# Test Suite & Limitations (Tier 2)

## Running the Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## What Is Covered
- `tests/test_rules.py`: Hand-built tiny logs verifying every rule in Section 2 (skew correction before deduplication, smallest `event_id` retention, tie-breaking by `event_id`, weekend and public holiday exclusion in SLA calculation, nearest-rank percentiles at `n = 0, 1, 2, 10`, open cases excluded from `missing_mandatory`, `total_wait_s` bottleneck ranking, and edge cases: all open, single event, all duplicates, empty log) plus exact comparison against `sample_data/expected/report.json`.
- `tests/test_sql_crosscheck.py`: Independent SQLite SQL implementation computing `events_in`, `duplicates_removed`, `cases`, `closed_cases`, `open_cases`, `rework_cases`, `dfg`, and `bottleneck`, verified against the Python auditor.

## What Our Tests Cannot Detect
1. **Domain / Model Validity:** Tests cannot detect if `model.json` itself misstates the real loan workflow (e.g., an omitted allowed transition or wrong `end` state).
2. **External Clock-Skew Sign Convention:** Tests verify the specification rule (*subtract `skew_b_minutes` from source B*). If System B's real-world clock were actually behind rather than ahead, unit tests would pass while real metrics would be wrong.
3. **Unseen Input Schema / Malformed Data:** Tests assume valid JSONL rows with UTC `YYYY-MM-DDTHH:MM:SS` timestamps and required fields; corrupted rows, timezones with offsets, or missing keys are not fuzzed.
4. **Scale & Memory Limits:** Hand-built logs and the 526-row sample do not stress-test multi-million-row memory usage or Docker container I/O timeouts.
5. **SLA Business-Seconds Independent SQL Check:** The SQLite cross-check validates counts, DFG, bottleneck, and rework, while `biz_seconds` and percentiles are covered by hand-calculated unit tests rather than a second SQL implementation.
