-- Purpose:     load one delivered file into landing, raw, with its file metadata (docs/design.md
--              sections 6 and 22)
-- Deliverable: D7
-- Engines:     Snowflake
-- Runs in:     transaction 1, once per file, after control.run_context and control.run_log
-- Inputs:      the file in @landing.inbox/<feed>/, and the session variables below
-- Outputs:     landing.member_record or landing.redemption_record, and control.run_file
--
-- The orchestrator reads the control file, makes the checks that can stop a run (docs/dq_rules.md),
-- and sets the variables. For the first demo delivery's USA.csv:
--     PUT file://data/samples/USA.csv @landing.inbox/members/ AUTO_COMPRESS = FALSE;
--     SET source_id = 'USA';
--     SET file_format = 'csv';                       -- from config/sources.toml
--     SET source_file = 'data/samples/USA.csv';      -- the delivered path: the audit value
--     SET staged_file = 'USA.csv';                   -- its name in the stage
--     SET file_sha256 = 'f0f2817de311c0ce352182814938b20484713c7d5a4287b9a11b875db3300f05';
--     SET size_bytes = 129;
--     SET extracted_at = '2022-09-13 18:00:00';      -- UTC
--     SET control_rows = 3;
--
-- - source_file is never METADATA$FILENAME, which names the staged file. AUS.xlsx is staged as a
--   converted copy, one JSON array per row. The staged path goes to control.run_file.staged_path.
-- - Names are fully qualified, with no USE: it could commit the open transaction.
-- - A file whose records are in landing is never copied again, whatever its name in the stage. If a
--   succeeded run loaded it, it is SKIPPED_ALREADY_LOADED, and sql/21 types nothing.
--
-- VERIFY: not run on Snowflake yet.
-- - Session variables work inside the block, in the COPY transformation and in FILES. If not, the
--   orchestrator writes the values into the statement.
-- - METADATA$FILE_ROW_NUMBER is the line number, with the header as 1 (V-03).
-- - A blank line loads as an empty record. If it fails the load instead, the orchestrator has to
--   report it.
-- - This file loads JSON as one document per line. A file that is one array (A14) isn't supported on
--   Snowflake yet.

SET run_id = (SELECT run_id FROM skypoints.control.run_context);
SET feed = (SELECT feed FROM skypoints.control.run_context);
SET delivery_id = (SELECT delivery_id FROM skypoints.control.run_context);
SET business_date = (SELECT CAST(as_of_date AS VARCHAR) FROM skypoints.control.run_context);
SET run_ts = (
    SELECT TO_VARCHAR(run_ts, 'YYYY-MM-DD HH24:MI:SS.FF6') FROM skypoints.control.run_context
);

EXECUTE IMMEDIATE $$
DECLARE
    landed_records INTEGER;
BEGIN
    SELECT COUNT(*) INTO :landed_records
    FROM (
        SELECT source_file, file_sha256 FROM skypoints.landing.member_record
        UNION ALL
        SELECT source_file, file_sha256 FROM skypoints.landing.redemption_record
    )
    WHERE source_file = $source_file
        AND file_sha256 = $file_sha256;

    IF (landed_records = 0 AND $feed = 'members') THEN
        COPY INTO skypoints.landing.member_record (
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
                skypoints.landing.sha256_hex($1)
            FROM @skypoints.landing.inbox/members/
        )
        FILES = ($staged_file)
        FILE_FORMAT = (FORMAT_NAME = 'skypoints.landing.raw_line')
        ON_ERROR = ABORT_STATEMENT;
    ELSEIF (landed_records = 0) THEN
        COPY INTO skypoints.landing.redemption_record (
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
                skypoints.landing.sha256_hex($1),
                skypoints.landing.to_json($1)
            FROM @skypoints.landing.inbox/redemptions/
        )
        FILES = ($staged_file)
        FILE_FORMAT = (FORMAT_NAME = 'skypoints.landing.raw_line')
        ON_ERROR = ABORT_STATEMENT;
    END IF;
END;
$$;

-- The file registry. data_records leaves out the header: the H records of a flat file, or the first
-- line of a CSV or a converted workbook. A redemption file has none.
DELETE FROM skypoints.control.run_file
WHERE run_id = $run_id
    AND path = $source_file;

INSERT INTO skypoints.control.run_file (
    run_id, path, staged_path, source_id, size_bytes, sha256, extracted_at, control_rows,
    data_records, status
)
SELECT
    $run_id,
    $source_file,
    $feed || '/' || $staged_file,
    $source_id,
    $size_bytes,
    $file_sha256,
    TO_TIMESTAMP_NTZ($extracted_at),
    $control_rows,
    COUNT_IF(
        CASE $file_format
            WHEN 'json' THEN TRUE
            WHEN 'flat' THEN NOT STARTSWITH(landed.raw_record, '|H|')
            ELSE landed.file_row_number > 1
        END
    ),
    IFF(
        (
            SELECT COUNT(*)
            FROM skypoints.control.run_file AS f
            INNER JOIN skypoints.control.run_log AS r ON r.run_id = f.run_id
            WHERE f.path = $source_file
                AND f.sha256 = $file_sha256
                AND f.status = 'LOADED'
                AND r.status = 'SUCCEEDED'
        ) > 0,
        'SKIPPED_ALREADY_LOADED',
        'LOADED'
    )
FROM (
    SELECT file_row_number, raw_record
    FROM skypoints.landing.member_record
    WHERE source_file = $source_file AND file_sha256 = $file_sha256
    UNION ALL
    SELECT file_row_number, raw_record
    FROM skypoints.landing.redemption_record
    WHERE source_file = $source_file AND file_sha256 = $file_sha256
) AS landed;
