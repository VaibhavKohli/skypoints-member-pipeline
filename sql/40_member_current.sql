-- Purpose:     keep the latest record per member (ADR-0001)
-- Deliverable: D3
-- Engines:     Snowflake, DuckDB
-- Runs in:     transaction 2, after sql/31
-- Inputs:      control.run_context, staging.member
-- Outputs:     core.member_current
--
-- Latest record wins, per member_key: extraction time, then Last Flight Date, then file and row,
-- which are unique. Load order never decides, so a late delivery can't replace a newer record.
-- Only the members staged in this run are looked up again, and only changed rows are written.

MERGE INTO core.member_current AS target
USING (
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
        s.age,
        s.stale_member,
        s.as_of_date,
        s.source_id,
        s.source_file,
        s.file_row_number,
        s.extracted_at,
        s.record_hash,
        ctx.run_ts AS load_ts,
        ctx.run_id
    FROM control.run_context AS ctx
    INNER JOIN (
        SELECT DISTINCT run_id, member_key
        FROM staging.member
    ) AS affected ON affected.run_id = ctx.run_id
    INNER JOIN staging.member AS s ON s.member_key = affected.member_key
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY s.member_key
        ORDER BY
            s.extracted_at DESC NULLS LAST,
            s.last_flight_date DESC NULLS LAST,
            s.source_file DESC NULLS LAST,
            s.file_row_number DESC NULLS LAST
    ) = 1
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
