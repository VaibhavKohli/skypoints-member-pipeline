# SkyPoints member pipeline

A data pipeline for an airline loyalty programme. It loads member files from several sources, checks
them, keeps the latest record per member, and splits the members into one table per country. It also
flattens a JSON feed of mileage redemptions and joins it to the members.

It runs locally on DuckDB with no credentials. The business rules are Snowflake SQL files that DuckDB
runs unchanged.

> **On Snowflake, this has run only without input data.** The shared SQL is tested on DuckDB. Every SQL
> file except `sql/11` has also run on a Snowflake trial account. `sql/11` loads the files, so no result
> on real data has been checked there. [Open VERIFY items](#open-verify-items) lists what is open and what
> is cleared.

## Run it

You need Python 3.11 or later and Git. Nothing else.

```
git clone https://github.com/VaibhavKohli/skypoints-member-pipeline.git
cd skypoints-member-pipeline
python tasks.py setup     # creates .venv and installs four pinned packages
python tasks.py demo      # runs the demo deliveries and prints the results
python tasks.py check     # ruff, mypy and pytest
```

On Linux and macOS, `make setup`, `make demo` and `make check` do the same. The database is
`out/skypoints.duckdb`, and `python tasks.py clean` removes it.

To run one delivery or look at a table:

```
.venv/bin/python -m skypoints run data/demo/members_20220913/control.json
.venv/bin/python -m skypoints show core.table_india
```

On Windows the interpreter is `.venv\Scripts\python`.

[`DEMO.md`](DEMO.md) is the script for the live demo.

## The problem

- Members of a global programme are in one place, and the owner wants them split by country.
- Two feeds arrive daily: a flat file of member profiles, and partner JSON with redemptions.
- A member who moves country must leave the old table and appear in the new one.
- `Age` and `Stale_Member` (more than 90 days since the last flight) are derived.
- The design must hold for billions of records a day.

The inputs are messy on purpose. The three sample files have three different schemas and three date
formats, and they reuse the same member IDs for different people.
[`docs/requirements.md`](docs/requirements.md) has the full list, with evidence.

## How it works

```mermaid
flowchart LR
  D["Delivery<br/>control.json + files"] --> L[("landing<br/>raw records")]
  L --> C[("candidates<br/>typed, with raw text")]
  C -->|"passes the rules"| S[("staging.member<br/>Age, Stale_Member")]
  C -->|"fails a rule"| Q[("dq.quarantine")]
  S --> M[("core.member_current<br/>latest record per member")]
  M --> T[("core.table_&lt;country&gt;")]
  C --> R[("core.redemption<br/>one row per transaction")]
  R --> V["core.v_redemption_member"]
  M --> V
```

A **delivery** is a `control.json` plus the files it lists. One run processes one delivery:

1. **Prepare.** Create the tables, load the reference data and check the source configs.
2. **Land.** Keep every record as received, with its source file, row number, load time and hash.
3. **Process,** in one transaction: type the records, apply the rules, quarantine or stage each one,
   keep the latest record per member, refresh the country tables, and reconcile the counts.
4. **Commit or roll back.** If the counts don't reconcile, nothing beyond landing is published.

Every run writes a run log and a DQ summary with a count for every rule.

Four decisions shape the design:

| Decision | In short |
|---|---|
| [ADR-0001](docs/adr/0001-member-identity-and-latest-record.md) | Each source says whether its member IDs are global or local. "Latest" is the file's extraction time. Load order never decides. |
| [ADR-0002](docs/adr/0002-field-value-actions.md) | An unreadable value quarantines the record. It is never replaced with a silent NULL. |
| [ADR-0003](docs/adr/0003-one-home-for-business-logic.md) | The business rules live once, as SQL that DuckDB and Snowflake both run. |
| [ADR-0004](docs/adr/0004-business-date-and-derived-columns.md) | Age and Stale_Member move with the feed's business date, even when a member has no new record. |

## Where each deliverable is

| Deliverable | Files |
|---|---|
| **D1.** Snowflake DDL for the landing, staging and country tables | [`sql/01_setup.sql`](sql/01_setup.sql), [`sql/02_tables.sql`](sql/02_tables.sql), [`sql/50_country_table_ddl.template.sql`](sql/50_country_table_ddl.template.sql), [`sql/51_country_tables_ddl.sql`](sql/51_country_tables_ddl.sql) |
| **D2.** Staging with `Age` and `Stale_Member` | [`sql/31_member_staging.sql`](sql/31_member_staging.sql); typing in [`parse.py`](src/skypoints/parse.py) and [`candidates.py`](src/skypoints/candidates.py) |
| **D3.** Country tables, latest record wins | [`sql/40_member_current.sql`](sql/40_member_current.sql), [`sql/55_country_table_refresh.template.sql`](sql/55_country_table_refresh.template.sql), [`sql/56_country_tables_refresh.sql`](sql/56_country_tables_refresh.sql), [`seeds/country.csv`](seeds/country.csv) |
| **D4.** The JSON flattened, and its join to members | [`sql/60_redemption.sql`](sql/60_redemption.sql), [`sql/70_analytics_views.sql`](sql/70_analytics_views.sql); on Snowflake, [`sql/21_type_redemption_candidates.sql`](sql/21_type_redemption_candidates.sql) |
| **D5.** Validations | [`docs/dq_rules.md`](docs/dq_rules.md), [`sql/30_member_dq.sql`](sql/30_member_dq.sql), [`sql/80_reconciliation.sql`](sql/80_reconciliation.sql), [`sql/81_dq_summary.sql`](sql/81_dq_summary.sql), [`header.py`](src/skypoints/header.py) |
| **D6.** Live demo | `python tasks.py demo`, [`DEMO.md`](DEMO.md), [`data/demo/`](data/demo/README.md) |
| **D7.** Billions of records a day | [Scaling](#scaling) below, [`docs/design.md`](docs/design.md) §16 and §17, [`sql/11_copy_into_landing.sql`](sql/11_copy_into_landing.sql) |

[`docs/traceability.md`](docs/traceability.md) maps every deliverable and data issue to its tests.

**How the redemptions join to members (D4).** The feed has one key, `member_id`, and no country or name.
`core.v_redemption_member` joins it to members with global IDs and shows the member's current country and
tier:

```sql
FROM core.redemption AS r
LEFT JOIN core.member_current AS m ON m.key_scope = 'GLOBAL' AND m.member_id = r.member_id
LEFT JOIN ref.country AS c ON c.iso3 = m.country_code
```

A redemption whose member isn't known is kept, marked `is_orphan` and counted. After a member moves, all
their redemptions show the new country.

## What was wrong with the data

27 issues are registered, each with file, row and value, in [`docs/data_issues.md`](docs/data_issues.md).
The ones that change results:

| Issue | Example | What the pipeline does |
|---|---|---|
| The same ID means different people | ID `1` is Mike (AUS), Sam (USA) and Vikas (IND) | Keys carry the source: `AUS:1`, `USA:1`, `IND:1` |
| A lost leading zero | USA `1052022`, which Python's `strptime` reads as 5 October | Padded to 5 January 2022, and counted |
| An impossible date | AUS row 3: enrolled `2021-13-13` | Quarantined, with the raw value |
| `NULL` as text | AUS cell D2, a date of birth | Turned into a real NULL, counted, and the missing DOB warns |
| Dates stored as Excel serials | AUS `44692` | Read as 2022-05-11 |
| Mixed country codes | `AU`, `PHIL` next to `USA`, `IND`, `CAN` | Mapped to `AUS` and `PHL`, and counted |
| No column says how recent a row is | All three samples | The control file gives each file's extraction time |
| The brief's staging example loses `Agent_Name` in 4 of 5 rows | Same row count, so easy to miss | Column counts are reconciled, and a loss rejects the run |
| The layout has `Post_Code`, but the sample header doesn't | Reading by position would shift DOB | Columns are mapped by name, and the missing one warns |

23 of the 27 designed rules are built, across both feeds. On the first demo delivery they find 1 invalid
date, 4 padded dates, 4 missing birth dates, 2 country aliases, 1 null token and 1 missing column.

## Assumptions, and how to change each

These are working decisions. The questions we would ask first are in
[`docs/requirements.md`](docs/requirements.md) §10. A loaded file is skipped, so most changes need a fresh
start: `python -m skypoints reset`, then every delivery again.

| # | Assumption | To change it |
|---|---|---|
| A1 | The three samples are per-country extracts, and the country comes from the file | `country` in `config/sources.toml` |
| A2 | Flat-file and JSON member IDs are global; AUS, USA and IND IDs are local | `key_scope` in `config/sources.toml`. The JSON always joins to global members: that is in `sql/60` and `sql/70`. |
| A3 | "Latest" is the extraction time, then last flight date, then file and row | `ORDER BY` in `sql/40_member_current.sql` |
| A4 | The flat file's DOB is MMDDYYYY | `date_format` in `config/sources.toml`. Day-first (DDMMYYYY) also needs a new format in `config.py` and `parse.py`. |
| A5 | 7-digit USA dates lost a leading zero | `parse_date` in `parse.py` |
| A6 | Post Code is optional text | its length in `sql/02_tables.sql`, `sql/30_member_dq.sql` and `sql/50_country_table_ddl.template.sql` |
| A7 | `AU` means `AUS`, and `PHIL` means `PHL` | `seeds/country_alias.csv` |
| A8 | Tables are named `table_<country name>` | `table_name` in `seeds/country.csv`; the `table_` prefix is checked in `render.py`. If the old table has members, a run stops until it is dropped. |
| A9 | Stale means strictly more than 90 days; no flight date gives NULL | `sql/31` and `sql/40` |
| A10 | Age is completed years; a 29 February birthday counts from 1 March | `sql/31` and `sql/40` |
| A11 | Tiers are `GLD`, `SLV` and `PLT`; others warn | `seeds/allowed_value.csv` |
| A12 | Active Member is `A` or `I`; others warn | `seeds/allowed_value.csv` |
| A13 | `Individual or Corporate` is a member type, `I` or `C` | `config/sources.toml`, `seeds/allowed_value.csv` |
| A14 | The JSON is one document per line, or one array; `txn_id` identifies a redemption | `readers/json_reader.py`, `sql/60_redemption.sql` |
| A15 | `Flight_Date` means the last flight date | the column mapping in `config/sources.toml` |
| A16 | Every member is routed, active or not | a filter in `sql/55_country_table_refresh.template.sql` |
| A17 | Member files hold changes only: a missing member is unchanged, never deleted | a new rule for absent members (ADR-0004) |
| A18 | The Post Code column would be called `Post_Code` | `config/sources.toml` |
| A19 | Post Code is up to 10 characters | the same three files as A6 |
| A20 | Extraction times carry a UTC offset | `control.py`; a time without one stops the run |

After changing a seed or a template, run `python -m skypoints render-snowflake`. A test fails if the
generated SQL is stale. `python` here is the one in `.venv`, as [above](#run-it).

**To add a country,** add a row to `seeds/country.csv`. The next run creates its table, and new deliveries
fill it. Records already quarantined for that country have to be sent again. **To add a source** in a
known format, add a table to `config/sources.toml`.

## Scaling

This is the design for Snowflake. Of it, the load, the flattening and the shared SQL are written; pipes
and tasks aren't. Members number in the millions, so the volume is mostly redemptions.

- **Ingest.** Files land in cloud storage, and Snowpipe loads them with COPY INTO. Landing is
  append-only.
- **Work on what changed.** The row, key and staging rules are set-based and read only the current run's
  rows. Members are looked up again only if this run staged them.
- **What still reads whole tables:**
  - when the business date moves, every member row is rewritten, once a day;
  - each member run compares the country tables with the current members;
  - each redemption run counts orphans over every redemption. This is the one that would hurt at
    billions of rows. The first change would be to keep a table of open orphans and re-check only those.
- **Cluster** staging by business date, current members by country and redemptions by transaction date.
- **If the redemption MERGE gets expensive,** switch to an append-only history with a view of the latest
  version.
- **Replays are safe.** The result doesn't depend on load order, and a repeated file is skipped.

The local typing step is Python, one record at a time, and it doesn't scale. For redemptions the Snowflake
version is written (`sql/21`). For members it is designed, not built.
[`docs/design.md`](docs/design.md) §16 has the detail.

## Azure mapping

| Here | On Azure |
|---|---|
| `data/` | ADLS Gen2, one folder per source and date, read through a Snowflake external stage |
| `python -m skypoints run` | Event Grid starts Snowpipe; the control file's arrival starts the run in Azure Data Factory |
| The xlsx reader | The same function, in an Azure Function activity: Snowflake can't load .xlsx |
| Shared SQL on DuckDB | The same files on Snowflake, with `EXECUTE IMMEDIATE FROM` a stage |
| No secrets | Key Vault, and key-pair authentication |
| The printed run log | Run log and DQ summary tables, with Azure Monitor alerts |

## Designed, not built

These were cut to deliver D1 to D7 end to end first. Each is in [`docs/backlog.md`](docs/backlog.md),
tagged EXTRA.

| What | Where it is designed | What the pipeline does without it |
|---|---|---|
| Control-file checks: SHA-256, row count, unlisted files (C11; DQ-25, DQ-26) | `design.md` §4, ADR-0004 | It doesn't notice a hash or row count that differs, or a file in the folder that the control file doesn't list. It does stop on a missing file, a time without an offset, or a loaded path with new content. |
| Same-time country conflicts, and a global ID with a new name (C23; DQ-24, DQ-17) | ADR-0001 | One record wins, the same one in any load order, but nothing flags the conflict |
| Freezing the business date when a file is rejected (C38) | ADR-0004 | The date moves, and the DQ summary shows the rejected file |
| Reporting views: miles by country, tier and month; stale members by country (C39) | `design.md` §12 | A `GROUP BY` answers both: over the join view for miles, and over `core.member_current` for stale members |
| Lints for the shared SQL and the file headers (C14, C40) | `design.md` §18, `.claude/rules/sql.md` | A reviewer checks the SQL against the same lists |
| A redemption file that is one JSON array, on Snowflake (A14) | `sql/11` | It loads locally. On Snowflake, only one document per line works. |
| Member typing on Snowflake (C33) | `design.md` §7 | Members are typed by Python only, so the member path doesn't run end to end on Snowflake |
| Tasks and pipes, the trial runbook, and the xlsx export (C34) | `design.md` §16, §22 | Nothing runs a whole delivery on Snowflake. A person would have to write the run context and run log by hand, and AUS.xlsx can't load without the export. |
| Generated parity checks between the engines (C35) | ADR-0003 | The case tables and golden files run on DuckDB only |

Where the build differs from the approved design, and why, is in
[`docs/traceability.md`](docs/traceability.md#where-the-build-differs-from-the-design).

## Open VERIFY items

DuckDB can't prove these. The checks to run on a Snowflake account are in
[`docs/design.md`](docs/design.md) §24, and in the `VERIFY` notes at the top of the SQL files.

| Item | What to confirm |
|---|---|
| `sql/21` to `81` | The results on real data. No file has been loaded on Snowflake yet. |
| V-02, V-03 | Raw lines from a CRLF file keep no `\r`, and row numbers are physical line numbers |
| V-07 | A stage's directory table gives MD5, not SHA-256 |
| V-08 | `EXECUTE IMMEDIATE FROM` a stage runs a shared file unchanged, inside a transaction too. So far, the files have only been pasted. |
| V-12 | Replacing a stage that a pipe reads stops the pipe |
| V-14 | COPY accepts the two SQL functions that wrap `SHA2` and `TRY_PARSE_JSON`, and session variables in its `SELECT` and `FILES` |
| V-15, V-16 | For the parts not built: splitting member lines, and the parity checks |
| V-17 | MERGE's result row can feed the row counts |
| `sql/02`, `sql/51` | Running them again keeps the rows of a table that holds data |
| `sql/11` | Names in the scripting block, a blank line, and staging a file twice |
| `sql/21` | What `PARSE_JSON`, `IS_INTEGER` and `FLATTEN` do with odd input, such as `12000.0`, `NaN` or a stray comma |

V-01 is cleared: DuckDB 2.0.1 runs `MERGE` as Snowflake SQL writes it.

### Cleared on a Snowflake trial account, 2026-12-21

- **V-04:** `TRY_TO_DATE('6/15/2022', 'MM/DD/YYYY')` gave 2022-06-15, and
  `TRY_TO_DATE('2021-13-13', 'YYYY-MM-DD')` gave NULL.
- **V-05:** `DATEDIFF('year', ...)` from 2020-12-31 to 2021-01-01 gave 1: it counts boundaries.
- **V-06:** `LENGTH('a'::CHAR(5))` gave 1: `CHAR` isn't padded.
- **V-09, in part:** `SYSDATE()` is a `TIMESTAMP_NTZ`. That it is UTC rests on Snowflake's documentation.
- **V-10:** with no input data, `sql/21`, `30`, `31`, `40`, `56`, `60`, `80` and `81` ran in one
  transaction. It was still open after the last file, and after a rollback `control.feed_state` and
  `dq.dq_summary` were empty again. So these files hold no DDL.
- **V-11:** on empty tables, the country refresh ran, with its `DELETE ... NOT IN`. So did the two MERGEs
  that also read their target (`sql/40`, `sql/60`).
- **V-13:** `ORDER BY x DESC` put NULL first, which is why every sort key states its NULL order.
- **`sql/31`, `sql/40`:** `'2022-09-14'::DATE - '2022-06-15'::DATE` gave 91, a number of days.
  Stale_Member depends on it.
- **`sql/01`, `02`, `03`, `51`, `70`:** each ran twice, and the second run duplicated nothing. `sql/10`
  also ran twice.

## The AI workspace

Claude Code wrote most of this repo under rules that are in the repo:

- [`AGENTS.md`](AGENTS.md): the goal, the non-negotiables and the workflow.
- [`.claude/rules/`](.claude/rules): Python and SQL standards, loaded when a matching file is touched.
- [`.claude/commands/`](.claude/commands): planning and building are separate commands that only the owner
  can run.
- [`.claude/agents/reviewer.md`](.claude/agents/reviewer.md): an independent, read-only reviewer that sees
  each section's diff and its test cases, never an explanation.
- [`.claude/settings.json`](.claude/settings.json): commands that could rewrite history or throw work away
  are blocked.

Work is test-first, with one logical change per commit. The four headline cases have their failing test
committed on its own, before the code. [`docs/AI_USAGE.md`](docs/AI_USAGE.md) records what was accepted,
what was rejected, and the mistakes.

## What's next

1. Load files on the Snowflake trial account with `sql/11`, check the results on real data, and clear the
   VERIFY items that are still open.
2. Build the control-file checks (C11). They are the cheapest protection against a truncated file.
3. Type members on Snowflake (C33), then generate the parity checks (C35).
4. Add member history, so a redemption can count toward the country the member lived in at the time.

[`docs/design.md`](docs/design.md) §26 has the longer list.
