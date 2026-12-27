-- M1 SQL Checkpoint: verify seeded raw counts (4,500 raw txns, 320 late disputes)
SELECT
    (SELECT COUNT(*) FROM raw_cnp_events) AS raw_cnt,
    (SELECT COUNT(*) FROM raw_dispute_events) AS dispute_cnt;
