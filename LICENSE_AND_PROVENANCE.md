# License and Provenance Statement

## Task Identification

| Field | Value |
| --- | --- |
| Task ID | `risk_cnp_feature_pipe_17376` (Order `#17376`) |
| Track / Category | `B4` Data Pipeline Refactoring, Risk & Anti-Fraud (Hard) |
| Repository | `risk_cnp_feature_pipe_17376/` |
| Delivery Date (UTC) | `2026-12-27` |
| Contributor | `AlderForge <alderforge@users.noreply.local>` |

## Originality and Provenance

All task specifications (`task.yaml`, `task.toml`, `instruction.md`), starting workspace scaffolds (`environment/`), PostgreSQL 16 schema (`environment/db/schema.sql`), deterministic synthetic CNP and late-dispute generator (`environment/seed_cnp.py`, `seed=417376`), reference and alternative solutions (`solution/solve.sh`, `solution/reference.patch`, `solution/alt_impl.patch`), decoupled grading and anti-cheat suites (`tests/`), milestone DAG and M1-M4 git+SQL checkpoints (`milestones/`), and audit harnesses (`audit/`) were authored clean-room by the contributor specifically for this delivery.

This delivery was not created by stripping code from an existing third-party repository or re-packaging confidential employer, client, or proprietary source code. All card hashes, synthetic test BINs, device identifiers, RFC1918 IP addresses, merchant IDs, transactions, and dispute notices are 100% synthetic and deterministically generated offline.

## License Grant and AI Training / Evaluation Rights

All original materials in this repository are licensed under the MIT License (full text below).

In addition to the permissions in the MIT License, the contributor grants the commissioning party, the platform, and their designated licensees a perpetual, irrevocable, worldwide, non-exclusive, royalty-free, transferable, and sublicensable license to use, copy, store, distribute, publicly display, modify, adapt, translate, reformat, and create derivative works from all original materials in this repository for:

- Training, pre-training, post-training, fine-tuning, reinforcement learning, and distillation of artificial intelligence and machine learning models.
- Automated and human benchmark evaluation, scoring, calibration, and safety or anti-cheat auditing.
- Redaction, re-packaging, synthetic augmentation, and incorporation into internal or commercial benchmark datasets.

## Data Hygiene and Compliance Attestation

Before delivery, the repository was scanned with strict SPDX license enforcement and regex secret/PII checks (`audit/compliance_scan.txt` and `audit/spdx_inventory.json`). The contributor attests that this repository contains:

- No real cardholder PANs, live issuer BIN databases, production transactions, or external risk-bureau records.
- No live credentials, API tokens, cloud access keys, GitHub personal access tokens, or private cryptographic keys.
- No real personal identifying information (phone numbers, national IDs, physical addresses, or private emails).
- Only permissive OSI-approved dependencies with zero restrictive share-alike packages (zero GPL, AGPL, SSPL, LGPL, or MPL).

## Third-Party Dependencies and Assets

All external packages and base container images are pinned in `requirements.txt`, `requirements.lock`, and `Dockerfile` with an offline wheelhouse built during container construction. See `audit/spdx_inventory.json` for the machine-readable SPDX inventory.

| Component | Version | Ecosystem | SPDX License | Source URL | Usage Scope |
| --- | --- | --- | --- | --- | --- |
| `python:3.12-slim` | `3.12` | Docker / Python | `PSF-2.0` | `https://hub.docker.com/_/python` | Offline Python runtime container |
| `postgres:16-alpine` | `16` | Docker / Database | `PostgreSQL` | `https://hub.docker.com/_/postgres` | Offline PostgreSQL 16 database |
| `fastapi` | `0.115.6` | Python | `MIT` | `https://pypi.org/project/fastapi/0.115.6/` | Pipeline REST API service |
| `uvicorn` | `0.32.1` | Python | `BSD-3-Clause` | `https://pypi.org/project/uvicorn/0.32.1/` | ASGI HTTP server |
| `pydantic` | `2.10.3` | Python | `MIT` | `https://pypi.org/project/pydantic/2.10.3/` | Request/response schema validation |
| `pg8000` | `1.31.2` | Python | `BSD-3-Clause` | `https://pypi.org/project/pg8000/1.31.2/` | Pure-Python PostgreSQL 16 DBAPI driver |
| `pyyaml` | `6.0.2` | Python | `MIT` | `https://pypi.org/project/PyYAML/6.0.2/` | Harbor manifest and Compose parsing |
| `pytest` | `8.3.4` | Python | `MIT` | `https://pypi.org/project/pytest/8.3.4/` | Decoupled grading and anti-cheat tests |
| `ruff` | `0.8.4` | Python | `MIT` | `https://pypi.org/project/ruff/0.8.4/` | Static lint and formatting verification |

## Verification Artifacts

- `audit/repro_hashes.txt` and `audit/repro_report.json`: 2x clean Docker Compose build reproducibility logs and `seed=417376` SHA-256 verification.
- `audit/nop_result.txt`, `audit/oracle_result.txt`, `audit/alt_impl_result.txt`: baseline failure log and dual valid solution pass logs.
- `audit/negative_controls.txt` and `audit/negative_controls.json`: 3/3 targeted cheat rejection logs.
- `audit/mutation_report.json`: 24 AST/domain mutation testing results across M2-M4.
- `audit/milestones_report.json`, `milestones/DAG.json`, `milestones/trace.jsonl`: DAG acyclicity, M1-M4 git+SQL checkpoint replay, and telemetry trace checks.
- `audit/model_trial_log.jsonl`, `audit/model_trial_report.md`, `audit/anti_cheat_audit.md`: authentic isolated model trial and anti-cheat audit records.
- `audit/compliance_scan.txt`, `audit/spdx_inventory.json`, `audit/SHA256SUMS`: zero-hit license/secret/PII compliance audit and deterministic integrity manifest.

## MIT License

Copyright (c) 2026 AlderForge

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
