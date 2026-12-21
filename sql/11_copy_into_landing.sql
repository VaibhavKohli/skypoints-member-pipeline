-- Purpose:     load one delivered file into landing, raw, with its file metadata (docs/design.md
--              sections 6 and 22)
-- Deliverable: D7
-- Engines:     Snowflake
-- Runs in:     transaction 1, once per file, after control.run_context and control.run_log
-- Inputs:      the file in @landing.inbox, and the session variables below
-- Outputs:     control.run_file, landing.member_record or landing.redemption_record
--
-- The orchestrator reads the control file and sets the variables. For the first demo delivery's
-- USA.csv, uploaded with PUT to @landing.inbox/members/:
--     SET source_id = 'USA';
--     SET source_file = 'data/samples/USA.csv';      -- the delivered path: the audit value
--     SET staged_file = 'USA.csv';                   -- its name in the stage
--     SET file_sha256 = 'f0f2817de311c0ce352182814938b20484713c7d5a4287b9a11b875db3300f05';
--     SET size_bytes = 129;
--     SET extracted_at = '2022-09-13 18:00:00';      -- UTC
--     SET control_rows = 3;
-- source_file is never METADATA$FILENAME, which names the staged file. AUS.xlsx is staged as a
-- converted copy, one JSON array per row. The staged name goes to control.run_file.staged_path.
--
-- A second run loads nothing: COPY INTO skips a file it has loaded before.
-- VERIFY: not run on Snowflake yet.
-- - Session variables work in the COPY transformation and in FILES. If not, the orchestrator writes
--   the values into the statement.
-- - METADATA$FILE_ROW_NUMBER is the line number, with the header as 1 (V-03).
-- - This file loads JSON as one document per line. A file that is one array (A14) needs a JSON file
--   format with STRIP_OUTER_ARRAY = TRUE.

USE DATABASE skypoints;

SET run_id = (SELECT run_id FROM control.run_context);
SET delivery_id = (SELECT delivery_id FROM control.run_context);
SET business_date = (SELECT CAST(as_of_date AS VARCHAR) FROM control.run_context);
SET run_ts = (SELECT CAST(run_ts AS VARCHAR) FROM control.run_context);

-- A member file.
COPY INTO landing.member_record (
    run_id, delivery_id, source_id, source_file, file_sha256, file_row_number, raw_record,
    extracted_at, business_date, load_ts, record_hash
)
FROM (
    SELECT
        $run_id,
        $delivery_id,
        $source_id,
        $source_file,
        $file_sha256,
        METADATA$FILE_ROW_NUMBER,
        $1,
        TO_TIMESTAMP_NTZ($extracted_at),
        TO_DATE($business_date),
        TO_TIMESTAMP_NTZ($run_ts),
        landing.sha256_hex($1)
    FROM @landing.inbox/members/
)
FILES = ($staged_file)
FILE_FORMAT = (FORMAT_NAME = 'landing.raw_line')
ON_ERROR = ABORT_STATEMENT;

-- A redemption file. Run this statement in place of the one above.
COPY INTO landing.redemption_record (
    run_id, delivery_id, source_id, source_file, file_sha256, file_row_number, raw_record,
    extracted_at, business_date, load_ts, record_hash, raw_json
)
FROM (
    SELECT
        $run_id,
        $delivery_id,
        $source_id,
        $source_file,
        $file_sha256,
        METADATA$FILE_ROW_NUMBER,
        $1,
        TO_TIMESTAMP_NTZ($extracted_at),
        TO_DATE($business_date),
        TO_TIMESTAMP_NTZ($run_ts),
        landing.sha256_hex($1),
        landing.to_json($1)
    FROM @landing.inbox/redemptions/
)
FILES = ($staged_file)
FILE_FORMAT = (FORMAT_NAME = 'landing.raw_line')
ON_ERROR = ABORT_STATEMENT;

-- The file registry. data_records leaves out the header: the H record of a flat file, or the first
-- line of a CSV or a converted workbook. A redemption file has none.
DELETE FROM control.run_file
WHERE run_id = $run_id
    AND path = $source_file;

INSERT INTO control.run_file (
    run_id, path, staged_path, source_id, size_bytes, sha256, extracted_at, control_rows,
    data_records, status
)
SELECT
    $run_id,
    $source_file,
    MAX(METADATA$FILENAME),
    $source_id,
    $size_bytes,
    $file_sha256,
    TO_TIMESTAMP_NTZ($extracted_at),
    $control_rows,
    COUNT_IF(
        STARTSWITH(METADATA$FILENAME, 'redemptions/')
        OR (STARTSWITH($1, '|') AND NOT STARTSWITH($1, '|H|'))
        OR (NOT STARTSWITH($1, '|') AND METADATA$FILE_ROW_NUMBER > 1)
    ),
    'LOADED'
FROM @landing.inbox (FILE_FORMAT => 'landing.raw_line')
WHERE METADATA$FILENAME IN ('members/' || $staged_file, 'redemptions/' || $staged_file);
