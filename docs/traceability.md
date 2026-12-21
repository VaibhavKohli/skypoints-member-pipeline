# Traceability

Each deliverable and each data issue mapped to its design, its files and its tests, and where the build
differs from the design.
- The `T-nnn` cases are in `backlog.md`, and each DQ rule's tests are in `dq_rules.md`.
- `V-nn` items are Snowflake or DuckDB behaviour to confirm (`design.md` §24).
- `/next-tdd-step` updates this file when a step changes the files.
- **Designed, not built:** the cases of the backlog's EXTRA headings: T-025 to T-027, T-031, T-033,
  T-034, T-055, T-056, T-058, T-074, T-075 and T-077 to T-079. Their rows below show where each would
  fit. A file marked *(designed)* isn't built either.

## Deliverables

| D | Deliverable | Design | ADR | Files | Tests |
|---|---|---|---|---|---|
| D1 | DDL for the landing, staging and country tables (Snowflake) | §6, §11, §14 | 0003 | `sql/01_setup.sql`, `sql/02_tables.sql`, `sql/50_country_table_ddl.template.sql`, `sql/51_country_tables_ddl.sql` | T-028, T-062, T-063, T-077, T-079; V-06, V-10 |
| D2 | Staging with Age and Stale_Member | §7, §8, §10 | 0004 | `src/skypoints/parse.py`, `src/skypoints/candidates.py`, `sql/31_member_staging.sql`, `sql/40_member_current.sql`; `sql/15_parse_functions.sql`, `sql/20_type_member_candidates.sql` *(designed)* | T-004 to T-009, T-035 to T-039, T-057, T-095 |
| D3 | Country tables, latest record wins | §9, §10, §11 | 0001, 0004 | `sql/40_member_current.sql`, `sql/55_country_table_refresh.template.sql`, `sql/56_country_tables_refresh.sql`, `seeds/country.csv`, `seeds/country_alias.csv` | T-053 to T-062, T-064, T-065, T-097 |
| D4 | The JSON flattened, and joined to members | §12 | 0001 | `src/skypoints/readers/json_reader.py`, `src/skypoints/candidates.py`, `sql/21_type_redemption_candidates.sql`, `sql/60_redemption.sql`, `sql/70_analytics_views.sql` | T-022, T-023, T-067 to T-073, T-098, T-099 |
| D5 | Validations | §13; `dq_rules.md` | 0002 | `src/skypoints/control.py`, `src/skypoints/header.py`, `src/skypoints/parse.py`, `sql/30_member_dq.sql`, `sql/31_member_staging.sql`, `sql/80_reconciliation.sql`, `sql/81_dq_summary.sql` | every rule's tests in `dq_rules.md`; T-050, T-076, T-096 |
| D6 | Live demo, locally, with no credentials | §15, §18, §19 | 0003 | `tasks.py`, `Makefile`, `src/skypoints/cli.py`, `data/demo/`, `DEMO.md`, `README.md` | T-001, T-024, T-076, T-080, T-081, T-085, T-099 |
| D7 | Billions of records a day | §16, §17, §20 to §23 | 0003, 0004 | `sql/10_stages_and_formats.sql`, `sql/11_copy_into_landing.sql`; `sql/90_tasks.sql`, `sql/99_trial_runbook.sql` *(designed)* | V-02, V-03, V-07 to V-17 |

## Beyond the brief

| What | Why | Design | Files | Tests |
|---|---|---|---|---|
| Analytics views: miles by country, tier and month; stale members by country | the kickoff's reporting ask (the job description's analytics share) | §12, §15 | in `sql/70_analytics_views.sql` *(designed)* | T-074, T-075 |

## Non-negotiables (`AGENTS.md`)

| Non-negotiable | Where | Tests |
|---|---|---|
| No silent coercion: every bad or missing value gets its rule's action and is counted | ADR-0002, `dq_rules.md`, `design.md` §13 | T-050, T-076 |
| An injectable `as_of_date`, stored next to Age and Stale_Member | ADR-0004; `design.md` §4, §8, §10 | T-039, T-057 |
| Idempotent re-runs | ADR-0004; `design.md` §4, §6 | T-030, T-032, T-064, T-066, T-084 |
| Audit columns on every landing, staging and target table | `design.md` §14 | T-028, T-029 |
| Member IDs stay strings | `design.md` §5, §7 | T-009, T-017 |
| No latest-record-wins code before the identity ADR | ADR-0001; the gate in `backlog.md` | T-054 |
| No secrets and no real customer data | `design.md` §21 | none: no credentials exist |

## Data issues

| DI | Handling | Rule or decision | Tests |
|---|---|---|---|
| DI-01 | Map by header name; `Post_Code` is optional (A18) | DQ-02, DQ-04 | T-012, T-020, T-021, T-086 |
| DI-02 | Member ID, scoped per source, is the identity key; a repeated name warns (ADR-0001) | DQ-16, DQ-17, DQ-27 | T-048, T-049, T-056 |
| DI-03 | IDs stay text; length 18 at most | DQ-15 | T-009, T-047 |
| DI-04 | Country reference table and aliases | DQ-12, DQ-13 | T-045, T-060 |
| DI-05 | DOB read as `MMDDYYYY` (A4), strictly | DQ-09 | T-005 |
| DI-06 | Landing keeps raw text; `MMDDYYYY` values are padded | DQ-10 | T-004, T-005, T-029 |
| DI-07 | Column and row reconciliation | DQ-22, DQ-23 | T-050, T-051 |
| DI-08 | Canonical field names (`design.md` §5) | decision | T-002 |
| DI-09 | VARCHAR everywhere; Post Code is VARCHAR(10) (A19) | DQ-15 | T-028, T-047; V-06 |
| DI-10 | Record-type check; control-file counts; reconciliation | DQ-04, DQ-22, DQ-25 | T-021, T-025, T-026, T-050 |
| DI-11 | State kept as received; length 5 at most | DQ-15 | T-047 |
| DI-12 | Flattened; strict dates; duplicates and status checked | DQ-14, DQ-18, DQ-19, DQ-20 | T-022, T-023, T-067, T-068, T-070, T-071 |
| DI-13 | The demo loads the brief's flat file; orphans warn | DQ-21 | T-072, T-073, T-076 |
| DI-14 | Source configs; header checks | DQ-01, DQ-02, DQ-03 | T-002, T-003, T-082, T-088, T-092, T-010 to T-013 |
| DI-15 | The country of a per-country file comes from its config | DQ-12, DQ-13 | T-035 |
| DI-16 | Configs list the columns each source provides; a missing DOB warns | DQ-02, DQ-07 | T-012, T-041 |
| DI-17 | Source-scoped keys (ADR-0001) | DQ-16, DQ-17 | T-035, T-048, T-056 |
| DI-18 | Two Mikes, two keys, two tables (ADR-0001) | DQ-16, DQ-27 | T-049, T-060, T-076 |
| DI-19 | Extraction time from the control file; latest-record-wins ordering (ADR-0001) | decision; DQ-24, DQ-25 | T-027, T-053 to T-055, T-083 |
| DI-20 | The CSV reader handles CRLF | decision | T-014, T-089, T-091 |
| DI-21 | The xlsx reader keeps raw serials; serial-or-ISO parsing; one canonical raw form per row | DQ-09 | T-007, T-016, T-018, T-019, T-087, T-090 |
| DI-22 | Strict parse, no guessing | DQ-09 | T-007, T-043 |
| DI-23 | The `NULL` token becomes NULL; a missing DOB warns | DQ-06, DQ-07 | T-008, T-036, T-041 |
| DI-24 | Integral numbers become integer text | decision | T-017 |
| DI-25 | 7-digit `MMDDYYYY` values padded; length checked before parsing | DQ-09, DQ-10 | T-004, T-006, T-036 |
| DI-26 | `M/D/YYYY`, strict, per source | DQ-09 | T-005 |
| DI-27 | `member_type` mapped; allowed values checked | DQ-14 | T-035, T-046 |

## Where the build differs from the design

`design.md` is the approved design, so these differences are listed here rather than edited into it.

| `design.md` | What was built | Why |
|---|---|---|
| §4: a missing file is rejected, and the others load | The run stops before anything lands. So do an unreadable file, a path listed twice, and a source of the other feed. | The checks that reject one file (DQ-25) aren't built, and stopping is safe (T-084, T-093) |
| §4: `run_context` is written in the prepare step | It is written in transaction 1, with the run log | It belongs with the run it describes |
| §4: a rejected run rolls transaction 2 back | It does, but the run's DQ results and summary are written again | A rejected run has to say why (T-051) |
| §5, §7: DQ-04 checks the flat file | It also checks CSV and xlsx rows, and a quoted line break | Read anyway, such a line could pass for a member (T-086, T-087, T-089) |
| §10: a row uses the later of the feed's date and its record's own | It uses the feed's date | They differ only with the date freeze (C38), which isn't built |
| §11: adding a country is a seed row | Also, a run stops if a country table that the seeds no longer list still holds members | They would stay there, wherever they move (T-097) |
| §12: DQ-20 checks one file | It also checks two files of a delivery with the same feed date and extraction time | The file name would have decided, uncounted (T-098) |
| §12: DQ-11 is for members | It also covers a redemption's `feed_date` and `txn_date` | A feed dated in the future would beat every later correction (T-098) |
| §13: the columns of `dq_result` and `quarantine` | Both have `array_index`, and `quarantine` has no `staged_run_id` | One tells a document's redemptions apart. Only DQ-24, which isn't built, would fill the other. |
| §13: DQ-22 | It also covers redemption files. The country-table count is in `sql/55`. | A static file can't name the tables that `ref.country` lists |
| §18: `sql/10` holds formats and stages | It also creates two SQL functions, for `record_hash` and `raw_json` | COPY's list of functions has neither `SHA2` nor `TRY_PARSE_JSON` (V-14) |
| §24, V-11: a correlated `DELETE` and an `UPDATE` | The refresh uses `NOT IN`, and the recompute is a MERGE | Both are simpler to run on two engines |

## Files

```text
config/sources.toml                 source configs (design §5)
seeds/                              country.csv, country_alias.csv, allowed_value.csv
src/skypoints/
  cli.py, __main__.py               python -m skypoints: run, demo, show, reset, render-snowflake
  config.py                         source configs
  rules.py                          reason codes and actions of the rules Python applies
  control.py                        control files (T-083; DQ-25 would go here)
  header.py                         header checks (DQ-01 to DQ-03)
  readers/                          records.py, csv_reader.py, xlsx_reader.py, flat_reader.py,
                                    json_reader.py (DQ-04, DQ-18)
  parse.py                          dates, null tokens, IDs (DQ-06, DQ-09, DQ-10)
  landing.py                        raw records and audit columns
  candidates.py                     typing into candidates (DQ-19)
  db.py                             DuckDB, DDL translation, run_context, running SQL files
  pipeline.py                       one delivery, end to end (design §4)
  runlog.py                         run log, file registry (T-084; DQ-26 would go here)
  render.py                         seeds, templates and generated Snowflake files
sql/                                01 to 81 (design §18, without 15, 20 and 90 to 99)
tests/                              test_*.py, support.py, cases/*.csv, golden/
data/demo/                          README.md and four delivery folders (design §15)
tasks.py, Makefile, pyproject.toml, .github/workflows/ci.yml
README.md, DEMO.md
```
