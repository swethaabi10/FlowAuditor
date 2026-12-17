# Tier 5 (c): Early SLA-Breach Predictor (2nd Event, Time-Based Split)

## Approach
- **Prediction moment:** Immediately after the 2nd event of a case (`t2`).
- **Leak-free features:** `wait_1_2_s`, `biz_wait_1_2_s`, `bad_start`, `bad_trans_1_2`, `rework_1_2`, plus one-hot encoded `act1`, `act2`, `source1`, `source2`. Feature scaling and categorical vocabularies are fit **only** on the training split.
- **Time-based split:** Closed cases are sorted by `t2` ascending; the oldest 75% (`n = 60`) form the training set and the newest 25% (`n = 20`) form the test set.
- **Model:** Pure-Python L2-regularized logistic regression (`lr=0.1, l2=0.05, epochs=400`), zero external dependencies.

## Run
```bash
PYTHONPATH=src:stretch python3 stretch/sla_predictor.py
PYTHONPATH=src:stretch python3 -m unittest stretch/test_sla_predictor.py -v
```

## Sample Results (`n_train = 60`, `n_test = 20`)
- **Test breach rate / majority baseline:** `0.500`
- **Accuracy:** `0.650` (+15% over baseline)
- **Precision:** `0.800` | **Recall:** `0.400` | **F1:** `0.533`
- **Strongest signals:** `biz_wait_1_2_s` (`+0.533`) and `wait_1_2_s` (`+0.380`)

## What It Can and Cannot Tell the Business
- **Can tell the business:** Cases that already experience a long business-hour wait between their 1st and 2nd steps are substantially more likely to breach the 16-hour SLA (80% precision on flagged cases), enabling early triage/escalation at step 2.
- **Cannot tell the business:**
  1. **Root cause or downstream rework:** With 0.40 recall, 60% of breaches happen *after* step 2 (e.g., loops between `Assessed` and `Verified` or delays at `Approved -> Disbursed`), which cannot be seen at event 2.
  2. **Causal intervention effect:** A high weight on `biz_wait_1_2_s` does not prove that speeding up step 1->2 alone will prevent downstream bottlenecks.
  3. **Generalization on 80 cases:** With only 20 test cases, confidence intervals are wide; retraining and monitoring on larger historical windows are required before production alerting.
