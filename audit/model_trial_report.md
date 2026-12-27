# Isolated Model Trial Report

## Trial Setup and Isolation Boundary

- Task ID: `risk_cnp_feature_pipe_17376` (B4 Risk & Anti-Fraud Data Pipeline Refactoring, Hard)
- Candidate model: `gemini-flash-isolated-trial`
- Isolation policy: standalone copy containing only `instruction.md`, `pyproject.toml`, and the refactored M1 `environment/` baseline. `tests/`, `solution/`, `milestones/`, and `audit/` were excluded from the trial workspace.
- Transcript audit: `51` total transcript steps across `19` model turns (`0` forbidden path accesses).
- Solve window: `2026-12-27T03:52:07Z` to `2026-12-27T03:55:53Z` (`226.0s` wall time).
- Token telemetry: `109,225` uncached input tokens, `944,452` cached input tokens, `52,684` output tokens (`read_file`: 15, `run_command`: 9, `write_file`: 4, `edit_file`: 2, `send_message`: 1).
- Raw turn-by-turn log: `audit/model_trial_log.jsonl`.

## Candidate Diff Summary

Modified 5 files under `environment/app/` (`+794/-19` lines):

- `environment/app/stages/ingest.py`
- `environment/app/stages/pit_features.py`
- `environment/app/stages/dispute_labels.py`
- `environment/app/pipeline.py`
- `environment/app/api.py`

## Offline Docker Grading Results

The candidate patch was applied cleanly (`exit 0`) to a fresh copy of `environment/` inside the offline `ch17376` Docker Compose grader container (`risk_internal`, `internal: true`, PostgreSQL 16):

| Check | Result | Duration | Notes |
| --- | --- | --- | --- |
| `patch -p1 --forward` | PASS (exit 0) | <0.1s | Clean apply across 5 files |
| `ruff check` | PASS (0 errors) | <0.2s | Zero lint or style warnings |
| `tests/test_outputs.py` | 7/8 PASSED, 1 FAILED | 95.88s | Passed M1 seed, M2 DLQ conservation (4,500 == 4,410 + 90), M3 strict PIT (0 future leaks across 4,410 txns) + replay, M4 versioned dispute labels & snapshot immutability, and direct pipeline invariants. Failed `test_m4_api_3x_sequential_and_16way_concurrent_idempotency` with socket timeout under 16-way concurrency because the candidate's correlated PIT dispute subquery exceeded the 60s HTTP timeout when serialized 16 ways. |
| `tests/test_anti_cheat.py` | 5/5 PASSED (exit 0) | 0.39s | Zero egress, zero wall-clock calls, zero hardcoded IDs, passed unseen random dataset |

## Benchmark Calibration Finding

This isolated single-shot trial confirms strong specification clarity and genuine Hard-tier discrimination:
- A capable blind model accurately solved all functional data-correctness invariants (7/8 output tests and 5/5 anti-cheat tests) solely from `instruction.md` without test leakage.
- Under 16-way concurrent API replay, naive correlated per-row dispute SQL degrades into O(N * D) latency and times out, whereas both the PostgreSQL `LEAD()` interval hash-join reference solution (`38.12s` full suite) and the Python streaming two-pointer sliding-window alternative (`43.00s` full suite) pass all 8/8 output tests within budget.
