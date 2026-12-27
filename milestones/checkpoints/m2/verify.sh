#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Checkpoint M2 verifier: applies m2.patch, validates M1+M2 invariants + SQL conservation.

set -euo pipefail

PROJECT="${COMPOSE_PROJECT_NAME:-ch17376}"
docker compose -p "${PROJECT}" up -d --wait db >/dev/null
docker compose -p "${PROJECT}" run --rm -T grader bash -c '
set -euo pipefail
WORK=/tmp/ckpt_m2
rm -rf "${WORK}" && mkdir -p "${WORK}"
cp -r /workspace/environment "${WORK}/environment"
cd "${WORK}"
patch -p1 --forward < /milestones/checkpoints/m2/m2.patch >/dev/null
export HARBOR_ENV_DIR="${WORK}/environment"
export PYTHONPATH="${WORK}/environment"
pytest -q -o cache_dir=/tmp/pytest_cache /tests/test_outputs.py -k "test_m1_ or test_m2_"
python3 - <<PY
from pathlib import Path
from app.db import db_transaction
from app.stages.pit_features import run_pit_features_stage

sql = Path("/milestones/checkpoints/m2/check.sql").read_text(encoding="utf-8")
with db_transaction() as conn:
    cur = conn.cursor()
    cur.execute(sql)
    raw_cnt, clean_cnt, dlq_cnt, overlap = cur.fetchone()
    cur.close()
    assert raw_cnt == 4500 and clean_cnt == 4410 and dlq_cnt == 90 and overlap == 0

with db_transaction() as conn:
    try:
        run_pit_features_stage(conn)
        raise SystemExit("M2 unexpectedly implemented M3 pit_features")
    except NotImplementedError:
        print("M2 checkpoint OK: 4500 == 4410 + 90 conserved, M3 boundary intact")
PY
'
