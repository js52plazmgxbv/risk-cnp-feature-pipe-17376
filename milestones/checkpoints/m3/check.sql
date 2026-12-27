-- M3 SQL Checkpoint: verify 4,410 feature rows with non-zero prior-dispute coverage
SELECT
    COUNT(*) AS feat_cnt,
    SUM(CASE WHEN card_dispute_cnt_7d > 0 THEN 1 ELSE 0 END) AS nonzero_card_disp,
    SUM(CASE WHEN card_txn_cnt_7d >= card_txn_cnt_24h AND card_txn_cnt_24h >= card_txn_cnt_1h THEN 1 ELSE 0 END) AS monotonic_vel
FROM txn_pit_features;
