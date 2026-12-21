-- Purpose:     every table of the pipeline, except the country tables (sql/50 and sql/51)
-- Deliverable: D1
-- Engines:     Snowflake; DuckDB through the translator (src/skypoints/db.py)
-- Runs in:     prepare (DDL, so never inside a run's transactions)
-- Inputs:      the schemas of sql/01_setup.sql
-- Outputs:     control.*, landing.*, staging.*, core.*, dq.* and ref.* tables
--
-- - CREATE OR ALTER TABLE keeps the data on a re-run, but it drops a column that is removed here.
-- - Primary keys document each table's grain. Snowflake doesn't enforce them, and DuckDB doesn't
--   get them, so DQ rules and tests check uniqueness instead. NOT NULL is enforced by both.
-- - Timestamps are TIMESTAMP_NTZ in UTC (docs/design.md section 20).
-- Ran on a Snowflake trial account, 2026-12-21: twice, and the second run duplicated nothing.
-- VERIFY: run it again once the tables hold data. Every row must still be there.

-- ---------------------------------------------------------------------------------------------
-- Control: the current run's parameters, and the run log (docs/design.md section 13)
-- ---------------------------------------------------------------------------------------------

CREATE OR ALTER TABLE control.run_context (
    run_id VARCHAR(20) NOT NULL,
    feed VARCHAR(20) NOT NULL,
    delivery_id VARCHAR(255) NOT NULL,
    as_of_date DATE NOT NULL,
    run_ts TIMESTAMP_NTZ NOT NULL
)
COMMENT = 'One row: the parameters of the current run, read by the shared SQL';

CREATE OR ALTER TABLE control.run_log (
    run_id VARCHAR(20) NOT NULL,
    feed VARCHAR(20) NOT NULL,
    delivery_id VARCHAR(255) NOT NULL,
    control_file VARCHAR NOT NULL,
    business_date DATE NOT NULL,
    run_ts TIMESTAMP_NTZ NOT NULL,
    status VARCHAR(10) NOT NULL,
    date_advanced BOOLEAN NOT NULL,
    feed_business_date DATE,
    CONSTRAINT pk_run_log PRIMARY KEY (run_id)
)
COMMENT = 'One row per run. status is REJECTED until the run commits, then SUCCEEDED';

CREATE OR ALTER TABLE control.run_file (
    run_id VARCHAR(20) NOT NULL,
    path VARCHAR NOT NULL,
    staged_path VARCHAR,
    source_id VARCHAR(20) NOT NULL,
    size_bytes BIGINT NOT NULL,
    sha256 VARCHAR(64) NOT NULL,
    extracted_at TIMESTAMP_NTZ NOT NULL,
    control_rows BIGINT NOT NULL,
    data_records BIGINT NOT NULL,
    status VARCHAR(25) NOT NULL,
    reason_code VARCHAR(50),
    CONSTRAINT pk_run_file PRIMARY KEY (run_id, path)
)
COMMENT = 'One row per file per run: LOADED, SKIPPED_ALREADY_LOADED or REJECTED';

CREATE OR ALTER TABLE control.run_layer_count (
    run_id VARCHAR(20) NOT NULL,
    table_name VARCHAR(255) NOT NULL,
    rows_inserted BIGINT NOT NULL,
    rows_updated BIGINT NOT NULL,
    rows_deleted BIGINT NOT NULL,
    CONSTRAINT pk_run_layer_count PRIMARY KEY (run_id, table_name)
)
COMMENT = 'One row per data table per run, zeros included';

CREATE OR ALTER TABLE control.feed_state (
    feed VARCHAR(20) NOT NULL,
    business_date DATE NOT NULL,
    CONSTRAINT pk_feed_state PRIMARY KEY (feed)
)
COMMENT = 'One row per feed: the latest business date among its succeeded runs (ADR-0004)';

-- ---------------------------------------------------------------------------------------------
-- Landing: every physical record as received, headers included. Never updated or deleted
-- ---------------------------------------------------------------------------------------------

CREATE OR ALTER TABLE landing.member_record (
    run_id VARCHAR(20) NOT NULL,
    delivery_id VARCHAR(255) NOT NULL,
    source_id VARCHAR(20) NOT NULL,
    source_file VARCHAR NOT NULL,
    file_sha256 VARCHAR(64) NOT NULL,
    file_row_number BIGINT NOT NULL,
    raw_record VARCHAR NOT NULL,
    extracted_at TIMESTAMP_NTZ NOT NULL,
    business_date DATE NOT NULL,
    load_ts TIMESTAMP_NTZ NOT NULL,
    record_hash VARCHAR(64) NOT NULL,
    CONSTRAINT pk_member_record PRIMARY KEY (source_file, file_sha256, file_row_number)
)
COMMENT = 'Raw member records: a line, or an xlsx row as a JSON array of its cell texts';

CREATE OR ALTER TABLE landing.redemption_record (
    run_id VARCHAR(20) NOT NULL,
    delivery_id VARCHAR(255) NOT NULL,
    source_id VARCHAR(20) NOT NULL,
    source_file VARCHAR NOT NULL,
    file_sha256 VARCHAR(64) NOT NULL,
    file_row_number BIGINT NOT NULL,
    raw_record VARCHAR NOT NULL,
    extracted_at TIMESTAMP_NTZ NOT NULL,
    business_date DATE NOT NULL,
    load_ts TIMESTAMP_NTZ NOT NULL,
    record_hash VARCHAR(64) NOT NULL,
    raw_json VARIANT,
    CONSTRAINT pk_redemption_record PRIMARY KEY (source_file, file_sha256, file_row_number)
)
COMMENT = 'Raw redemption documents. raw_json is NULL if the text is not valid JSON (DQ-18)';

-- ---------------------------------------------------------------------------------------------
-- Candidates: a run's data records, typed next to their raw text (docs/design.md section 7).
-- The typed text has no length here, so that DQ-15 can find a value that is too long
-- ---------------------------------------------------------------------------------------------

CREATE OR ALTER TABLE staging.member_candidate (
    run_id VARCHAR(20) NOT NULL,
    delivery_id VARCHAR(255) NOT NULL,
    source_id VARCHAR(20) NOT NULL,
    source_file VARCHAR NOT NULL,
    file_sha256 VARCHAR(64) NOT NULL,
    file_row_number BIGINT NOT NULL,
    raw_record VARCHAR NOT NULL,
    extracted_at TIMESTAMP_NTZ NOT NULL,
    business_date DATE NOT NULL,
    load_ts TIMESTAMP_NTZ NOT NULL,
    record_hash VARCHAR(64) NOT NULL,
    key_scope VARCHAR(20) NOT NULL,
    member_key VARCHAR,
    member_id_raw VARCHAR,
    member_id VARCHAR,
    member_name_raw VARCHAR,
    member_name VARCHAR,
    enrollment_date_raw VARCHAR,
    enrollment_date DATE,
    last_flight_date_raw VARCHAR,
    last_flight_date DATE,
    tier_code_raw VARCHAR,
    tier_code VARCHAR,
    agent_name_raw VARCHAR,
    agent_name VARCHAR,
    state_raw VARCHAR,
    state VARCHAR,
    country_raw VARCHAR,
    country VARCHAR,
    post_code_raw VARCHAR,
    post_code VARCHAR,
    dob_raw VARCHAR,
    dob DATE,
    active_member_raw VARCHAR,
    active_member VARCHAR,
    member_type_raw VARCHAR,
    member_type VARCHAR,
    CONSTRAINT pk_member_candidate PRIMARY KEY (run_id, source_file, file_row_number)
)
COMMENT = 'One row per data record per run. For a per-country file, country_raw is from its config';

CREATE OR ALTER TABLE staging.redemption_candidate (
    run_id VARCHAR(20) NOT NULL,
    delivery_id VARCHAR(255) NOT NULL,
    source_id VARCHAR(20) NOT NULL,
    source_file VARCHAR NOT NULL,
    file_sha256 VARCHAR(64) NOT NULL,
    file_row_number BIGINT NOT NULL,
    array_index BIGINT,
    raw_record VARCHAR NOT NULL,
    extracted_at TIMESTAMP_NTZ NOT NULL,
    business_date DATE NOT NULL,
    load_ts TIMESTAMP_NTZ NOT NULL,
    record_hash VARCHAR(64) NOT NULL,
    member_id VARCHAR,
    feed_date DATE,
    txn_id VARCHAR,
    txn_date DATE,
    partner VARCHAR,
    miles_redeemed BIGINT,
    status VARCHAR
)
COMMENT = 'One row per redemption per run. A document that is invalid (DQ-18), or has no redemptions, is one row with a NULL array_index, so every document is accounted for';

-- ---------------------------------------------------------------------------------------------
-- Staging: every accepted member record, with Age and Stale_Member at its delivery's business
-- date (D2). It is the typed history that core.member_current is built from
-- ---------------------------------------------------------------------------------------------

CREATE OR ALTER TABLE staging.member (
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
    delivery_id VARCHAR(255) NOT NULL,
    source_id VARCHAR(20) NOT NULL,
    source_file VARCHAR NOT NULL,
    file_row_number BIGINT NOT NULL,
    extracted_at TIMESTAMP_NTZ NOT NULL,
    business_date DATE NOT NULL,
    record_hash VARCHAR(64) NOT NULL,
    load_ts TIMESTAMP_NTZ NOT NULL,
    run_id VARCHAR(20) NOT NULL,
    CONSTRAINT pk_member PRIMARY KEY (source_file, file_row_number)
)
COMMENT = 'One row per accepted member record. A path loads once, so its rows are unique';

-- ---------------------------------------------------------------------------------------------
-- Conformed: one current row per member, the single source of truth (docs/design.md section 3).
-- At scale, cluster it by country_code, so that each country refresh prunes (section 16)
-- ---------------------------------------------------------------------------------------------

CREATE OR ALTER TABLE core.member_current (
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
    CONSTRAINT pk_member_current PRIMARY KEY (member_key)
)
COMMENT = 'The latest record per member (ADR-0001). load_ts and run_id: the run that last wrote the row';

-- ---------------------------------------------------------------------------------------------
-- Redemptions: one current row per transaction. At scale, cluster it by txn_date
-- ---------------------------------------------------------------------------------------------

CREATE OR ALTER TABLE core.redemption (
    txn_id VARCHAR NOT NULL,
    member_id VARCHAR NOT NULL,
    feed_date DATE NOT NULL,
    txn_date DATE NOT NULL,
    partner VARCHAR,
    miles_redeemed BIGINT NOT NULL,
    status VARCHAR,
    source_id VARCHAR(20) NOT NULL,
    source_file VARCHAR NOT NULL,
    file_row_number BIGINT NOT NULL,
    array_index BIGINT NOT NULL,
    extracted_at TIMESTAMP_NTZ NOT NULL,
    record_hash VARCHAR(64) NOT NULL,
    load_ts TIMESTAMP_NTZ NOT NULL,
    run_id VARCHAR(20) NOT NULL,
    CONSTRAINT pk_redemption PRIMARY KEY (txn_id)
)
COMMENT = 'The latest version of each transaction, by feed date. The brief gives its text no lengths';

-- ---------------------------------------------------------------------------------------------
-- DQ: every rule's results (docs/dq_rules.md). Raw values can be personal data, so access to this
-- schema is restricted (docs/design.md section 21)
-- ---------------------------------------------------------------------------------------------

CREATE OR ALTER TABLE dq.dq_result (
    run_id VARCHAR(20) NOT NULL,
    feed VARCHAR(20) NOT NULL,
    rule_id VARCHAR(5) NOT NULL,
    reason_code VARCHAR(50) NOT NULL,
    action VARCHAR(11) NOT NULL,
    source_id VARCHAR(20),
    source_file VARCHAR,
    file_row_number BIGINT,
    array_index BIGINT,
    record_key VARCHAR,
    field VARCHAR,
    raw_value VARCHAR
)
COMMENT = 'One row per rule result. file_row_number is NULL for a result about a whole file or run';

CREATE OR ALTER TABLE dq.quarantine (
    run_id VARCHAR(20) NOT NULL,
    feed VARCHAR(20) NOT NULL,
    rule_id VARCHAR(5) NOT NULL,
    reason_code VARCHAR(50) NOT NULL,
    action VARCHAR(11) NOT NULL,
    source_id VARCHAR(20) NOT NULL,
    source_file VARCHAR NOT NULL,
    file_row_number BIGINT NOT NULL,
    array_index BIGINT,
    record_key VARCHAR,
    field VARCHAR,
    raw_value VARCHAR,
    raw_record VARCHAR NOT NULL,
    load_ts TIMESTAMP_NTZ NOT NULL,
    record_hash VARCHAR(64) NOT NULL
)
COMMENT = 'Withheld records: one row per result with action quarantine, with the record itself';

CREATE OR ALTER TABLE dq.dq_summary (
    run_id VARCHAR(20) NOT NULL,
    feed VARCHAR(20) NOT NULL,
    rule_id VARCHAR(5) NOT NULL,
    rule_name VARCHAR(100) NOT NULL,
    action VARCHAR(11) NOT NULL,
    result_count BIGINT NOT NULL,
    CONSTRAINT pk_dq_summary PRIMARY KEY (run_id, rule_id)
)
COMMENT = 'One row per built rule per run, zero counts included. Counts only, no member values';

-- ---------------------------------------------------------------------------------------------
-- Reference data, loaded from seeds/ in every prepare step (sql/03)
-- ---------------------------------------------------------------------------------------------

CREATE OR ALTER TABLE ref.country (
    iso3 VARCHAR(3) NOT NULL,
    country_name VARCHAR(100) NOT NULL,
    table_name VARCHAR(100) NOT NULL,
    CONSTRAINT pk_country PRIMARY KEY (iso3)
)
COMMENT = 'One row per country that has members: its ISO 3166-1 alpha-3 code and its target table';

CREATE OR ALTER TABLE ref.country_alias (
    alias VARCHAR(5) NOT NULL,
    iso3 VARCHAR(3) NOT NULL,
    CONSTRAINT pk_country_alias PRIMARY KEY (alias)
)
COMMENT = 'Other codes that sources send, and the country each one means (DQ-12)';

CREATE OR ALTER TABLE ref.allowed_value (
    field VARCHAR(50) NOT NULL,
    allowed_value VARCHAR(50) NOT NULL,
    CONSTRAINT pk_allowed_value PRIMARY KEY (field, allowed_value)
)
COMMENT = 'The known values of each coded field (DQ-14)';
