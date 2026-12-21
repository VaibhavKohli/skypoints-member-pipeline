-- Purpose:     check this run's redemptions, and keep the latest version of each transaction
--              (docs/design.md section 12)
-- Deliverable: D4, D5
-- Engines:     Snowflake, DuckDB
-- Runs in:     transaction 2, on a redemption delivery, after typing
-- Inputs:      control.run_context, staging.redemption_candidate, core.member_current,
--              ref.allowed_value, and typing's rows in dq.dq_result
-- Outputs:     dq.dq_result, dq.quarantine, core.redemption
--
-- Ran on a Snowflake trial account, 2026-12-21: inside one transaction, with no input data.
-- VERIFY: its results on real data, and EXECUTE IMMEDIATE FROM a stage (V-08).

DELETE FROM dq.dq_result
WHERE run_id = (SELECT run_id FROM control.run_context)
    AND rule_id IN ('DQ-11', 'DQ-14', 'DQ-20', 'DQ-21');

-- DQ-20: a transaction repeats within a file, or in two files of the run with the same feed date
-- and extraction time. Nothing says which copy is right, and miles carry value, so every copy is
-- withheld.
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    array_index, record_key, field, raw_value
)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-20',
    'DUPLICATE_TXN',
    'quarantine',
    c.source_id,
    c.source_file,
    c.file_row_number,
    c.array_index,
    c.txn_id,
    'txn_id',
    c.txn_id
FROM control.run_context AS ctx
INNER JOIN staging.redemption_candidate AS c ON c.run_id = ctx.run_id
WHERE c.txn_id IS NOT NULL
QUALIFY COUNT(*) OVER (PARTITION BY c.source_file, c.txn_id) > 1
    OR COUNT(*) OVER (PARTITION BY c.txn_id, c.feed_date, c.extracted_at) > 1;

-- DQ-11: a feed or transaction dated after the delivery's business date. A feed date in the future
-- would beat every later correction.
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    array_index, record_key, field, raw_value
)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-11',
    'DATE_AFTER_AS_OF',
    'quarantine',
    c.source_id,
    c.source_file,
    c.file_row_number,
    c.array_index,
    c.txn_id,
    f.field,
    CAST(CASE f.field WHEN 'feed_date' THEN c.feed_date ELSE c.txn_date END AS VARCHAR)
FROM control.run_context AS ctx
INNER JOIN staging.redemption_candidate AS c ON c.run_id = ctx.run_id
CROSS JOIN (VALUES ('feed_date'), ('txn_date')) AS f (field)
WHERE CASE f.field WHEN 'feed_date' THEN c.feed_date ELSE c.txn_date END > ctx.as_of_date;

-- DQ-14: an unknown status passes with a warning.
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    array_index, record_key, field, raw_value
)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-14',
    'VALUE_NOT_ALLOWED',
    'warn',
    c.source_id,
    c.source_file,
    c.file_row_number,
    c.array_index,
    c.txn_id,
    'status',
    c.status
FROM control.run_context AS ctx
INNER JOIN staging.redemption_candidate AS c ON c.run_id = ctx.run_id
LEFT JOIN ref.allowed_value AS v ON v.field = 'status' AND v.allowed_value = c.status
WHERE c.status IS NOT NULL
    AND v.field IS NULL;

DELETE FROM dq.quarantine
WHERE run_id = (SELECT run_id FROM control.run_context);

-- One row per reason, with the whole raw document. A result about a document has no array index.
INSERT INTO dq.quarantine (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    array_index, record_key, field, raw_value, raw_record, load_ts, record_hash
)
SELECT
    r.run_id,
    r.feed,
    r.rule_id,
    r.reason_code,
    r.action,
    r.source_id,
    r.source_file,
    r.file_row_number,
    r.array_index,
    r.record_key,
    r.field,
    r.raw_value,
    c.raw_record,
    c.load_ts,
    c.record_hash
FROM control.run_context AS ctx
INNER JOIN dq.dq_result AS r ON r.run_id = ctx.run_id
INNER JOIN staging.redemption_candidate AS c
    ON c.run_id = r.run_id
        AND c.source_file = r.source_file
        AND c.file_row_number = r.file_row_number
        AND c.array_index IS NOT DISTINCT FROM r.array_index
WHERE r.action = 'quarantine';

-- The latest version of a transaction wins: the later feed date, then the later extraction, then
-- file and position, which are unique. The version already kept competes too, so feeds may arrive
-- in any order.
MERGE INTO core.redemption AS target
USING (
    WITH accepted AS (
        SELECT
            c.txn_id,
            c.member_id,
            c.feed_date,
            c.txn_date,
            c.partner,
            c.miles_redeemed,
            c.status,
            c.source_id,
            c.source_file,
            c.file_row_number,
            c.array_index,
            c.extracted_at,
            c.record_hash
        FROM control.run_context AS ctx
        INNER JOIN staging.redemption_candidate AS c ON c.run_id = ctx.run_id
        LEFT JOIN (
            SELECT DISTINCT source_file, file_row_number, array_index
            FROM dq.quarantine
            WHERE run_id = (SELECT run_id FROM control.run_context)
        ) AS q
            ON q.source_file = c.source_file
                AND q.file_row_number = c.file_row_number
                AND q.array_index = c.array_index
        WHERE c.array_index IS NOT NULL
            AND q.source_file IS NULL
    ),

    txn_version AS (
        SELECT
            txn_id,
            member_id,
            feed_date,
            txn_date,
            partner,
            miles_redeemed,
            status,
            source_id,
            source_file,
            file_row_number,
            array_index,
            extracted_at,
            record_hash
        FROM accepted
        UNION ALL
        SELECT
            r.txn_id,
            r.member_id,
            r.feed_date,
            r.txn_date,
            r.partner,
            r.miles_redeemed,
            r.status,
            r.source_id,
            r.source_file,
            r.file_row_number,
            r.array_index,
            r.extracted_at,
            r.record_hash
        FROM core.redemption AS r
        INNER JOIN (SELECT DISTINCT txn_id FROM accepted) AS a ON a.txn_id = r.txn_id
    )

    SELECT
        t.txn_id,
        t.member_id,
        t.feed_date,
        t.txn_date,
        t.partner,
        t.miles_redeemed,
        t.status,
        t.source_id,
        t.source_file,
        t.file_row_number,
        t.array_index,
        t.extracted_at,
        t.record_hash,
        ctx.run_ts AS load_ts,
        ctx.run_id
    FROM txn_version AS t
    CROSS JOIN control.run_context AS ctx
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY t.txn_id
        ORDER BY
            t.feed_date DESC NULLS LAST,
            t.extracted_at DESC NULLS LAST,
            t.source_file DESC NULLS LAST,
            t.file_row_number DESC NULLS LAST,
            t.array_index DESC NULLS LAST
    ) = 1
) AS source
    ON target.txn_id = source.txn_id
WHEN MATCHED AND (
    target.member_id IS DISTINCT FROM source.member_id
    OR target.feed_date IS DISTINCT FROM source.feed_date
    OR target.txn_date IS DISTINCT FROM source.txn_date
    OR target.partner IS DISTINCT FROM source.partner
    OR target.miles_redeemed IS DISTINCT FROM source.miles_redeemed
    OR target.status IS DISTINCT FROM source.status
    OR target.source_id IS DISTINCT FROM source.source_id
    OR target.source_file IS DISTINCT FROM source.source_file
    OR target.file_row_number IS DISTINCT FROM source.file_row_number
    OR target.array_index IS DISTINCT FROM source.array_index
    OR target.extracted_at IS DISTINCT FROM source.extracted_at
    OR target.record_hash IS DISTINCT FROM source.record_hash
) THEN UPDATE SET
    member_id = source.member_id,
    feed_date = source.feed_date,
    txn_date = source.txn_date,
    partner = source.partner,
    miles_redeemed = source.miles_redeemed,
    status = source.status,
    source_id = source.source_id,
    source_file = source.source_file,
    file_row_number = source.file_row_number,
    array_index = source.array_index,
    extracted_at = source.extracted_at,
    record_hash = source.record_hash,
    load_ts = source.load_ts,
    run_id = source.run_id
WHEN NOT MATCHED THEN INSERT (
    txn_id, member_id, feed_date, txn_date, partner, miles_redeemed, status, source_id,
    source_file, file_row_number, array_index, extracted_at, record_hash, load_ts, run_id
) VALUES (
    source.txn_id, source.member_id, source.feed_date, source.txn_date, source.partner,
    source.miles_redeemed, source.status, source.source_id, source.source_file,
    source.file_row_number, source.array_index, source.extracted_at, source.record_hash,
    source.load_ts, source.run_id
);

-- DQ-21: a redemption whose member isn't known. It is kept, and every redemption run counts the
-- current orphans again, because the member may arrive later. The feed names no source, so only
-- global member IDs can match (ADR-0001).
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    array_index, record_key, field, raw_value
)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-21',
    'ORPHAN_REDEMPTION',
    'warn',
    r.source_id,
    r.source_file,
    r.file_row_number,
    r.array_index,
    r.txn_id,
    'member_id',
    r.member_id
FROM control.run_context AS ctx
CROSS JOIN core.redemption AS r
LEFT JOIN core.member_current AS m ON m.key_scope = 'GLOBAL' AND m.member_id = r.member_id
WHERE m.member_key IS NULL;
