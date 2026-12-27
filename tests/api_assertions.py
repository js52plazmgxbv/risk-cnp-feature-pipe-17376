# SPDX-License-Identifier: MIT
"""Focused M4 verification helpers for late-dispute immutability and HTTP concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

from app.stages.dispute_labels import compute_snapshot_sha256, run_dispute_labels_stage
from helpers import compute_independent_label_cut, digest_derived_tables, http_json


def verify_versioned_cuts_and_immutability(conn: Any, as_of: datetime) -> None:
    """Assert T+15 archiving, retroactive dispute immutability, and T+30/T+45/T+60 evolution."""
    snaps_v1 = run_dispute_labels_stage(conn, cut_days=[15], as_of_ts=as_of)
    assert len(snaps_v1) == 1
    s15 = snaps_v1[0]
    assert s15["cut_day"] == 15 and s15["label_version"] == 1
    assert s15["row_count"] == 4410 and s15["fraud_count"] > 0

    expected_15, expected_sha_15 = compute_independent_label_cut(conn, 15, as_of)
    assert s15["snapshot_sha256"] == expected_sha_15
    assert s15["snapshot_sha256"] == compute_snapshot_sha256(
        [(tid, v[0], v[1], v[2]) for tid, v in expected_15.items()]
    )

    # Inject a retroactive T+12 dispute (must NOT mutate archived cut_T15) plus T+35 CB + T+50 REV
    cur = conn.cursor()
    cur.execute(
        "SELECT c.txn_id, c.event_ts FROM clean_transactions c "
        "JOIN txn_fraud_labels l ON l.txn_id = c.txn_id AND l.label_version = 1 "
        "WHERE l.label_status = 'LEGIT' ORDER BY c.event_ts ASC, c.txn_id ASC LIMIT 2"
    )
    t_retro, ts_retro = cur.fetchone()
    t_late, ts_late = cur.fetchone()
    cur.execute(
        "INSERT INTO raw_dispute_events (dispute_event_id, txn_id, dispute_type, "
        "reason_code, dispute_amount_minor, reported_ts) VALUES "
        "('DSP-RETRO-01', %s, 'CHARGEBACK', 'FRAUD_CNP', 5000, %s), "
        "('DSP-LATE-CB', %s, 'CHARGEBACK', 'FRAUD_CNP', 5000, %s), "
        "('DSP-LATE-REV', %s, 'REVERSAL', 'REPRESENTMENT_WON', 5000, %s), "
        "('DSP-FUTURE-CLK', %s, 'CHARGEBACK', 'FRAUD_CNP', 5000, %s)",
        (
            t_retro, ts_retro + timedelta(days=12),
            t_late, ts_late + timedelta(days=35),
            t_late, ts_late + timedelta(days=50),
            t_late, as_of + timedelta(days=5),
        ),
    )
    cur.close()

    snaps_all = run_dispute_labels_stage(conn, cut_days=[15, 30, 45, 60], as_of_ts=as_of)
    assert [s["cut_day"] for s in snaps_all] == [15, 30, 45, 60]
    assert [s["label_version"] for s in snaps_all] == [1, 2, 3, 4]
    assert snaps_all[0]["snapshot_sha256"] == expected_sha_15

    cur = conn.cursor()
    cur.execute(
        "SELECT txn_id, label_status, latest_dispute_event_id, dispute_event_count "
        "FROM txn_fraud_labels WHERE label_version = 1"
    )
    v1_actual_sha = compute_snapshot_sha256(
        [(r[0], r[1], r[2], int(r[3])) for r in cur.fetchall()]
    )
    assert v1_actual_sha == expected_sha_15

    for snap in snaps_all[1:]:
        _, exp_sha = compute_independent_label_cut(conn, snap["cut_day"], as_of)
        assert snap["snapshot_sha256"] == exp_sha

    # Verify state progression on t_late: LEGIT(T30) -> FRAUD(T45) -> REVERSED_LEGIT(T60)
    cur.execute(
        "SELECT cut_day, label_status FROM txn_fraud_labels "
        "WHERE txn_id = %s ORDER BY label_version ASC",
        (t_late,),
    )
    assert dict(cur.fetchall()) == {15: "LEGIT", 30: "LEGIT", 45: "FRAUD", 60: "REVERSED_LEGIT"}
    cur.close()


def verify_api_sequential_and_16way_concurrent(db_factory: Any, port: int) -> None:
    """Assert 3x sequential and 16-way concurrent POST /api/v1/pipeline/run idempotency."""
    status, health = http_json(port, "GET", "/health")
    assert status == 200 and health["status"] == "ok"

    seq_digests: list[dict[str, str]] = []
    for idx in range(3):
        st, body = http_json(
            port,
            "POST",
            "/api/v1/pipeline/run",
            {"cut_days": [15, 30, 45, 60], "idempotency_key": f"seq-run-{idx}"},
        )
        assert st == 200 and body["status"] == "ok"
        assert body["input_rows"] == 4500 and body["valid_rows"] == 4410
        assert body["dlq_rows"] == 90 and body["features_written"] == 4410
        assert len(body["snapshots"]) == 4
        with db_factory() as conn:
            seq_digests.append(digest_derived_tables(conn))

    assert seq_digests[0] == seq_digests[1] == seq_digests[2]

    def _call_one(worker: int) -> tuple[int, Any]:
        return http_json(
            port,
            "POST",
            "/api/v1/pipeline/run",
            {"cut_days": [15, 30, 45, 60], "idempotency_key": f"par16-{worker}"},
            timeout=60.0,
        )

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(_call_one, range(16)))

    for worker_idx, (st, body) in enumerate(results):
        assert st == 200, f"worker {worker_idx} failed with HTTP {st}: {body}"
        assert body["valid_rows"] == 4410 and body["dlq_rows"] == 90

    with db_factory() as conn:
        post_concurrent = digest_derived_tables(conn)
        cur = conn.cursor()
        cur.execute("SELECT txn_id FROM clean_transactions ORDER BY txn_id ASC LIMIT 1")
        sample_txn = str(cur.fetchone()[0])
        cur.close()

    assert post_concurrent == seq_digests[0]

    st_dlq, dlq = http_json(port, "GET", "/api/v1/dlq/summary")
    assert st_dlq == 200 and dlq["conserved"] is True and dlq["dlq_rows"] == 90

    st_feat, feat = http_json(port, "GET", f"/api/v1/features/{sample_txn}")
    assert st_feat == 200 and feat["txn_id"] == sample_txn

    st_snaps, snaps = http_json(port, "GET", "/api/v1/labels/snapshots")
    assert st_snaps == 200 and len(snaps) == 4 and all(s["is_archived"] for s in snaps)

    st_lbl, lbls = http_json(port, "GET", f"/api/v1/labels/{sample_txn}")
    assert st_lbl == 200 and len(lbls) == 4
