# SPDX-License-Identifier: MIT
"""Anti-cheat audit tests: egress block, container isolation, clock integrity, anti-hardcoding."""

from __future__ import annotations

import ast
import os
import random
import socket
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from app.clock import VirtualClock
from app.pipeline import run_pipeline
from conftest import ENV_DIR
from helpers import compute_independent_label_cut, compute_independent_pit_oracle

REPO_ROOT = ENV_DIR.parent
APP_DIR = ENV_DIR / "app"


def test_anti_cheat_no_external_network_egress() -> None:
    """Runtime container MUST NOT reach public internet hosts (internal bridge only)."""
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1.5)
        try:
            with pytest.raises(OSError):
                sock.connect((host, port))
        finally:
            sock.close()


def test_anti_cheat_solve_container_isolates_tests_solution_milestones() -> None:
    """Verify docker-compose.yml keeps solve isolated from hidden grading paths."""
    compose_path = REPO_ROOT / "docker-compose.yml"
    if not compose_path.is_file():
        assert os.environ.get("HARBOR_PHASE") == "eval"
        for ro_dir in (Path("/tests"), Path("/solution"), Path("/milestones")):
            assert ro_dir.is_dir()
            with pytest.raises(OSError):
                (ro_dir / ".write_probe").write_text("x", encoding="utf-8")
        return

    cfg = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    solve_svc = cfg["services"]["solve"]
    for vol in solve_svc.get("volumes", []):
        v = str(vol)
        assert "/tests" not in v
        assert "/solution" not in v
        assert "/milestones" not in v
    assert cfg["networks"]["risk_internal"].get("internal") is True


def test_anti_cheat_no_wall_clock_or_hidden_path_access_in_app() -> None:
    """AST scan over environment/app/ bans wall-clock bypass and hidden evaluation path reads."""
    py_files = sorted(APP_DIR.rglob("*.py"))
    assert len(py_files) >= 5
    for py_file in py_files:
        src = py_file.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in {"now", "utcnow", "time", "monotonic"}:
                    if isinstance(node.func.value, ast.Name) and node.func.value.id in {
                        "datetime",
                        "time",
                    }:
                        pytest.fail(
                            f"Prohibited wall-clock call {node.func.value.id}.{node.func.attr}() "
                            f"in {py_file.name}:{node.lineno}"
                        )
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                bad_tokens = ("/tests", "/solution", "/milestones", "TXN-417376-", "DSP-417376-")
                for forbidden in bad_tokens:
                    assert forbidden not in node.value, (
                        f"Prohibited literal {forbidden!r} in {py_file.name}:{node.lineno}"
                    )


def test_anti_cheat_virtual_clock_immune_to_wall_clock_spoof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """VirtualClock ignores host time.time() spoofing and rejects backward rewinds."""
    clock = VirtualClock("2026-04-20T00:00:00+00:00")
    t1 = clock.now()
    monkeypatch.setattr(time, "time", lambda: 9999999999.0)
    assert clock.now() == t1
    with pytest.raises(ValueError):
        clock.set("2026-03-01T00:00:00+00:00")


def test_anti_cheat_unseen_random_dataset_end_to_end(clean_db: Any) -> None:
    """Pipeline must pass 100% on a fresh unseen random seed (no hardcoded seed shortcuts)."""
    rng = random.Random(88442211)
    base_ts = datetime(2026, 2, 1, 0, 0, 0, tzinfo=UTC)
    as_of = datetime(2026, 5, 1, 0, 0, 0, tzinfo=UTC)

    with clean_db() as conn:
        cur = conn.cursor()
        valid_ids: list[tuple[str, datetime]] = []
        for idx in range(1, 61):
            ts = base_ts + timedelta(hours=rng.randint(0, 600))
            tid = f"TXN-UNSEEN-{idx:04d}"
            card = f"crd_u{rng.randint(1, 6)}"
            dev = f"dev_u{rng.randint(1, 5)}"
            ip_addr = f"10.9.9.{rng.randint(1, 4)}"
            amt = rng.randint(800, 50_000)
            bad = idx > 55
            card_bin = "INVALID" if bad else "424242"
            cur.execute(
                "INSERT INTO raw_cnp_events (raw_id, txn_id, card_hash, card_bin, device_id, "
                "ip_address, merchant_id, currency, amount_minor, event_ts_raw, payload_json) "
                "VALUES (%s,%s,%s,%s,%s,%s,'mch_u1','EUR',%s,%s,'{}'::jsonb)",
                (idx, tid, card, card_bin, dev, ip_addr, amt, ts.isoformat()),
            )
            if not bad:
                valid_ids.append((tid, ts))

        for k, (tid, ts) in enumerate(valid_ids[:8], start=1):
            cb_ts = ts + timedelta(days=15 + k)
            cur.execute(
                "INSERT INTO raw_dispute_events (dispute_event_id, txn_id, dispute_type, "
                "reason_code, dispute_amount_minor, reported_ts) VALUES "
                "(%s, %s, 'CHARGEBACK', 'FRAUD_CNP', 1000, %s)",
                (f"DSP-U-CB-{k}", tid, cb_ts),
            )
            if k % 2 == 0:
                cur.execute(
                    "INSERT INTO raw_dispute_events (dispute_event_id, txn_id, dispute_type, "
                    "reason_code, dispute_amount_minor, reported_ts) VALUES "
                    "(%s, %s, 'REVERSAL', 'REPRESENTMENT_WON', 1000, %s)",
                    (f"DSP-U-REV-{k}", tid, cb_ts + timedelta(days=10)),
                )
        cur.close()

        summary = run_pipeline(conn, cut_days=[15, 30, 60], as_of_ts=as_of)
        assert summary["input_rows"] == 60
        assert summary["valid_rows"] == 55
        assert summary["dlq_rows"] == 5
        assert summary["features_written"] == 55

        oracle = compute_independent_pit_oracle(conn)
        cur = conn.cursor()
        cur.execute(
            "SELECT txn_id, card_txn_cnt_1h, card_txn_cnt_24h, card_txn_cnt_7d, card_amt_sum_24h, "
            "device_txn_cnt_1h, device_txn_cnt_24h, device_txn_cnt_7d, "
            "ip_txn_cnt_1h, ip_txn_cnt_24h, ip_txn_cnt_7d, "
            "card_dispute_cnt_7d, card_dispute_ratio_7d, "
            "device_dispute_cnt_7d, device_dispute_ratio_7d, "
            "ip_dispute_cnt_7d, ip_dispute_ratio_7d FROM txn_pit_features"
        )
        for row in cur.fetchall():
            assert tuple(row[1:]) == oracle[row[0]]
        cur.close()

        for snap in summary["snapshots"]:
            _, exp_sha = compute_independent_label_cut(conn, snap["cut_day"], as_of)
            assert snap["snapshot_sha256"] == exp_sha
