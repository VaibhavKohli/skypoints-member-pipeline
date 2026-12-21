-- Purpose:     make one country's table equal to that country's rows in core.member_current
-- Deliverable: D3
-- Engines:     template; rendered per row of ref.country into sql/56, which runs unchanged on
--              Snowflake and DuckDB (src/skypoints/render.py)
-- Runs in:     transaction 2, after sql/40
-- Inputs:      control.run_context, core.member_current
-- Outputs:     core.table_<country>, dq.dq_result (DQ-22)
-- Rendered as sql/56, it ran on a Snowflake trial account, 2026-12-21: inside one transaction, with
-- no input data.
-- VERIFY: its results on real data, and EXECUTE IMMEDIATE FROM a stage (V-08).

-- {{country_name}}: members who left the country, or the programme's data, leave its table.
DELETE FROM core.{{table_name}}
WHERE member_key NOT IN (
    SELECT member_key
    FROM core.member_current
    WHERE country_code = '{{iso3}}'
);

-- New and changed members only, so a re-run that changes nothing writes nothing.
MERGE INTO core.{{table_name}} AS target
USING (
    SELECT
        member_key,
        key_scope,
        member_id,
        member_name,
        enrollment_date,
        last_flight_date,
        tier_code,
        agent_name,
        state,
        country_code,
        post_code,
        dob,
        active_member,
        member_type,
        age,
        stale_member,
        as_of_date,
        source_id,
        source_file,
        file_row_number,
        extracted_at,
        record_hash,
        load_ts,
        run_id
    FROM core.member_current
    WHERE country_code = '{{iso3}}'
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
    OR target.load_ts IS DISTINCT FROM source.load_ts
    OR target.run_id IS DISTINCT FROM source.run_id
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

-- DQ-22: the table holds as many members as core.member_current has for the country.
DELETE FROM dq.dq_result
WHERE run_id = (SELECT run_id FROM control.run_context)
    AND rule_id = 'DQ-22'
    AND field = '{{table_name}}';

INSERT INTO dq.dq_result (run_id, feed, rule_id, reason_code, action, field, raw_value)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-22',
    'RECON_ROW_COUNT',
    'reject',
    '{{table_name}}',
    'conformed ' || CAST(conformed.records AS VARCHAR)
        || ', country table ' || CAST(routed.records AS VARCHAR)
FROM control.run_context AS ctx
CROSS JOIN (
    SELECT COUNT(*) AS records
    FROM core.member_current
    WHERE country_code = '{{iso3}}'
) AS conformed
CROSS JOIN (SELECT COUNT(*) AS records FROM core.{{table_name}}) AS routed
WHERE conformed.records <> routed.records;
