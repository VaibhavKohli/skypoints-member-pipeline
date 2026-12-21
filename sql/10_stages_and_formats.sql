-- Purpose:     the stage, the file format and the two functions that sql/11 loads with
-- Deliverable: D7
-- Engines:     Snowflake
-- Runs in:     setup, once
-- Inputs:      the schemas of sql/01_setup.sql
-- Outputs:     landing.inbox, landing.raw_line, landing.sha256_hex, landing.to_json
-- Ran on a Snowflake trial account, 2026-12-21: twice.
-- VERIFY: no file has been loaded with these objects yet. See the note on each one.

USE DATABASE skypoints;

-- One column per line, exactly as received: no delimiter, no quoting, no escapes, no NULLs.
-- - The default record delimiter also takes CRLF as a line end (V-02): after loading USA.csv,
--   SELECT COUNT(*) FROM landing.member_record WHERE CONTAINS(raw_record, CHR(13)) gives 0.
-- - ESCAPE_UNENCLOSED_FIELD = NONE, because the default, a backslash, would change the text.
-- - Bytes that aren't UTF-8 fail the load, as they do locally.
CREATE OR REPLACE FILE FORMAT landing.raw_line
    TYPE = CSV
    FIELD_DELIMITER = NONE
    ESCAPE_UNENCLOSED_FIELD = NONE
    FIELD_OPTIONALLY_ENCLOSED_BY = NONE
    NULL_IF = ()
    EMPTY_FIELD_AS_NULL = FALSE
    SKIP_BLANK_LINES = FALSE
    REPLACE_INVALID_CHARACTERS = FALSE
    COMMENT = 'A text file as whole lines';

-- An internal stage, for a trial account. In production it is an external stage on ADLS Gen2:
--     CREATE STAGE IF NOT EXISTS landing.inbox
--         URL = 'azure://<account>.blob.core.windows.net/<container>/'
--         STORAGE_INTEGRATION = <integration>
--         FILE_FORMAT = landing.raw_line;
-- Never OR REPLACE it: a pipe that reads the stage would stop (V-12).
CREATE STAGE IF NOT EXISTS landing.inbox
    FILE_FORMAT = landing.raw_line
    DIRECTORY = (ENABLE = TRUE)
    COMMENT = 'Delivered files, in members/ and redemptions/. An .xlsx arrives converted';

-- A COPY transformation accepts a list of functions, and SHA2 and TRY_PARSE_JSON aren't in it, but
-- it accepts SQL functions. VERIFY: that holds for functions that wrap those two (V-14). If not,
-- load the lines without record_hash and raw_json, and fill both from the loaded text.
CREATE OR REPLACE FUNCTION landing.sha256_hex(raw_text VARCHAR)
    RETURNS VARCHAR
    COMMENT = 'The record_hash audit column: SHA-256 of the raw record in UTF-8, in hex'
    AS 'SHA2(raw_text, 256)';

-- Invalid JSON gives NULL (DQ-18), and so does a repeated key. sql/21 lists what PARSE_JSON accepts
-- and the local reader doesn't.
CREATE OR REPLACE FUNCTION landing.to_json(raw_text VARCHAR)
    RETURNS VARIANT
    COMMENT = 'A redemption document as VARIANT, or NULL if the text is not valid JSON'
    AS 'TRY_PARSE_JSON(raw_text)';
