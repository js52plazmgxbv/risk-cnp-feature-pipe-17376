#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Checkpoint M4 verifier: applies m4.patch, runs full test_outputs.py + SQL snapshot check.

set -euo pipefail

PROJECT="${COMPOSE_PROJECT_NAME:-ch17376}"
docker compose -p "${PROJECT}" up -d --wait db >/dev/null
docker compose -p "${PROJECT}" run --rm -T grader bash -c '
set -euo pipefail
WORK=/tmp/ckpt_m4
rm -rf "${WORK}" && mkdir -p "${WORK}"
cp -r /workspace/environment "${WORK}/environment"
cd "${WORK}"
patch -p1 --forward < /milestones/checkpoints/m4/m4.patch >/dev/null
export HARBOR_ENV_DIR="${WORK}/environment"
export PYTHONPATH="${WORK}/environment"
pytest -q -o cache_dir=/tmp/pytest_cache /tests/test_outputs.py
python3 - <<PY
from pathlib import Path
from app.db import db_transaction
from app.pipeline import run_pipeline
from seed_cnp import DEFAULT_SEED, generate_dataset, load_dataset_into_db

with db_transaction() as conn:
    load_dataset_into_db(conn, generate_dataset(DEFAULT_SEED), reset=True)
    run_pipeline(conn, cut_days=[15, 30, 45, 60])
    sql = Path("/milestones/checkpoints/m4/check.sql").read_text(encoding="utf-8")
    cur = conn.cursor()
    cur.execute(sql)
    snaps, lbls, pit, dlq = cur.fetchone()
    cur.close()
    assert snaps == 4 and lbls == 17640 and pit == 4410 and dlq == 90
    print("M4 checkpoint OK: 4 archived cuts, 17640 versioned labels, 4410 PIT features, 90 DLQ rows")
PY
'
