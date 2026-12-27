#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Deterministic synthetic CNP transaction generator and PostgreSQL 16 bulk loader (seed=417376)."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from datetime import UTC, datetime, timedelta
from typing import Any

from app.clock import DEFAULT_CLOCK_ISO, parse_utc_iso
from seed_disputes import TOTAL_DISPUTES, build_disputes

DEFAULT_SEED = 417376
TOTAL_RAW_TXNS = 4500
VALID_TXNS = 4410
CORRUPT_TXNS = 90
BASE_START = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
HORIZON_SECONDS = 45 * 86400
VALID_CURRENCIES = ("USD", "EUR", "GBP", "CAD")
VALID_BINS = (
    "411111", "424242", "510510", "520082", "378282",
    "601111", "453201", "542523", "400005", "555555",
)


def _base_valid_record(rng: random.Random, card_idx: int, ts: datetime) -> dict[str, Any]:
    dev_idx = (card_idx * 7 + rng.randint(0, 3)) % 360 + 1
    ip_idx = (card_idx * 5 + rng.randint(0, 4)) % 300 + 1
    return {
        "card_hash": f"crd_{card_idx:04d}",
        "card_bin": VALID_BINS[card_idx % len(VALID_BINS)],
        "device_id": f"dev_{dev_idx:04d}",
        "ip_address": f"10.{(ip_idx // 250) + 1}.{(ip_idx % 250) + 1}.{(card_idx % 200) + 10}",
        "merchant_id": f"mch_{rng.randint(1, 80):03d}",
        "currency": VALID_CURRENCIES[rng.randint(0, len(VALID_CURRENCIES) - 1)],
        "amount_minor": rng.randint(500, 250_000),
        "event_ts_raw": ts.isoformat(),
        "_ts": ts,
        "_valid": True,
    }


def _build_corrupt_rows(rng: random.Random) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    def _template() -> dict[str, Any]:
        ts = BASE_START + timedelta(seconds=rng.randint(3600, HORIZON_SECONDS - 3600))
        rec = _base_valid_record(rng, rng.randint(1, 420), ts)
        rec["_valid"] = False
        return rec

    for bad_bin in ("41A111", "12345", "000000", "", "9999999"):
        for _ in range(5):
            r = _template()
            r["card_bin"] = bad_bin
            rows.append(r)
    for bad_ccy in ("XYZ", "BTC", "", None):
        for _ in range(5):
            r = _template()
            r["currency"] = bad_ccy
            rows.append(r)
    for bad_ts in (
        "not-a-timestamp", "2026-02-30T12:00:00Z",
        "2026-01-15T12:00:00", "2026-06-01T00:00:00+00:00",
    ):
        for _ in range(5):
            r = _template()
            r["event_ts_raw"] = bad_ts
            rows.append(r)
    for bad_amt in (0, -4500, None):
        for _ in range(5):
            r = _template()
            r["amount_minor"] = bad_amt
            rows.append(r)
    missing_specs = [
        ("card_hash", None), ("card_hash", None), ("card_hash", None),
        ("device_id", "   "), ("device_id", "   "), ("device_id", ""),
        ("ip_address", None), ("ip_address", None),
        ("merchant_id", ""), ("merchant_id", "  "),
    ]
    for field, val in missing_specs:
        r = _template()
        r[field] = val
        rows.append(r)
    assert len(rows) == CORRUPT_TXNS
    return rows


def _build_valid_rows(rng: random.Random) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for idx in range(4330):
        card_idx = rng.randint(1, 180) if idx % 3 != 0 else rng.randint(1, 420)
        offset_s = rng.randint(0, HORIZON_SECONDS)
        rows.append(_base_valid_record(rng, card_idx, BASE_START + timedelta(seconds=offset_s)))

    for i in range(40):
        sib = dict(rows[i * 15])
        sib["amount_minor"] = rng.randint(1000, 90_000)
        sib["merchant_id"] = f"mch_{((i * 3) % 80) + 1:03d}"
        rows.append(sib)

    offsets = (
        [-3600] * 8 + [-3601] * 6 + [-86400] * 7
        + [-86401] * 6 + [-604800] * 7 + [-604801] * 6
    )
    anchors = [r for r in rows[:4330] if r["_ts"] >= BASE_START + timedelta(days=8)]
    for i, delta_s in enumerate(offsets):
        anchor = anchors[i * 7]
        pred = dict(anchor)
        pred_ts = anchor["_ts"] + timedelta(seconds=delta_s)
        pred["event_ts_raw"] = pred_ts.isoformat()
        pred["_ts"] = pred_ts
        pred["amount_minor"] = rng.randint(1200, 45_000)
        rows.append(pred)
    assert len(rows) == VALID_TXNS
    return rows


def generate_dataset(seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """Generate deterministic raw CNP events, late disputes, and canonical SHA-256."""
    rng = random.Random(seed)
    clock_ceiling = parse_utc_iso(DEFAULT_CLOCK_ISO)
    combined = _build_valid_rows(rng) + _build_corrupt_rows(rng)
    rng.shuffle(combined)

    raw_events: list[dict[str, Any]] = []
    numbered_valid: list[dict[str, Any]] = []
    for raw_id, rec in enumerate(combined, start=1):
        row = {
            "raw_id": raw_id,
            "txn_id": f"TXN-{seed}-{raw_id:05d}",
            "card_hash": rec["card_hash"],
            "card_bin": rec["card_bin"],
            "device_id": rec["device_id"],
            "ip_address": rec["ip_address"],
            "merchant_id": rec["merchant_id"],
            "currency": rec["currency"],
            "amount_minor": rec["amount_minor"],
            "event_ts_raw": rec["event_ts_raw"],
        }
        raw_events.append(row)
        if rec["_valid"]:
            numbered_valid.append({**row, "_ts": rec["_ts"]})

    dispute_rows = build_disputes(
        rng, numbered_valid, seed=seed, base_start=BASE_START, clock_ceiling=clock_ceiling
    )
    clean_disputes = [{k: v for k, v in d.items() if not k.startswith("_")} for d in dispute_rows]
    canonical_blob = json.dumps(
        {"seed": seed, "raw_cnp_events": raw_events, "raw_dispute_events": clean_disputes},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return {
        "seed": seed,
        "raw_cnp_events": raw_events,
        "raw_dispute_events": clean_disputes,
        "sha256": hashlib.sha256(canonical_blob).hexdigest(),
    }


def load_dataset_into_db(
    conn: Any,
    dataset: dict[str, Any],
    *,
    reset: bool = True,
) -> dict[str, Any]:
    """Load generated dataset into PostgreSQL 16 in two fast JSONB bulk statements."""
    from app.db import apply_schema, truncate_all_tables

    apply_schema(conn)
    if reset:
        truncate_all_tables(conn)

    batch_id = f"seed_{dataset['seed']}"
    raw_rows = dataset["raw_cnp_events"]
    disp_rows = dataset["raw_dispute_events"]
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO raw_cnp_events (
            raw_id, txn_id, card_hash, card_bin, device_id, ip_address,
            merchant_id, currency, amount_minor, event_ts_raw, payload_json,
            ingested_batch_id
        )
        SELECT
            (e->>'raw_id')::int, e->>'txn_id', e->>'card_hash', e->>'card_bin',
            e->>'device_id', e->>'ip_address', e->>'merchant_id', e->>'currency',
            (e->>'amount_minor')::bigint, e->>'event_ts_raw', e, %s
        FROM jsonb_array_elements(%s::jsonb) AS e
        ON CONFLICT (raw_id) DO NOTHING
        """,
        (batch_id, json.dumps(raw_rows, sort_keys=True)),
    )
    cur.execute(
        """
        INSERT INTO raw_dispute_events (
            dispute_event_id, txn_id, dispute_type, reason_code,
            dispute_amount_minor, reported_ts
        )
        SELECT
            r.dispute_event_id, r.txn_id, r.dispute_type, r.reason_code,
            r.dispute_amount_minor, r.reported_ts
        FROM jsonb_to_recordset(%s::jsonb) AS r(
            dispute_event_id text, txn_id text, dispute_type text,
            reason_code text, dispute_amount_minor bigint, reported_ts timestamptz
        )
        ON CONFLICT (dispute_event_id) DO NOTHING
        """,
        (json.dumps(disp_rows, sort_keys=True),),
    )
    cur.close()
    return {
        "seed": dataset["seed"],
        "raw_cnp_events": len(raw_rows),
        "raw_dispute_events": len(disp_rows),
        "sha256": dataset["sha256"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed synthetic CNP dataset into PostgreSQL.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--hash-only", action="store_true")
    args = parser.parse_args()

    dataset = generate_dataset(args.seed)
    if args.hash_only:
        print(json.dumps({"seed": args.seed, "sha256": dataset["sha256"]}, sort_keys=True))
        return 0

    from app.db import db_transaction

    with db_transaction() as conn:
        summary = load_dataset_into_db(conn, dataset, reset=True)
    print(json.dumps(summary, sort_keys=True))
    return 0


__all__ = [
    "BASE_START", "CORRUPT_TXNS", "DEFAULT_SEED", "TOTAL_DISPUTES",
    "TOTAL_RAW_TXNS", "VALID_TXNS", "generate_dataset", "load_dataset_into_db",
]

if __name__ == "__main__":
    raise SystemExit(main())
