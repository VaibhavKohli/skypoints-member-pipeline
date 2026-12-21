# Backlog

The TDD backlog for Phases 2 and 3.

**How a run works:**
- One `/next-tdd-step` run builds every remaining MVP heading (C-nn), section by section. For each
  of a heading's cases, in order, it does one red, green and refactor cycle. Then it runs the
  checks and commits the heading with its message. Each section ends with one review, a push and a
  CI check. The run stops only for the reasons the command lists.
- A case marked **(red-first)** comes first in its heading. Its failing test is committed alone,
  with the red message given under the heading, before the code that makes it pass. Four headline
  cases are red-first:
  - the `strptime` trap (T-004);
  - the 90/91-day boundary (T-037);
  - Elena winning in either load order (T-053);
  - Vikas turning stale with no new record (T-057).
- A case marked **(characterisation)** may pass at once, because it pins down behaviour that
  earlier headings built. If it fails, the fix goes in the same heading.
- **EXTRA headings aren't built.** They stay designed, in `design.md` and the ADRs, and the README
  lists them as designed, not built.
- A heading without cases has a single box. Its run writes the listed files, runs the checks and
  commits, like any other.

**How it is organised:**
- Each `T-nnn` is one test case, in Given/When/Then form. Test names follow it:
  `test_t004_given_..._when_..._then_...`.
- Each heading is tagged **MVP** or **EXTRA**. An EXTRA heading can be dropped without breaking
  D1 to D7, the demo or a later MVP heading.
- **Re-scoped on 2026-12-21** to the brief's deliverables, for an earlier submission. Now EXTRA:
  the control-file checks (C11), the shared-SQL lint (C14), DQ-24 and DQ-17 (C23), the date freeze
  (C38), the two analytics views (C39) and the lint of every SQL file (C40). IDs are labels, so a
  heading split off another gets the next free ID and sits after it.
- The order follows `/planner`: scaffold, parsing, landing, staging, validations, routing,
  JSON, analytics views, Snowflake, docs and demo. One change from it: the shared SQL starts at
  the staging step, not in the Snowflake section (ADR-0003; `/planner` now says so).
- **Gate:** latest-record-wins code (C22 onwards) needed ADR-0001 accepted; it was accepted on
  2026-12-20.
- `design.md` gives the detail behind each case. `traceability.md` maps the cases to
  deliverables and data issues.

## Before Phase 2 (the owner)

- [x] Apply the approved Phase 1 edits outside `docs/`: `AGENTS.md`, `.claude/rules/`,
  `.claude/commands/`, `.claude/agents/reviewer.md` and `.gitattributes`, in one `chore:`
  commit.
- [x] Set ADR-0001 to ADR-0004 to Accepted (2026-12-20).

## 1. Scaffold and tooling

### C01 · MVP · `chore: scaffold the package, tasks.py, Makefile and CI (T-001, T-081)`
Files: `pyproject.toml`, `tasks.py`, `Makefile`, `.github/workflows/ci.yml` (Ubuntu 3.11 and
3.13, Windows 3.13), `.gitignore` (`out/`), `src/skypoints/__init__.py`,
`src/skypoints/__main__.py`, `src/skypoints/cli.py`, `tests/test_cli.py`, `tests/test_tasks.py`.

`pyproject.toml` pins `duckdb==2.0.1` (it needs Python 3.11 or later), pytest, ruff and mypy;
ruff targets `py311`, and mypy 3.11.
- [x] **T-001** Given the package installed by `python tasks.py setup`, when
  `python -m skypoints --version` runs, then it prints the version and exits 0.
- [x] **T-081** (characterisation) Given one tool that fails, when `python tasks.py check` runs,
  then the other tools still run and it exits 1. CI relies on this.
- [x] **T-085** (added by the section review) Given no failing tool, when `python tasks.py check`
  runs, then it exits 0. Given no `.venv`, then it exits 1 and runs nothing.

## 2. Source configs and parsing

### C02 · MVP · `feat(config): load source configs from TOML (T-002, T-003, T-082)`
Files: `config/sources.toml`, `src/skypoints/config.py`, `tests/test_config.py`.
- [x] **T-002** Given `config/sources.toml`, when it is loaded, then FLAT, AUS, USA, IND and
  REDEMPTIONS are defined with their format, `key_scope`, country and column mapping. For
  example, USA's `EnrollmentDate` maps to `enrollment_date`, as `MMDDYYYY`, mandatory.
- [x] **T-003** Given a source with an unknown date format or an unknown canonical field, when
  it is loaded, then a `ConfigError` names the source and the column, before any file is read.
- [x] **T-082** Given a source config with any of these mistakes, when it is loaded, then a
  `ConfigError` names the source, and the column if the mistake is in one:
  - two columns mapped to one field;
  - a date format on a field that isn't a date;
  - an unknown `format` or `key_scope`;
  - a misspelt or missing key;
  - a `mandatory` that isn't true or false, such as `"false"` in quotes.

### C03 · MVP · `feat(parse): parse dates strictly by configured format (T-004 to T-007)`
Red commit first: `test(parse): the strptime trap, failing (T-004, red)`.

Files: `src/skypoints/parse.py`, `tests/test_parse_dates.py`, `tests/cases/date_parse.csv`.
- [x] **T-004** (red-first) Given USA's `1052022` and `1152022` in an `MMDDYYYY` field, when
  parsed, then 2022-01-05 and 2022-01-15 with `DATE_ZERO_PADDED`, not the 2022-10-05 and
  2022-11-05 that `strptime` returns (DI-25).
- [x] **T-005** Given `tests/cases/date_parse.csv`, when each raw value is parsed with its
  format, then the date and the outcome match every case. The cases include `20121013`,
  `03051985` → 1985-03-05, `6/15/2022`, `3/5/2022` → 2022-03-05, `2021-13-13` (invalid), and
  NULL inputs (`NULL`, an empty value). This is a parametrised test; the Snowflake check runs
  the same file.
- [x] **T-006** Given `2010112` in a `YYYYMMDD` field, when parsed, then `INVALID_DATE`: a
  `YYYYMMDD` field is never padded (DQ-10).
- [x] **T-007** Given an `EXCEL_OR_YYYY-MM-DD` column, when the raw value is `44692`, then
  2022-05-11. When it is `2021-13-13`, `1`, `60` or `44692.5`, then `INVALID_DATE`. Serials 1
  to 60 are rejected by decision, because no member date falls in early 1900 (DI-21, DI-22).

### C04 · MVP · `feat(parse): turn null tokens into counted NULLs and keep IDs as text (T-008, T-009)`
Files: `src/skypoints/parse.py`, `tests/test_parse_values.py`.
- [x] **T-008** Given the raw `NULL` (AUS D2) or an empty value, when typed, then NULL, with a
  `NULL_TOKEN` standardisation (DQ-06) that keeps the raw value.
- [x] **T-009** Given the raw Member ID `00123`, when typed, then the string `00123`, never a
  number (DI-03).

### C05 · MVP · `feat(schema): check each file's header against its source config (T-010 to T-013)`
Files: `src/skypoints/header.py`, `tests/test_header.py`.
- [x] **T-010** Given a USA header without `ID`, when checked, then the file is rejected with
  `SCHEMA_MISSING_MANDATORY_COLUMN` (DQ-01).
- [x] **T-011** Given a header that has `ID` twice, an empty file, or a source missing from the
  config, when checked, then the file is rejected with `SCHEMA_DUPLICATE_COLUMN`,
  `SCHEMA_NO_HEADER` or `SOURCE_UNKNOWN` (DQ-01).
- [x] **T-012** Given the brief's flat-file header, which has no `Post_Code`, when checked, then
  one `SCHEMA_MISSING_OPTIONAL_COLUMN` warning for the file, and `post_code` is NULL (DQ-02,
  DI-01).
- [x] **T-013** Given an extra `Email` column, when checked, then one `SCHEMA_UNEXPECTED_COLUMN`
  warning (DQ-03). Given IND's columns in another order, then no warning: mapping is by name.

### C06 · MVP · `feat(readers): read CSV records with CRLF line endings (T-014, T-015)`
Files: `src/skypoints/readers/__init__.py`, `src/skypoints/readers/records.py`,
`src/skypoints/readers/csv_reader.py`, `tests/test_reader_csv.py`.
- [x] **T-014** Given USA.csv's bytes, when read, then the header names are `ID`, `Name`,
  `TierCode`, `EnrollmentDate` and `FlightDate` with no `\r`, and line 4's FlightDate is
  `12302021` (DI-20).
- [x] **T-015** Given a CSV, when read, then each record keeps its raw text without the line
  terminator, and its `file_row_number` is its line number, with the header as 1.
- [x] **T-086** (added while building) Given a CSV line with too few or too many fields, an unclosed
  quote or no text, when split, then that record gets `RECORD_FIELD_COUNT` (DQ-04), and the others
  continue. Mapped anyway, its values could land under the wrong names, silently.

### C07 · MVP · `feat(readers): read xlsx rows with the standard library (T-016 to T-019)`
Files: `src/skypoints/readers/xlsx_reader.py`, `tests/test_reader_xlsx.py`.
- [x] **T-016** Given a workbook built in the test, with shared strings, date serials and a text
  date in one column, when read, then each row is the list of raw cell texts. `44692` stays
  `44692`, and `2021-13-13` stays text (DI-21).
- [x] **T-017** Given integral numeric ID cells, when read, then the IDs are `1`, `2` and `3`,
  never `1.0` (DI-24).
- [x] **T-018** Given a workbook with `date1904` set, when read, then the file reports the 1904
  date system, and typing reads the serial `43230` as 2022-05-11. In that system, serial n is
  1904-01-01 plus n days, with no leap-year bug.
- [x] **T-019** Given xlsx rows, one with a cell that holds a comma, a double quote and a line
  break, when each row is written in its canonical raw form, then each is one line: a JSON array
  of the cell texts, with the quote and the line break escaped. Landing and `xlsx-export` call
  this one function, so record hashes match on both engines (`design.md` §6).
- [x] **T-087** (added while building) Given blank cells, when a row is split, then each is an empty
  value in its own column, and a value past the header is `RECORD_FIELD_COUNT`. Given a file that
  isn't a workbook, or a workbook with two sheets, when read, then an error says so: reading only the
  first sheet would drop the second silently.

### C08 · MVP · `feat(readers): read flat-file records by header name (T-020, T-021)`
Files: `src/skypoints/readers/flat_reader.py`, `tests/test_reader_flat.py`.
- [x] **T-020** Given the brief's flat file, when read, then:
  - the leading pipe is dropped;
  - the `H` record gives 10 names;
  - each `D` record maps by name: Elena's `Country` is `USA` and her `DOB` is `03051985`
    (DI-01, DI-10).
- [x] **T-021** Given a record of type `T`, or a `D` record with 11 fields under a 10-name
  header, when read, then that record gets `RECORD_TYPE_UNKNOWN` or `RECORD_FIELD_COUNT`
  (DQ-04), and the other records continue.

### C09 · MVP · `feat(readers): read redemption documents, one per line or an array (T-022, T-023)`
Files: `src/skypoints/readers/json_reader.py`, `tests/test_reader_json.py`.
- [x] **T-022** Given the brief's document on one line, when read, then one document, with
  `member_id` `223457` (a string), `feed_date` `20240115` and two redemptions.
- [x] **T-023** Given a top-level array, when read, then each element is a document (A14).
  Given an invalid line, a document without `redemptions`, or a numeric `member_id`, then that
  document gets `JSON_INVALID` (DQ-18), and the others continue.
- [x] **T-088** (added while building) Given a source config with no column for a mandatory field, when
  loaded, then a `ConfigError` names the field. The JSON reader looks its fields up by config.

Added by the section review:
- [x] **T-089** Given a quoted CSV field that runs on over more lines, when split, then every one of
  those lines is quarantined (DQ-04). Read on its own, a line inside the quotes could pass for a
  member.
- [x] **T-090** Given xlsx cells without references, when read, then a blank one keeps its place.
- [x] **T-091** Given a text file that isn't UTF-8, when read, then an error says so.
- [x] **T-092** Given a source config that is not valid TOML, has no country, or doesn't mark a
  mandatory field as such, when loaded, then a `ConfigError` says why.

## 3. Landing

### C10 · MVP · `chore(demo): add the demo deliveries and their control files (T-024)`
The `.gitattributes` line for `data/demo/**` keeps these files byte-exact.

Files: `data/demo/README.md` (provenance), plus four delivery folders, each with a
`control.json`:
- `members_20220913/`, with `members_20220913_brief.txt`;
- `members_20220914/`, with `members_20220914_synthetic.txt`;
- `redemptions_20240115/`, with `redemptions_20240115_brief.jsonl`;
- `redemptions_20240116/`, with `redemptions_20240116_synthetic.jsonl`.

Also `tests/test_demo_data.py`. The values are exactly those in `design.md` §15.
- [x] **T-024** Given `data/demo/`, when each `control.json` is read, then:
  - every listed file exists, and its SHA-256 and data-record count match;
  - each entry has a source, a UTC `extracted_at` and a provenance label;
  - no delivery folder holds an unlisted file, apart from its own `control.json`.

### C11 · EXTRA · `feat(control): check each delivery against its control file (T-025 to T-027, T-031)`
Files: `src/skypoints/control.py`, `src/skypoints/runlog.py`, `tests/test_control.py`.

DQ-25 and DQ-26 reject one file, record why, and let the delivery's other files load. Without them,
C13 stops the whole run on the two problems that could give a wrong result (T-083, T-084). A SHA-256
or row count that differs from the control file goes unnoticed. T-024 checks both for the demo
deliveries.
- [ ] **T-025** Given a control file that lists a missing file, when checked, then that file is
  rejected with `CONTROL_FILE_MISSING` (DQ-25). Given an unreadable control file, then the run
  is rejected with `CONTROL_INVALID`.
- [ ] **T-026** Given a file whose SHA-256 or data-record count differs from its entry, or an
  unlisted file in the delivery folder, when checked, then the file is rejected with
  `CONTROL_SHA256_MISMATCH`, `CONTROL_ROW_COUNT_MISMATCH` or `FILE_NOT_IN_CONTROL` (DQ-25). The
  control file itself is never `FILE_NOT_IN_CONTROL`.
- [ ] **T-027** Given `extracted_at` `2022-09-13T23:30:00+05:30`, when read, then
  2022-09-13 18:00:00 UTC. Given a time with no offset, for a source that declares no zone,
  then the file is rejected with `CONTROL_TIMESTAMP_INVALID` (DQ-25).
- [ ] **T-031** Given a loaded path that arrives with a different SHA-256, when checked, then the
  file is rejected with `FILE_NAME_REUSED` (DQ-26). Given that the earlier copy was rejected,
  then the new copy loads.

With this heading, T-032 also covers a copy rejected for a control-file reason.

### C12 · MVP · `feat(db): create the local DuckDB tables from the Snowflake DDL (T-028)`
Files: `sql/02_tables.sql` (the control and landing tables first; later headings add theirs),
`src/skypoints/db.py`, `tests/test_db.py`.
- [x] **T-028** Given `sql/02_tables.sql`, when it is translated and run on DuckDB, then every
  table exists with the DDL's columns, and running it twice changes nothing. The translation
  turns `CREATE OR ALTER TABLE` into `CREATE TABLE IF NOT EXISTS`, `TIMESTAMP_NTZ` into
  `TIMESTAMP` and `VARIANT` into `JSON`, and drops table options and constraints. All DDL runs
  in the prepare step, before the run's transactions (`design.md` §4).

### C13 · MVP · `feat(landing): land raw records with audit columns, once per file (T-029, T-030, T-032, T-083, T-084)`
Files: `src/skypoints/control.py` (reads `control.json`; C11 would add its checks),
`src/skypoints/landing.py`, `src/skypoints/runlog.py`, `tests/test_control.py`,
`tests/test_landing.py`.
- [x] **T-083** Given a `control.json`, when read, then it gives the delivery's feed and business
  date, and each file's path, source and `extracted_at` in UTC: `2022-09-13T23:30:00+05:30` is
  2022-09-13 18:00:00. Given a time with no offset, then the run stops with an error that names
  the file, before anything lands: a guessed zone could pick the wrong latest record.
- [x] **T-029** Given delivery 1, when landed, then `landing.member_record` holds every physical
  record of the four files, headers included. Each row has `source_file`, `file_sha256`,
  `file_row_number`, the run's injected `load_ts`, `extracted_at`, `business_date`, and a
  `record_hash` (the SHA-256 of `raw_record`). Raw values such as `1052022` and `NULL` are
  unchanged. Landing inserts only rows whose (`source_file`, `file_sha256`,
  `file_row_number`) isn't there yet.
- [x] **T-030** Given a file that a succeeded run already loaded (same path, same SHA-256), when
  the delivery runs again, then the file is `SKIPPED_ALREADY_LOADED`, and no rows are added.
- [x] **T-032** Given a file already in landing from a run that was rejected, when the same bytes
  land again, then no landing row is added.
- [x] **T-084** Given a path that a succeeded run loaded, when it arrives with different content,
  then the run stops with an error that names the file, before anything lands. Otherwise the two
  versions could tie on every key of latest record wins, and the winner would be arbitrary.
  The run also stops for a file that is missing or unreadable, a control file that lists a path
  twice (its records would be staged twice), and a source that belongs to the other feed.

Added by the section review:
- [x] **T-093** Given a control file with a value of the wrong kind (a row count as text, no source, a
  path that isn't plain and relative), when read, then the run stops. Nothing is converted.
- [x] **T-094** Given a skipped file, then it has no findings to count again. Given a run that hasn't
  committed, then it counts as `REJECTED`. Given a corrected control file for a file that a rejected
  run landed, when typed, then the corrected extraction time is used, not landing's.

## 4. Staging with Age and Stale_Member

### C14 · EXTRA · `test(sql): lint shared SQL for engine-specific syntax and DDL in transactions (T-033, T-034)`
Files: `src/skypoints/sql_lint.py`, `tests/test_sql_lint.py`.

Until it is built, each section's review checks the SQL against `.claude/rules/sql.md`, which holds
the same lists.
- [ ] **T-033** Given a shared SQL file (its header says `Engines: Snowflake, DuckDB`), when
  linted, then the lint names the file, the line and the construct if it uses any of these:
  - a construct only one engine has: `IFF`, `DATEADD`, `DATEDIFF`, `FLATTEN`, `TRY_TO_DATE`,
    `LISTAGG`, `SHA2`, a `$` variable, `USE`, `CURRENT_DATE`, `CURRENT_TIMESTAMP`, `SYSDATE`;
  - a function both engines run but answer differently: `CONCAT` (use `||`), `GREATEST` and
    `LEAST` (use `CASE`), `DATE_TRUNC` (use `YEAR` and `MONTH`, or a cast to DATE).

  Snowflake-only files aren't linted for these.
- [ ] **T-034** Given a file whose header says `Runs in: transaction 1` or
  `Runs in: transaction 2` and that holds `CREATE`, `ALTER`, `DROP`, a `CREATE ... AS SELECT`
  or a temporary table, when linted, then the lint names the file, the line and the statement,
  because Snowflake would commit the open transaction there (`design.md` §4). `TRUNCATE` is
  flagged in every file, for another reason. Snowflake treats it as DML, but on a landing table
  it also deletes the load metadata, so COPY INTO would load the same files again; use
  `DELETE`.

### C15 · MVP · `feat(staging): type member records into candidates (T-035, T-036)`
Files: `src/skypoints/candidates.py`, `sql/02_tables.sql` (`staging.member_candidate`,
`dq.dq_result`), `tests/test_candidates.py`.
- [x] **T-035** Given delivery 1, when typed, then 14 candidates (AUS 3, USA 3, IND 3, FLAT 5),
  with:
  - `member_key` from `AUS:1` to `GLOBAL:2256`;
  - typed dates, with raw values kept;
  - the country from the file (AUS, USA, IND) or from the record (FLAT).

  Typing reads each file's landing rows by (`source_file`, `file_sha256`), not by `run_id`.

  The key builder also protects ADR-0001's key: it rejects a scope or a source ID that contains
  `:`, and a `GLOBAL` key from a source-scoped file. Both get their tests here.
- [x] **T-036** Given delivery 1, when typed, then `dq.dq_result` holds the parse results:
  - DQ-06 × 1 (AUS row 2, DOB `NULL`);
  - DQ-10 × 4 (USA lines 2 and 3);
  - DQ-09 × 1 (AUS row 3, enrolment `2021-13-13`).

Added by the section review:
- [x] **T-095** Given a skipped or rejected file, when typed, then it has no candidates: typed again,
  its members would be staged twice. Given two runs, when staged, then each record is there once, with
  every value in its own column. A source config can't give a country and map a country column too.

### C16 · MVP · `feat(staging): derive Age and Stale_Member in shared SQL (T-037 to T-039)`
Red commit first: `test(staging): the 90/91-day boundary, failing (T-037, red)`.

Files: `sql/31_member_staging.sql`, `sql/02_tables.sql` (`staging.member`), `tests/test_staging.py`,
`tests/cases/age.csv`, `tests/cases/stale.csv`.
- [x] **T-037** (red-first) Given `tests/cases/stale.csv`, when staged, then Stale_Member matches
  every case:
  - 90 days is false, and 91 is true;
  - a flight on `as_of_date` is false;
  - from 2023-12-01, 2024-02-29 is 90 days (false), and 2024-03-01 is true;
  - a NULL flight gives NULL.
- [x] **T-038** Given `tests/cases/age.csv`, when `sql/31_member_staging.sql` runs on DuckDB,
  then Age matches every case:
  - the day before the birthday, and the birthday itself;
  - a DOB equal to `as_of_date` gives 0;
  - a 29 February DOB is reached on 1 March in a non-leap year;
  - a NULL DOB gives NULL.
- [x] **T-039** Given delivery 1 (business date 2022-09-13), when staged, then each row stores
  `as_of_date` 2022-09-13 next to Age and Stale_Member. Vikas (`IND:1`) has Age 23 and
  Stale_Member false (90 days).

## 5. Validations and quarantine

### C17 · MVP · `feat(dq): check mandatory fields, missing optional values and future dates (T-040 to T-042)`
Files: `sql/30_member_dq.sql`, `tests/test_dq_rows.py`.
- [x] **T-040** Given a candidate without Member Name, Member ID or Enrollment Date, when the
  rules run, then `MISSING_MANDATORY_FIELD` (DQ-05), with action quarantine.
- [x] **T-041** Given a member without DOB, or without Last Flight Date, when staged, then the row
  is staged with Age or Stale_Member NULL, and a `DOB_MISSING` or `FLIGHT_DATE_MISSING` warning
  (DQ-07, DQ-08). Delivery 1 has 4 `DOB_MISSING`.
- [x] **T-042** Given a DOB or Last Flight Date after the delivery's business date, when the rules
  run, then `DATE_AFTER_AS_OF` (DQ-11), with action quarantine.

### C18 · MVP · `feat(dq): route quarantined rows to dq.quarantine (T-043, T-044)`
Files: `sql/31_member_staging.sql`, `sql/02_tables.sql` (`dq.quarantine`),
`tests/test_quarantine.py`.
- [x] **T-043** Given delivery 1, when run, then `dq.quarantine` holds one row: `AUS:2`
  Jonnathan, DQ-09, `INVALID_DATE`, `enrollment_date`, raw `2021-13-13`,
  `data/samples/AUS.xlsx`, row 3. `staging.member` holds the other 13 records.
- [x] **T-044** Given a record with an invalid date and a missing mandatory field, when run, then
  both results are in `dq.dq_result`, the quarantine has one row per reason, and the record is
  not staged.

### C19 · MVP · `feat(dq): standardise countries and check allowed values and lengths (T-045 to T-047)`
Files: `seeds/country.csv`, `seeds/country_alias.csv`, `seeds/allowed_value.csv`,
`sql/02_tables.sql` (`ref.*`), `sql/30_member_dq.sql`, `src/skypoints/render.py` (loads the seeds),
`tests/test_dq_values.py`, `tests/test_render.py`.
- [x] **T-045** Given `AU` or `PHIL`, when the rules run, then `AUS` or `PHL`, with
  `COUNTRY_STANDARDISED` (DQ-12). Given `GBR` (not in `ref.country`) or no country, then
  `COUNTRY_UNKNOWN` (DQ-13), with action quarantine.
- [x] **T-046** Given tier `GOLD`, active flag `X` or member type `Z`, when the rules run, then the
  row is staged, with `VALUE_NOT_ALLOWED` (DQ-14).
- [x] **T-047** Given a 19-character Member ID or a 6-character State, when the rules run, then
  `LENGTH_EXCEEDED` (DQ-15), with action quarantine.

### C20 · MVP · `feat(dq): check key uniqueness within a file (T-048, T-049)`
Files: `sql/30_member_dq.sql`, `tests/test_dq_keys.py`.
- [x] **T-048** Given Member ID `1` twice in one file, when the rules run, then both rows get
  `DUPLICATE_KEY` (DQ-16), with action quarantine. Given `1` in AUS and in USA (source scope),
  then there is no duplicate (DI-17).
- [x] **T-049** Given two members named `Mike` in one file, with different IDs, when the rules
  run, then both are staged with `DUPLICATE_NAME` warnings (DQ-27). `Mike` in AUS and in USA
  doesn't warn (DI-18).

### C21 · MVP · `feat(dq): reconcile counts and write the run log and DQ summary (T-050 to T-052)`
Files: `sql/80_reconciliation.sql`, `sql/81_dq_summary.sql`, `src/skypoints/pipeline.py`,
`src/skypoints/runlog.py`, `sql/02_tables.sql` (`control.run_log`, `run_file`,
`run_layer_count`, `dq.dq_summary`), `tests/test_reconciliation.py`.

This is the first heading that loads the source configs in a run, so T-003's "before any file is
read" gets its test here: with a bad config, the run stops before it opens a delivery's files.
- [x] **T-050** Given delivery 1, when the run ends, then:
  - DQ-22 passes: per file, data records = candidates = staged + quarantined;
  - the run log tables are written;
  - `dq.dq_summary` lists the 23 rules the MVP builds (DQ-01 to DQ-16, DQ-18 to DQ-23, DQ-27):
    DQ-02 1, DQ-06 1, DQ-07 4, DQ-09 1, DQ-10 4, DQ-12 2, and 0 for the rest. It leaves out DQ-17,
    DQ-24, DQ-25 and DQ-26, because a 0 would claim a check that never ran.
- [x] **T-051** Given a staging step that loses `agent_name` for 4 of 5 rows, as the brief's
  staging example does (DI-07), when the run ends, then DQ-23 (`RECON_COLUMN_LOSS`) rejects the
  run. Nothing beyond landing is kept but the DQ results and summary, which say why, and the
  business date doesn't move.
- [x] **T-052** Given a count mismatch between candidates and staged plus quarantined records,
  when the run ends, then DQ-22 (`RECON_ROW_COUNT`) rejects the run, and `control.run_log`
  says `REJECTED`.

Added by the section review:
- [x] **T-096** Given a typing step that loses a record, or a skipped file whose record is staged
  again, when the run ends, then DQ-22 rejects the run. Given a seed that repeats a key, or an alias
  that is a country's own code, longer than the field or for no country, when rendered, then a
  `ConfigError` names it. The summary gives each rule the action that `dq_rules.md` defines.

## 6. Country routing and latest-record-wins (ADR-0001 accepted)

### C22 · MVP · `feat(conformed): keep the latest record per member key (T-053, T-054)`
Red commit first: `test(conformed): Elena wins in either load order, failing (T-053, red)`.

Files: `sql/40_member_current.sql`, `sql/02_tables.sql` (`core.member_current`),
`tests/test_member_current.py`, `tests/cases/latest_record.csv`.
- [x] **T-053** (red-first) Given Elena from delivery 1 (USA, GLD, extracted 2022-09-13T18:00Z)
  and from delivery 2 (IND, PLT, 2022-09-14T18:00Z), loaded in either order, then one current
  row: IND, PLT.
- [x] **T-054** Given `tests/cases/latest_record.csv`, when `core.member_current` is built, in
  both load orders, then each key's winner follows `extracted_at DESC`,
  `last_flight_date DESC NULLS LAST`, `source_file DESC`, `file_row_number DESC`. The cases
  include NULL Last Flight Dates. This is the first MERGE: VERIFY V-01.

### C23 · EXTRA · `feat(dq): quarantine same-time country conflicts and warn on name changes (T-055, T-056)`
Files: `sql/31_member_staging.sql`, `tests/test_identity_rules.py`.

Without it, latest record wins still picks one winner, the same in any load order (T-054). But two
records of one member with the same `extracted_at` and different countries aren't flagged, and
neither is a global ID that arrives with a new name.
- [ ] **T-055** Given two records of one global key, with the same `extracted_at` and different
  countries, in one delivery or across two and in either order, when run, then both are
  quarantined with `COUNTRY_CONFLICT` (DQ-24). A record already staged moves from staging to
  quarantine:
  - its quarantine row records the run that moved it and the run that staged it;
  - `control.run_layer_count` counts the row removed from staging;
  - the member's current row becomes the latest record left in staging, or they have none.
- [ ] **T-056** Given a global ID whose new record has a Member Name that its earlier records
  don't have, when run, then the record is applied, and `IDENTITY_CONFLICT` is warned (DQ-17).

### C24 · MVP · `feat(conformed): derive Age and Stale_Member at the feed's business date (T-057, T-059)`
Red commit first: `test(conformed): Vikas turns stale with no new record, failing (T-057, red)`.

Files: `sql/40_member_current.sql`, `sql/02_tables.sql` (`control.feed_state`),
`tests/test_business_date.py`.

The feed's business date is the latest business date among its succeeded runs. A file rejected by
DQ-01 doesn't hold it back: the DQ summary shows the rejected file, and C38 would freeze the date.
- [x] **T-057** (red-first) Given delivery 1 (2022-09-13) and then delivery 2 (2022-09-14, Elena
  only), when run, then:
  - Vikas is not stale after delivery 1 (90 days);
  - he is stale after delivery 2 (91 days), with no new Vikas record;
  - every `core.member_current` row has `as_of_date` 2022-09-14.
- [x] **T-059** Given delivery 2 loaded before delivery 1, when both run, then the business date
  stays 2022-09-14, and delivery 1's records still compete by `extracted_at`.

### C38 · EXTRA · `feat(conformed): freeze the business date when a file is rejected (T-058)`
Files: `sql/40_member_current.sql`, `tests/test_business_date.py`.
- [ ] **T-058** Given a delivery with one rejected file, when run, then its other files load, but
  the feed's business date doesn't move. Then:
  - a winning record from that delivery is published at the later of the feed's date and its
    own business date, so a Last Flight Date between the two dates gives days since flight
    of 0 or more, never negative, and a DOB there gives Age 0, never -1;
  - members not in the delivery stay at the frozen date.

  Recovery: the fixed file is re-sent, and the delivery runs again. The good files are skipped,
  the fixed file loads, and the date moves.

### C25 · MVP · `feat(routing): refresh per-country tables and render their Snowflake SQL (T-060 to T-063)`
Files: `sql/50_country_table_ddl.template.sql`, `sql/55_country_table_refresh.template.sql`,
`src/skypoints/render.py`, `src/skypoints/cli.py` (`render-snowflake`),
`sql/03_reference_data.sql`, `sql/51_country_tables_ddl.sql`, `sql/56_country_tables_refresh.sql`,
`tests/test_country_tables.py`, `tests/test_render.py`.
- [x] **T-060** Given `ref.country`, when the country tables are refreshed after delivery 1, then
  `table_australia` holds 3 rows, `table_canada` 1, `table_india` 4, `table_philippines` 1 and
  `table_united_states` 4. Each holds exactly its country's current members.
- [x] **T-061** Given delivery 2 (Elena moves from USA to IND), when run, then Elena is deleted
  from `table_united_states` and inserted into `table_india`, and `control.run_layer_count`
  shows that 1 delete and that 1 insert.
- [x] **T-062** Given a new seed row (GBR, United Kingdom, `table_united_kingdom`), when the next
  run prepares, then the table is created in the prepare step, outside the run's transactions,
  with no code change.
- [x] **T-063** Given `seeds/` and the two templates, when `python -m skypoints render-snowflake`
  runs, then it writes `sql/03_reference_data.sql`, `sql/51_country_tables_ddl.sql` and
  `sql/56_country_tables_refresh.sql`. A test fails if a committed file differs from a fresh
  render.

### C26 · MVP · `test(pipeline): prove idempotent re-runs and load-order independence (T-064 to T-066)`
Files: `tests/test_idempotency.py`.
- [x] **T-064** (characterisation) Given delivery 1 run twice, then:
  - the second run's log shows 4 files skipped;
  - it shows zero rows inserted or updated in every table;
  - every table is unchanged.
- [x] **T-065** (characterisation) Given deliveries 1 and 2 loaded in either order, on fresh
  databases, then landing, staging, quarantine, `core.member_current` and the country tables
  are equal on business columns. The audit columns `load_ts` and `run_id` may differ.
- [x] **T-066** (characterisation) Given delivery 1, whose first run is rejected by a
  reconciliation failure injected once, when the delivery runs again, then each physical record
  is in landing once, the second run succeeds, and every table equals a clean first run on
  business columns.

Added by the section review:
- [x] **T-097** Given a country name with an apostrophe, when run, then its table is created. Given a
  country table that `seeds/country.csv` no longer lists but still holds members, when a run starts,
  then it stops and names the table: its members would stay there, wherever they move. Given a good
  run and then a rejected one, then everything the first one published stays.

## 7. JSON flatten and join

### C27 · MVP · `feat(redemptions): flatten documents to one candidate per redemption (T-067, T-068)`
Files: `src/skypoints/candidates.py`, `sql/02_tables.sql` (`landing.redemption_record`,
`staging.redemption_candidate`), `tests/test_redemption_candidates.py`.
- [x] **T-067** Given the brief's document, when flattened, then two candidates, each with
  `member_id` `223457` and `feed_date` 2024-01-15:
  - RX10091: 2024-01-10, AeroLink, 12000, `COMPLETED`;
  - RX10092: 2024-01-13, SkyPoints, 5000, `PENDING`.
- [x] **T-068** Given a redemption without `txn_id`, with `txn_date` `20240132`, or with
  `miles_redeemed` `"12000"` or `12000.5`, when flattened, then that redemption gets
  `REDEMPTION_INVALID` (DQ-19), and its siblings continue.

### C28 · MVP · `feat(redemptions): upsert by txn_id with the latest feed date winning (T-069 to T-072)`
Files: `sql/60_redemption.sql`, `sql/02_tables.sql` (`core.redemption`),
`tests/test_redemptions.py`.
- [x] **T-069** Given feed 1 (RX10092 `PENDING`, 2024-01-15) and feed 2 (RX10092 `COMPLETED`,
  2024-01-16), in either order, when run, then one RX10092 row: `COMPLETED`, feed date
  2024-01-16.
- [x] **T-070** Given one `txn_id` twice in a file, when run, then both copies get
  `DUPLICATE_TXN` (DQ-20), with action quarantine.
- [x] **T-071** Given status `CANCELLED`, when run, then the redemption is kept, with
  `VALUE_NOT_ALLOWED` (DQ-14).
- [x] **T-072** Given a redemption for member `999999`, when run, then it is kept, with
  `ORPHAN_REDEMPTION` (DQ-21). Once a member delivery adds `GLOBAL:999999`, the next
  redemption run counts no orphan.

Added by the section review:
- [x] **T-098** Given a `txn_id` in two files of one delivery, with the same feed date and extraction
  time, when run, then both are quarantined (DQ-20): the file name would have decided. Given a
  `feed_date` or `txn_date` after the business date, then it is quarantined (DQ-11). Given a missing
  optional key, a JSON `null` or an unknown key, then it is counted (DQ-02, DQ-06, DQ-03). Given half
  an emoji, then the document is invalid (DQ-18), and the run doesn't crash.

## 8. The redemption join view and the end-to-end test

### C29 · MVP · `feat(analytics): the redemption join view (T-073)`
Files: `sql/70_analytics_views.sql` (`Runs in: prepare`: views are DDL),
`tests/test_analytics_views.py`.
- [x] **T-073** Given deliveries 1 and 2 and feeds 1 and 2, when queried,
  `core.v_redemption_member` shows RX10091 and RX10092 for `GLOBAL:223457` Elena, with country
  IND, `table_india` and tier PLT, and RX10092 `COMPLETED`. An orphan shows `is_orphan` true and
  no country.

### C39 · EXTRA · `feat(analytics): miles and stale members by country (T-074, T-075)`
Files: `sql/70_analytics_views.sql`, `tests/test_analytics_views.py`, `tests/golden/`.
- [ ] **T-074** Given deliveries 1 and 2 and feed 1, when `core.v_miles_by_country_tier_month` is
  queried, then India, PLT, 2024-01 has 12000 completed and 5000 pending miles. After feed 2 it
  has 17000 completed and 0 pending. Completed and pending miles are counted separately, by
  the member's current country and tier. An orphan redemption shows as its own row, with
  `is_orphan` true, and is never dropped.
- [ ] **T-075** Given delivery 1, when `core.v_stale_members_by_country` is queried, then the
  stale counts are AUS 2 of 3, CAN 1 of 1, IND 3 of 4, PHL 1 of 1 and USA 3 of 4: 10 of 13.
  After delivery 2 they are IND 5 of 5 and USA 2 of 3, with the rest unchanged: 11 of 13.

With this heading, T-076 and the demo also cover both views, after delivery 1 and at the end.

### C30 · MVP · `test(e2e): assert the exact outputs of the demo sequence (T-076)`
Files: `tests/test_e2e_demo.py`, `tests/golden/after_d1/*.csv`, `tests/golden/final/*.csv`. The
golden files are written by hand from `design.md` §15, not generated by the pipeline.
- [x] **T-076** Given a fresh database and the four demo deliveries, with fixed run timestamps,
  when they run in order, then these equal `tests/golden/` on business columns:
  - the country tables after delivery 1 and at the end;
  - `dq.quarantine`, `core.redemption` and `core.v_redemption_member` at the end;
  - the DQ summaries of runs R0001 to R0004, with the 23 rules the MVP builds (T-050).

Added by the section review:
- [x] **T-099** Given a member who arrives, and then moves, after their redemptions were stored, when
  the join view is queried, then it follows them. Given the demo's four deliveries and then delivery 1
  again, then the fifth run writes nothing. T-076's golden files hold every column but the audit
  ones, and tell a NULL from an empty string.

## 9. Snowflake SQL deliverables

### C31 · MVP · `feat(snowflake): add the setup SQL`
Files: `sql/01_setup.sql` (the database and schemas).

- [x] Done: the file exists, and follows `.claude/rules/sql.md`. There is no case: Snowflake-only SQL
  is checked on the trial account.

### C40 · EXTRA · `test(sql): lint every SQL file (T-077)`
Files: `src/skypoints/sql_lint.py`, `tests/test_sql_lint.py`. It needs C14's lint.
- [ ] **T-077** Given every file in `sql/`, when linted, then:
  - each has a header with its purpose, deliverable, engines, the step it runs in, inputs and
    outputs;
  - data tables use `CREATE OR ALTER TABLE`;
  - nothing uses `OR REPLACE` on a table, stream, pipe, or stage that a pipe reads;
  - no transformation file uses `CURRENT_DATE` or `CURRENT_TIMESTAMP`.

### C32 · MVP · `feat(snowflake): load landing with COPY INTO and flatten redemptions`
Files: `sql/10_stages_and_formats.sql` (setup), `sql/11_copy_into_landing.sql` (transaction 1),
`sql/21_type_redemption_candidates.sql` (transaction 2).
- COPY INTO writes each record with its file metadata:
  - `METADATA$FILE_ROW_NUMBER`;
  - `METADATA$FILENAME`, into `control.run_file.staged_path`;
  - from session variables, the control file's path, SHA-256, `extracted_at` and business
    date (`design.md` §4, §22).
- `sql/21` reads the JSON as VARIANT and flattens `redemptions` with `LATERAL FLATTEN` (DQ-18,
  DQ-19). It parses its `YYYYMMDD` dates inline, with `TRY_TO_DATE` and the format after a shape
  check, so it doesn't need the EXTRA `sql/15`.

- [x] Done: the files exist, and follow `.claude/rules/sql.md`. There is no new case:
  Snowflake-only SQL is checked on the trial account (V-02, V-03, V-14).

Added by the section review (Snowflake-only, so without a case): a file whose records are in landing is
never copied again, a file that a succeeded run loaded is skipped, and the two files hold no `USE`.

### C33 · EXTRA · `feat(snowflake): type member records on Snowflake`
Files: `sql/15_parse_functions.sql` (prepare), `sql/20_type_member_candidates.sql`
(transaction 2).

- [ ] Done: the files exist, and follow `.claude/rules/sql.md`. There is no new case:
  Snowflake-only SQL is checked on the trial account (V-04, V-15).

### C34 · EXTRA · `feat(snowflake): add tasks, the trial runbook and the xlsx export (T-078)`
Files: `sql/90_tasks.sql`, `sql/99_trial_runbook.sql`, `src/skypoints/cli.py` (`xlsx-export`),
`tests/test_xlsx_export.py`. The runbook needs the files of C32 and C33.
- [ ] **T-078** Given AUS.xlsx, when `python -m skypoints xlsx-export` runs, then each line of its
  output is the row's canonical raw form, equal to that row's `raw_record` in landing. For
  example, row 2 is `["1","Mike","PLT","NULL","44692","44774"]`.

Snowflake behaviour is checked on the trial account: V-08, V-10 and V-12.

### C35 · EXTRA · `feat(render): generate the Snowflake parity checks (T-079)`
Files: `src/skypoints/render.py`, `sql/95_check_cases.sql`, `sql/96_check_golden.sql`,
`tests/test_render.py`. It needs C33's parsing functions.
- [ ] **T-079** Given `tests/cases/` and `tests/golden/`, when
  `python -m skypoints render-snowflake` runs, then it writes `sql/95_check_cases.sql` and
  `sql/96_check_golden.sql`:
  - 95 runs every case table on Snowflake, inside a transaction that it rolls back: date
    parsing through the parsing functions, and Age, Stale_Member and latest record wins through
    the shared files;
  - 96 compares the tables with the golden outputs.

  A test fails if a committed file differs from a fresh render. On the trial account, both
  return zero rows (V-16).

## 10. Docs and demo

### C36 · MVP · `feat(cli): run, show and demo commands for the live demo (T-080)`
Files: `src/skypoints/cli.py`, `tasks.py` and `Makefile` (`demo`), `.github/workflows/ci.yml` (demo
smoke step), `tests/test_cli.py`.
- [x] **T-080** Given a fresh local database, when `python tasks.py demo` runs, then it:
  - resets `out/skypoints.duckdb`;
  - runs the four deliveries and then delivery 1 again;
  - prints each run's summary, the country tables and the redemption join view, as `DEMO.md` shows;
  - exits 0.

### C37 · MVP · `docs: write the README and the demo script`
Files: `README.md`, `DEMO.md`.

The README covers the problem, the architecture, how to run it, the deliverable-to-file map, the
data-issue summary, A1 to A20 with how to change each, scaling, the Azure mapping, the AI
workspace, open VERIFY items, and what's next. It lists every EXTRA heading as designed, not built,
with where its design is and what the pipeline doesn't do without it. `DEMO.md` is a 10 to 15 minute
script, with a one-minute walkthrough of the AI workspace.

- [x] Done: `README.md` and `DEMO.md` are written.

Added by the section review:
- [x] **T-100** Given a rejected run, when printed, then it says why, and that nothing beyond landing was
  published. Given no database, or one that another program has open, when a command runs, then it says
  so, with no traceback.

Phase 3 then does the self-review against D1 to D7, every DI and the brief's expectations, and a
clean-clone run. It also adds `notes/interview-prep.md`, which stays local.
