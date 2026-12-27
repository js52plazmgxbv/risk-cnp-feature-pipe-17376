# SPDX-License-Identifier: MIT
"""Independent reference oracles and stdlib HTTP helpers for grading tests."""

from __future__ import annotations

import hashlib
import http.client
import json
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

Q6 = Decimal("0.000001")


def http_json(
    port: int,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> tuple[int, Any]:
    """Send an HTTP JSON request using pure Python stdlib http.client."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    headers = {"Accept": "application/json"}
    body: bytes | None = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    try:
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8")
        try:
            data = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            data = raw
        return resp.status, data
    finally:
        conn.close()


def _ratio_dec(cnt: int, denom: int) -> Decimal:
    if denom == 0:
        return Decimal("0.000000")
    return (Decimal(cnt) / Decimal(denom)).quantize(Q6, rounding=ROUND_HALF_UP)


def compute_independent_pit_oracle(conn: Any) -> dict[str, tuple[Any, ...]]:
    """Independently compute strict event_ts < txn_ts features using bisect over clean tables."""
    cur = conn.cursor()
    cur.execute(
        "SELECT txn_id, card_hash, device_id, ip_address, amount_minor, event_ts "
        "FROM clean_transactions ORDER BY event_ts ASC, txn_id ASC"
    )
    txns = cur.fetchall()
    cur.execute(
        """
        SELECT d.txn_id, d.dispute_event_id, d.dispute_type, d.reported_ts,
               ct.card_hash, ct.device_id, ct.ip_address
        FROM raw_dispute_events d
        JOIN clean_transactions ct ON ct.txn_id = d.txn_id
        ORDER BY d.reported_ts ASC, d.dispute_event_id ASC
        """
    )
    disputes = cur.fetchall()
    cur.close()

    card_ts: dict[str, list[datetime]] = defaultdict(list)
    card_amt: dict[str, list[int]] = defaultdict(list)
    dev_ts: dict[str, list[datetime]] = defaultdict(list)
    ip_ts: dict[str, list[datetime]] = defaultdict(list)

    for _tid, card, dev, ip_addr, amt, evt_ts in txns:
        card_ts[card].append(evt_ts)
        card_amt[card].append(int(amt))
        dev_ts[dev].append(evt_ts)
        ip_ts[ip_addr].append(evt_ts)

    card_pref: dict[str, list[int]] = {}
    for card, amts in card_amt.items():
        pref = [0]
        for a in amts:
            pref.append(pref[-1] + a)
        card_pref[card] = pref

    card_disps: dict[str, list[tuple[str, str, str, datetime]]] = defaultdict(list)
    dev_disps: dict[str, list[tuple[str, str, str, datetime]]] = defaultdict(list)
    ip_disps: dict[str, list[tuple[str, str, str, datetime]]] = defaultdict(list)
    for tid, did, dtype, rep_ts, card, dev, ip_addr in disputes:
        entry = (tid, did, dtype, rep_ts)
        card_disps[card].append(entry)
        dev_disps[dev].append(entry)
        ip_disps[ip_addr].append(entry)

    def _window_cnt(ts_list: list[datetime], t_now: datetime, delta: timedelta) -> int:
        hi = bisect_left(ts_list, t_now)
        lo = bisect_left(ts_list, t_now - delta)
        return hi - lo

    def _active_disputes_7d(
        events: list[tuple[str, str, str, datetime]], t_now: datetime
    ) -> int:
        latest: dict[str, tuple[str, datetime]] = {}
        for tid, _did, dtype, rep_ts in events:
            if rep_ts < t_now:
                latest[tid] = (dtype, rep_ts)
            else:
                break
        lo = t_now - timedelta(days=7)
        return sum(1 for dtype, rts in latest.values() if dtype == "CHARGEBACK" and rts >= lo)

    expected: dict[str, tuple[Any, ...]] = {}
    for tid, card, dev, ip_addr, _amt, evt_ts in txns:
        c_list = card_ts[card]
        d_list = dev_ts[dev]
        i_list = ip_ts[ip_addr]

        c_hi = bisect_left(c_list, evt_ts)
        c_lo24 = bisect_left(c_list, evt_ts - timedelta(hours=24))
        c_amt24 = card_pref[card][c_hi] - card_pref[card][c_lo24]

        d_hi = bisect_left(d_list, evt_ts)
        i_hi = bisect_left(i_list, evt_ts)

        cd7 = _active_disputes_7d(card_disps[card], evt_ts)
        dd7 = _active_disputes_7d(dev_disps[dev], evt_ts)
        id7 = _active_disputes_7d(ip_disps[ip_addr], evt_ts)

        expected[tid] = (
            _window_cnt(c_list, evt_ts, timedelta(hours=1)),
            c_hi - c_lo24,
            _window_cnt(c_list, evt_ts, timedelta(days=7)),
            c_amt24,
            _window_cnt(d_list, evt_ts, timedelta(hours=1)),
            _window_cnt(d_list, evt_ts, timedelta(hours=24)),
            _window_cnt(d_list, evt_ts, timedelta(days=7)),
            _window_cnt(i_list, evt_ts, timedelta(hours=1)),
            _window_cnt(i_list, evt_ts, timedelta(hours=24)),
            _window_cnt(i_list, evt_ts, timedelta(days=7)),
            cd7,
            _ratio_dec(cd7, c_hi),
            dd7,
            _ratio_dec(dd7, d_hi),
            id7,
            _ratio_dec(id7, i_hi),
        )
    return expected


def compute_independent_label_cut(
    conn: Any, cut_day: int, as_of_ts: datetime
) -> tuple[dict[str, tuple[str, str | None, int]], str]:
    """Independently compute canonical label cut rows and SHA-256 digest."""
    cur = conn.cursor()
    cur.execute("SELECT txn_id, event_ts FROM clean_transactions ORDER BY txn_id ASC")
    txns = cur.fetchall()
    cur.execute(
        "SELECT txn_id, dispute_event_id, dispute_type, reported_ts "
        "FROM raw_dispute_events ORDER BY reported_ts ASC, dispute_event_id ASC"
    )
    disps: dict[str, list[tuple[str, str, datetime]]] = defaultdict(list)
    for tid, did, dtype, rts in cur.fetchall():
        disps[tid].append((did, dtype, rts))
    cur.close()

    horizon = timedelta(days=cut_day)
    out: dict[str, tuple[str, str | None, int]] = {}
    hasher = hashlib.sha256()
    for tid, evt_ts in txns:
        cap = min(evt_ts + horizon, as_of_ts)
        eligible = [e for e in disps.get(tid, []) if e[2] <= cap]
        if not eligible:
            st, lid = "LEGIT", None
        else:
            lid, ltype, _ = eligible[-1]
            st = "FRAUD" if ltype == "CHARGEBACK" else "REVERSED_LEGIT"
        out[tid] = (st, lid, len(eligible))
        hasher.update(f"{tid}|{st}|{lid or ''}|{len(eligible)}\n".encode())
    return out, hasher.hexdigest()


def digest_derived_tables(conn: Any) -> dict[str, str]:
    """Compute canonical SHA-256 digests of all 5 derived pipeline tables."""
    queries = {
        "clean_transactions": (
            "SELECT txn_id, raw_id, card_hash, card_bin, device_id, ip_address, "
            "merchant_id, currency, amount_minor, event_ts FROM clean_transactions "
            "ORDER BY txn_id ASC"
        ),
        "pipeline_dlq": (
            "SELECT raw_id, txn_id, error_code, raw_payload::text FROM pipeline_dlq "
            "ORDER BY raw_id ASC"
        ),
        "txn_pit_features": (
            "SELECT txn_id, event_ts, card_txn_cnt_1h, card_txn_cnt_24h, card_txn_cnt_7d, "
            "card_amt_sum_24h, device_txn_cnt_1h, device_txn_cnt_24h, device_txn_cnt_7d, "
            "ip_txn_cnt_1h, ip_txn_cnt_24h, ip_txn_cnt_7d, card_dispute_cnt_7d, "
            "card_dispute_ratio_7d, device_dispute_cnt_7d, device_dispute_ratio_7d, "
            "ip_dispute_cnt_7d, ip_dispute_ratio_7d FROM txn_pit_features ORDER BY txn_id ASC"
        ),
        "label_snapshots": (
            "SELECT snapshot_id, label_version, cut_day, row_count, fraud_count, "
            "reversed_count, legit_count, snapshot_sha256, is_archived "
            "FROM label_snapshots ORDER BY label_version ASC"
        ),
        "txn_fraud_labels": (
            "SELECT txn_id, label_version, cut_day, label_status, "
            "latest_dispute_event_id, dispute_event_count "
            "FROM txn_fraud_labels ORDER BY label_version ASC, txn_id ASC"
        ),
    }
    digests: dict[str, str] = {}
    cur = conn.cursor()
    for name, sql in queries.items():
        cur.execute(sql)
        h = hashlib.sha256()
        for row in cur.fetchall():
            h.update(("|".join(str(x) for x in row) + "\n").encode("utf-8"))
        digests[name] = h.hexdigest()
    cur.close()
    return digests
