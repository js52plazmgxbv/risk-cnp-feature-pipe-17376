# SPDX-License-Identifier: MIT
"""Deterministic late T+15..T+60 chargeback and reversal generator for seed=417376."""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any

TOTAL_DISPUTES = 320
CB_REASONS = ("FRAUD_CNP", "UNAUTH_TXN", "STOLEN_CARD", "ACCOUNT_TAKEOVER")
REV_REASONS = ("REPRESENTMENT_WON", "CARDHOLDER_REVERSAL", "ISSUER_CREDIT_ADJ")


def build_disputes(
    rng: random.Random,
    valid_rows: list[dict[str, Any]],
    *,
    seed: int,
    base_start: datetime,
    clock_ceiling: datetime,
) -> list[dict[str, Any]]:
    """Build 320 deterministic T+15..T+60 dispute events (265 chargebacks + 55 reversals)."""
    by_card: dict[str, list[dict[str, Any]]] = {}
    for row in valid_rows:
        by_card.setdefault(row["card_hash"], []).append(row)
    for items in by_card.values():
        items.sort(key=lambda r: (r["_ts"], r["txn_id"]))

    used_txns: set[str] = set()
    chargebacks: list[tuple[dict[str, Any], dict[str, Any]]] = []
    disputes: list[dict[str, Any]] = []
    seq = 1

    def _add_event(txn: dict[str, Any], dtype: str, reported_ts: datetime) -> dict[str, Any]:
        nonlocal seq
        reasons = CB_REASONS if dtype == "CHARGEBACK" else REV_REASONS
        evt = {
            "dispute_event_id": f"DSP-{seed}-{seq:04d}",
            "txn_id": txn["txn_id"],
            "dispute_type": dtype,
            "reason_code": reasons[seq % len(reasons)],
            "dispute_amount_minor": int(txn["amount_minor"]),
            "reported_ts": reported_ts.isoformat(),
            "_reported_dt": reported_ts,
        }
        seq += 1
        disputes.append(evt)
        return evt

    # 1. 10 exact reported_ts == later_txn.event_ts boundary chargebacks (tests < vs <=)
    for card_hash in sorted(by_card.keys()):
        if len(chargebacks) >= 10:
            break
        items = by_card[card_hash]
        for i, early in enumerate(items):
            if early["txn_id"] in used_txns:
                continue
            match = next(
                (
                    late for late in items[i + 1 :]
                    if timedelta(days=15) <= (late["_ts"] - early["_ts"]) <= timedelta(days=44)
                ),
                None,
            )
            if match is not None:
                used_txns.add(early["txn_id"])
                evt = _add_event(early, "CHARGEBACK", match["_ts"])
                chargebacks.append((early, evt))
                break

    # 2. 110 early-horizon chargebacks (Days 0..22, lag T+15..T+24) for rich non-zero PIT ratios
    early_pool = [
        r for r in valid_rows
        if r["txn_id"] not in used_txns and r["_ts"] <= base_start + timedelta(days=22)
    ]
    early_pool.sort(key=lambda r: (r["_ts"], r["txn_id"]))
    rng.shuffle(early_pool)
    early_cbs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for i, txn in enumerate(early_pool[:110]):
        lag_s = 15 * 86400 if i < 30 else rng.randint(15 * 86400 + 60, 24 * 86400)
        rep_ts = min(txn["_ts"] + timedelta(seconds=lag_s), clock_ceiling - timedelta(seconds=60))
        used_txns.add(txn["txn_id"])
        evt = _add_event(txn, "CHARGEBACK", rep_ts)
        chargebacks.append((txn, evt))
        early_cbs.append((txn, evt))

    # 3. 145 mid/late chargebacks spanning T+15, T+16..T+30, T+31..T+45, T+46..T+55
    rem_pool = [r for r in valid_rows if r["txn_id"] not in used_txns]
    rem_pool.sort(key=lambda r: r["txn_id"])
    rng.shuffle(rem_pool)
    lag_buckets = [(15, 15)] * 20 + [(16, 30)] * 45 + [(31, 45)] * 45 + [(46, 55)] * 35
    mid_cbs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for txn, (lo_d, hi_d) in zip(rem_pool[:145], lag_buckets, strict=True):
        lag_s = lo_d * 86400 if lo_d == hi_d else rng.randint(lo_d * 86400, hi_d * 86400)
        rep_ts = min(txn["_ts"] + timedelta(seconds=lag_s), clock_ceiling - timedelta(seconds=60))
        used_txns.add(txn["txn_id"])
        evt = _add_event(txn, "CHARGEBACK", rep_ts)
        chargebacks.append((txn, evt))
        mid_cbs.append((txn, evt))

    # 4. 55 REVERSAL events (25 on early_cbs within +1..4d, 30 on mid_cbs within +3..15d, <= T+60)
    for txn, cb_evt in early_cbs[:25]:
        rev_ts = min(
            cb_evt["_reported_dt"] + timedelta(seconds=rng.randint(86400, 4 * 86400)),
            txn["_ts"] + timedelta(days=60),
            clock_ceiling - timedelta(seconds=30),
        )
        _add_event(txn, "REVERSAL", rev_ts)

    for txn, cb_evt in mid_cbs[:30]:
        max_ts = min(txn["_ts"] + timedelta(days=60), clock_ceiling - timedelta(seconds=30))
        cand_ts = cb_evt["_reported_dt"] + timedelta(seconds=rng.randint(3 * 86400, 15 * 86400))
        rev_ts = min(cand_ts, max_ts)
        if rev_ts <= cb_evt["_reported_dt"]:
            rev_ts = cb_evt["_reported_dt"] + timedelta(seconds=3600)
        _add_event(txn, "REVERSAL", rev_ts)

    assert len(disputes) == TOTAL_DISPUTES
    return disputes
