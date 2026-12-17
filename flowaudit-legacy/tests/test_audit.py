import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flowaudit.audit import biz_seconds, percentile, run  # noqa: E402

MODEL = {"start": ["A"], "end": ["C"], "allowed": [["A", "B"], ["B", "C"]], "mandatory": ["A", "B"]}


def make(events, sla=8):
    d = tempfile.mkdtemp()
    with open(d + "/events.jsonl", "w") as f:
        for i, (c, a, t) in enumerate(events):
            f.write(json.dumps({"event_id": f"e{i:03d}", "case_id": c, "activity": a, "ts": t, "resource": "u", "source": "A"}) + "\n")
    json.dump(MODEL, open(d + "/model.json", "w"))
    json.dump({"skew_b_minutes": 0, "holidays": [], "sla_hours": sla}, open(d + "/config.json", "w"))
    return run(d, d + "/out")


class AuditTests(unittest.TestCase):
    def test_simple_case(self):
        r = make([("c1", "A", "2026-01-05T09:00:00"), ("c1", "B", "2026-01-05T10:00:00"), ("c1", "C", "2026-01-05T11:00:00")])
        self.assertEqual((r["cases"], r["closed_cases"], r["open_cases"]), (1, 1, 0))
        self.assertEqual(r["duration_p50_s"], 7200)
        self.assertEqual(r["conformance"]["conforming_cases"], 1)

    def test_business_seconds_within_day(self):
        self.assertEqual(biz_seconds(1767603600, 1767607200, set()), 3600)

    def test_percentile_single(self):
        self.assertEqual(percentile([5], 90), 5)

    def test_bad_transition_counted(self):
        r = make([("c1", "A", "2026-01-05T09:00:00"), ("c1", "C", "2026-01-05T10:00:00")])
        self.assertEqual(r["conformance"]["violations"]["bad_transition"], 1)

    def test_exact_duplicate_removed(self):
        r = make([("c1", "A", "2026-01-05T09:00:00"), ("c1", "A", "2026-01-05T09:00:00")])
        self.assertEqual(r["duplicates_removed"], 1)


if __name__ == "__main__":
    unittest.main()
