-- Purpose:     one country's member table, with the columns of core.member_current
-- Deliverable: D1
-- Engines:     template; rendered per row of ref.country into sql/51 (Snowflake), and for DuckDB
--              through the translator (src/skypoints/render.py)
-- Runs in:     prepare (DDL, so never inside a run's transactions)
-- Inputs:      ref.country
-- Outputs:     core.table_<country>
-- Rendered as sql/51, it ran on a Snowflake trial account, 2026-12-21: twice, and the second run
-- duplicated nothing.
-- VERIFY: run sql/51 again once the tables hold members. Every row must still be there.

CREATE OR ALTER TABLE core.{{table_name}} (
    member_key VARCHAR(39) NOT NULL,
    key_scope VARCHAR(20) NOT NULL,
    member_id VARCHAR(18) NOT NULL,
    member_name VARCHAR(255) NOT NULL,
    enrollment_date DATE NOT NULL,
    last_flight_date DATE,
    tier_code VARCHAR(5),
    agent_name VARCHAR(255),
    state VARCHAR(5),
    country_code VARCHAR(5) NOT NULL,
    post_code VARCHAR(10),
    dob DATE,
    active_member VARCHAR(1),
    member_type VARCHAR(1),
    age INTEGER,
    stale_member BOOLEAN,
    as_of_date DATE NOT NULL,
    source_id VARCHAR(20) NOT NULL,
    source_file VARCHAR NOT NULL,
    file_row_number BIGINT NOT NULL,
    extracted_at TIMESTAMP_NTZ NOT NULL,
    record_hash VARCHAR(64) NOT NULL,
    load_ts TIMESTAMP_NTZ NOT NULL,
    run_id VARCHAR(20) NOT NULL,
    CONSTRAINT pk_{{table_name}} PRIMARY KEY (member_key)
)
COMMENT = 'Current members of {{country_name}} ({{iso3}}), copied from core.member_current';
