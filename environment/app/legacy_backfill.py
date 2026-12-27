# SPDX-License-Identifier: MIT
"""Legacy monolithic CNP fraud-feature and dispute backfill (M1 buggy baseline).

Deliberately reproduces four coupled production flaws to be refactored away:
1. Corrupt BIN/currency/timestamp rows crash ingestion (or silently drop when skip_bad_rows=True)
   without quarantining into pipeline_dlq.
2. Feature computation leaks same-timestamp and future rows (event_ts <= txn_ts and unfiltered
   future disputes across the entire batch).
3. Non-idempotent plain INSERTs without ON CONFLICT fail or duplicate state on replay.
4. Dispute label reconciliation overwrites archived label cuts in place instead of versioning.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

from app.clock import get_clock


def _legacy_parse_ts(raw_val: str) -> datetime:
    cleaned = raw_val.replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def run_legacy_backfill(
    conn: Any,
    *,
    cut_days: list[int] | None = None,
    as_of_ts: datetime | None = None,
    skip_bad_rows: bool = False,
) -> dict[str, Any]:
    """Run the legacy monolithic backfill directly against PostgreSQL."""
    now_ts = as_of_ts or get_clock().now()
    cuts = cut_days or [15, 30, 45, 60]
    cur = conn.cursor()

    cur.execute(
        "SELECT raw_id, txn_id, card_hash, card_bin, device_id, ip_address, "
        "merchant_id, currency, amount_minor, event_ts_raw FROM raw_cnp_events ORDER BY raw_id"
    )
    raw_rows = cur.fetchall()
    inserted = 0

    for row in raw_rows:
        (
            raw_id, txn_id, card_hash, card_bin, device_id,
            ip_address, merchant_id, currency, amount_minor, event_ts_raw,
        ) = row
        try:
            bin_int = int(str(card_bin))
            if bin_int <= 0 or len(str(card_bin)) != 6:
                raise ValueError(f"invalid BIN: {card_bin!r}")
            event_ts = _legacy_parse_ts(str(event_ts_raw))
            if not card_hash or not device_id or not ip_address or not merchant_id:
                raise ValueError("missing entity field")
            if not currency or len(str(currency)) != 3:
                raise ValueError(f"invalid currency: {currency!r}")
            if amount_minor is None or int(amount_minor) <= 0:
                raise ValueError(f"invalid amount: {amount_minor!r}")
        except (TypeError, ValueError):
            if skip_bad_rows:
                # Bug 1b: silently drops corrupt rows instead of writing to pipeline_dlq
                continue
            raise

        # Bug 3: plain INSERT without ON CONFLICT breaks idempotent replay
        cur.execute(
            "INSERT INTO clean_transactions (txn_id, raw_id, card_hash, card_bin, device_id, "
            "ip_address, merchant_id, currency, amount_minor, event_ts, ingested_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                txn_id, raw_id, card_hash, str(card_bin), device_id,
                ip_address, merchant_id, str(currency), int(amount_minor), event_ts, now_ts,
            ),
        )
        inserted += 1

    # Bug 2: leaky window using CURRENT ROW (includes event_ts == txn_ts) AND all future disputes!
    cur.execute(
        """
        WITH vel AS (
            SELECT
                c.txn_id,
                c.card_hash,
                c.device_id,
                c.ip_address,
                c.event_ts,
                COUNT(*) OVER (
                    PARTITION BY c.card_hash ORDER BY c.event_ts
                    RANGE BETWEEN INTERVAL '1 hour' PRECEDING AND CURRENT ROW
                )::int AS card_txn_cnt_1h,
                COUNT(*) OVER (
                    PARTITION BY c.card_hash ORDER BY c.event_ts
                    RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND CURRENT ROW
                )::int AS card_txn_cnt_24h,
                COUNT(*) OVER (
                    PARTITION BY c.card_hash ORDER BY c.event_ts
                    RANGE BETWEEN INTERVAL '7 days' PRECEDING AND CURRENT ROW
                )::int AS card_txn_cnt_7d,
                COALESCE(SUM(c.amount_minor) OVER (
                    PARTITION BY c.card_hash ORDER BY c.event_ts
                    RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND CURRENT ROW
                ), 0)::bigint AS card_amt_sum_24h,
                COUNT(*) OVER (
                    PARTITION BY c.device_id ORDER BY c.event_ts
                    RANGE BETWEEN INTERVAL '1 hour' PRECEDING AND CURRENT ROW
                )::int AS device_txn_cnt_1h,
                COUNT(*) OVER (
                    PARTITION BY c.device_id ORDER BY c.event_ts
                    RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND CURRENT ROW
                )::int AS device_txn_cnt_24h,
                COUNT(*) OVER (
                    PARTITION BY c.device_id ORDER BY c.event_ts
                    RANGE BETWEEN INTERVAL '7 days' PRECEDING AND CURRENT ROW
                )::int AS device_txn_cnt_7d,
                COUNT(*) OVER (
                    PARTITION BY c.ip_address ORDER BY c.event_ts
                    RANGE BETWEEN INTERVAL '1 hour' PRECEDING AND CURRENT ROW
                )::int AS ip_txn_cnt_1h,
                COUNT(*) OVER (
                    PARTITION BY c.ip_address ORDER BY c.event_ts
                    RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND CURRENT ROW
                )::int AS ip_txn_cnt_24h,
                COUNT(*) OVER (
                    PARTITION BY c.ip_address ORDER BY c.event_ts
                    RANGE BETWEEN INTERVAL '7 days' PRECEDING AND CURRENT ROW
                )::int AS ip_txn_cnt_7d,
                COUNT(*) OVER (PARTITION BY c.card_hash)::int AS card_total_cnt,
                COUNT(*) OVER (PARTITION BY c.device_id)::int AS device_total_cnt,
                COUNT(*) OVER (PARTITION BY c.ip_address)::int AS ip_total_cnt
            FROM clean_transactions c
        ),
        leaky_disputes AS (
            SELECT ct.card_hash, ct.device_id, ct.ip_address, COUNT(DISTINCT d.txn_id)::int AS cnt
            FROM raw_dispute_events d
            JOIN clean_transactions ct ON ct.txn_id = d.txn_id
            WHERE d.dispute_type = 'CHARGEBACK'
            GROUP BY ct.card_hash, ct.device_id, ct.ip_address
        )
        INSERT INTO txn_pit_features (
            txn_id, event_ts,
            card_txn_cnt_1h, card_txn_cnt_24h, card_txn_cnt_7d, card_amt_sum_24h,
            device_txn_cnt_1h, device_txn_cnt_24h, device_txn_cnt_7d,
            ip_txn_cnt_1h, ip_txn_cnt_24h, ip_txn_cnt_7d,
            card_dispute_cnt_7d, card_dispute_ratio_7d,
            device_dispute_cnt_7d, device_dispute_ratio_7d,
            ip_dispute_cnt_7d, ip_dispute_ratio_7d,
            computed_at
        )
        SELECT
            v.txn_id, v.event_ts,
            v.card_txn_cnt_1h, v.card_txn_cnt_24h, v.card_txn_cnt_7d, v.card_amt_sum_24h,
            v.device_txn_cnt_1h, v.device_txn_cnt_24h, v.device_txn_cnt_7d,
            v.ip_txn_cnt_1h, v.ip_txn_cnt_24h, v.ip_txn_cnt_7d,
            COALESCE(ld.cnt, 0),
            ROUND(COALESCE(ld.cnt, 0)::numeric / GREATEST(v.card_total_cnt, 1)::numeric, 6),
            COALESCE(ld.cnt, 0),
            ROUND(COALESCE(ld.cnt, 0)::numeric / GREATEST(v.device_total_cnt, 1)::numeric, 6),
            COALESCE(ld.cnt, 0),
            ROUND(COALESCE(ld.cnt, 0)::numeric / GREATEST(v.ip_total_cnt, 1)::numeric, 6),
            %s
        FROM vel v
        LEFT JOIN (
            SELECT card_hash, SUM(cnt)::int AS cnt FROM leaky_disputes GROUP BY card_hash
        ) ld ON ld.card_hash = v.card_hash
        """,
        (now_ts,),
    )

    # Bug 4: overwrites archived label cut in-place using a single mutable version
    target_cut = max(cuts)
    cur.execute("DELETE FROM txn_fraud_labels WHERE label_version = 1")
    cur.execute("DELETE FROM label_snapshots WHERE label_version = 1")
    digest = hashlib.sha256(f"legacy:{target_cut}:{inserted}".encode()).hexdigest()
    cur.execute(
        "INSERT INTO label_snapshots (snapshot_id, label_version, cut_day, as_of_ts, row_count, "
        "fraud_count, reversed_count, legit_count, snapshot_sha256, is_archived, created_at) "
        "VALUES ('legacy_mutable', 1, %s, %s, %s, 0, 0, %s, %s, FALSE, %s)",
        (target_cut, now_ts, inserted, inserted, digest, now_ts),
    )
    cur.execute(
        "INSERT INTO txn_fraud_labels (txn_id, label_version, cut_day, label_status, "
        "dispute_event_count, labeled_at) "
        "SELECT txn_id, 1, %s, 'LEGIT', 0, %s FROM clean_transactions",
        (target_cut, now_ts),
    )
    cur.close()
    return {
        "status": "legacy_ok",
        "input_rows": len(raw_rows),
        "valid_rows": inserted,
        "dlq_rows": 0,
        "features_written": inserted,
        "snapshots": [],
    }
