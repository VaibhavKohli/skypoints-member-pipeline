-- Purpose:     move the feed's business date, and keep the latest record per member, with Age and
--              Stale_Member at that date (docs/design.md section 10, ADR-0001, ADR-0004)
-- Deliverable: D2, D3
-- Engines:     Snowflake, DuckDB
-- Runs in:     transaction 2, after sql/31
-- Inputs:      control.run_context, staging.member
-- Outputs:     control.feed_state, core.member_current
--
-- - Latest record wins, per member_key: extraction time, then Last Flight Date, then file and row,
--   which are unique. Load order never decides, so a late delivery can't replace a newer record.
-- - Only the members staged in this run are looked up in staging again. The others keep their
--   record, but when the date moves their Age and Stale_Member move with it. That is how a member
--   who stops flying turns stale with no new record.
-- - Only changed rows are written.
-- - Age and Stale_Member follow the rules explained in sql/31. tests/cases/age.csv and stale.csv
--   run against both files.
-- Ran on a Snowflake trial account, 2026-12-21: inside one transaction, with no input data.
-- VERIFY: its results on real data, and EXECUTE IMMEDIATE FROM a stage (V-08).

-- The feed's business date never moves back, so a late delivery leaves it alone.
MERGE INTO control.feed_state AS target
USING (
    SELECT
        feed,
        as_of_date AS business_date
    FROM control.run_context
) AS source
    ON target.feed = source.feed
WHEN MATCHED AND target.business_date < source.business_date
    THEN UPDATE SET business_date = source.business_date
WHEN NOT MATCHED THEN INSERT (feed, business_date) VALUES (source.feed, source.business_date);

MERGE INTO core.member_current AS target
USING (
    WITH affected AS (
        SELECT DISTINCT s.member_key
        FROM control.run_context AS ctx
        INNER JOIN staging.member AS s ON s.run_id = ctx.run_id
    ),

    winner AS (
        SELECT
            s.member_key,
            s.key_scope,
            s.member_id,
            s.member_name,
            s.enrollment_date,
            s.last_flight_date,
            s.tier_code,
            s.agent_name,
            s.state,
            s.country_code,
            s.post_code,
            s.dob,
            s.active_member,
            s.member_type,
            s.source_id,
            s.source_file,
            s.file_row_number,
            s.extracted_at,
            s.record_hash
        FROM staging.member AS s
        INNER JOIN affected AS a ON a.member_key = s.member_key
        QUALIFY ROW_NUMBER() OVER (
            PARTITION BY s.member_key
            ORDER BY
                s.extracted_at DESC NULLS LAST,
                s.last_flight_date DESC NULLS LAST,
                s.source_file DESC NULLS LAST,
                s.file_row_number DESC NULLS LAST
        ) = 1
        UNION ALL
        -- A member with no new record keeps the one they have. Only a date that moved changes them.
        SELECT
            c.member_key,
            c.key_scope,
            c.member_id,
            c.member_name,
            c.enrollment_date,
            c.last_flight_date,
            c.tier_code,
            c.agent_name,
            c.state,
            c.country_code,
            c.post_code,
            c.dob,
            c.active_member,
            c.member_type,
            c.source_id,
            c.source_file,
            c.file_row_number,
            c.extracted_at,
            c.record_hash
        FROM core.member_current AS c
        INNER JOIN control.feed_state AS f
            ON f.feed = 'members' AND f.business_date <> c.as_of_date
        LEFT JOIN affected AS a ON a.member_key = c.member_key
        WHERE a.member_key IS NULL
    )

    SELECT
        w.member_key,
        w.key_scope,
        w.member_id,
        w.member_name,
        w.enrollment_date,
        w.last_flight_date,
        w.tier_code,
        w.agent_name,
        w.state,
        w.country_code,
        w.post_code,
        w.dob,
        w.active_member,
        w.member_type,
        YEAR(f.business_date) - YEAR(w.dob)
            - CASE
                WHEN MONTH(f.business_date) * 100 + DAY(f.business_date)
                    < MONTH(w.dob) * 100 + DAY(w.dob) THEN 1
                ELSE 0
            END AS age,
        f.business_date - w.last_flight_date > 90 AS stale_member,
        f.business_date AS as_of_date,
        w.source_id,
        w.source_file,
        w.file_row_number,
        w.extracted_at,
        w.record_hash,
        ctx.run_ts AS load_ts,
        ctx.run_id
    FROM winner AS w
    INNER JOIN control.feed_state AS f ON f.feed = 'members'
    CROSS JOIN control.run_context AS ctx
) AS source
    ON target.member_key = source.member_key
WHEN MATCHED AND (
    target.key_scope IS DISTINCT FROM source.key_scope
    OR target.member_id IS DISTINCT FROM source.member_id
    OR target.member_name IS DISTINCT FROM source.member_name
    OR target.enrollment_date IS DISTINCT FROM source.enrollment_date
    OR target.last_flight_date IS DISTINCT FROM source.last_flight_date
    OR target.tier_code IS DISTINCT FROM source.tier_code
    OR target.agent_name IS DISTINCT FROM source.agent_name
    OR target.state IS DISTINCT FROM source.state
    OR target.country_code IS DISTINCT FROM source.country_code
    OR target.post_code IS DISTINCT FROM source.post_code
    OR target.dob IS DISTINCT FROM source.dob
    OR target.active_member IS DISTINCT FROM source.active_member
    OR target.member_type IS DISTINCT FROM source.member_type
    OR target.age IS DISTINCT FROM source.age
    OR target.stale_member IS DISTINCT FROM source.stale_member
    OR target.as_of_date IS DISTINCT FROM source.as_of_date
    OR target.source_id IS DISTINCT FROM source.source_id
    OR target.source_file IS DISTINCT FROM source.source_file
    OR target.file_row_number IS DISTINCT FROM source.file_row_number
    OR target.extracted_at IS DISTINCT FROM source.extracted_at
    OR target.record_hash IS DISTINCT FROM source.record_hash
) THEN UPDATE SET
    key_scope = source.key_scope,
    member_id = source.member_id,
    member_name = source.member_name,
    enrollment_date = source.enrollment_date,
    last_flight_date = source.last_flight_date,
    tier_code = source.tier_code,
    agent_name = source.agent_name,
    state = source.state,
    country_code = source.country_code,
    post_code = source.post_code,
    dob = source.dob,
    active_member = source.active_member,
    member_type = source.member_type,
    age = source.age,
    stale_member = source.stale_member,
    as_of_date = source.as_of_date,
    source_id = source.source_id,
    source_file = source.source_file,
    file_row_number = source.file_row_number,
    extracted_at = source.extracted_at,
    record_hash = source.record_hash,
    load_ts = source.load_ts,
    run_id = source.run_id
WHEN NOT MATCHED THEN INSERT (
    member_key, key_scope, member_id, member_name, enrollment_date, last_flight_date, tier_code,
    agent_name, state, country_code, post_code, dob, active_member, member_type, age,
    stale_member, as_of_date, source_id, source_file, file_row_number, extracted_at, record_hash,
    load_ts, run_id
) VALUES (
    source.member_key, source.key_scope, source.member_id, source.member_name,
    source.enrollment_date, source.last_flight_date, source.tier_code, source.agent_name,
    source.state, source.country_code, source.post_code, source.dob, source.active_member,
    source.member_type, source.age, source.stale_member, source.as_of_date, source.source_id,
    source.source_file, source.file_row_number, source.extracted_at, source.record_hash,
    source.load_ts, source.run_id
);
