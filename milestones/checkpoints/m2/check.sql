-- M2 SQL Checkpoint: verify exact 4,500 == 4,410 + 90 conservation and 0 overlap
SELECT
    (SELECT COUNT(*) FROM raw_cnp_events) AS raw_cnt,
    (SELECT COUNT(*) FROM clean_transactions) AS clean_cnt,
    (SELECT COUNT(*) FROM pipeline_dlq) AS dlq_cnt,
    (SELECT COUNT(*) FROM clean_transactions c JOIN pipeline_dlq d ON d.raw_id = c.raw_id) AS overlap_cnt;
