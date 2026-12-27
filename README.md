# risk_cnp_feature_pipe_17376

Offline Harbor B4 benchmark task for refactoring a leaky Card-Not-Present (CNP) fraud-feature and late dispute attribution batch into a staged point-in-time pipeline in Python 3.12 and PostgreSQL 16.

## Layout

- `task.yaml`, `task.toml`, `instruction.md`: Harbor task metadata and specification.
- `Dockerfile`, `docker-compose.yml`: Offline 2-container stack (`python:3.12-slim` + `postgres:16-alpine`, `<= 1.5 GB` RAM, internal-only network).
- `environment/`: PostgreSQL schema (`db/schema.sql`), deterministic seeder (`seed_cnp.py`, `seed=417376`), baseline leaky monolith (`app/legacy_backfill.py`), stage stubs (`app/stages/`), orchestrator (`app/pipeline.py`), and FastAPI service (`app/api.py`).
- `solution/`: Reference solution (`solve.sh`, `reference.patch`) and genuinely distinct secondary valid implementation (`alt_impl.patch`).
- `tests/`: Decoupled contract tests (`test_outputs.py`) and runtime isolation / anti-cheat suite (`test_anti_cheat.py`).
- `milestones/`: Acyclic milestone DAG (`DAG.json`), telemetry trace (`trace.jsonl`), and M1-M4 git+SQL checkpoints (`checkpoints/m1..m4/`).
- `audit/`: Master verifier (`verify_all.sh`), reproducibility check, negative controls, 24-mutant harness, milestone validator, isolated model trial log, compliance scan, and `SHA256SUMS`.

## Reproduce Offline

```bash
sha256sum -c audit/SHA256SUMS
bash audit/verify_all.sh
```
