-- Purpose:     stage this run's member candidates, with Age and Stale_Member (docs/design.md
--              section 8)
-- Deliverable: D2
-- Engines:     Snowflake, DuckDB
-- Runs in:     transaction 2
-- Inputs:      control.run_context, staging.member_candidate
-- Outputs:     staging.member
--
-- - Age: completed years on as_of_date. A 29 February birthday is reached on 1 March in a
--   non-leap year (A10). DATEDIFF('year', ...) would count year boundaries, not birthdays.
-- - Stale_Member: more than 90 days since the last flight (A9). NULL when the date is missing.
-- - sql/40 derives both again at the feed's business date, by the same rules. The case tables in
--   tests/cases/ (age.csv, stale.csv) run against both files, which keeps them in step.

DELETE FROM staging.member
WHERE run_id = (SELECT run_id FROM control.run_context);

INSERT INTO staging.member (
    member_key, key_scope, member_id, member_name, enrollment_date, last_flight_date, tier_code,
    agent_name, state, country_code, post_code, dob, active_member, member_type, age,
    stale_member, as_of_date, delivery_id, source_id, source_file, file_row_number, extracted_at,
    business_date, record_hash, load_ts, run_id
)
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
    c.country,
    c.post_code,
    c.dob,
    c.active_member,
    c.member_type,
    YEAR(ctx.as_of_date) - YEAR(c.dob)
        - CASE
            WHEN MONTH(ctx.as_of_date) * 100 + DAY(ctx.as_of_date)
                < MONTH(c.dob) * 100 + DAY(c.dob) THEN 1
            ELSE 0
        END AS age,
    ctx.as_of_date - c.last_flight_date > 90 AS stale_member,
    ctx.as_of_date,
    c.delivery_id,
    c.source_id,
    c.source_file,
    c.file_row_number,
    c.extracted_at,
    c.business_date,
    c.record_hash,
    c.load_ts,
    c.run_id
FROM control.run_context AS ctx
INNER JOIN staging.member_candidate AS c ON c.run_id = ctx.run_id;
