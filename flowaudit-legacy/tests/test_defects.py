"""Tier 3: Six regression tests reproducing each reported defect in flowaudit-legacy."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flowaudit.audit import biz_seconds, percentile, run  # noqa: E402

MODEL = {
    "start": ["A"],
    "end": ["C"],
    "allowed": [["A", "B"], ["B", "C"]],
    "mandatory": ["A", "B"],
}


def run_legacy(events, holidays=None, skew_b=0, sla=8):
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "events.jsonl"), "w", encoding="utf-8") as f:
        for i, (eid, cid, act, ts_str, src) in enumerate(events):
            f.write(
                json.dumps(
                    {
                        "event_id": eid,
                        "case_id": cid,
                        "activity": act,
                        "ts": ts_str,
                        "resource": "u",
                        "source": src,
                    }
                )
                + "\n"
            )
    with open(os.path.join(d, "model.json"), "w", encoding="utf-8") as f:
        json.dump(MODEL, f)
    with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
        json.dump(
            {"skew_b_minutes": skew_b, "holidays": holidays or [], "sla_hours": sla},
            f,
        )
    return run(d, os.path.join(d, "out"))


class LegacyDefectTests(unittest.TestCase):
    def test_defect_1_skew_b_not_subtracted_before_dedupe(self):
        # Symptom: "the number of duplicate events looks too low"
        r = run_legacy(
            [
                ("e1", "c1", "A", "2026-01-05T09:00:00", "A"),
                ("e2", "c1", "A", "2026-01-05T09:30:00", "B"),
            ],
            skew_b=30,
        )
        self.assertEqual(r["duplicates_removed"], 1)

    def test_defect_2_tie_order_not_broken_by_event_id(self):
        # Symptom: "traces of different cases have steps in impossible order"
        r = run_legacy(
            [
                ("e3", "c1", "C", "2026-01-05T09:00:00", "A"),
                ("e1", "c1", "A", "2026-01-05T09:00:00", "A"),
                ("e2", "c1", "B", "2026-01-05T09:00:00", "A"),
            ]
        )
        self.assertEqual(r["variants_top5"][0]["variant"], "A>B>C")

    def test_defect_3_holidays_not_excluded_from_biz_seconds(self):
        # Symptom: "SLA breaches change when a public holiday falls inside a case"
        # 2026-01-26 is Monday; 09:00 to 17:00 UTC on a holiday must be 0 working seconds.
        start_ts = 1769418000  # 2026-01-26T09:00:00Z
        end_ts = 1769446800    # 2026-01-26T17:00:00Z
        self.assertEqual(biz_seconds(start_ts, end_ts, {"2026-01-26"}), 0)

    def test_defect_4_bottleneck_ranked_by_mean_instead_of_total_wait(self):
        # Symptom: 'the "slowest step" in the report is not the step that costs the most time'
        # A->B occurs twice for 100s each (total 200s, mean 100s).
        # B->C occurs once for 150s (total 150s, mean 150s).
        r = run_legacy(
            [
                ("e1", "c1", "A", "2026-01-05T09:00:00", "A"),
                ("e2", "c1", "B", "2026-01-05T09:01:40", "A"),
                ("e3", "c1", "C", "2026-01-05T09:04:10", "A"),
                ("e4", "c2", "A", "2026-01-05T10:00:00", "A"),
                ("e5", "c2", "B", "2026-01-05T10:01:40", "A"),
            ]
        )
        self.assertEqual(r["bottleneck"], {"from": "A", "to": "B"})

    def test_defect_5_percentile_off_by_one_nearest_rank(self):
        # Symptom: "a few percentiles look off by one position"
        # For n=10, p=50 -> rank ceil(5.0) = 5 -> value 50 (legacy returned index 5 -> 60).
        vals = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
        self.assertEqual(percentile(vals, 50), 50)

    def test_defect_6_open_case_charged_missing_mandatory(self):
        # Symptom: "cases that are still in progress are reported as missing mandatory steps"
        r = run_legacy([("e1", "c1", "A", "2026-01-05T09:00:00", "A")])
        self.assertEqual(r["open_cases"], 1)
        self.assertEqual(r["conformance"]["violations"]["missing_mandatory"], 0)


if __name__ == "__main__":
    unittest.main()
