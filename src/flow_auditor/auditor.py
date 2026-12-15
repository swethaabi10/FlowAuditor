"""Core Flow Auditor implementation matching Challenge 07 specification."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

TS_FORMAT = "%Y-%m-%dT%H:%M:%S"
SECONDS_PER_DAY = 86400
WORK_START_OFFSET_S = 9 * 3600
WORK_END_OFFSET_S = 17 * 3600


def read_jsonl(path: str) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def parse_utc_ts(ts_str: str) -> int:
    return int(datetime.strptime(ts_str, TS_FORMAT).replace(tzinfo=timezone.utc).timestamp())


def biz_seconds(start_ts: int, end_ts: int, holidays: set[str]) -> int:
    """Return working seconds in [start_ts, end_ts): Mon-Fri 09:00-17:00 UTC, excluding holidays."""
    if end_ts <= start_ts:
        return 0
    total = 0
    start_day_dt = datetime.fromtimestamp(start_ts, tz=timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    day_ts = int(start_day_dt.timestamp())
    while day_ts < end_ts:
        dt = datetime.fromtimestamp(day_ts, tz=timezone.utc)
        if dt.weekday() < 5 and dt.strftime("%Y-%m-%d") not in holidays:
            win_lo = max(start_ts, day_ts + WORK_START_OFFSET_S)
            win_hi = min(end_ts, day_ts + WORK_END_OFFSET_S)
            if win_hi > win_lo:
                total += win_hi - win_lo
        day_ts += SECONDS_PER_DAY
    return total


def correct_and_dedupe(
    events: list[dict[str, Any]], skew_b_minutes: int
) -> tuple[list[dict[str, Any]], int]:
    """Correct System B clock skew first, then deduplicate by (case_id, activity, t)."""
    skew_s = skew_b_minutes * 60
    best: dict[tuple[str, str, int], dict[str, Any]] = {}
    for event in events:
        t = parse_utc_ts(event["ts"])
        if event["source"] == "B":
            t -= skew_s
        corrected = {**event, "t": t}
        key = (corrected["case_id"], corrected["activity"], t)
        if key not in best or corrected["event_id"] < best[key]["event_id"]:
            best[key] = corrected
    deduped = list(best.values())
    return deduped, len(events) - len(deduped)


def sort_trace(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order case events by corrected timestamp ascending, ties broken by event_id ascending."""
    return sorted(events, key=lambda e: (e["t"], e["event_id"]))


def nearest_rank_percentile(values: list[int], p: int) -> int | None:
    """Compute nearest-rank percentile using exact integer arithmetic: ceil(p/100 * n)."""
    if not values:
        return None
    ordered = sorted(values)
    n = len(ordered)
    rank_1_based = max(1, (p * n + 99) // 100)
    return ordered[rank_1_based - 1]


def audit(in_dir: str, out_dir: str) -> dict[str, Any]:
    """Run the full Flow Auditor pipeline on in_dir and write report.json to out_dir."""
    events = read_jsonl(os.path.join(in_dir, "events.jsonl"))
    with open(os.path.join(in_dir, "model.json"), encoding="utf-8") as f:
        model = json.load(f)
    with open(os.path.join(in_dir, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)

    holidays = set(cfg["holidays"])
    sla_seconds = cfg["sla_hours"] * 3600
    deduped, duplicates_removed = correct_and_dedupe(events, cfg["skew_b_minutes"])

    cases: dict[str, list[dict[str, Any]]] = {}
    for event in deduped:
        cases.setdefault(event["case_id"], []).append(event)

    allowed = {tuple(pair) for pair in model["allowed"]}
    starts = set(model["start"])
    ends = set(model["end"])
    mandatory = list(model["mandatory"])

    variants: dict[tuple[str, ...], int] = {}
    edges: dict[tuple[str, str], list[int]] = {}
    durations: list[int] = []
    sla_breaches = 0
    closed_cases = 0
    open_cases = 0
    violations = {"bad_start": 0, "bad_transition": 0, "missing_mandatory": 0}
    conforming_cases = 0
    rework_cases = 0

    for cid in sorted(cases):
        trace = sort_trace(cases[cid])
        activities = [e["activity"] for e in trace]
        variant_key = tuple(activities)
        variants[variant_key] = variants.get(variant_key, 0) + 1

        is_closed = activities[-1] in ends
        if is_closed:
            closed_cases += 1
        else:
            open_cases += 1

        case_violations = 0
        if activities[0] not in starts:
            violations["bad_start"] += 1
            case_violations += 1

        for prev_ev, next_ev in zip(trace, trace[1:]):
            pair = (prev_ev["activity"], next_ev["activity"])
            agg = edges.setdefault(pair, [0, 0])
            agg[0] += 1
            agg[1] += next_ev["t"] - prev_ev["t"]
            if pair not in allowed:
                violations["bad_transition"] += 1
                case_violations += 1

        if is_closed:
            act_set = set(activities)
            for req in mandatory:
                if req not in act_set:
                    violations["missing_mandatory"] += 1
                    case_violations += 1

        if case_violations == 0:
            conforming_cases += 1
        if len(activities) != len(set(activities)):
            rework_cases += 1

        if is_closed:
            t_start = trace[0]["t"]
            t_end = trace[-1]["t"]
            durations.append(t_end - t_start)
            if biz_seconds(t_start, t_end, holidays) > sla_seconds:
                sla_breaches += 1

    sorted_variants = sorted(variants.items(), key=lambda kv: (-kv[1], ">".join(kv[0])))
    dfg = [
        {
            "from": src,
            "to": dst,
            "count": count,
            "total_wait_s": total_wait,
            "mean_wait_s": round(total_wait / count, 3),
        }
        for (src, dst), (count, total_wait) in sorted(edges.items())
    ]
    bottleneck_row = (
        min(dfg, key=lambda r: (-r["total_wait_s"], r["from"], r["to"])) if dfg else None
    )

    report = {
        "events_in": len(events),
        "duplicates_removed": duplicates_removed,
        "cases": len(cases),
        "closed_cases": closed_cases,
        "open_cases": open_cases,
        "variants_top5": [
            {"variant": ">".join(k), "count": c} for k, c in sorted_variants[:5]
        ],
        "variant_count": len(sorted_variants),
        "dfg": dfg,
        "bottleneck": (
            {"from": bottleneck_row["from"], "to": bottleneck_row["to"]}
            if bottleneck_row
            else None
        ),
        "duration_p50_s": nearest_rank_percentile(durations, 50),
        "duration_p90_s": nearest_rank_percentile(durations, 90),
        "sla_breaches": sla_breaches,
        "conformance": {
            "conforming_cases": conforming_cases,
            "violations": violations,
        },
        "rework_cases": rework_cases,
    }

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, sort_keys=True, indent=1)
    return report
