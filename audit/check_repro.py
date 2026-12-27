#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""AC1 reproducibility verifier: validates seed=417376 SHA-256 and DB load determinism."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ENV_DIR = Path("/workspace/environment")
if str(ENV_DIR) not in sys.path:
    sys.path.insert(0, str(ENV_DIR))

from app.db import db_transaction  # noqa: E402
from seed_cnp import DEFAULT_SEED, generate_dataset, load_dataset_into_db  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify seed=417376 reproducibility.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--compare-hash", default=None)
    args = parser.parse_args()

    ds1 = generate_dataset(args.seed)
    ds2 = generate_dataset(args.seed)
    h1, h2 = ds1["sha256"], ds2["sha256"]

    with db_transaction() as conn:
        summary = load_dataset_into_db(conn, ds1, reset=True)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM raw_cnp_events")
        raw_cnt = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM raw_dispute_events")
        disp_cnt = int(cur.fetchone()[0])
        cur.close()

    matched_self = h1 == h2
    matched_prev = True if args.compare_hash is None else (h1 == args.compare_hash)
    ok = matched_self and matched_prev and raw_cnt == 4500 and disp_cnt == 320

    report = {
        "schema_version": "1.0",
        "task_id": "risk_cnp_feature_pipe_17376",
        "seed": args.seed,
        "run1_sha256": h1,
        "run2_sha256": h2,
        "compare_hash": args.compare_hash,
        "raw_cnp_events": raw_cnt,
        "raw_dispute_events": disp_cnt,
        "load_summary": summary,
        "status": "PASS" if ok else "FAIL",
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
