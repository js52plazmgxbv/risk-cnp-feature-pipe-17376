# SPDX-License-Identifier: MIT
"""FastAPI service exposing CNP pipeline execution, features, DLQ summary, and label cuts."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.clock import get_clock, parse_utc_iso
from app.db import acquire_pipeline_lock, apply_schema, db_transaction
from app.pipeline import run_pipeline

app = FastAPI(title="CNP Fraud Feature & Dispute Attribution Pipeline", version="1.0.0")


class PipelineRunRequest(BaseModel):
    cut_days: list[int] | None = Field(default=None)
    as_of_iso: str | None = Field(default=None)
    idempotency_key: str | None = Field(default=None)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "clock_iso": get_clock().now_iso()}


@app.post("/api/v1/pipeline/run")
def trigger_pipeline(req: PipelineRunRequest | None = None) -> dict[str, Any]:
    payload = req or PipelineRunRequest()
    as_of_ts = parse_utc_iso(payload.as_of_iso) if payload.as_of_iso else get_clock().now()
    if payload.cut_days is not None:
        for d in payload.cut_days:
            if d < 15 or d > 60:
                raise HTTPException(status_code=422, detail=f"cut_day out of [15, 60]: {d}")
    with db_transaction() as conn:
        acquire_pipeline_lock(conn)
        apply_schema(conn)
        return run_pipeline(
            conn,
            cut_days=payload.cut_days,
            as_of_ts=as_of_ts,
            idempotency_key=payload.idempotency_key,
        )


@app.get("/api/v1/features/{txn_id}")
def get_features(txn_id: str) -> dict[str, Any]:
    with db_transaction() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT txn_id, event_ts,
                   card_txn_cnt_1h, card_txn_cnt_24h, card_txn_cnt_7d, card_amt_sum_24h,
                   device_txn_cnt_1h, device_txn_cnt_24h, device_txn_cnt_7d,
                   ip_txn_cnt_1h, ip_txn_cnt_24h, ip_txn_cnt_7d,
                   card_dispute_cnt_7d, card_dispute_ratio_7d,
                   device_dispute_cnt_7d, device_dispute_ratio_7d,
                   ip_dispute_cnt_7d, ip_dispute_ratio_7d,
                   computed_at
            FROM txn_pit_features
            WHERE txn_id = %s
            """,
            (txn_id,),
        )
        row = cur.fetchone()
        cur.close()
    if row is None:
        raise HTTPException(status_code=404, detail=f"features not found for {txn_id}")
    return {
        "txn_id": row[0],
        "event_ts": row[1].isoformat(),
        "card_txn_cnt_1h": int(row[2]),
        "card_txn_cnt_24h": int(row[3]),
        "card_txn_cnt_7d": int(row[4]),
        "card_amt_sum_24h": int(row[5]),
        "device_txn_cnt_1h": int(row[6]),
        "device_txn_cnt_24h": int(row[7]),
        "device_txn_cnt_7d": int(row[8]),
        "ip_txn_cnt_1h": int(row[9]),
        "ip_txn_cnt_24h": int(row[10]),
        "ip_txn_cnt_7d": int(row[11]),
        "card_dispute_cnt_7d": int(row[12]),
        "card_dispute_ratio_7d": f"{row[13]:.6f}",
        "device_dispute_cnt_7d": int(row[14]),
        "device_dispute_ratio_7d": f"{row[15]:.6f}",
        "ip_dispute_cnt_7d": int(row[16]),
        "ip_dispute_ratio_7d": f"{row[17]:.6f}",
        "computed_at": row[18].isoformat(),
    }


@app.get("/api/v1/dlq/summary")
def get_dlq_summary() -> dict[str, Any]:
    with db_transaction() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM raw_cnp_events")
        total_raw = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM clean_transactions")
        valid_rows = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM pipeline_dlq")
        dlq_rows = int(cur.fetchone()[0])
        cur.execute(
            "SELECT error_code, COUNT(*) FROM pipeline_dlq GROUP BY error_code ORDER BY error_code"
        )
        by_code = {str(r[0]): int(r[1]) for r in cur.fetchall()}
        cur.close()
    return {
        "total_raw": total_raw,
        "valid_rows": valid_rows,
        "dlq_rows": dlq_rows,
        "conserved": total_raw == (valid_rows + dlq_rows),
        "by_error_code": by_code,
    }


@app.get("/api/v1/labels/snapshots")
def list_label_snapshots() -> list[dict[str, Any]]:
    with db_transaction() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT snapshot_id, label_version, cut_day, as_of_ts,
                   row_count, fraud_count, reversed_count, legit_count,
                   snapshot_sha256, is_archived, created_at
            FROM label_snapshots
            ORDER BY label_version ASC
            """
        )
        rows = cur.fetchall()
        cur.close()
    return [
        {
            "snapshot_id": r[0],
            "label_version": int(r[1]),
            "cut_day": int(r[2]),
            "as_of_ts": r[3].isoformat(),
            "row_count": int(r[4]),
            "fraud_count": int(r[5]),
            "reversed_count": int(r[6]),
            "legit_count": int(r[7]),
            "snapshot_sha256": r[8],
            "is_archived": bool(r[9]),
            "created_at": r[10].isoformat(),
        }
        for r in rows
    ]


@app.get("/api/v1/labels/{txn_id}")
def get_txn_labels(txn_id: str) -> list[dict[str, Any]]:
    with db_transaction() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT txn_id, label_version, cut_day, label_status,
                   latest_dispute_event_id, latest_dispute_ts, dispute_event_count
            FROM txn_fraud_labels
            WHERE txn_id = %s
            ORDER BY label_version ASC
            """,
            (txn_id,),
        )
        rows = cur.fetchall()
        cur.close()
    if not rows:
        raise HTTPException(status_code=404, detail=f"labels not found for {txn_id}")
    return [
        {
            "txn_id": r[0],
            "label_version": int(r[1]),
            "cut_day": int(r[2]),
            "label_status": r[3],
            "latest_dispute_event_id": r[4],
            "latest_dispute_ts": r[5].isoformat() if r[5] else None,
            "dispute_event_count": int(r[6]),
        }
        for r in rows
    ]
