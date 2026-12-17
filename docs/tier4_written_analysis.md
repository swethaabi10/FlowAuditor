# Tier 4: Written Analysis

## 1. Bottleneck by Total Wait vs. Mean Wait

Management should act on **total wait (`total_wait_s`)** when the goal is to reduce overall SLA breaches and total operational delay, because `total_wait_s = count × mean_wait_s` measures **aggregate system impact**, whereas `mean_wait_s` measures only **per-transition latency** and can be dominated by rare outliers.

**Example from `sample_data/expected/report.json`:**
- **`Approved -> Closed`**: `mean_wait_s = 240,000.0s` (66.7 hours), `count = 1`, `total_wait_s = 240,000s`.
- **`Received -> Verified`**: `mean_wait_s = 70,113.043s` (19.5 hours), `count = 69`, `total_wait_s = 4,837,800s` (1,343.8 hours).

Fixing `Approved -> Closed` saves at most 66.7 hours across 1 exceptional case, whereas cutting `Received -> Verified` wait time by even 20% saves **~269 hours** across 69 applications—nearly 4× the total time of the entire `Approved -> Closed` edge. (`mean_wait_s` is still useful as a secondary diagnostic to spot long-tail anomalies once high-volume bottlenecks are addressed.)

---

## 2. Why "Correct Clocks, Then Deduplicate" Matters

Deduplication groups events by `(case_id, activity, corrected_timestamp)`. If you deduplicate *before* correcting System B's clock skew, the same real-world event logged by both System A and System B appears to have **different** timestamps and fails to deduplicate.

**Concrete Example (`skew_b_minutes = 30`):**
- `e1`: `case_id="c1"`, `activity="Verified"`, `ts="2026-01-05T10:00:00"`, `source="A"`
- `e2`: `case_id="c1"`, `activity="Verified"`, `ts="2026-01-05T10:30:00"`, `source="B"`

- **Correct order (correct clocks -> deduplicate):** Subtracting 30 minutes from `e2` shifts it to `10:00:00`. Now `e1` and `e2` share `("c1", "Verified", 10:00:00)`, so `e2` is removed (`duplicates_removed = 1`), leaving 1 event.
- **Opposite order (deduplicate -> correct clocks):** Before correction, `e1` is at `10:00:00` and `e2` is at `10:30:00`. They do not match, so `duplicates_removed = 0`. Correcting clocks afterward moves `e2` to `10:00:00`, leaving **both** events in the trace and creating a false self-transition `Verified -> Verified` (inflating `rework_cases` and `bad_transition` counts).

---

## 3. Feature Leakage at the 2nd Event of a Case

At the moment the **2nd event** occurs (`t2`), only information observable up to `t2` is valid.

**Allowed Features (No Leakage):**
- **Early timing:** `t2 - t1` (wall-clock wait between event 1 and 2), `biz_seconds(t1, t2, holidays)` (business-hour wait so far), UTC hour and day-of-week of `t1` and `t2`.
- **Early process state:** `activity_1`, `activity_2`, transition `(activity_1, activity_2)`, `source_1`, `source_2`, `resource_1`, `resource_2`.
- **Early conformance/rework flags:** `is_bad_start` (`activity_1 not in model.start`), `is_bad_transition_1_2`, `is_early_rework` (`activity_1 == activity_2`).

**Forbidden Features (Leak Future Information):**
- Full-case outcomes or aggregates: total case duration (`t_last - t_first`), `is_closed`, `variant`, `missing_mandatory` count, total `rework_cases` / total event count.
- Future events or waits: whether `Rejected` or `Verified -> Assessed` occurs later, total `bad_transition` count across the full trace, or `t_last - t2`.
- Target-derived statistics computed across future cases (e.g., global variant breach rates computed on the test period).

---

## 4. What Goes Wrong If SMOTE Is Applied Before Train/Test Split

In highly imbalanced pass/fail datasets (such as Semiconductor Yield prediction, where failures are rare), applying **SMOTE before splitting** causes **synthetic data leakage**:

1. SMOTE generates synthetic minority ("fail") examples by interpolating in feature space between a minority sample and its $k$-nearest minority neighbors.
2. If applied to the full dataset before splitting, a minority sample in the **test set** is used to generate synthetic neighbors that land in the **training set** (and vice versa).
3. Because those synthetic training points sit right next to real test points, the model effectively memorizes the test set's minority neighborhood.
4. **Result:** Cross-validation and test metrics (PR-AUC, F1, recall) look artificially high, but the model fails to generalize to genuinely unseen production wafers.

**Correct workflow:** Split into train and test first (using a time-based or stratified split), and apply SMOTE **only inside the training fold** during cross-validation/fitting, evaluating on untouched real test samples.
