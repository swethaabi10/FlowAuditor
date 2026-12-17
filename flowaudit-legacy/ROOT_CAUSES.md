# Root Cause Notes (`flowaudit-legacy`)

All six defects were reproduced with failing tests in `tests/test_defects.py` before patching `flowaudit/audit.py`.

## 1. Duplicate count too low (`correct_and_dedupe`)
- **Symptom:** *"The number of duplicate events looks too low."*
- **Failing test:** `test_defect_1_skew_b_not_subtracted_before_dedupe` (returned `0` instead of `1`).
- **Root cause:** `correct_and_dedupe(events, skew_b_min)` accepted `skew_b_min` as a parameter but never subtracted `skew_b_min * 60` from events where `source == "B"`. As a result, duplicate events logged by System A and System B had timestamps differing by `skew_b_minutes` and failed to match on `(case_id, activity, t)`.
- **Fix:** Subtract `skew_b_min * 60` from `t` for `source == "B"` before building the deduplication key.

## 2. Steps in impossible order (`sort_trace`)
- **Symptom:** *"Traces of different cases have steps in impossible order."*
- **Failing test:** `test_defect_2_tie_order_not_broken_by_event_id` (returned `"C>A>B"` instead of `"A>B>C"`).
- **Root cause:** `sort_trace(evs)` sorted only by `e["t"]`. Because `events.jsonl` rows can arrive in any order, events with equal corrected timestamps retained arbitrary input order instead of breaking ties by `event_id` ascending.
- **Fix:** Sort by `(e["t"], e["event_id"])`.

## 3. SLA breaches wrong across public holidays (`biz_seconds`)
- **Symptom:** *"SLA breaches change when a public holiday falls inside a case."*
- **Failing test:** `test_defect_3_holidays_not_excluded_from_biz_seconds` (returned `28800` instead of `0` on `2026-01-26`).
- **Root cause:** `biz_seconds(a, b, holidays)` checked `dt.weekday() < 5` but ignored the `holidays` set, counting weekday public holidays as 8-hour working days.
- **Fix:** Exclude days where `dt.strftime("%Y-%m-%d") in holidays`.

## 4. Wrong bottleneck ("slowest step") (`bottleneck_key`)
- **Symptom:** *'The "slowest step" in the report is not the step that costs the most time.'*
- **Failing test:** `test_defect_4_bottleneck_ranked_by_mean_instead_of_total_wait` (returned `B->C` instead of `A->B`).
- **Root cause:** `bottleneck_key(row)` ranked transitions by `-row["mean_wait_s"]` rather than `-row["total_wait_s"]`, allowing low-frequency, high-mean transitions to outrank high-volume transitions that consume far more total waiting time.
- **Fix:** Rank by `(-row["total_wait_s"], row["from"], row["to"])`.

## 5. Percentiles off by one position (`percentile`)
- **Symptom:** *"A few percentiles look off by one position."*
- **Failing test:** `test_defect_5_percentile_off_by_one_nearest_rank` (for `n = 10, p = 50`, returned `60` instead of `50`).
- **Root cause:** `percentile(vals, p)` computed the 0-based index via `int(p * len(vals) / 100)` instead of the nearest-rank formula `ceil(p / 100 * n) - 1`. For `p = 50, n = 10`, `int(5.0)` indexed position `5` (6th element = `60`) instead of rank `5` (index `4` = `50`).
- **Fix:** Use exact integer ceiling `rank = max(1, (p * len(vals) + 99) // 100)` and return `vals[rank - 1]`.

## 6. Open cases charged for missing mandatory steps (`mandatory_applies`)
- **Symptom:** *"Cases that are still in progress are reported as missing mandatory steps."*
- **Failing test:** `test_defect_6_open_case_charged_missing_mandatory` (returned `1` instead of `0`).
- **Root cause:** `mandatory_applies(closed)` ignored `closed` and hardcoded `return True`, penalizing in-progress cases for steps they had not yet reached.
- **Fix:** Return `closed` so `missing_mandatory` is evaluated only on closed cases.
