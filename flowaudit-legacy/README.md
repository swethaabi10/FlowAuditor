# flowaudit-legacy

An earlier process-log analysis script (standard library only, Python 3.10+). It computes everything in the challenge document.

The operations team reports: **the number of duplicate events looks too low, traces of different cases have steps in impossible order, SLA breaches change when a public holiday falls inside a case, the "slowest step" in the report is not the step that costs the most time, a few percentiles look off by one position, and cases that are still in progress are reported as missing mandatory steps.** The existing tests pass.

```
python -m unittest discover -s tests
python run.py ../sample_data/input /tmp/out
```

Tier 3 of the challenge: find the defects, show each with a **failing test**, fix it, and explain the root cause in a short note. Fixes must not change the rules in the challenge document.
