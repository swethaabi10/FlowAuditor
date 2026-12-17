# Flow Auditor (Challenge 07)

Process-log auditing, conformance checking, and SLA reporting tool for messy dual-system loan-application logs.

## Repository Structure
- `src/flow_auditor/`: **Tier 1** containerized Flow Auditor (`python -m flow_auditor /data/in /data/out`).
- `tests/`: **Tier 2** hand-built rule/edge-case tests (`test_rules.py`), independent SQLite SQL cross-check (`test_sql_crosscheck.py`), and coverage limitations (`tests/README.md`).
- `flowaudit-legacy/`: **Tier 3** fixed legacy package, 6 defect-reproduction tests (`tests/test_defects.py`), and root-cause notes (`ROOT_CAUSES.md`).
- `docs/tier4_written_analysis.md`: **Tier 4** written analysis (4 questions).
- `stretch/`: **Tier 5 (c)** leak-free 2nd-event SLA-breach predictor with time-based split.
- `Dockerfile` & `docker-compose.yml`: Containerized execution matching the `auditor` contract.

## How to Run

### Docker (Contract)
```bash
docker compose run --rm auditor
```
Reads `/data/in` (read-only) and writes `/data/out/report.json`. By default, `docker-compose.yml` mounts `./sample_data/input` and `./out` (override via `INPUT_DIR` and `OUTPUT_DIR` environment variables).

### Local Python (Zero External Dependencies, Python 3.10+)
```bash
# Run Tier 1 auditor on sample data
PYTHONPATH=src python3 -m flow_auditor sample_data/input out

# Run Tier 2 tests (rulebook, edge cases, and SQLite SQL cross-check)
PYTHONPATH=src python3 -m unittest discover -s tests -v

# Run Tier 3 legacy tests (original + 6 defect regression tests)
cd flowaudit-legacy && python3 -m unittest discover -s tests -v

# Run Tier 5(c) SLA predictor and tests
PYTHONPATH=src:stretch python3 stretch/sla_predictor.py
PYTHONPATH=src:stretch python3 -m unittest stretch/test_sla_predictor.py -v
```

## Design Decisions
1. **Zero-dependency standard library core (Tier 1 & Tier 5):** Using Python 3.12 standard library only keeps the Docker image small, startup fast, and arithmetic deterministic.
2. **Exact integer arithmetic for percentiles & timestamps:** Nearest-rank uses `(p * n + 99) // 100` rather than floating-point `math.ceil(p / 100 * n)` to avoid binary floating-point edge rounding (e.g., `0.9 * 10`).
3. **Independent SQLite verification (Tier 2):** `tests/test_sql_crosscheck.py` re-implements deduplication, ordering, case status, rework, DFG, and bottleneck in SQLite window functions (`ROW_NUMBER`, `LEAD`) to catch logic bugs in the Python loop.
4. **Tier 5 choice — Option (c) SLA Predictor:** Selected to align with the AI/ML focus while directly applying the no-leakage principles from Tier 4 Question 3.

## What Was Not Finished
- **Tier 5 options (a) and (b):** Only Tier 5 option (c) was implemented, as one stretch option is requested.
- **SQL cross-check for `biz_seconds` and percentiles:** Verified by hand-calculated unit tests (`tests/test_rules.py`) rather than duplicated in SQL.

## AI-Tool Disclosure
- **AI tool used:** Gemini (Google).
- **Used for:** Explaining the challenge specification, verifying all 6 defects in `flowaudit-legacy`, structuring the Tier 1–5 Python modules, writing unit/SQL tests, and drafting documentation. All code, test outputs, and design trade-offs were reviewed and verified locally against `sample_data/expected/report.json`.
