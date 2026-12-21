# ADR-0003: One home for the business logic: SQL that runs on DuckDB and Snowflake

- **Status:** Accepted, 2026-12-20.
- **Built in this submission:** without the SQL lints (backlog C14, C40), member typing on
  Snowflake (C33) and the parity checks (C35), which are designed, not built. Instead, a reviewer
  checks the SQL against `.claude/rules/sql.md`, Python types the members locally, and the case and
  golden tests run on DuckDB only.
- **Deliverables:** D1 to D5 (where the logic lives), D6 (the local demo), D7 (Snowflake in
  production).
- **Tests:** T-028, T-033, T-034, T-076, T-077, T-079; the parity checks
  `sql/95_check_cases.sql` and `sql/96_check_golden.sql` (VERIFY V-16).

## Context

- The demo and the tests run locally with no credentials (D6, `AGENTS.md`). Production is
  Snowflake (brief p.3, D1).
- Python tests next to hand-written Snowflake SQL would be two implementations of the same
  rules, and they would drift apart.
- Snowflake's COPY INTO reads CSV, JSON, Avro, ORC, Parquet and XML, but not .xlsx. Locally,
  something has to read AUS.xlsx.
- The workflow is TDD with pytest (`AGENTS.md`, `/next-tdd-step`).
- We pick what we can build well fastest.

## Options

1. **Python for everything locally.** The Snowflake SQL is a second implementation, and both are
   checked against one shared table of test cases.
2. **Shared SQL for the business rules**, run on DuckDB locally and on Snowflake in production.
   Ingestion and typing are engine-specific. Shared test cases and golden outputs keep the
   engine-specific parts in step.
3. **dbt**, with the DuckDB and Snowflake adapters.
4. **Snowflake SQL, transpiled to DuckDB by SQLGlot** for the tests.
5. **Snowpark Python UDFs:** the same Python code in both places.

## Decision

Option 2.

**Shared SQL.** Every rule after typing lives once, in files under `sql/` whose header says
`Engines: Snowflake, DuckDB`:
- the row, key and reference rules (DQ-05, DQ-07, DQ-08, DQ-11 to DQ-17, DQ-20, DQ-21, DQ-24,
  DQ-27);
- quarantine routing, Age and Stale_Member;
- latest record wins, the country tables and the redemption upsert;
- the D4 join view and the analytics views;
- reconciliation (DQ-22, DQ-23) and the DQ summary.

pytest runs these files on an in-memory DuckDB, and Snowflake runs the same files.

**Engine-specific, by necessity: reading files and typing raw values into candidate tables.**
These steps carry the file and parse rules (DQ-01 to DQ-04, DQ-06, DQ-09, DQ-10, DQ-18, DQ-19,
DQ-25, DQ-26):
- Locally they are Python, which also reads .xlsx.
- On Snowflake they are COPY INTO and typing SQL.

Both write the same candidate tables and the same `dq.dq_result` rows. Those tables are the
contract between the two.

**Keeping the engine-specific parts in step:**
- `tests/cases/date_parse.csv` drives the Python parsing tests. Rendered into
  `sql/95_check_cases.sql`, it runs the same cases through the Snowflake parsing functions.
- `tests/golden/` holds the exact outputs of the demo sequence. The end-to-end test asserts them
  locally, and `sql/96_check_golden.sql` compares Snowflake's tables with them. Zero rows back
  means the two engines agree.
- CI fails if a generated check file is stale. The checks run on Snowflake by hand, on the
  owner's trial account (VERIFY V-16), because no credentials belong in this repo.

**The rest of the design that makes shared SQL work:**
- **One DDL file.** `sql/02_tables.sql` is Snowflake SQL. A small translator creates the same
  tables in DuckDB: `CREATE OR ALTER TABLE` becomes `CREATE TABLE IF NOT EXISTS`,
  `TIMESTAMP_NTZ` becomes `TIMESTAMP`, `VARIANT` becomes `JSON`, and table options and
  constraints are dropped.
- **No session variables.** Parameters come from a one-row table, `control.run_context` (run
  ID, `as_of_date`, run timestamp), so the same text runs on both engines.
- **A lint keeps shared files portable.** It rejects constructs only one engine has: `IFF`,
  `DATEADD`, `DATEDIFF`, `FLATTEN`, `TRY_TO_*`, `LISTAGG`, `SHA2`, `$` variables, `USE`, and the
  clock functions. Those fail loudly. It also rejects functions both engines run but answer
  differently, which would fail silently:
  - `CONCAT`: DuckDB skips NULL inputs, while Snowflake returns NULL;
  - `GREATEST` and `LEAST`: DuckDB ignores NULLs, while Snowflake returns NULL;
  - `DATE_TRUNC`: DuckDB 2.0 returns a TIMESTAMP for a DATE, while Snowflake returns a DATE.

  Every sort key states its NULL ordering, because the engines' defaults differ.
- **No DDL inside a transaction.** Snowflake commits any DDL implicitly, so all DDL runs in a
  prepare step, and the files that run inside a transaction hold DML and queries only
  (`design.md` §4). DuckDB allows DDL in a transaction, so a lint enforces this, not the tests.

**Why DuckDB.** It runs in-process, with no server, from one wheel with no dependencies. Of the
local engines it has the dialect closest to Snowflake: `QUALIFY`, `MERGE` (from 1.4), DATE
arithmetic, `YEAR`/`MONTH`/`DAY`, `NULLS LAST`. SQLite has no `QUALIFY`, no `MERGE` and no DATE
type.

## Is dbt worth it? Not now

- **What it would give:** one SQL codebase across both engines through adapter macros, plus
  lineage, docs and built-in tests.
- **Why not now:**
  - The transformation graph has about six steps.
  - The DQ design (row-level quarantine with reason codes, counted standardisations, a count per
    rule) would be custom SQL in dbt too.
  - TDD runs through pytest. dbt unit tests are YAML run by `dbt test`, which takes seconds per
    run instead of milliseconds.
  - It adds dbt-core and two adapters, with their transitive packages, and a profile setup on
    Windows.
  - D1 asks for DDL that we would hand-write anyway.
- **When it becomes worth it:** with more models, more sources and a team. Then dbt-snowflake
  for production, with DuckDB for local unit tests (`design.md` §26).

## Why not the other options

- **Option 1:** everything after typing would exist twice, and only the shared cases, run by
  hand on Snowflake, would catch drift.
- **Option 4:** another dependency, whose translations of date formats and `FLATTEN` we would
  have to verify ourselves. The shared subset needs no translator.
- **Option 5:** Python UDFs need packaging and deployment, and they are slower than native SQL
  at billions of rows a day.

## Consequences

- One runtime dependency: `duckdb`, pinned to 2.0.1, the current release. It needs Python 3.11
  or later, which is our floor. The first MERGE test confirms `MERGE` (VERIFY V-01). If it ever
  fails, the shared SQL uses `DELETE` and `INSERT` in one transaction, which both engines run.
- `.claude/rules/sql.md` and `.claude/rules/python.md` were updated at the end of Phase 1 to
  match. The backlog writes shared SQL from the staging step onwards.
- Typing exists twice, once in Python and once in Snowflake SQL. The case and golden checks
  cover it.
- In production, Python stays the orchestrator (control files, file checks, running the SQL). It
  is not in the data path.
