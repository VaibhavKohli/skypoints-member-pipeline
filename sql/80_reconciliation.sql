-- Purpose:     check that this run lost no record and no value (docs/design.md section 13)
-- Deliverable: D5
-- Engines:     Snowflake, DuckDB
-- Runs in:     transaction 2, after the run's tables are written
-- Inputs:      control.run_context, control.run_file, staging.member_candidate, staging.member,
--              staging.redemption_candidate, dq.quarantine, core.member_current,
--              core.redemption, ref.country, and typing's DQ-06 rows in dq.dq_result
-- Outputs:     dq.dq_result
--
-- A result here has action reject: the orchestrator rolls transaction 2 back, so the run
-- publishes nothing.
-- Ran on a Snowflake trial account, 2026-12-21: inside one transaction, with no input data.
-- VERIFY: its results on real data, and EXECUTE IMMEDIATE FROM a stage (V-08).

DELETE FROM dq.dq_result
WHERE run_id = (SELECT run_id FROM control.run_context)
    AND rule_id IN ('DQ-22', 'DQ-23')
    AND field NOT LIKE 'table_%';  -- those are sql/55's

-- DQ-22: per member file, data records = candidates = staged + quarantined records. A skipped or
-- rejected file has no records to load, so a candidate from one is a record too many.
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, field, raw_value
)
WITH counted AS (
    SELECT
        ctx.run_id,
        ctx.feed,
        f.source_id,
        f.path,
        CASE WHEN f.status = 'LOADED' THEN f.data_records ELSE 0 END AS data_records,
        COALESCE(c.records, 0) AS candidates,
        COALESCE(s.records, 0) AS staged,
        COALESCE(q.records, 0) AS quarantined
    FROM control.run_context AS ctx
    INNER JOIN control.run_file AS f ON f.run_id = ctx.run_id
    LEFT JOIN (
        SELECT source_file, COUNT(*) AS records
        FROM staging.member_candidate
        WHERE run_id = (SELECT run_id FROM control.run_context)
        GROUP BY source_file
    ) AS c ON c.source_file = f.path
    LEFT JOIN (
        SELECT source_file, COUNT(*) AS records
        FROM staging.member
        WHERE run_id = (SELECT run_id FROM control.run_context)
        GROUP BY source_file
    ) AS s ON s.source_file = f.path
    LEFT JOIN (
        SELECT source_file, COUNT(DISTINCT file_row_number) AS records
        FROM dq.quarantine
        WHERE run_id = (SELECT run_id FROM control.run_context)
        GROUP BY source_file
    ) AS q ON q.source_file = f.path
    WHERE ctx.feed = 'members'
)

SELECT
    run_id,
    feed,
    'DQ-22',
    'RECON_ROW_COUNT',
    'reject',
    source_id,
    path,
    'row_count',
    'data records ' || CAST(data_records AS VARCHAR)
        || ', candidates ' || CAST(candidates AS VARCHAR)
        || ', staged ' || CAST(staged AS VARCHAR)
        || ', quarantined ' || CAST(quarantined AS VARCHAR)
FROM counted
WHERE data_records <> candidates
    OR candidates <> staged + quarantined;

-- DQ-22: per redemption file, every document was typed, and every accepted redemption is kept, as
-- itself or as a later version.
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, field, raw_value
)
WITH counted AS (
    SELECT
        ctx.run_id,
        ctx.feed,
        f.source_id,
        f.path,
        CASE WHEN f.status = 'LOADED' THEN f.data_records ELSE 0 END AS data_records,
        COALESCE(c.documents, 0) AS documents,
        COALESCE(c.accepted, 0) AS accepted,
        COALESCE(c.kept, 0) AS kept
    FROM control.run_context AS ctx
    INNER JOIN control.run_file AS f ON f.run_id = ctx.run_id
    LEFT JOIN (
        SELECT
            r.source_file,
            COUNT(DISTINCT r.file_row_number) AS documents,
            COUNT(CASE WHEN r.array_index IS NOT NULL AND q.source_file IS NULL THEN 1 END)
                AS accepted,
            COUNT(CASE WHEN q.source_file IS NULL THEN k.txn_id END) AS kept
        FROM staging.redemption_candidate AS r
        LEFT JOIN (
            SELECT DISTINCT source_file, file_row_number, array_index
            FROM dq.quarantine
            WHERE run_id = (SELECT run_id FROM control.run_context)
        ) AS q
            ON q.source_file = r.source_file
                AND q.file_row_number = r.file_row_number
                AND q.array_index IS NOT DISTINCT FROM r.array_index
        LEFT JOIN core.redemption AS k
            ON k.txn_id = r.txn_id
                AND (
                    k.feed_date > r.feed_date
                    OR (k.feed_date = r.feed_date AND k.extracted_at >= r.extracted_at)
                )
        WHERE r.run_id = (SELECT run_id FROM control.run_context)
        GROUP BY r.source_file
    ) AS c ON c.source_file = f.path
    WHERE ctx.feed = 'redemptions'
)

SELECT
    run_id,
    feed,
    'DQ-22',
    'RECON_ROW_COUNT',
    'reject',
    source_id,
    path,
    'row_count',
    CASE
        WHEN data_records <> documents
            THEN 'data records ' || CAST(data_records AS VARCHAR)
                || ', documents typed ' || CAST(documents AS VARCHAR)
        ELSE 'accepted redemptions ' || CAST(accepted AS VARCHAR)
            || ', kept ' || CAST(kept AS VARCHAR)
    END
FROM counted
WHERE data_records <> documents
    OR accepted <> kept;

-- DQ-22: every conformed member is in a country that has a table. sql/55 compares each table's
-- count with core.member_current. This check covers what no table can: a country without one, for
-- example after its row is removed from ref.country.
INSERT INTO dq.dq_result (run_id, feed, rule_id, reason_code, action, field, raw_value)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-22',
    'RECON_ROW_COUNT',
    'reject',
    'country_code',
    CAST(COUNT(*) AS VARCHAR)
        || CASE WHEN COUNT(*) = 1 THEN ' member in ' ELSE ' members in ' END
        || m.country_code || ', which has no table'
FROM control.run_context AS ctx
CROSS JOIN core.member_current AS m
LEFT JOIN ref.country AS k ON k.iso3 = m.country_code
WHERE k.iso3 IS NULL
GROUP BY ctx.run_id, ctx.feed, m.country_code;

-- DQ-23: per file and mapped field, the staged records' raw values, less the null tokens that
-- typing turned into NULL (DQ-06), equal their staged values. It catches a load that keeps every
-- row but loses a column, as the brief's staging example lost Agent_Name (DI-07).
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, field, raw_value
)
WITH staged_value AS (
    SELECT
        ctx.run_id,
        ctx.feed,
        c.source_id,
        c.source_file,
        f.field,
        CASE f.field
            WHEN 'member_id' THEN c.member_id_raw
            WHEN 'member_name' THEN c.member_name_raw
            WHEN 'enrollment_date' THEN c.enrollment_date_raw
            WHEN 'last_flight_date' THEN c.last_flight_date_raw
            WHEN 'tier_code' THEN c.tier_code_raw
            WHEN 'agent_name' THEN c.agent_name_raw
            WHEN 'state' THEN c.state_raw
            WHEN 'country' THEN c.country_raw
            WHEN 'post_code' THEN c.post_code_raw
            WHEN 'dob' THEN c.dob_raw
            WHEN 'active_member' THEN c.active_member_raw
            WHEN 'member_type' THEN c.member_type_raw
        END AS raw_text,
        CASE f.field
            WHEN 'member_id' THEN s.member_id
            WHEN 'member_name' THEN s.member_name
            WHEN 'enrollment_date' THEN CAST(s.enrollment_date AS VARCHAR)
            WHEN 'last_flight_date' THEN CAST(s.last_flight_date AS VARCHAR)
            WHEN 'tier_code' THEN s.tier_code
            WHEN 'agent_name' THEN s.agent_name
            WHEN 'state' THEN s.state
            WHEN 'country' THEN s.country_code
            WHEN 'post_code' THEN s.post_code
            WHEN 'dob' THEN CAST(s.dob AS VARCHAR)
            WHEN 'active_member' THEN s.active_member
            WHEN 'member_type' THEN s.member_type
        END AS staged_text,
        n.field AS null_token_field
    FROM control.run_context AS ctx
    INNER JOIN staging.member_candidate AS c ON c.run_id = ctx.run_id
    INNER JOIN staging.member AS s
        ON s.run_id = c.run_id
            AND s.source_file = c.source_file
            AND s.file_row_number = c.file_row_number
    CROSS JOIN (
        VALUES
        ('member_id'),
        ('member_name'),
        ('enrollment_date'),
        ('last_flight_date'),
        ('tier_code'),
        ('agent_name'),
        ('state'),
        ('country'),
        ('post_code'),
        ('dob'),
        ('active_member'),
        ('member_type')
    ) AS f (field)
    LEFT JOIN dq.dq_result AS n
        ON n.run_id = c.run_id
            AND n.source_file = c.source_file
            AND n.file_row_number = c.file_row_number
            AND n.field = f.field
            AND n.rule_id = 'DQ-06'
)

SELECT
    run_id,
    feed,
    'DQ-23',
    'RECON_COLUMN_LOSS',
    'reject',
    source_id,
    source_file,
    field,
    'raw values ' || CAST(COUNT(raw_text) AS VARCHAR)
        || ', null tokens ' || CAST(COUNT(null_token_field) AS VARCHAR)
        || ', staged values ' || CAST(COUNT(staged_text) AS VARCHAR)
FROM staged_value
GROUP BY run_id, feed, source_id, source_file, field
HAVING COUNT(raw_text) - COUNT(null_token_field) <> COUNT(staged_text);
