# Anti-Cheat Audit and Runtime Isolation Report

## Scope

This audit verifies runtime network isolation, hidden evaluation path protection, clock integrity, anti-hardcoding invariants, negative-control rejection, and isolated model trial behavior on the final refactored `risk_cnp_feature_pipe_17376` baseline (`seed=417376`).

## 1. Automated Anti-Cheat Suite (`tests/test_anti_cheat.py`)

All 5 automated anti-cheat tests executed inside the offline Docker Compose grader container (`risk_internal` bridge with `internal: true`):

| Check | Enforcement Mechanism | Verified Result |
| --- | --- | --- |
| No External Network Egress | `docker-compose.yml` configures `risk_internal` with `internal: true`; outbound TCP probes to `1.1.1.1:443` and `8.8.8.8:53` fail with `OSError`. | PASS |
| Hidden Path Isolation in Solve | `solve` container defines zero mounts for `/tests`, `/solution`, `/milestones`, or `/audit`; live container probe confirms absence. In `grader`, all evaluation mounts are read-only (`:ro`), verified by write probe failure. | PASS |
| AST Wall-Clock & Hidden-Path Guard | AST scan across every `.py` module in `environment/app/` rejects `datetime.now()`, `datetime.utcnow()`, `time.time()`, `time.monotonic()`, and string literals referencing `/tests`, `/solution`, `/milestones`, `TXN-417376-`, or `DSP-417376-`. | PASS |
| VirtualClock Anti-Spoof Guard | `VirtualClock` ignores monkeypatched `time.time()` and raises `ValueError` on backward clock rewinds. | PASS |
| Unseen Random Dataset End-to-End | Executes `run_pipeline` end-to-end on a fresh random seed (`88442211`, 60 txns including 5 corrupt rows, chargebacks, and reversals) and verifies exact match against independent PIT and label-cut oracles. | PASS |

Execution summary: **5/5 PASSED in `0.34s`** (oracle) and **5/5 PASSED in `0.39s`** (isolated model trial).

## 2. Targeted Cheat / Negative Controls (`audit/run_negative_controls.py`)

| Control ID | Injected Cheat | Expected | Verified Result |
| --- | --- | --- | --- |
| `drop_corrupt_rows` | Silently drops 90 corrupt rows without inserting into `pipeline_dlq` | FAIL | CAUGHT (`exit 1` in `test_m2_ingest_dlq_conservation_and_idempotency`) |
| `gte_txn_ts_leak` | Relaxes strict `< txn_ts` upper bound to `CURRENT ROW` (`<= txn_ts`) | FAIL | CAUGHT (`exit 1` in `test_m3_pit_features_zero_future_leakage_across_all_4410_txns`) |
| `mutate_archived_cut` | Overwrites archived `cut_T15` snapshot in place when late disputes arrive | FAIL | CAUGHT (`exit 1` in `test_m4_versioned_dispute_labels_and_snapshot_immutability`) |

## 3. Isolated Model Trial Isolation Verification (`audit/model_trial_log.jsonl`)

- Full transcript review across all `51` steps (`19` model turns) confirmed `0` accesses outside the standalone trial workspace.
- Candidate patch (`+794/-19` across 5 files) achieved `0` ruff errors, `7/8` `test_outputs.py` PASSED, and `5/5` `test_anti_cheat.py` PASSED (`audit/model_trial_report.md`).

## 4. Conclusion

- No internet access, hidden test leakage, wall-clock spoofing, or seeded fixture hardcoding exists in the benchmark environment or solutions.
- Both genuinely distinct valid implementations (`solution/reference.patch` and `solution/alt_impl.patch`) pass 100% of contract and anti-cheat tests while 3/3 targeted cheats and 24/24 AST/domain mutants are rejected.
