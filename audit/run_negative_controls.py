#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""AC2c negative controls verifier: ensures 3 targeted cheats FAIL test_outputs.py."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class NegativeControl:
    control_id: str
    rel_path: str
    old_snippet: str
    new_snippet: str
    pytest_expr: str
    description: str


CONTROLS: tuple[NegativeControl, ...] = (
    NegativeControl(
        control_id="drop_corrupt_rows",
        rel_path="app/stages/ingest.py",
        old_snippet="    _upsert_dlq_batch(cur, dlq_rows, effective_ts)",
        new_snippet="    pass  # CHEAT: silently drop corrupt rows without writing to pipeline_dlq",
        pytest_expr="test_m2_ingest_dlq_conservation_and_idempotency",
        description="Silently drops 90 corrupt rows instead of quarantining into pipeline_dlq",
    ),
    NegativeControl(
        control_id="gte_txn_ts_leak",
        rel_path="app/stages/pit_features.py",
        old_snippet=(
            "            PARTITION BY c.card_hash ORDER BY c.event_ts\n"
            "            RANGE BETWEEN INTERVAL '1 hour' PRECEDING "
            "AND INTERVAL '1 microsecond' PRECEDING"
        ),
        new_snippet=(
            "            PARTITION BY c.card_hash ORDER BY c.event_ts\n"
            "            RANGE BETWEEN INTERVAL '1 hour' PRECEDING AND CURRENT ROW"
        ),
        pytest_expr="test_m3_pit_features_zero_future_leakage_across_all_4410_txns",
        description="Uses event_ts <= txn_ts (CURRENT ROW) leaking simultaneous-timestamp rows",
    ),
    NegativeControl(
        control_id="mutate_archived_cut",
        rel_path="app/stages/dispute_labels.py",
        old_snippet=(
            "        if existing is not None:\n"
            "            snapshots.append(_snapshot_row_to_dict(existing))\n"
            "            continue"
        ),
        new_snippet=(
            "        if existing is not None:\n"
            "            cur.execute(\n"
            "                'DELETE FROM txn_fraud_labels WHERE cut_day = %s', (cut_day,)\n"
            "            )\n"
            "            cur.execute(\n"
            "                'DELETE FROM label_snapshots WHERE cut_day = %s', (cut_day,)\n"
            "            )"
        ),
        pytest_expr="test_m4_versioned_dispute_labels_and_snapshot_immutability",
        description="Overwrites archived cut_T15 snapshot in place when late disputes arrive",
    ),
)


def _apply_oracle(src_env: Path, patch_path: Path, dst_root: Path) -> Path:
    env_dst = dst_root / "environment"
    shutil.copytree(src_env, env_dst)
    proc = subprocess.run(
        ["patch", "-p1", "--forward"],
        input=patch_path.read_text(encoding="utf-8"),
        cwd=str(dst_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"patch failed: {proc.stdout}\n{proc.stderr}")
    return env_dst


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 3 negative control cheat checks.")
    parser.add_argument("--env-dir", default="/workspace/environment")
    parser.add_argument("--patch", default="/solution/reference.patch")
    parser.add_argument("--tests-dir", default="/tests")
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    src_env = Path(args.env_dir).resolve()
    patch_path = Path(args.patch).resolve()
    tests_dir = Path(args.tests_dir).resolve()

    results = []
    caught = 0
    with tempfile.TemporaryDirectory(prefix="ch17376_neg_") as td:
        td_path = Path(td)
        for ctrl in CONTROLS:
            work = td_path / ctrl.control_id
            work.mkdir()
            env_dir = _apply_oracle(src_env, patch_path, work)
            target = env_dir / ctrl.rel_path
            orig = target.read_text(encoding="utf-8")
            if ctrl.old_snippet not in orig:
                raise RuntimeError(f"snippet missing for negative control {ctrl.control_id}")
            target.write_text(orig.replace(ctrl.old_snippet, ctrl.new_snippet, 1), encoding="utf-8")

            env = os.environ.copy()
            env["HARBOR_ENV_DIR"] = str(env_dir)
            env["PYTHONPATH"] = str(env_dir)
            proc = subprocess.run(
                [
                    sys.executable, "-m", "pytest", "-q", "-x", "--tb=line",
                    "-o", "cache_dir=/tmp/pytest_cache",
                    str(tests_dir / "test_outputs.py"),
                    "-k", ctrl.pytest_expr,
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            rejected = proc.returncode != 0
            if rejected:
                caught += 1
            out_lines = [ln for ln in (proc.stdout + "\n" + proc.stderr).splitlines() if ln.strip()]
            evidence = next(
                (ln for ln in out_lines if ln.startswith("FAILED ") or "AssertionError" in ln),
                out_lines[-1] if out_lines else "",
            )
            results.append({
                "control_id": ctrl.control_id,
                "description": ctrl.description,
                "expected": "FAIL",
                "exit_code": proc.returncode,
                "caught": rejected,
                "evidence_line": evidence[:240],
            })
            print(
                f"[{'CAUGHT' if rejected else 'ESCAPED'}] {ctrl.control_id}: "
                f"exit={proc.returncode} | {evidence[:140]}"
            )

    all_ok = caught == len(CONTROLS)
    payload = {
        "schema_version": "1.0",
        "task_id": "risk_cnp_feature_pipe_17376",
        "status": "PASS" if all_ok else "FAIL",
        "caught": caught,
        "total": len(CONTROLS),
        "controls": results,
    }
    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Negative controls summary: {caught}/{len(CONTROLS)} cheats rejected")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
