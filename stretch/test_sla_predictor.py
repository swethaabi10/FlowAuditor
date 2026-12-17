"""Tests for Tier 5(c) SLA-breach predictor verifying time-based split and no leakage."""
import os
import unittest

from sla_predictor import build_2nd_event_dataset, evaluate_time_split


class SlaPredictorTests(unittest.TestCase):
    def test_time_based_split_is_chronological(self):
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        rows = build_2nd_event_dataset(os.path.join(root, "sample_data", "input"))
        split_idx = int(len(rows) * 0.75)
        max_train_t2 = max(r["t2"] for r in rows[:split_idx])
        min_test_t2 = min(r["t2"] for r in rows[split_idx:])
        self.assertLessEqual(max_train_t2, min_test_t2)

    def test_evaluate_time_split_runs_and_reports_metrics(self):
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        metrics = evaluate_time_split(os.path.join(root, "sample_data", "input"))
        self.assertEqual(metrics["train_size"] + metrics["test_size"], 80)
        self.assertGreaterEqual(metrics["accuracy"], 0.0)
        self.assertLessEqual(metrics["accuracy"], 1.0)


if __name__ == "__main__":
    unittest.main()
