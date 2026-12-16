"""Tier 2: Hand-built unit tests covering every rule in Section 2 and all edge cases."""
import json
import os
import tempfile
import unittest

from flow_auditor.auditor import audit, biz_seconds, nearest_rank_percentile

MODEL = {
    "start": ["Received"],
    "end": ["Closed"],
    "allowed": [["Received", "Verified"], ["Verified", "Assessed"], ["Assessed", "Closed"]],
    "mandatory": ["Received", "Verified", "Assessed"],
}


def run_case(events, model=None, config=None):
    d = tempfile.mkdtemp()
    in_dir = os.path.join(d, "in")
    out_dir = os.path.join(d, "out")
    os.makedirs(in_dir)
    with open(os.path.join(in_dir, "events.jsonl"), "w", encoding="utf-8") as f:
        for ev in events:
            f.write(json.dumps(ev) + "\n")
    with open(os.path.join(in_dir, "model.json"), "w", encoding="utf-8") as f:
        json.dump(model or MODEL, f)
    with open(os.path.join(in_dir, "config.json"), "w", encoding="utf-8") as f:
        json.dump(
            config or {"skew_b_minutes": 30, "holidays": [], "sla_hours": 8},
            f,
        )
    return audit(in_dir, out_dir)


class RulebookTests(unittest.TestCase):
    def test_sample_data_matches_expected(self):
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        out_dir = tempfile.mkdtemp()
        got = audit(os.path.join(root, "sample_data", "input"), out_dir)
        with open(os.path.join(root, "sample_data", "expected", "report.json"), encoding="utf-8") as f:
            expected = json.load(f)
        self.assertEqual(got, expected)

    def test_skew_before_dedupe_and_smallest_event_id_kept(self):
        # Source B is +30m ahead; after subtracting 30m, both events are at 09:00:00.
        # Smallest event_id ("e01") must be kept, and 1 duplicate counted.
        events = [
            {"event_id": "e02", "case_id": "c1", "activity": "Received", "ts": "2026-01-05T09:00:00", "resource": "u1", "source": "A"},
            {"event_id": "e01", "case_id": "c1", "activity": "Received", "ts": "2026-01-05T09:30:00", "resource": "u1", "source": "B"},
        ]
        r = run_case(events)
        self.assertEqual(r["events_in"], 2)
        self.assertEqual(r["duplicates_removed"], 1)
        self.assertEqual(r["cases"], 1)
        self.assertEqual(r["variants_top5"], [{"variant": "Received", "count": 1}])

    def test_tie_order_uses_event_id_ascending(self):
        # Input rows are out of order with identical timestamps; trace must sort by event_id ascending.
        events = [
            {"event_id": "e03", "case_id": "c1", "activity": "Closed", "ts": "2026-01-05T09:00:00", "resource": "u1", "source": "A"},
            {"event_id": "e01", "case_id": "c1", "activity": "Received", "ts": "2026-01-05T09:00:00", "resource": "u1", "source": "A"},
            {"event_id": "e02", "case_id": "c1", "activity": "Verified", "ts": "2026-01-05T09:00:00", "resource": "u1", "source": "A"},
        ]
        r = run_case(events)
        self.assertEqual(r["variants_top5"], [{"variant": "Received>Verified>Closed", "count": 1}])

    def test_weekend_and_holiday_excluded_from_sla(self):
        # Fri 16:00 -> Tue 10:00 with Mon as holiday:
        # Fri 16:00-17:00 (1h) + Sat (0h) + Sun (0h) + Mon holiday (0h) + Tue 09:00-10:00 (1h) = 2h = 7200s.
        start_ts = 1767369600  # 2026-01-02T16:00:00Z (Friday)
        end_ts = 1767693600    # 2026-01-06T10:00:00Z (Tuesday)
        self.assertEqual(biz_seconds(start_ts, end_ts, {"2026-01-05"}), 7200)

        events = [
            {"event_id": "e1", "case_id": "c1", "activity": "Received", "ts": "2026-01-02T16:00:00", "resource": "u1", "source": "A"},
            {"event_id": "e2", "case_id": "c1", "activity": "Closed", "ts": "2026-01-06T10:00:00", "resource": "u1", "source": "A"},
        ]
        # SLA = 2h (7200s): exact boundary is NOT a breach.
        r_ok = run_case(events, config={"skew_b_minutes": 0, "holidays": ["2026-01-05"], "sla_hours": 2})
        self.assertEqual(r_ok["sla_breaches"], 0)
        # SLA = 1h (3600s): 7200 > 3600 IS a breach.
        r_breach = run_case(events, config={"skew_b_minutes": 0, "holidays": ["2026-01-05"], "sla_hours": 1})
        self.assertEqual(r_breach["sla_breaches"], 1)

    def test_nearest_rank_percentiles_n_1_2_10_and_empty(self):
        self.assertIsNone(nearest_rank_percentile([], 50))
        self.assertIsNone(nearest_rank_percentile([], 90))
        # n = 1
        self.assertEqual(nearest_rank_percentile([42], 50), 42)
        self.assertEqual(nearest_rank_percentile([42], 90), 42)
        # n = 2: ceil(0.5*2)=1 -> 10; ceil(0.9*2)=2 -> 20
        self.assertEqual(nearest_rank_percentile([20, 10], 50), 10)
        self.assertEqual(nearest_rank_percentile([20, 10], 90), 20)
        # n = 10: ceil(0.5*10)=5 -> 50; ceil(0.9*10)=9 -> 90
        vals = [100, 10, 90, 20, 80, 30, 70, 40, 60, 50]
        self.assertEqual(nearest_rank_percentile(vals, 50), 50)
        self.assertEqual(nearest_rank_percentile(vals, 90), 90)

    def test_open_case_not_charged_missing_mandatory(self):
        # Open case ends at Received (missing Verified, Assessed), must have 0 missing_mandatory.
        # Closed case ends at Closed (missing Verified, Assessed), must have 2 missing_mandatory.
        events = [
            {"event_id": "e1", "case_id": "c_open", "activity": "Received", "ts": "2026-01-05T09:00:00", "resource": "u1", "source": "A"},
            {"event_id": "e2", "case_id": "c_closed", "activity": "Received", "ts": "2026-01-05T09:00:00", "resource": "u1", "source": "A"},
            {"event_id": "e3", "case_id": "c_closed", "activity": "Closed", "ts": "2026-01-05T10:00:00", "resource": "u1", "source": "A"},
        ]
        r = run_case(events)
        self.assertEqual(r["open_cases"], 1)
        self.assertEqual(r["closed_cases"], 1)
        self.assertEqual(r["conformance"]["violations"]["missing_mandatory"], 2)
        self.assertEqual(r["conformance"]["conforming_cases"], 1)

    def test_bottleneck_uses_total_wait_with_lex_tiebreak(self):
        # A->B has 2 transitions of 100s (total 200s, mean 100s)
        # B->C has 1 transition of 150s (total 150s, mean 150s)
        # Bottleneck must be A->B (largest total_wait_s).
        events = [
            {"event_id": "e1", "case_id": "c1", "activity": "Received", "ts": "2026-01-05T09:00:00", "resource": "u1", "source": "A"},
            {"event_id": "e2", "case_id": "c1", "activity": "Verified", "ts": "2026-01-05T09:01:40", "resource": "u1", "source": "A"},
            {"event_id": "e3", "case_id": "c1", "activity": "Closed", "ts": "2026-01-05T09:04:10", "resource": "u1", "source": "A"},
            {"event_id": "e4", "case_id": "c2", "activity": "Received", "ts": "2026-01-05T10:00:00", "resource": "u1", "source": "A"},
            {"event_id": "e5", "case_id": "c2", "activity": "Verified", "ts": "2026-01-05T10:01:40", "resource": "u1", "source": "A"},
        ]
        r = run_case(events)
        self.assertEqual(r["bottleneck"], {"from": "Received", "to": "Verified"})

    def test_edge_cases_all_open_single_event_all_duplicates_empty(self):
        # All open + single event
        r_open = run_case([
            {"event_id": "e1", "case_id": "c1", "activity": "Received", "ts": "2026-01-05T09:00:00", "resource": "u1", "source": "A"},
        ])
        self.assertEqual(r_open["closed_cases"], 0)
        self.assertEqual(r_open["open_cases"], 1)
        self.assertIsNone(r_open["bottleneck"])
        self.assertIsNone(r_open["duration_p50_s"])
        self.assertIsNone(r_open["duration_p90_s"])
        self.assertEqual(r_open["sla_breaches"], 0)

        # Everything duplicated
        r_dup = run_case([
            {"event_id": "e1", "case_id": "c1", "activity": "Received", "ts": "2026-01-05T09:00:00", "resource": "u1", "source": "A"},
            {"event_id": "e2", "case_id": "c1", "activity": "Received", "ts": "2026-01-05T09:00:00", "resource": "u1", "source": "A"},
            {"event_id": "e3", "case_id": "c1", "activity": "Received", "ts": "2026-01-05T09:30:00", "resource": "u1", "source": "B"},
        ])
        self.assertEqual(r_dup["events_in"], 3)
        self.assertEqual(r_dup["duplicates_removed"], 2)
        self.assertEqual(r_dup["cases"], 1)

        # Empty log
        r_empty = run_case([])
        self.assertEqual(r_empty["events_in"], 0)
        self.assertEqual(r_empty["cases"], 0)
        self.assertIsNone(r_empty["bottleneck"])
        self.assertIsNone(r_empty["duration_p50_s"])


if __name__ == "__main__":
    unittest.main()
