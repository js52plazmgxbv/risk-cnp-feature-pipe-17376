-- SPDX-License-Identifier: MIT
-- PostgreSQL 16 schema for risk_cnp_feature_pipe_17376

CREATE TABLE IF NOT EXISTS raw_cnp_events (
    raw_id INTEGER PRIMARY KEY,
    txn_id TEXT NOT NULL,
    card_hash TEXT,
    card_bin TEXT,
    device_id TEXT,
    ip_address TEXT,
    merchant_id TEXT,
    currency TEXT,
    amount_minor BIGINT,
    event_ts_raw TEXT,
    payload_json JSONB NOT NULL,
    ingested_batch_id TEXT NOT NULL DEFAULT 'seed_417376'
);

CREATE TABLE IF NOT EXISTS raw_dispute_events (
    dispute_event_id TEXT PRIMARY KEY,
    txn_id TEXT NOT NULL,
    dispute_type TEXT NOT NULL CHECK (dispute_type IN ('CHARGEBACK', 'REVERSAL')),
    reason_code TEXT NOT NULL,
    dispute_amount_minor BIGINT NOT NULL CHECK (dispute_amount_minor > 0),
    reported_ts TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_raw_disputes_txn_ts
    ON raw_dispute_events (txn_id, reported_ts, dispute_event_id);

CREATE INDEX IF NOT EXISTS idx_raw_disputes_reported_ts
    ON raw_dispute_events (reported_ts);

CREATE TABLE IF NOT EXISTS clean_transactions (
    txn_id TEXT PRIMARY KEY,
    raw_id INTEGER NOT NULL UNIQUE REFERENCES raw_cnp_events(raw_id),
    card_hash TEXT NOT NULL,
    card_bin VARCHAR(6) NOT NULL,
    device_id TEXT NOT NULL,
    ip_address TEXT NOT NULL,
    merchant_id TEXT NOT NULL,
    currency VARCHAR(3) NOT NULL,
    amount_minor BIGINT NOT NULL CHECK (amount_minor > 0),
    event_ts TIMESTAMPTZ NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_clean_card_ts
    ON clean_transactions (card_hash, event_ts);

CREATE INDEX IF NOT EXISTS idx_clean_device_ts
    ON clean_transactions (device_id, event_ts);

CREATE INDEX IF NOT EXISTS idx_clean_ip_ts
    ON clean_transactions (ip_address, event_ts);

CREATE INDEX IF NOT EXISTS idx_clean_event_ts
    ON clean_transactions (event_ts);

CREATE TABLE IF NOT EXISTS pipeline_dlq (
    raw_id INTEGER PRIMARY KEY REFERENCES raw_cnp_events(raw_id),
    txn_id TEXT NOT NULL,
    error_code TEXT NOT NULL,
    error_detail TEXT NOT NULL,
    raw_payload JSONB NOT NULL,
    quarantined_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS txn_pit_features (
    txn_id TEXT PRIMARY KEY REFERENCES clean_transactions(txn_id),
    event_ts TIMESTAMPTZ NOT NULL,
    card_txn_cnt_1h INTEGER NOT NULL CHECK (card_txn_cnt_1h >= 0),
    card_txn_cnt_24h INTEGER NOT NULL CHECK (card_txn_cnt_24h >= 0),
    card_txn_cnt_7d INTEGER NOT NULL CHECK (card_txn_cnt_7d >= 0),
    card_amt_sum_24h BIGINT NOT NULL CHECK (card_amt_sum_24h >= 0),
    device_txn_cnt_1h INTEGER NOT NULL CHECK (device_txn_cnt_1h >= 0),
    device_txn_cnt_24h INTEGER NOT NULL CHECK (device_txn_cnt_24h >= 0),
    device_txn_cnt_7d INTEGER NOT NULL CHECK (device_txn_cnt_7d >= 0),
    ip_txn_cnt_1h INTEGER NOT NULL CHECK (ip_txn_cnt_1h >= 0),
    ip_txn_cnt_24h INTEGER NOT NULL CHECK (ip_txn_cnt_24h >= 0),
    ip_txn_cnt_7d INTEGER NOT NULL CHECK (ip_txn_cnt_7d >= 0),
    card_dispute_cnt_7d INTEGER NOT NULL CHECK (card_dispute_cnt_7d >= 0),
    card_dispute_ratio_7d NUMERIC(10, 6) NOT NULL CHECK (card_dispute_ratio_7d >= 0),
    device_dispute_cnt_7d INTEGER NOT NULL CHECK (device_dispute_cnt_7d >= 0),
    device_dispute_ratio_7d NUMERIC(10, 6) NOT NULL CHECK (device_dispute_ratio_7d >= 0),
    ip_dispute_cnt_7d INTEGER NOT NULL CHECK (ip_dispute_cnt_7d >= 0),
    ip_dispute_ratio_7d NUMERIC(10, 6) NOT NULL CHECK (ip_dispute_ratio_7d >= 0),
    computed_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS label_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    label_version INTEGER NOT NULL UNIQUE,
    cut_day INTEGER NOT NULL UNIQUE CHECK (cut_day BETWEEN 15 AND 60),
    as_of_ts TIMESTAMPTZ NOT NULL,
    row_count INTEGER NOT NULL CHECK (row_count >= 0),
    fraud_count INTEGER NOT NULL CHECK (fraud_count >= 0),
    reversed_count INTEGER NOT NULL CHECK (reversed_count >= 0),
    legit_count INTEGER NOT NULL CHECK (legit_count >= 0),
    snapshot_sha256 TEXT NOT NULL,
    is_archived BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS txn_fraud_labels (
    txn_id TEXT NOT NULL REFERENCES clean_transactions(txn_id),
    label_version INTEGER NOT NULL REFERENCES label_snapshots(label_version),
    cut_day INTEGER NOT NULL CHECK (cut_day BETWEEN 15 AND 60),
    label_status TEXT NOT NULL CHECK (label_status IN ('LEGIT', 'FRAUD', 'REVERSED_LEGIT')),
    latest_dispute_event_id TEXT,
    latest_dispute_ts TIMESTAMPTZ,
    dispute_event_count INTEGER NOT NULL DEFAULT 0 CHECK (dispute_event_count >= 0),
    labeled_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (txn_id, label_version)
);

CREATE INDEX IF NOT EXISTS idx_fraud_labels_version
    ON txn_fraud_labels (label_version, txn_id);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id TEXT PRIMARY KEY,
    idempotency_key TEXT UNIQUE,
    status TEXT NOT NULL,
    input_rows INTEGER NOT NULL,
    valid_rows INTEGER NOT NULL,
    dlq_rows INTEGER NOT NULL,
    features_written INTEGER NOT NULL,
    snapshots_archived INTEGER NOT NULL,
    executed_at TIMESTAMPTZ NOT NULL
);
