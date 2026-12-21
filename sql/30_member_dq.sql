-- Purpose:     the row and key rules on this run's member candidates (docs/dq_rules.md)
-- Deliverable: D5
-- Engines:     Snowflake, DuckDB
-- Runs in:     transaction 2, after typing
-- Inputs:      control.run_context, staging.member_candidate, ref.country, ref.country_alias,
--              ref.allowed_value, and typing's rows in dq.dq_result
-- Outputs:     dq.dq_result
--
-- Every rule checks every candidate, so one record can collect several results. sql/31 then
-- withholds the records that have one with action quarantine.
-- Ran on a Snowflake trial account, 2026-12-21: inside one transaction, with no input data.
-- VERIFY: its results on real data, and EXECUTE IMMEDIATE FROM a stage (V-08).

DELETE FROM dq.dq_result
WHERE run_id = (SELECT run_id FROM control.run_context)
    AND rule_id IN (
        'DQ-05', 'DQ-07', 'DQ-08', 'DQ-11', 'DQ-12', 'DQ-13', 'DQ-14', 'DQ-15', 'DQ-16', 'DQ-27'
    );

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

-- DQ-12: an alias stands for a country. sql/31 stages its ISO 3166-1 alpha-3 code.
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    record_key, field, raw_value
)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-12',
    'COUNTRY_STANDARDISED',
    'standardise',
    c.source_id,
    c.source_file,
    c.file_row_number,
    c.member_key,
    'country',
    c.country_raw
FROM control.run_context AS ctx
INNER JOIN staging.member_candidate AS c ON c.run_id = ctx.run_id
INNER JOIN ref.country_alias AS a ON a.alias = c.country
INNER JOIN ref.country AS k ON k.iso3 = a.iso3;

-- DQ-13: no country, or neither a code nor an alias. The record has no table to go to, so it is
-- withheld, never sent to a default one. A record that couldn't be split (DQ-04) isn't checked.
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    record_key, field, raw_value
)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-13',
    'COUNTRY_UNKNOWN',
    'quarantine',
    c.source_id,
    c.source_file,
    c.file_row_number,
    c.member_key,
    'country',
    c.country_raw
FROM control.run_context AS ctx
INNER JOIN staging.member_candidate AS c ON c.run_id = ctx.run_id
LEFT JOIN ref.country_alias AS a ON a.alias = c.country
LEFT JOIN ref.country AS k ON k.iso3 = COALESCE(a.iso3, c.country)
LEFT JOIN dq.dq_result AS unreadable
    ON unreadable.run_id = c.run_id
        AND unreadable.source_file = c.source_file
        AND unreadable.file_row_number = c.file_row_number
        AND unreadable.rule_id = 'DQ-04'
WHERE k.iso3 IS NULL
    AND unreadable.run_id IS NULL;

-- DQ-14: a coded value outside its known set passes with a warning, because new values appear.
-- DQ-15: a value longer than its column (the brief's layout, p.2; Post Code by A19).
-- A text value is typed unchanged, so it is also the raw value.
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    record_key, field, raw_value
)
WITH text_value AS (
    SELECT
        ctx.run_id,
        ctx.feed,
        c.source_id,
        c.source_file,
        c.file_row_number,
        c.member_key,
        f.field,
        f.max_length,
        CASE f.field
            WHEN 'member_id' THEN c.member_id
            WHEN 'member_name' THEN c.member_name
            WHEN 'agent_name' THEN c.agent_name
            WHEN 'tier_code' THEN c.tier_code
            WHEN 'state' THEN c.state
            WHEN 'country' THEN c.country
            WHEN 'post_code' THEN c.post_code
            WHEN 'active_member' THEN c.active_member
            WHEN 'member_type' THEN c.member_type
        END AS text_value
    FROM control.run_context AS ctx
    INNER JOIN staging.member_candidate AS c ON c.run_id = ctx.run_id
    CROSS JOIN (
        VALUES
        ('member_id', 18),
        ('member_name', 255),
        ('agent_name', 255),
        ('tier_code', 5),
        ('state', 5),
        ('country', 5),
        ('post_code', 10),
        ('active_member', 1),
        ('member_type', 1)
    ) AS f (field, max_length)
)

SELECT
    t.run_id,
    t.feed,
    'DQ-14',
    'VALUE_NOT_ALLOWED',
    'warn',
    t.source_id,
    t.source_file,
    t.file_row_number,
    t.member_key,
    t.field,
    t.text_value
FROM text_value AS t
INNER JOIN (SELECT DISTINCT field FROM ref.allowed_value) AS coded ON coded.field = t.field
LEFT JOIN ref.allowed_value AS v ON v.field = t.field AND v.allowed_value = t.text_value
WHERE t.text_value IS NOT NULL
    AND v.field IS NULL
UNION ALL
SELECT
    t.run_id,
    t.feed,
    'DQ-15',
    'LENGTH_EXCEEDED',
    'quarantine',
    t.source_id,
    t.source_file,
    t.file_row_number,
    t.member_key,
    t.field,
    t.text_value
FROM text_value AS t
WHERE LENGTH(t.text_value) > t.max_length;

-- DQ-16: a Member ID repeats within a file. Nothing says which row is right, so every row that
-- shares it is withheld (ADR-0001). The same ID in another source's file is another member.
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    record_key, field, raw_value
)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-16',
    'DUPLICATE_KEY',
    'quarantine',
    c.source_id,
    c.source_file,
    c.file_row_number,
    c.member_key,
    'member_id',
    c.member_id
FROM control.run_context AS ctx
INNER JOIN staging.member_candidate AS c ON c.run_id = ctx.run_id
WHERE c.member_id IS NOT NULL
QUALIFY COUNT(*) OVER (PARTITION BY c.source_file, c.member_id) > 1;

-- DQ-27: a Member Name repeats within a file. The layout marks it as the key column (brief p.2),
-- but namesakes are legitimate at millions of members, so it only warns (ADR-0001).
INSERT INTO dq.dq_result (
    run_id, feed, rule_id, reason_code, action, source_id, source_file, file_row_number,
    record_key, field, raw_value
)
SELECT
    ctx.run_id,
    ctx.feed,
    'DQ-27',
    'DUPLICATE_NAME',
    'warn',
    c.source_id,
    c.source_file,
    c.file_row_number,
    c.member_key,
    'member_name',
    c.member_name
FROM control.run_context AS ctx
INNER JOIN staging.member_candidate AS c ON c.run_id = ctx.run_id
WHERE c.member_name IS NOT NULL
QUALIFY COUNT(*) OVER (PARTITION BY c.source_file, c.member_name) > 1;
