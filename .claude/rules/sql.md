---
paths: ["sql/**/*.sql"]
---
# SQL standards (Snowflake, and DuckDB for shared files)

These files are a deliverable. The owner runs them on a Snowflake trial account. Shared files
also run on DuckDB, locally and in CI (ADR-0003).

## Files
- Every file is valid Snowflake SQL. Its header says which engines run it
  (`Engines: Snowflake`, or `Engines: Snowflake, DuckDB` for a shared file) and which step it
  runs in (`Runs in: setup`, `prepare`, `transaction 1`, `transaction 2`, `check` or `manual`).
- A shared file runs unchanged on DuckDB, so it uses only syntax both engines accept, with the
  same results. Not allowed in shared files:
  - constructs only one engine has: `IFF`, `DATEADD`, `DATEDIFF`, `FLATTEN`, `TRY_TO_*`,
    `LISTAGG`, `SHA2`, session variables (`$name`), `USE`, `CURRENT_DATE`,
    `CURRENT_TIMESTAMP`, `SYSDATE`;
  - functions both engines run but answer differently: `CONCAT` (DuckDB skips NULL inputs,
    Snowflake returns NULL; use `||`), `GREATEST` and `LEAST` (DuckDB ignores NULLs, Snowflake
    returns NULL; use `CASE`), `DATE_TRUNC` (DuckDB 2.0 returns a TIMESTAMP for a DATE; use
    `YEAR` and `MONTH`, or cast to DATE).

  Authors follow both lists, and the section reviewer checks them. The lint test for them (T-033)
  is designed, not built (backlog C14, EXTRA). Parsing (dates, JSON) and hashing are
  engine-specific: they live in Snowflake-only files and, locally, in Python.
- One purpose per file, numbered in run order: `sql/01_setup.sql`, `sql/02_tables.sql`, ...
- Each file starts with a header comment: purpose, deliverable number, engines, the step it
  runs in, inputs, outputs.
- Snowflake-only files set context explicitly (`USE DATABASE`, `USE SCHEMA`) or fully qualify
  object names. Shared files use schema-qualified names (`core.member_current`); the runner sets
  the database.
- Templates (`*.template.sql`) hold `{{name}}` placeholders, filled per country from
  `ref.country`; their rendered SQL meets every rule here. Generated files say so in their
  header and are never edited by hand: change the source and re-render (T-063, T-079).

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
- Loads use `COPY INTO` (its load metadata skips files already loaded), `MERGE`, or `DELETE`
  and `INSERT` in one transaction (shared files can't use `INSERT OVERWRITE`, which DuckDB
  lacks). Never a plain append `INSERT` that duplicates rows on a re-run; per-run tables (the
  run log, DQ results) are keyed by run ID.

## Transactions
- On Snowflake, any DDL (`CREATE`, `ALTER`, `DROP`, a `CREATE ... AS SELECT`, a temporary
  table) commits the open transaction implicitly. The statements after it then autocommit one
  by one, so a rollback would undo nothing. DuckDB allows DDL in a transaction, so local tests
  can't catch this.
- So all DDL runs in the prepare step, before the run's transactions. A file whose header says
  `Runs in: transaction 1` or `Runs in: transaction 2` holds DML and queries only. Its work
  tables are CTEs or run-keyed tables. The section reviewer checks this: the lint test for it
  (T-034) is designed, not built (backlog C14, EXTRA).
- Never `TRUNCATE`; use `DELETE`. Snowflake treats `TRUNCATE` as DML, so it isn't a
  transaction risk, but on a landing table it also deletes the load metadata, so COPY INTO
  would load the same files again. The section reviewer checks every file for it.
- In a task, transaction 2 is an explicit `BEGIN TRANSACTION ... COMMIT`, because tasks run with
  AUTOCOMMIT on.

## Modelling
- Landing columns are `VARCHAR` (JSON is `VARIANT`); typing happens in the candidate step.
- In Snowflake typing files, cast with `TRY_TO_DATE` / `TRY_TO_NUMBER` and an explicit format:
  member typing through the functions in `sql/15_parse_functions.sql`, and redemption typing
  inline. A NULL result from a non-empty input is a DQ failure that gets its rule's action; it
  is never accepted silently.
- Audit columns on every landing, staging and target table: source file (the delivered path from
  the control file, never `METADATA$FILENAME`, which goes to `control.run_file.staged_path`),
  file row number (`METADATA$FILE_ROW_NUMBER`), load timestamp, record hash.
  The exact names are fixed in `docs/design.md` §14.
- Upper-case keywords, snake_case unquoted identifiers, explicit column lists, no `SELECT *`.
- No `CURRENT_DATE()` in transformation logic. Read `as_of_date` and the run timestamp from
  `control.run_context` (one row per run), and store the `as_of_date` used next to `Age` and
  `Stale_Member`. On Snowflake the run timestamp comes from `SYSDATE()` (UTC), read once per
  run, never `CURRENT_TIMESTAMP()`.

## Latest record wins
- Latest record wins follows ADR-0001: partition by `member_key`; order by
  `extracted_at DESC, last_flight_date DESC NULLS LAST, source_file DESC, file_row_number DESC`.
  Load order never decides.
- Pattern: `MERGE INTO <target> USING (SELECT ... QUALIFY ROW_NUMBER() OVER
  (PARTITION BY <business key> ORDER BY <key> DESC NULLS LAST, ...) = 1) AS src ON ...`
- Write the null ordering on every key. Snowflake puts NULLs first on `DESC` by default and
  DuckDB puts them last, so implicit ordering differs between the two engines.
- The last tie-breaker must be unique, so the result is deterministic.
- Cite DQ rule IDs (`-- DQ-nn`) where a rule is implemented, so SQL and Python stay traceable.

## Tests
- Shared files are tested through pytest on an in-memory DuckDB, with small inline rows.
- `tests/cases/` and `tests/golden/` also feed the Snowflake checks (`sql/95_check_cases.sql`,
  `sql/96_check_golden.sql`); add a case there rather than only inline, NULL inputs included.

## Verify
- Mark anything not yet run on a real account with `-- VERIFY: <what to check and how>`.
- List open VERIFY items in the README until they are cleared.
