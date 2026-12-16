"""Tier 2: Independent SQLite SQL computation cross-checking the Python auditor."""
import json
import os
import sqlite3
import tempfile
import unittest

from flow_auditor.auditor import audit


def compute_via_sql(in_dir: str) -> dict:
    """Compute core Flow Auditor metrics independently using SQLite SQL."""
    with open(os.path.join(in_dir, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    with open(os.path.join(in_dir, "model.json"), encoding="utf-8") as f:
        model = json.load(f)

    skew_s = cfg["skew_b_minutes"] * 60
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE raw_events (event_id TEXT, case_id TEXT, activity TEXT, ts TEXT, resource TEXT, source TEXT)"
    )
    conn.execute("CREATE TABLE end_activities (activity TEXT PRIMARY KEY)")
    conn.executemany(
        "INSERT INTO end_activities VALUES (?)", [(a,) for a in model["end"]]
    )

    with open(os.path.join(in_dir, "events.jsonl"), encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    conn.executemany(
        "INSERT INTO raw_events VALUES (:event_id, :case_id, :activity, :ts, :resource, :source)",
        rows,
    )

    # SQLite unixepoch() parses ISO-8601 UTC strings directly.
    sql = """
    WITH corrected AS (
        SELECT
            event_id,
            case_id,
            activity,
            CAST(strftime('%s', ts) AS INTEGER) - CASE WHEN source = 'B' THEN ? ELSE 0 END AS t
        FROM raw_events
    ),
    ranked_dups AS (
        SELECT
            *,
            ROW_NUMBER() OVER (PARTITION BY case_id, activity, t ORDER BY event_id ASC) AS rn
        FROM corrected
    ),
    deduped AS (
        SELECT event_id, case_id, activity, t
        FROM ranked_dups
        WHERE rn = 1
    ),
    ordered AS (
        SELECT
            event_id,
            case_id,
            activity,
            t,
            ROW_NUMBER() OVER (PARTITION BY case_id ORDER BY t ASC, event_id ASC) AS pos,
            COUNT(*) OVER (PARTITION BY case_id) AS case_len,
            LEAD(activity) OVER (PARTITION BY case_id ORDER BY t ASC, event_id ASC) AS next_activity,
            LEAD(t) OVER (PARTITION BY case_id ORDER BY t ASC, event_id ASC) AS next_t
        FROM deduped
    ),
    case_stats AS (
        SELECT
            case_id,
            MAX(CASE WHEN pos = case_len AND activity IN (SELECT activity FROM end_activities) THEN 1 ELSE 0 END) AS is_closed,
            CASE WHEN COUNT(*) != COUNT(DISTINCT activity) THEN 1 ELSE 0 END AS has_rework
        FROM ordered
        GROUP BY case_id
    )
    SELECT
        (SELECT COUNT(*) FROM raw_events) AS events_in,
        (SELECT COUNT(*) FROM raw_events) - (SELECT COUNT(*) FROM deduped) AS duplicates_removed,
        (SELECT COUNT(*) FROM case_stats) AS cases,
        (SELECT COALESCE(SUM(is_closed), 0) FROM case_stats) AS closed_cases,
        (SELECT COALESCE(SUM(1 - is_closed), 0) FROM case_stats) AS open_cases,
        (SELECT COALESCE(SUM(has_rework), 0) FROM case_stats) AS rework_cases
    """
    row = conn.execute(sql, (skew_s,)).fetchone()

    dfg_sql = """
    WITH corrected AS (
        SELECT event_id, case_id, activity,
               CAST(strftime('%s', ts) AS INTEGER) - CASE WHEN source = 'B' THEN ? ELSE 0 END AS t
        FROM raw_events
    ),
    deduped AS (
        SELECT event_id, case_id, activity, t
        FROM (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY case_id, activity, t ORDER BY event_id ASC) AS rn
            FROM corrected
        ) WHERE rn = 1
    ),
    ordered AS (
        SELECT
            activity AS src,
            LEAD(activity) OVER (PARTITION BY case_id ORDER BY t ASC, event_id ASC) AS dst,
            LEAD(t) OVER (PARTITION BY case_id ORDER BY t ASC, event_id ASC) - t AS wait_s
        FROM deduped
    )
    SELECT src, dst, COUNT(*) AS cnt, SUM(wait_s) AS total_wait_s
    FROM ordered
    WHERE dst IS NOT NULL
    GROUP BY src, dst
    ORDER BY src ASC, dst ASC
    """
    dfg_rows = conn.execute(dfg_sql, (skew_s,)).fetchall()
    dfg = [
        {
            "from": src,
            "to": dst,
            "count": cnt,
            "total_wait_s": tot,
            "mean_wait_s": round(tot / cnt, 3),
        }
        for src, dst, cnt, tot in dfg_rows
    ]
    bn = min(dfg, key=lambda r: (-r["total_wait_s"], r["from"], r["to"])) if dfg else None

    return {
        "events_in": row[0],
        "duplicates_removed": row[1],
        "cases": row[2],
        "closed_cases": row[3],
        "open_cases": row[4],
        "rework_cases": row[5],
        "dfg": dfg,
        "bottleneck": {"from": bn["from"], "to": bn["to"]} if bn else None,
    }


class SqlCrossCheckTests(unittest.TestCase):
    def test_sql_matches_python_on_sample_data(self):
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        in_dir = os.path.join(root, "sample_data", "input")
        py_res = audit(in_dir, tempfile.mkdtemp())
        sql_res = compute_via_sql(in_dir)

        for key in (
            "events_in",
            "duplicates_removed",
            "cases",
            "closed_cases",
            "open_cases",
            "rework_cases",
            "dfg",
            "bottleneck",
        ):
            self.assertEqual(py_res[key], sql_res[key], f"Mismatch on {key}")


if __name__ == "__main__":
    unittest.main()
