# SPDX-License-Identifier: MIT
"""Decoupled Harbor contract tests covering M1-M4 invariants for risk_cnp_feature_pipe_17376."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from api_assertions import (
    verify_api_sequential_and_16way_concurrent,
    verify_versioned_cuts_and_immutability,
)
from app.clock import DEFAULT_CLOCK_ISO, parse_utc_iso
from app.pipeline import run_pipeline
from app.stages.ingest import run_ingest_stage, validate_raw_event
from app.stages.pit_features import run_pit_features_stage
from helpers import compute_independent_pit_oracle, digest_derived_tables
from seed_cnp import (
    CORRUPT_TXNS,
    DEFAULT_SEED,
    TOTAL_DISPUTES,
    TOTAL_RAW_TXNS,
    VALID_TXNS,
    generate_dataset,
)


def test_m1_seed_417376_determinism_and_shape(seeded_db: Any) -> None:
    """M1: Seed=417376 is deterministic with exact 4,500 txns and 320 T+15..T+60 disputes."""
    ds1 = generate_dataset(DEFAULT_SEED)
    ds2 = generate_dataset(DEFAULT_SEED)
    assert ds1["sha256"] == ds2["sha256"]
    assert len(ds1["raw_cnp_events"]) == TOTAL_RAW_TXNS == 4500
    assert len(ds1["raw_dispute_events"]) == TOTAL_DISPUTES == 320

    with seeded_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM raw_cnp_events")
        assert int(cur.fetchone()[0]) == 4500
        cur.execute("SELECT COUNT(*) FROM raw_dispute_events")
        assert int(cur.fetchone()[0]) == 320
        cur.close()


def test_m2_validate_raw_event_priority_and_boundaries() -> None:
    """M2: validate_raw_event enforces priority order and exact field boundaries."""
    as_of = parse_utc_iso(DEFAULT_CLOCK_ISO)
    good = {
        "raw_id": 1,
        "txn_id": "TXN-UNIT-01",
        "card_hash": "crd_0001",
        "card_bin": "411111",
        "device_id": "dev_0001",
        "ip_address": "10.1.1.10",
        "merchant_id": "mch_001",
        "currency": "USD",
        "amount_minor": 1500,
        "event_ts_raw": "2026-01-10T00:00:00+00:00",
    }
    clean, err = validate_raw_event(good, as_of_ts=as_of)
    assert err is None and clean is not None and clean["amount_minor"] == 1500

    cases = [
        ({"card_hash": "  ", "card_bin": "bad"}, "MISSING_ENTITY"),
        ({"event_ts_raw": "2026-01-10T00:00:00"}, "INVALID_TIMESTAMP"),
        ({"event_ts_raw": "2026-05-01T00:00:00+00:00"}, "INVALID_TIMESTAMP"),
        ({"card_bin": "299999"}, "INVALID_BIN"),
        ({"card_bin": "41A111"}, "INVALID_BIN"),
        ({"currency": "JPY"}, "INVALID_CURRENCY"),
        ({"amount_minor": 0}, "INVALID_AMOUNT"),
        ({"amount_minor": -100}, "INVALID_AMOUNT"),
    ]
    for overrides, expected_code in cases:
        mutated = dict(good)
        mutated.update(overrides)
        c_rec, err_pair = validate_raw_event(mutated, as_of_ts=as_of)
        assert c_rec is None and err_pair is not None
        assert err_pair[0] == expected_code


def test_m2_ingest_dlq_conservation_and_idempotency(seeded_db: Any) -> None:
    """M2: Ingest enforces 4,500 == 4,410 + 90 conservation, error codes, and idempotency."""
    as_of = parse_utc_iso(DEFAULT_CLOCK_ISO)
    with seeded_db() as conn:
        res1 = run_ingest_stage(conn, as_of_ts=as_of)
        assert res1 == {
            "input_rows": TOTAL_RAW_TXNS,
            "valid_rows": VALID_TXNS,
            "dlq_rows": CORRUPT_TXNS,
        }
        assert res1["input_rows"] == res1["valid_rows"] + res1["dlq_rows"]

        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM clean_transactions")
        assert int(cur.fetchone()[0]) == 4410
        cur.execute("SELECT COUNT(*) FROM pipeline_dlq")
        assert int(cur.fetchone()[0]) == 90
        cur.execute(
            "SELECT COUNT(*) FROM clean_transactions c "
            "JOIN pipeline_dlq d ON d.raw_id = c.raw_id"
        )
        assert int(cur.fetchone()[0]) == 0

        cur.execute(
            "SELECT error_code, COUNT(*) FROM pipeline_dlq "
            "GROUP BY error_code ORDER BY error_code"
        )
        counts = {str(r[0]): int(r[1]) for r in cur.fetchall()}
        assert counts == {
            "INVALID_AMOUNT": 15,
            "INVALID_BIN": 25,
            "INVALID_CURRENCY": 20,
            "INVALID_TIMESTAMP": 20,
            "MISSING_ENTITY": 10,
        }
        cur.execute("SELECT COUNT(*) FROM pipeline_dlq WHERE raw_payload IS NULL")
        assert int(cur.fetchone()[0]) == 0
        cur.close()

        res2 = run_ingest_stage(conn, as_of_ts=as_of)
        assert res2 == res1
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM clean_transactions")
        assert int(cur.fetchone()[0]) == 4410
        cur.execute("SELECT COUNT(*) FROM pipeline_dlq")
        assert int(cur.fetchone()[0]) == 90
        cur.close()


def test_m3_pit_features_zero_future_leakage_across_all_4410_txns(seeded_db: Any) -> None:
    """M3: Every one of 4,410 txns matches strict event_ts < txn_ts oracle with 0 leaks."""
    as_of = parse_utc_iso(DEFAULT_CLOCK_ISO)
    with seeded_db() as conn:
        run_ingest_stage(conn, as_of_ts=as_of)
        feat_res = run_pit_features_stage(conn, as_of_ts=as_of)
        assert feat_res["features_written"] == 4410

        oracle = compute_independent_pit_oracle(conn)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT txn_id,
                   card_txn_cnt_1h, card_txn_cnt_24h, card_txn_cnt_7d, card_amt_sum_24h,
                   device_txn_cnt_1h, device_txn_cnt_24h, device_txn_cnt_7d,
                   ip_txn_cnt_1h, ip_txn_cnt_24h, ip_txn_cnt_7d,
                   card_dispute_cnt_7d, card_dispute_ratio_7d,
                   device_dispute_cnt_7d, device_dispute_ratio_7d,
                   ip_dispute_cnt_7d, ip_dispute_ratio_7d
            FROM txn_pit_features
            ORDER BY txn_id ASC
            """
        )
        rows = cur.fetchall()
        cur.close()

    assert len(rows) == 4410
    nonzero_card_disp = 0
    nonzero_dev_disp = 0
    nonzero_ip_disp = 0
    for row in rows:
        tid = row[0]
        actual = (
            int(row[1]), int(row[2]), int(row[3]), int(row[4]),
            int(row[5]), int(row[6]), int(row[7]),
            int(row[8]), int(row[9]), int(row[10]),
            int(row[11]), Decimal(str(row[12])).quantize(Decimal("0.000001")),
            int(row[13]), Decimal(str(row[14])).quantize(Decimal("0.000001")),
            int(row[15]), Decimal(str(row[16])).quantize(Decimal("0.000001")),
        )
        assert actual == oracle[tid], f"PIT feature mismatch on {tid}: {actual} != {oracle[tid]}"
        if actual[10] > 0:
            nonzero_card_disp += 1
        if actual[12] > 0:
            nonzero_dev_disp += 1
        if actual[14] > 0:
            nonzero_ip_disp += 1

    assert nonzero_card_disp >= 15
    assert nonzero_dev_disp >= 15
    assert nonzero_ip_disp >= 15


def test_m3_pit_features_idempotent_replay(seeded_db: Any) -> None:
    """M3: Re-running pit_features yields identical feature table SHA-256."""
    as_of = parse_utc_iso(DEFAULT_CLOCK_ISO)
    with seeded_db() as conn:
        run_ingest_stage(conn, as_of_ts=as_of)
        run_pit_features_stage(conn, as_of_ts=as_of)
        d1 = digest_derived_tables(conn)["txn_pit_features"]
        run_pit_features_stage(conn, as_of_ts=as_of)
        d2 = digest_derived_tables(conn)["txn_pit_features"]
        assert d1 == d2


def test_m4_versioned_dispute_labels_and_snapshot_immutability(seeded_db: Any) -> None:
    """M4: T+15..T+60 versioned cuts match oracle and keep archived snapshot SHA-256 immutable."""
    as_of = parse_utc_iso(DEFAULT_CLOCK_ISO)
    with seeded_db() as conn:
        run_ingest_stage(conn, as_of_ts=as_of)
        verify_versioned_cuts_and_immutability(conn, as_of)


def test_m4_api_3x_sequential_and_16way_concurrent_idempotency(
    seeded_db: Any, live_api_port: int
) -> None:
    """M4: 3x sequential and 16-way concurrent POST /api/v1/pipeline/run yield identical tables."""
    verify_api_sequential_and_16way_concurrent(seeded_db, live_api_port)


def test_m4_direct_pipeline_orchestration_invariants(clean_db: Any) -> None:
    """M4: run_pipeline executes cleanly on a compact fresh scenario with strict invariants."""
    as_of = datetime(2026, 3, 15, 0, 0, 0, tzinfo=UTC)
    t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC)
    with clean_db() as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO raw_cnp_events (raw_id, txn_id, card_hash, card_bin, device_id, "
            "ip_address, merchant_id, currency, amount_minor, event_ts_raw, payload_json) "
            "VALUES "
            "(1, 'TXN-MINI-1', 'crd_m1', '411111', 'dev_m1', '10.0.0.1', 'mch_1', "
            "'USD', 1000, %s, '{}'::jsonb), "
            "(2, 'TXN-MINI-2', 'crd_m1', '411111', 'dev_m1', '10.0.0.1', 'mch_1', "
            "'USD', 2000, %s, '{}'::jsonb), "
            "(3, 'TXN-MINI-BAD', 'crd_m1', 'BADBIN', 'dev_m1', '10.0.0.1', 'mch_1', "
            "'USD', 3000, %s, '{}'::jsonb)",
            (t0.isoformat(), t0.isoformat(), t0.isoformat()),
        )
        cur.close()
        out = run_pipeline(conn, cut_days=[15, 60], as_of_ts=as_of)
        assert out["input_rows"] == 3 and out["valid_rows"] == 2 and out["dlq_rows"] == 1
        cur = conn.cursor()
        cur.execute("SELECT txn_id, card_txn_cnt_1h FROM txn_pit_features ORDER BY txn_id")
        assert [tuple(r) for r in cur.fetchall()] == [("TXN-MINI-1", 0), ("TXN-MINI-2", 0)]
        cur.close()
