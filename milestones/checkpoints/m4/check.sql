-- M4 SQL Checkpoint: verify 4 archived versioned cuts and 4 * 4,410 = 17,640 label rows
SELECT
    (SELECT COUNT(*) FROM label_snapshots WHERE is_archived = TRUE) AS archived_snaps,
    (SELECT COUNT(*) FROM txn_fraud_labels) AS total_label_rows,
    (SELECT COUNT(*) FROM txn_pit_features) AS pit_rows,
    (SELECT COUNT(*) FROM pipeline_dlq) AS dlq_rows;
