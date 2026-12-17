"""Tier 5 (c): Leak-free 2nd-event SLA-breach predictor with a time-based split."""
from __future__ import annotations

import json
import math
import os
from typing import Any

from flow_auditor.auditor import biz_seconds, correct_and_dedupe, read_jsonl, sort_trace


def build_2nd_event_dataset(in_dir: str) -> list[dict[str, Any]]:
    """Extract leak-free features observable at the 2nd event for closed cases >= 2 events."""
    events = read_jsonl(os.path.join(in_dir, "events.jsonl"))
    with open(os.path.join(in_dir, "model.json"), encoding="utf-8") as f:
        model = json.load(f)
    with open(os.path.join(in_dir, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)

    holidays = set(cfg["holidays"])
    sla_seconds = cfg["sla_hours"] * 3600
    starts = set(model["start"])
    ends = set(model["end"])
    allowed = {tuple(pair) for pair in model["allowed"]}

    deduped, _ = correct_and_dedupe(events, cfg["skew_b_minutes"])
    cases: dict[str, list[dict[str, Any]]] = {}
    for ev in deduped:
        cases.setdefault(ev["case_id"], []).append(ev)

    rows: list[dict[str, Any]] = []
    for cid in sorted(cases):
        trace = sort_trace(cases[cid])
        if len(trace) < 2 or trace[-1]["activity"] not in ends:
            continue
        e1, e2 = trace[0], trace[1]
        t1, t2 = e1["t"], e2["t"]
        label = 1 if biz_seconds(trace[0]["t"], trace[-1]["t"], holidays) > sla_seconds else 0
        rows.append(
            {
                "case_id": cid,
                "t1": t1,
                "t2": t2,
                "wait_1_2_s": float(t2 - t1),
                "biz_wait_1_2_s": float(biz_seconds(t1, t2, holidays)),
                "bad_start": 1.0 if e1["activity"] not in starts else 0.0,
                "bad_trans_1_2": 1.0 if (e1["activity"], e2["activity"]) not in allowed else 0.0,
                "rework_1_2": 1.0 if e1["activity"] == e2["activity"] else 0.0,
                "act1": e1["activity"],
                "act2": e2["activity"],
                "source1": e1["source"],
                "source2": e2["source"],
                "label": label,
            }
        )
    # Time-based ordering by t2 (the prediction moment)
    rows.sort(key=lambda r: (r["t2"], r["case_id"]))
    return rows


def _encode_features(
    train_rows: list[dict[str, Any]], test_rows: list[dict[str, Any]]
) -> tuple[list[list[float]], list[int], list[list[float]], list[int], list[str]]:
    num_cols = ["wait_1_2_s", "biz_wait_1_2_s", "bad_start", "bad_trans_1_2", "rework_1_2"]
    cat_cols = ["act1", "act2", "source1", "source2"]

    # Fit scaling and vocabulary strictly on train_rows (no test leakage).
    means = {c: sum(r[c] for r in train_rows) / len(train_rows) for c in num_cols}
    stds = {}
    for c in num_cols:
        var = sum((r[c] - means[c]) ** 2 for r in train_rows) / len(train_rows)
        stds[c] = math.sqrt(var) or 1.0

    vocab: dict[str, list[str]] = {
        c: sorted({r[c] for r in train_rows}) for c in cat_cols
    }
    feature_names = num_cols + [f"{c}={v}" for c in cat_cols for v in vocab[c]]

    def transform(rows: list[dict[str, Any]]) -> tuple[list[list[float]], list[int]]:
        X, y = [], []
        for r in rows:
            vec = [(r[c] - means[c]) / stds[c] for c in num_cols]
            for c in cat_cols:
                for v in vocab[c]:
                    vec.append(1.0 if r[c] == v else 0.0)
            X.append(vec)
            y.append(r["label"])
        return X, y

    X_train, y_train = transform(train_rows)
    X_test, y_test = transform(test_rows)
    return X_train, y_train, X_test, y_test, feature_names


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def train_logistic_regression(
    X: list[list[float]], y: list[int], lr: float = 0.1, l2: float = 0.05, epochs: int = 400
) -> tuple[list[float], float]:
    n = len(X)
    d = len(X[0])
    w = [0.0] * d
    b = 0.0
    for _ in range(epochs):
        gw = [0.0] * d
        gb = 0.0
        for xi, yi in zip(X, y):
            p = _sigmoid(sum(wj * xij for wj, xij in zip(w, xi)) + b)
            err = p - yi
            gb += err
            for j in range(d):
                gw[j] += err * xi[j]
        b -= lr * (gb / n)
        for j in range(d):
            w[j] -= lr * (gw[j] / n + l2 * w[j])
    return w, b


def evaluate_time_split(in_dir: str, train_frac: float = 0.75) -> dict[str, Any]:
    rows = build_2nd_event_dataset(in_dir)
    split_idx = max(1, int(len(rows) * train_frac))
    train_rows, test_rows = rows[:split_idx], rows[split_idx:]
    X_train, y_train, X_test, y_test, feature_names = _encode_features(train_rows, test_rows)
    w, b = train_logistic_regression(X_train, y_train)

    preds = [
        1 if _sigmoid(sum(wj * xij for wj, xij in zip(w, xi)) + b) >= 0.5 else 0
        for xi in X_test
    ]
    tp = sum(1 for p, y in zip(preds, y_test) if p == 1 and y == 1)
    fp = sum(1 for p, y in zip(preds, y_test) if p == 1 and y == 0)
    fn = sum(1 for p, y in zip(preds, y_test) if p == 0 and y == 1)
    tn = sum(1 for p, y in zip(preds, y_test) if p == 0 and y == 0)

    acc = (tp + tn) / len(y_test) if y_test else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    majority_acc = max(sum(y_test), len(y_test) - sum(y_test)) / len(y_test)

    top_weights = sorted(zip(feature_names, w), key=lambda kv: -abs(kv[1]))[:5]
    return {
        "train_size": len(train_rows),
        "test_size": len(test_rows),
        "test_breach_rate": round(sum(y_test) / len(y_test), 3),
        "majority_baseline_acc": round(majority_acc, 3),
        "accuracy": round(acc, 3),
        "precision": round(prec, 3),
        "recall": round(rec, 3),
        "f1": round(f1, 3),
        "top_features": [(name, round(val, 3)) for name, val in top_weights],
    }


if __name__ == "__main__":
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    metrics = evaluate_time_split(os.path.join(root, "sample_data", "input"))
    print(json.dumps(metrics, indent=2))
