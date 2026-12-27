# SPDX-License-Identifier: MIT
"""Catalog of 24 AST/domain mutants spanning M2 ingest, M3 PIT features, M4 labels, and replay."""

from __future__ import annotations

from dataclasses import dataclass

_US = "AND INTERVAL '1 microsecond' PRECEDING"


@dataclass(frozen=True)
class MutantSpec:
    mutant_id: str
    module: str
    rel_path: str
    old_snippet: str
    new_snippet: str
    pytest_expr: str
    description: str


MUTANTS: tuple[MutantSpec, ...] = (
    # --- M2: Ingest & DLQ Conservation (6 mutants) ---
    MutantSpec(
        "M01", "ingest", "app/stages/ingest.py",
        "    _upsert_dlq_batch(cur, dlq_rows, effective_ts)",
        "    pass",
        "test_m2_ingest_dlq_conservation_and_idempotency",
        "Drop corrupt rows instead of persisting into pipeline_dlq",
    ),
    MutantSpec(
        "M02", "ingest", "app/stages/ingest.py",
        'BIN_RE = re.compile(r"^[3456][0-9]{5}$")',
        'BIN_RE = re.compile(r"^[0-9A-Z]{5,7}$")',
        "test_m2_validate_raw_event_priority_and_boundaries or test_m2_ingest_dlq_conservation",
        "Weaken BIN regex to accept malformed BIN lengths/prefixes",
    ),
    MutantSpec(
        "M03", "ingest", "app/stages/ingest.py",
        'VALID_CURRENCIES: frozenset[str] = frozenset({"USD", "EUR", "GBP", "CAD"})',
        'VALID_CURRENCIES: frozenset[str] = frozenset({"USD", "EUR", "GBP", "CAD", "XYZ", "BTC"})',
        "test_m2_ingest_dlq_conservation_and_idempotency",
        "Accept invalid currencies XYZ/BTC as valid ISO-4217 currencies",
    ),
    MutantSpec(
        "M04", "ingest", "app/stages/ingest.py",
        "or amount_minor <= 0:",
        "or amount_minor < 0:",
        "test_m2_validate_raw_event_priority_and_boundaries or test_m2_ingest_dlq_conservation",
        "Allow zero-amount transactions (<= 0 mutated to < 0)",
    ),
    MutantSpec(
        "M05", "ingest", "app/stages/ingest.py",
        "    if event_ts > as_of_ts:",
        "    if False and event_ts > as_of_ts:",
        "test_m2_ingest_dlq_conservation_and_idempotency",
        "Disable future timestamp ceiling check against VirtualClock",
    ),
    MutantSpec(
        "M06", "ingest", "app/stages/ingest.py",
        "        ON CONFLICT (txn_id) DO UPDATE SET",
        "        -- ON CONFLICT removed\n        -- ",
        "test_m2_ingest_dlq_conservation_and_idempotency",
        "Break clean_transactions ON CONFLICT upsert on replay",
    ),
    # --- M3: Strict Point-in-Time Features (10 mutants) ---
    MutantSpec(
        "M07", "pit_features", "app/stages/pit_features.py",
        f"            PARTITION BY c.card_hash ORDER BY c.event_ts\n"
        f"            RANGE BETWEEN INTERVAL '1 hour' PRECEDING {_US}",
        "            PARTITION BY c.card_hash ORDER BY c.event_ts\n"
        "            RANGE BETWEEN INTERVAL '1 hour' PRECEDING AND CURRENT ROW",
        "test_m3_pit_features_zero_future_leakage_across_all_4410_txns",
        "Leak simultaneous card 1h transactions via CURRENT ROW (<=)",
    ),
    MutantSpec(
        "M08", "pit_features", "app/stages/pit_features.py",
        f"            PARTITION BY c.card_hash ORDER BY c.event_ts\n"
        f"            RANGE BETWEEN INTERVAL '24 hours' PRECEDING {_US}\n"
        "        )::int AS card_txn_cnt_24h,",
        f"            PARTITION BY c.card_hash ORDER BY c.event_ts\n"
        f"            RANGE BETWEEN INTERVAL '12 hours' PRECEDING {_US}\n"
        "        )::int AS card_txn_cnt_24h,",
        "test_m3_pit_features_zero_future_leakage_across_all_4410_txns",
        "Shrink card_txn_cnt_24h lookback window from 24h to 12h",
    ),
    MutantSpec(
        "M09", "pit_features", "app/stages/pit_features.py",
        f"            PARTITION BY c.card_hash ORDER BY c.event_ts\n"
        f"            RANGE BETWEEN INTERVAL '7 days' PRECEDING {_US}\n"
        "        )::int AS card_txn_cnt_7d,",
        f"            PARTITION BY c.card_hash ORDER BY c.event_ts\n"
        f"            RANGE BETWEEN INTERVAL '6 days' PRECEDING {_US}\n"
        "        )::int AS card_txn_cnt_7d,",
        "test_m3_pit_features_zero_future_leakage_across_all_4410_txns",
        "Shrink card_txn_cnt_7d lookback window from 7d to 6d",
    ),
    MutantSpec(
        "M10", "pit_features", "app/stages/pit_features.py",
        f"        COALESCE(SUM(c.amount_minor) OVER (\n"
        f"            PARTITION BY c.card_hash ORDER BY c.event_ts\n"
        f"            RANGE BETWEEN INTERVAL '24 hours' PRECEDING {_US}",
        "        COALESCE(SUM(c.amount_minor) OVER (\n"
        "            PARTITION BY c.card_hash ORDER BY c.event_ts\n"
        "            RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND CURRENT ROW",
        "test_m3_pit_features_zero_future_leakage_across_all_4410_txns",
        "Include current transaction amount in card_amt_sum_24h",
    ),
    MutantSpec(
        "M11", "pit_features", "app/stages/pit_features.py",
        f"            PARTITION BY c.device_id ORDER BY c.event_ts\n"
        f"            RANGE BETWEEN INTERVAL '1 hour' PRECEDING {_US}",
        f"            PARTITION BY c.device_id ORDER BY c.event_ts\n"
        f"            RANGE BETWEEN INTERVAL '2 hours' PRECEDING {_US}",
        "test_m3_pit_features_zero_future_leakage_across_all_4410_txns",
        "Widen device_txn_cnt_1h lookback window from 1h to 2h",
    ),
    MutantSpec(
        "M12", "pit_features", "app/stages/pit_features.py",
        f"            PARTITION BY c.device_id ORDER BY c.event_ts\n"
        f"            RANGE BETWEEN INTERVAL '24 hours' PRECEDING {_US}",
        "            PARTITION BY c.device_id ORDER BY c.event_ts\n"
        "            RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND CURRENT ROW",
        "test_m3_pit_features_zero_future_leakage_across_all_4410_txns",
        "Leak simultaneous device 24h transactions via CURRENT ROW",
    ),
    MutantSpec(
        "M13", "pit_features", "app/stages/pit_features.py",
        f"            PARTITION BY c.ip_address ORDER BY c.event_ts\n"
        f"            RANGE BETWEEN INTERVAL '7 days' PRECEDING {_US}",
        f"            PARTITION BY c.ip_address ORDER BY c.event_ts\n"
        f"            RANGE BETWEEN INTERVAL '14 days' PRECEDING {_US}",
        "test_m3_pit_features_zero_future_leakage_across_all_4410_txns",
        "Widen ip_txn_cnt_7d lookback window from 7d to 14d",
    ),
    MutantSpec(
        "M14", "pit_features", "app/stages/pit_features.py",
        "      ON ac.card_hash = v.card_hash\n"
        "     AND v.event_ts > ac.start_ts",
        "      ON ac.card_hash = v.card_hash\n"
        "     AND v.event_ts >= ac.start_ts",
        "test_m3_pit_features_zero_future_leakage_across_all_4410_txns",
        "Leak exact-timestamp boundary disputes via event_ts >= start_ts",
    ),
    MutantSpec(
        "M15", "pit_features", "app/stages/pit_features.py",
        "      ON ac.device_id = v.device_id\n"
        "     AND v.event_ts > ac.start_ts",
        "      ON ac.device_id = v.device_id\n"
        "     AND TRUE",
        "test_m3_pit_features_zero_future_leakage_across_all_4410_txns",
        "Remove future-dispute PIT cutoff on device_dispute_cnt_7d",
    ),
    MutantSpec(
        "M16", "pit_features", "app/stages/pit_features.py",
        "    WHERE dispute_type = 'CHARGEBACK'\n"
        "      AND end_ts > start_ts",
        "    WHERE dispute_type IN ('CHARGEBACK', 'REVERSAL')\n"
        "      AND end_ts > start_ts",
        "test_m3_pit_features_zero_future_leakage_across_all_4410_txns",
        "Count REVERSAL events as active chargebacks in dispute_cnt_7d",
    ),
    # --- M4: Versioned Dispute Labels & Snapshot Immutability (6 mutants) ---
    MutantSpec(
        "M17", "dispute_labels", "app/stages/dispute_labels.py",
        "        if existing is not None:\n"
        "            snapshots.append(_snapshot_row_to_dict(existing))\n"
        "            continue",
        "        if existing is not None:\n"
        "            cur.execute('DELETE FROM txn_fraud_labels WHERE cut_day = %s', (cut_day,))\n"
        "            cur.execute('DELETE FROM label_snapshots WHERE cut_day = %s', (cut_day,))",
        "test_m4_versioned_dispute_labels_and_snapshot_immutability",
        "Overwrite archived label snapshot on re-run instead of preserving SHA-256",
    ),
    MutantSpec(
        "M18", "dispute_labels", "app/stages/dispute_labels.py",
        "     AND d.reported_ts <= c.event_ts + make_interval(days => %s)",
        "     AND d.reported_ts <= c.event_ts + make_interval(days => %s + 45)",
        "test_m4_versioned_dispute_labels_and_snapshot_immutability",
        "Leak future T+60 disputes into T+15 maturity cut",
    ),
    MutantSpec(
        "M19", "dispute_labels", "app/stages/dispute_labels.py",
        "        ELSE 'REVERSED_LEGIT'",
        "        ELSE 'FRAUD'",
        "test_m4_versioned_dispute_labels_and_snapshot_immutability",
        "Misclassify REVERSAL dispute outcomes as FRAUD instead of REVERSED_LEGIT",
    ),
    MutantSpec(
        "M20", "dispute_labels", "app/stages/dispute_labels.py",
        "    ORDER BY txn_id, reported_ts DESC, dispute_event_id DESC",
        "    ORDER BY txn_id, reported_ts ASC, dispute_event_id ASC",
        "test_m4_versioned_dispute_labels_and_snapshot_immutability",
        "Select earliest instead of latest dispute event per transaction",
    ),
    MutantSpec(
        "M21", "dispute_labels", "app/stages/dispute_labels.py",
        '        line = f"{txn_id}|{label_status}|{latest_id or \'\'}|{int(evt_cnt)}\\n"',
        '        line = f"{txn_id}|{latest_id or \'\'}|{int(evt_cnt)}\\n"',
        "test_m4_versioned_dispute_labels_and_snapshot_immutability",
        "Omit label_status from canonical snapshot_sha256 digest",
    ),
    MutantSpec(
        "M22", "dispute_labels", "app/stages/dispute_labels.py",
        "     AND d.reported_ts <= %s",
        "     AND (%s IS NOT NULL OR TRUE)",
        "test_m4_versioned_dispute_labels_and_snapshot_immutability",
        "Drop as_of_ts logical clock cutoff from dispute attribution query",
    ),
    # --- Idempotency & Orchestration (2 mutants) ---
    MutantSpec(
        "M23", "pit_features", "app/stages/pit_features.py",
        "ON CONFLICT (txn_id) DO UPDATE SET\n",
        "-- broken replay\n",
        "test_m3_pit_features_idempotent_replay",
        "Remove ON CONFLICT clause from txn_pit_features upsert",
    ),
    MutantSpec(
        "M24", "ingest", "app/stages/ingest.py",
        "        ON CONFLICT (raw_id) DO UPDATE SET",
        "        -- broken dlq replay",
        "test_m2_ingest_dlq_conservation_and_idempotency",
        "Remove ON CONFLICT clause from pipeline_dlq upsert",
    ),
)
