-- Purpose:     flatten this run's redemption documents to one candidate per redemption, and record
--              what the parse rules found (docs/design.md section 12)
-- Deliverable: D4, D5
-- Engines:     Snowflake (locally, src/skypoints/candidates.py does the same)
-- Runs in:     transaction 2, before sql/40 and sql/60
-- Inputs:      control.run_context, control.run_file, landing.redemption_record
-- Outputs:     staging.redemption_candidate, dq.dq_result (DQ-02, DQ-03, DQ-06, DQ-18, DQ-19)
--
-- - A value of the wrong JSON type is never converted: "12000" isn't a number of miles (ADR-0002).
-- - Dates need the exact YYYYMMDD shape before TRY_TO_DATE reads them.
-- - Rows are read by path and SHA-256, whichever run landed them. The extraction time comes from
--   this run's control file.
-- - Names are fully qualified, with no USE: it could commit the open transaction.
--
-- Ran on a Snowflake trial account, 2026-12-21: inside one transaction, with no input data.
-- VERIFY: its results on real data. The demo's two feeds have no bad value, so also load the cases
-- of tests/test_redemption_candidates.py and tests/test_reader_json.py, and compare
-- staging.redemption_candidate and dq.dq_result with the local ones. Points to watch:
-- - FLATTEN with OUTER => TRUE gives one row, with a NULL INDEX, for a NULL input too;
-- - IS_INTEGER is FALSE for 12000.5. It may be TRUE for 12000.0, which the local typing refuses;
-- - NaN and half a surrogate pair make a document invalid locally. PARSE_JSON may accept them;
-- - PARSE_JSON accepts a stray comma, as in [1,,2], and FLATTEN skips the gap. Locally the document
--   is invalid;
-- - raw_value holds the same JSON, but TO_JSON writes it without spaces.

DELETE FROM skypoints.staging.redemption_candidate
WHERE run_id = (SELECT run_id FROM skypoints.control.run_context);

INSERT INTO skypoints.staging.redemption_candidate (
    run_id, delivery_id, source_id, source_file, file_sha256, file_row_number, array_index,
    raw_record, extracted_at, business_date, load_ts, record_hash, member_id, feed_date, txn_id,
    txn_date, partner, miles_redeemed, status
)
WITH document AS (
    SELECT
        ctx.run_id,
        ctx.delivery_id,
        f.source_id,
        f.path,
        f.sha256,
        r.file_row_number,
        r.raw_record,
        f.extracted_at,
        ctx.as_of_date,
        ctx.run_ts,
        r.record_hash,
        r.raw_json,
        -- DQ-18. A NULL in any part means that the part is missing, so the document is invalid.
        COALESCE(
            IS_OBJECT(r.raw_json)
            AND IS_VARCHAR(r.raw_json:member_id)
            AND r.raw_json:member_id::VARCHAR NOT IN ('', 'NULL')
            AND IS_VARCHAR(r.raw_json:feed_date)
            AND REGEXP_LIKE(r.raw_json:feed_date::VARCHAR, '[0-9]{8}')
            AND TRY_TO_DATE(r.raw_json:feed_date::VARCHAR, 'YYYYMMDD') IS NOT NULL
            AND IS_ARRAY(r.raw_json:redemptions),
            FALSE
        ) AS is_valid
    FROM skypoints.control.run_context AS ctx
    INNER JOIN skypoints.control.run_file AS f ON f.run_id = ctx.run_id AND f.status = 'LOADED'
    INNER JOIN skypoints.landing.redemption_record AS r
        ON r.source_file = f.path AND r.file_sha256 = f.sha256
)

SELECT
    d.run_id,
    d.delivery_id,
    d.source_id,
    d.path,
    d.sha256,
    d.file_row_number,
    item.index AS array_index,
    d.raw_record,
    d.extracted_at,
    d.as_of_date,
    d.run_ts,
    d.record_hash,
    IFF(d.is_valid, d.raw_json:member_id::VARCHAR, NULL) AS member_id,
    IFF(d.is_valid, TRY_TO_DATE(d.raw_json:feed_date::VARCHAR, 'YYYYMMDD'), NULL) AS feed_date,
    IFF(
        IS_VARCHAR(item.value:txn_id) AND item.value:txn_id::VARCHAR NOT IN ('', 'NULL'),
        item.value:txn_id::VARCHAR,
        NULL
    ) AS txn_id,
    IFF(
        IS_VARCHAR(item.value:txn_date)
        AND REGEXP_LIKE(item.value:txn_date::VARCHAR, '[0-9]{8}'),
        TRY_TO_DATE(item.value:txn_date::VARCHAR, 'YYYYMMDD'),
        NULL
    ) AS txn_date,
    IFF(
        IS_VARCHAR(item.value:partner) AND item.value:partner::VARCHAR NOT IN ('', 'NULL'),
        item.value:partner::VARCHAR,
        NULL
    ) AS partner,
    -- BIGINT is NUMBER(38, 0) here, so the 64-bit limit of the local typing is stated.
    IFF(
        IS_INTEGER(item.value:miles_redeemed)
        AND item.value:miles_redeemed::NUMBER(38, 0)
            BETWEEN -9223372036854775807 AND 9223372036854775807,
        item.value:miles_redeemed::NUMBER(38, 0),
        NULL
    ) AS miles_redeemed,
    IFF(
        IS_VARCHAR(item.value:status) AND item.value:status::VARCHAR NOT IN ('', 'NULL'),
        item.value:status::VARCHAR,
        NULL
    ) AS status
FROM document AS d,
    -- One row per redemption. OUTER keeps an invalid or empty document as one row with a NULL
    -- index, so every document is accounted for (DQ-22).
    LATERAL FLATTEN(INPUT => IFF(d.is_valid, d.raw_json:redemptions, NULL), OUTER => TRUE) AS item;

DELETE FROM skypoints.dq.dq_result
WHERE run_id = (SELECT run_id FROM skypoints.control.run_context)
    AND rule_id IN ('DQ-06', 'DQ-18', 'DQ-19')
    OR (
        run_id = (SELECT run_id FROM skypoints.control.run_context)
        AND rule_id IN ('DQ-02', 'DQ-03')
        AND file_row_number IS NOT NULL
    );

-- DQ-18: a document that isn't valid. A valid one always has a member ID.
INSERT INTO skypoints.dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number
)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-18',
    'JSON_INVALID',
    'quarantine',
    c.source_id,
    c.source_file,
    c.file_row_number
FROM skypoints.control.run_context AS ctx
INNER JOIN skypoints.staging.redemption_candidate AS c ON c.run_id = ctx.run_id
WHERE c.member_id IS NULL;

-- Per redemption and field that has no typed value:
-- - DQ-19: a mandatory value is missing or unusable, or an optional one has the wrong JSON type;
-- - DQ-02: an optional key is missing;
-- - DQ-06: an optional value is a null token, or JSON's own null.
INSERT INTO skypoints.dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    array_index, record_key, field, raw_value
)
WITH untyped AS (
    SELECT
        ctx.run_id,
        ctx.feed,
        c.source_id,
        c.source_file,
        c.file_row_number,
        c.array_index,
        c.txn_id,
        f.field,
        GET(GET(r.raw_json:redemptions, c.array_index), f.field) AS sent,
        CASE
            WHEN f.is_mandatory THEN 'DQ-19'
            WHEN sent IS NULL THEN 'DQ-02'
            WHEN IS_NULL_VALUE(sent) OR IS_VARCHAR(sent) THEN 'DQ-06'
            ELSE 'DQ-19'
        END AS rule_id
    FROM skypoints.control.run_context AS ctx
    INNER JOIN skypoints.staging.redemption_candidate AS c ON c.run_id = ctx.run_id
    INNER JOIN skypoints.landing.redemption_record AS r
        ON r.source_file = c.source_file
            AND r.file_sha256 = c.file_sha256
            AND r.file_row_number = c.file_row_number
    CROSS JOIN (
        VALUES
        ('txn_id', TRUE),
        ('txn_date', TRUE),
        ('miles_redeemed', TRUE),
        ('partner', FALSE),
        ('status', FALSE)
    ) AS f (field, is_mandatory)
    WHERE IS_OBJECT(GET(r.raw_json:redemptions, c.array_index))
        AND CASE f.field
            WHEN 'txn_id' THEN c.txn_id IS NULL
            WHEN 'txn_date' THEN c.txn_date IS NULL
            WHEN 'miles_redeemed' THEN c.miles_redeemed IS NULL
            WHEN 'partner' THEN c.partner IS NULL
            WHEN 'status' THEN c.status IS NULL
        END
)

SELECT
    run_id,
    feed,
    rule_id,
    CASE rule_id
        WHEN 'DQ-02' THEN 'SCHEMA_MISSING_OPTIONAL_COLUMN'
        WHEN 'DQ-06' THEN 'NULL_TOKEN'
        ELSE 'REDEMPTION_INVALID'
    END,
    CASE rule_id WHEN 'DQ-02' THEN 'warn' WHEN 'DQ-06' THEN 'standardise' ELSE 'quarantine' END,
    source_id,
    source_file,
    file_row_number,
    array_index,
    txn_id,
    field,
    CASE rule_id
        WHEN 'DQ-02' THEN field
        WHEN 'DQ-06' THEN COALESCE(sent::VARCHAR, 'null')
        ELSE TO_JSON(sent)
    END
FROM untyped;

-- DQ-19: an entry of the array that isn't an object.
INSERT INTO skypoints.dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    array_index, raw_value
)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-19',
    'REDEMPTION_INVALID',
    'quarantine',
    c.source_id,
    c.source_file,
    c.file_row_number,
    c.array_index,
    TO_JSON(GET(r.raw_json:redemptions, c.array_index))
FROM skypoints.control.run_context AS ctx
INNER JOIN skypoints.staging.redemption_candidate AS c ON c.run_id = ctx.run_id
INNER JOIN skypoints.landing.redemption_record AS r
    ON r.source_file = c.source_file
        AND r.file_sha256 = c.file_sha256
        AND r.file_row_number = c.file_row_number
WHERE c.array_index IS NOT NULL
    AND NOT COALESCE(IS_OBJECT(GET(r.raw_json:redemptions, c.array_index)), FALSE);

-- DQ-03: a key that the source's config doesn't map, in a document or in one of its redemptions.
INSERT INTO skypoints.dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    array_index, record_key, raw_value
)
WITH valid_document AS (
    SELECT DISTINCT
        c.run_id,
        c.source_id,
        c.source_file,
        c.file_sha256,
        c.file_row_number
    FROM skypoints.control.run_context AS ctx
    INNER JOIN skypoints.staging.redemption_candidate AS c ON c.run_id = ctx.run_id
    WHERE c.member_id IS NOT NULL
)

SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-03',
    'SCHEMA_UNEXPECTED_COLUMN',
    'warn',
    d.source_id,
    d.source_file,
    d.file_row_number,
    NULL,
    NULL,
    k.key
FROM skypoints.control.run_context AS ctx
INNER JOIN valid_document AS d ON d.run_id = ctx.run_id
INNER JOIN skypoints.landing.redemption_record AS r
    ON r.source_file = d.source_file
        AND r.file_sha256 = d.file_sha256
        AND r.file_row_number = d.file_row_number,
    LATERAL FLATTEN(INPUT => r.raw_json) AS k
WHERE k.key NOT IN ('member_id', 'feed_date', 'redemptions')
UNION ALL
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-03',
    'SCHEMA_UNEXPECTED_COLUMN',
    'warn',
    c.source_id,
    c.source_file,
    c.file_row_number,
    c.array_index,
    c.txn_id,
    k.key
FROM skypoints.control.run_context AS ctx
INNER JOIN skypoints.staging.redemption_candidate AS c ON c.run_id = ctx.run_id
INNER JOIN skypoints.landing.redemption_record AS r
    ON r.source_file = c.source_file
        AND r.file_sha256 = c.file_sha256
        AND r.file_row_number = c.file_row_number,
    LATERAL FLATTEN(INPUT => GET(r.raw_json:redemptions, c.array_index)) AS k
WHERE IS_OBJECT(GET(r.raw_json:redemptions, c.array_index))
    AND k.key NOT IN ('txn_id', 'txn_date', 'partner', 'miles_redeemed', 'status');
