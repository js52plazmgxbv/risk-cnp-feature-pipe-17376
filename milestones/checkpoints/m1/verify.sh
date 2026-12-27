#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Checkpoint M1 verifier: validates seed=417376, SQL raw counts, legacy BIN crash, and M2 boundary.

set -euo pipefail

PROJECT="${COMPOSE_PROJECT_NAME:-ch17376}"
docker compose -p "${PROJECT}" up -d --wait db >/dev/null
docker compose -p "${PROJECT}" run --rm -T grader bash -c '
set -euo pipefail
pytest -q -o cache_dir=/tmp/pytest_cache /tests/test_outputs.py -k "test_m1_"
python3 - <<PY
from pathlib import Path
from app.db import db_transaction
from app.legacy_backfill import run_legacy_backfill
from app.stages.ingest import run_ingest_stage

sql = Path("/milestones/checkpoints/m1/check.sql").read_text(encoding="utf-8")
with db_transaction() as conn:
    cur = conn.cursor()
    cur.execute(sql)
    raw_cnt, disp_cnt = cur.fetchone()
    cur.close()
    assert raw_cnt == 4500 and disp_cnt == 320, (raw_cnt, disp_cnt)

with db_transaction() as conn:
    try:
        run_legacy_backfill(conn)
        raise SystemExit("M1 legacy_backfill unexpectedly succeeded on corrupt BIN rows")
    except ValueError:
        pass

with db_transaction() as conn:
    try:
        run_ingest_stage(conn)
        raise SystemExit("M1 baseline unexpectedly implemented M2 ingest stage")
    except NotImplementedError:
        print("M1 checkpoint OK: seed=417376 (4500/320), legacy BIN crash reproduced, M2 unimplemented")
PY
'
