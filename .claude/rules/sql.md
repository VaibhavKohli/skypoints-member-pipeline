---
paths: ["sql/**/*.sql"]
---
# Snowflake SQL standards

These files are a deliverable. The owner runs them on a Snowflake trial account.

## Files
- Valid Snowflake syntax only; no syntax from other engines.
- One purpose per file, numbered in run order: `sql/01_setup.sql`, `sql/02_landing.sql`, ...
- Each file starts with a header comment: purpose, deliverable number, inputs, outputs.
- Set context explicitly (`USE DATABASE`, `USE SCHEMA`) or fully qualify object names.

## Idempotency
- Re-running any file is safe and never duplicates data.
- Tables that hold data: `CREATE OR ALTER TABLE`. It drops columns that are missing from the
  new definition, data included, so remove a column only on purpose. Rename a column only with
  `ALTER TABLE ... RENAME COLUMN`: renaming it in the definition drops the old column and its data.
  Never `OR REPLACE` a table that holds data.
- `CREATE OR REPLACE` for objects you can rebuild: views, file formats, procedures.
- `CREATE OR REPLACE TASK` leaves the task suspended, so follow it with `ALTER TASK ... RESUME`.
- Never `OR REPLACE` a stream, a pipe, or a stage that a pipe reads from. It resets the stream's
  offset or drops the pipe's load history. Use `CREATE ... IF NOT EXISTS` for these.
- Changing a stage that a pipe reads from stops the pipe until it is recreated. Confirmed:
  altering the stage's URL gives `STOPPED_STAGE_ALTERED`. VERIFY on the trial account that
  replacing the stage gives `STOPPED_STAGE_DROPPED`.
- Loads use `COPY INTO` (its load metadata skips files already loaded), `MERGE` or
  `INSERT OVERWRITE`. Never a plain append `INSERT` that duplicates rows on a re-run.

## Modelling
- Landing columns are `VARCHAR` (JSON is `VARIANT`); typing happens in staging.
- Cast with `TRY_TO_DATE` / `TRY_TO_NUMBER` and an explicit format. A NULL result from a
  non-empty input is a DQ failure that gets its rule's action; it is never accepted silently.
- Audit columns on every landing, staging and target table: source file (`METADATA$FILENAME`),
  file row number (`METADATA$FILE_ROW_NUMBER`), load timestamp, record hash.
  The exact names are fixed in `docs/design.md`.
- Upper-case keywords, snake_case unquoted identifiers, explicit column lists, no `SELECT *`.
- No `CURRENT_DATE()` in transformation logic. Use a session variable such as `$as_of_date`,
  and store the value used next to `Age` and `Stale_Member`.

## Latest record wins
- No latest-record-wins code until the member-identity ADR is accepted.
- Pattern: `MERGE INTO <target> USING (SELECT ... QUALIFY ROW_NUMBER() OVER
  (PARTITION BY <business key> ORDER BY <key> DESC NULLS LAST, ...) = 1) AS src ON ...`
- Write the null ordering on every key. Snowflake puts NULLs first on `DESC` by default and
  DuckDB puts them last, so implicit ordering differs between the two engines.
- The business key and ordering keys come from the ADR. The last tie-breaker must be
  unique, so the result is deterministic.
- Cite DQ rule IDs (`-- DQ-nn`) where a rule is implemented, so SQL and Python stay traceable.

## Verify
- Mark anything not yet run on a real account with `-- VERIFY: <what to check and how>`.
- List open VERIFY items in the README until they are cleared.
