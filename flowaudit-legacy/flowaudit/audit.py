import json
import os
from datetime import datetime, timezone

FMT = "%Y-%m-%dT%H:%M:%S"
DAY = 86400


def read_jsonl(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def ts(s):
    return int(datetime.strptime(s, FMT).replace(tzinfo=timezone.utc).timestamp())


def biz_seconds(a, b, holidays):
    """Working seconds in [a, b): Mon-Fri 09:00-17:00 UTC, minus holiday dates."""
    if b <= a:
        return 0
    total = 0
    d = datetime.fromtimestamp(a, tz=timezone.utc).replace(hour=0, minute=0, second=0)
    day = int(d.timestamp())
    while day < b:
        dt = datetime.fromtimestamp(day, tz=timezone.utc)
        if dt.weekday() < 5 and dt.strftime("%Y-%m-%d") not in holidays:
            lo, hi = max(a, day + 9 * 3600), min(b, day + 17 * 3600)
            if hi > lo:
                total += hi - lo
        day += DAY
    return total


def correct_and_dedupe(events, skew_b_min):
    fixed = []
    skew_s = skew_b_min * 60
    for e in events:
        t = ts(e["ts"])
        if e["source"] == "B":
            t -= skew_s
        fixed.append({**e, "t": t})
    best = {}
    for e in fixed:
        k = (e["case_id"], e["activity"], e["t"])
        if k not in best or e["event_id"] < best[k]["event_id"]:
            best[k] = e
    return list(best.values()), len(fixed) - len(best)


def sort_trace(evs):
    return sorted(evs, key=lambda e: (e["t"], e["event_id"]))


def percentile(vals, p):
    vals = sorted(vals)
    if not vals:
        return None
    rank = max(1, (p * len(vals) + 99) // 100)
    return vals[rank - 1]


def bottleneck_key(row):
    return (-row["total_wait_s"], row["from"], row["to"])


def mandatory_applies(closed):
    return closed


def run(in_dir, out_dir):
    events = read_jsonl(os.path.join(in_dir, "events.jsonl"))
    with open(os.path.join(in_dir, "model.json"), encoding="utf-8") as f:
        model = json.load(f)
    with open(os.path.join(in_dir, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    holidays = set(cfg["holidays"])
    evs, dups = correct_and_dedupe(events, cfg["skew_b_minutes"])
    cases = {}
    for e in evs:
        cases.setdefault(e["case_id"], []).append(e)
    allowed = {tuple(x) for x in model["allowed"]}
    starts, ends = set(model["start"]), set(model["end"])
    variants, edges = {}, {}
    durs, breaches, closed_n, open_n = [], 0, 0, 0
    viol = {"bad_start": 0, "bad_transition": 0, "missing_mandatory": 0}
    conforming = rework = 0
    for cid in sorted(cases):
        tr = sort_trace(cases[cid])
        acts = [e["activity"] for e in tr]
        variants[tuple(acts)] = variants.get(tuple(acts), 0) + 1
        closed = acts[-1] in ends
        closed_n += closed
        open_n += not closed
        v = 0
        if acts[0] not in starts:
            viol["bad_start"] += 1
            v += 1
        for x, y in zip(tr, tr[1:]):
            k = (x["activity"], y["activity"])
            w = edges.setdefault(k, [0, 0])
            w[0] += 1
            w[1] += y["t"] - x["t"]
            if k not in allowed:
                viol["bad_transition"] += 1
                v += 1
        if mandatory_applies(closed):
            for m in model["mandatory"]:
                if m not in acts:
                    viol["missing_mandatory"] += 1
                    v += 1
        conforming += v == 0
        rework += len(acts) != len(set(acts))
        if closed:
            durs.append(tr[-1]["t"] - tr[0]["t"])
            if biz_seconds(tr[0]["t"], tr[-1]["t"], holidays) > cfg["sla_hours"] * 3600:
                breaches += 1
    vl = sorted(variants.items(), key=lambda kv: (-kv[1], ">".join(kv[0])))
    dfg = []
    for (a, b), (c, tot) in sorted(edges.items()):
        dfg.append({"from": a, "to": b, "count": c, "total_wait_s": tot, "mean_wait_s": round(tot / c, 3)})
    bn = sorted(dfg, key=bottleneck_key)[0] if dfg else None
    res = {
        "events_in": len(events), "duplicates_removed": dups, "cases": len(cases), "closed_cases": closed_n, "open_cases": open_n,
        "variants_top5": [{"variant": ">".join(k), "count": c} for k, c in vl[:5]], "variant_count": len(vl),
        "dfg": dfg, "bottleneck": {"from": bn["from"], "to": bn["to"]} if bn else None,
        "duration_p50_s": percentile(durs, 50), "duration_p90_s": percentile(durs, 90), "sla_breaches": breaches,
        "conformance": {"conforming_cases": conforming, "violations": viol}, "rework_cases": rework,
    }
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, sort_keys=True, indent=1)
    return res
