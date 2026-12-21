-- Purpose:     the row and key rules on this run's member candidates (docs/dq_rules.md)
-- Deliverable: D5
-- Engines:     Snowflake, DuckDB
-- Runs in:     transaction 2, after typing
-- Inputs:      control.run_context, staging.member_candidate, and typing's rows in dq.dq_result
-- Outputs:     dq.dq_result
--
-- Every rule checks every candidate, so one record can collect several results. sql/31 then
-- withholds the records that have one with action quarantine.

DELETE FROM dq.dq_result
WHERE run_id = (SELECT run_id FROM control.run_context)
    AND rule_id IN ('DQ-05', 'DQ-07', 'DQ-08', 'DQ-11');

-- DQ-05: a mandatory field has no value. DQ-07 and DQ-08: DOB or Last Flight Date has none.
-- A value that typing couldn't read isn't missing: DQ-09 found the field, or DQ-04 the record.
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    record_key, field, raw_value
)
SELECT
    ctx.run_id,
    ctx.feed,
    f.rule_id,
    f.reason_code,
    f.action,
    c.source_id,
    c.source_file,
    c.file_row_number,
    c.member_key,
    f.field,
    CASE f.field
        WHEN 'member_name' THEN c.member_name_raw
        WHEN 'member_id' THEN c.member_id_raw
        WHEN 'enrollment_date' THEN c.enrollment_date_raw
        WHEN 'dob' THEN c.dob_raw
        WHEN 'last_flight_date' THEN c.last_flight_date_raw
    END AS raw_value
FROM control.run_context AS ctx
INNER JOIN staging.member_candidate AS c ON c.run_id = ctx.run_id
CROSS JOIN (
    VALUES
    ('member_name', 'DQ-05', 'MISSING_MANDATORY_FIELD', 'quarantine'),
    ('member_id', 'DQ-05', 'MISSING_MANDATORY_FIELD', 'quarantine'),
    ('enrollment_date', 'DQ-05', 'MISSING_MANDATORY_FIELD', 'quarantine'),
    ('dob', 'DQ-07', 'DOB_MISSING', 'warn'),
    ('last_flight_date', 'DQ-08', 'FLIGHT_DATE_MISSING', 'warn')
) AS f (field, rule_id, reason_code, action)
LEFT JOIN dq.dq_result AS unreadable
    ON unreadable.run_id = c.run_id
        AND unreadable.source_file = c.source_file
        AND unreadable.file_row_number = c.file_row_number
        AND (
            unreadable.rule_id = 'DQ-04'
            OR (unreadable.rule_id = 'DQ-09' AND unreadable.field = f.field)
        )
WHERE unreadable.run_id IS NULL
    AND CASE f.field
        WHEN 'member_name' THEN c.member_name IS NULL
        WHEN 'member_id' THEN c.member_id IS NULL
        WHEN 'enrollment_date' THEN c.enrollment_date IS NULL
        WHEN 'dob' THEN c.dob IS NULL
        WHEN 'last_flight_date' THEN c.last_flight_date IS NULL
    END;

-- DQ-11: DOB or Last Flight Date is after the delivery's business date, so Age or days since
-- flight would be negative.
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    record_key, field, raw_value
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
    c.member_key,
    f.field,
    CASE f.field WHEN 'dob' THEN c.dob_raw ELSE c.last_flight_date_raw END AS raw_value
FROM control.run_context AS ctx
INNER JOIN staging.member_candidate AS c ON c.run_id = ctx.run_id
CROSS JOIN (VALUES ('dob'), ('last_flight_date')) AS f (field)
WHERE CASE f.field WHEN 'dob' THEN c.dob ELSE c.last_flight_date END > ctx.as_of_date;
