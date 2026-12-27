#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Checkpoint M3 verifier: applies m3.patch, validates M1-M3 invariants + SQL feature counts.

set -euo pipefail

PROJECT="${COMPOSE_PROJECT_NAME:-ch17376}"
docker compose -p "${PROJECT}" up -d --wait db >/dev/null
docker compose -p "${PROJECT}" run --rm -T grader bash -c '
set -euo pipefail
WORK=/tmp/ckpt_m3
rm -rf "${WORK}" && mkdir -p "${WORK}"
cp -r /workspace/environment "${WORK}/environment"
cd "${WORK}"
patch -p1 --forward < /milestones/checkpoints/m3/m3.patch >/dev/null
export HARBOR_ENV_DIR="${WORK}/environment"
export PYTHONPATH="${WORK}/environment"
pytest -q -o cache_dir=/tmp/pytest_cache /tests/test_outputs.py -k "test_m1_ or test_m2_ or test_m3_"
python3 - <<PY
from pathlib import Path
from app.db import db_transaction
from app.stages.dispute_labels import run_dispute_labels_stage

sql = Path("/milestones/checkpoints/m3/check.sql").read_text(encoding="utf-8")
with db_transaction() as conn:
    cur = conn.cursor()
    cur.execute(sql)
    feat_cnt, nz_disp, mono = cur.fetchone()
    cur.close()
    assert feat_cnt == 4410 and nz_disp >= 15 and mono == 4410

with db_transaction() as conn:
    try:
        run_dispute_labels_stage(conn)
        raise SystemExit("M3 unexpectedly implemented M4 dispute_labels")
    except NotImplementedError:
        print("M3 checkpoint OK: 4410 strict PIT rows verified, M4 boundary intact")
PY
'
