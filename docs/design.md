# Design

Phase 1. This document shows how the pipeline meets D1 to D7 (`requirements.md` §2).
- Decisions with lasting consequences are ADRs (`docs/adr/`).
- The validation rules are in `dq_rules.md`, and the build order is in `backlog.md`.
- `traceability.md` links each deliverable and data issue to its design, files and tests.
- The README lists what is designed here but not built ("Designed, not built"), and
  `traceability.md` lists where the build differs.

**Labels:**
- **Decision:** made in Phase 1, and approved by the owner on 2026-12-20.
- **Assumption:** A-nn, listed in `requirements.md` §9.
- **O-nn:** a question raised in Phase 1, decided on 2026-12-20 (§25).
- **VERIFY:** V-nn, Snowflake or DuckDB behaviour to confirm (§24).

## 1. Summary

**Member deliveries.** A member delivery is a control file plus its files: the SkyPoints flat
file and the per-country extracts (AUS.xlsx, USA.csv, IND.csv). The pipeline:
1. checks the files against the control file;
2. lands every record raw;
3. types and validates each record;
4. stages it with Age and Stale_Member;
5. keeps the latest record per member;
6. copies each member into their country's table.

**Redemption deliveries** (JSON) are landed raw, flattened to one row per transaction, upserted
by `txn_id`, and joined to the member's current country.

**Every run** records each rule's results, and writes a run log and a DQ summary with a count per
rule.

**Decision (ADR-0003):** the business rules are SQL that runs unchanged on DuckDB (demo, tests,
CI) and Snowflake (production). Reading files and typing values is engine-specific: Python
locally, COPY INTO plus typing SQL on Snowflake.

The demo, step by step (§15):
1. Delivery 1 (business date 2022-09-13) puts 13 members in five country tables. Jonnathan is
   quarantined. Vikas is not stale: his last flight was 90 days ago. 10 of the 13 members are
   stale.
2. Delivery 2 (2022-09-14) is one synthetic record:
   - Vikas becomes stale, with no new record of his own;
   - Elena moves from `Table_United_States` to `Table_India`;
   - India's stale count goes from 3 of 4 to 5 of 5.
3. Two redemption feeds: Elena's miles count toward India, and RX10092 goes from `PENDING` to
   `COMPLETED`. India's PLT miles for January 2024 go from 12000 completed and 5000 pending to
   17000 completed.
4. Delivery 1 is run again: four files are skipped and nothing is written.

## 2. Layers and data flow

| Layer | Tables | What they hold | Written by |
|---|---|---|---|
| Control | `control.run_context`, `run_log`, `run_file`, `run_layer_count`, `feed_state` | the current run's parameters; one row per run, per file, and per table written | orchestrator, shared SQL |
| Landing | `landing.member_record`, `landing.redemption_record` | every physical record as received (header included), plus file metadata | engine-specific |
| Candidates | `staging.member_candidate`, `staging.redemption_candidate` | this run's records, typed, with their raw values | engine-specific typing |
| Staging | `staging.member` | every accepted member record, typed, with Age and Stale_Member at its delivery's business date: the history | shared SQL |
| Quarantine | `dq.quarantine` | withheld records, with rule, reason and raw values | shared SQL |
| Conformed | `core.member_current` | one current row per member, with Age and Stale_Member at the feed's business date | shared SQL |
| Country targets | `core.table_<country>` | the conformed rows of one country | shared SQL (template) |
| Redemptions | `core.redemption` | one current row per `txn_id` | shared SQL |
| Analytics | `core.v_redemption_member`, `core.v_miles_by_country_tier_month`, `core.v_stale_members_by_country` | redemptions with the member's current country (the D4 join); miles by country, tier and month; stale members by country | shared SQL (views) |
| DQ | `dq.dq_result`, `dq.dq_summary` | every rule result, and a count per rule per run | both |
| Reference | `ref.country`, `ref.country_alias`, `ref.allowed_value` | country codes, table names, allowed values (from `seeds/`) | seeds |

```mermaid
flowchart LR
  subgraph D["Delivery"]
    CF["control.json<br/>business date, and per file:<br/>rows, SHA-256, extracted_at"]
    MF["member files<br/>flat file, CSV, xlsx"]
    JF["redemption JSON"]
  end
  subgraph E["Engine-specific<br/>Python locally<br/>COPY INTO and typing SQL on Snowflake"]
    FC["file checks<br/>DQ-01 to 03, DQ-25, DQ-26"]
    L[("landing.member_record<br/>landing.redemption_record")]
    T["typing<br/>DQ-04, 06, 09, 10, 18, 19"]
    C[("staging.member_candidate<br/>staging.redemption_candidate")]
  end
  subgraph S["Shared SQL<br/>DuckDB locally<br/>Snowflake in production"]
    Q[("dq.quarantine")]
    SM[("staging.member<br/>Age, Stale_Member at<br/>the delivery's date")]
    MC[("core.member_current<br/>latest record wins<br/>Age, Stale_Member at the feed's date")]
    CT[("core.table_* (one per country)")]
    R[("core.redemption")]
    V["core.v_redemption_member<br/>and the analytics views"]
    LOG[("dq.dq_summary<br/>control.run_log")]
  end
  CF --> FC
  MF --> FC
  JF --> FC
  FC --> L --> T --> C
  C -->|"DQ-05 to 17, 24, 27"| SM
  C --> Q
  SM --> MC --> CT
  C -->|"DQ-20, 21"| R
  R --> V
  MC --> V
  SM -.->|"DQ-22, DQ-23"| LOG
```

## 3. The single source of truth

- **Decision.** `core.member_current` is the single source of truth for members: one row per
  `member_key` (ADR-0001).
- The country tables are copies built only from `core.member_current`, never from staging
  (`AGENTS.md`).
- `staging.member` is the typed history. `core.member_current` can be rebuilt from it for any
  key, which is how latest record wins handles late and out-of-order deliveries.
- `landing.*` is the raw record of what arrived. Nothing downstream reads landing except typing
  and reconciliation.
- Redemptions: `core.redemption` is their source of truth. The join reads `core.member_current`.

## 4. Deliveries, control files and runs

**Decision (ADR-0004).** A delivery is one control file plus the files it lists. One run
processes one delivery, and the run's `as_of_date` is the delivery's business date.

```json
{
  "delivery_id": "members-20220913",
  "feed": "members",
  "business_date": "2022-09-13",
  "files": [
    {"path": "data/samples/USA.csv", "source": "USA", "extracted_at": "2022-09-13T18:00:00Z",
     "rows": 3, "sha256": "f0f2817de311c0ce352182814938b20484713c7d5a4287b9a11b875db3300f05",
     "label": "sample, untouched"}
  ]
}
```

- **`path`** is relative to the inbox root: the repo root locally, the stage root on Snowflake.
  This exact string is the `source_file` audit value on both engines. On Snowflake, the
  orchestrator (or, on the trial, the runbook) supplies it from the control file. It is never
  `METADATA$FILENAME`, which can name a converted file (§22).
- **`rows`** counts data records:
  - CSV: lines after the header;
  - xlsx: rows after the header row;
  - flat file: `D` records;
  - JSON: documents.
- **`extracted_at`** is ISO 8601 with an offset. The demo uses UTC (`Z`).
- **In production the source system sends the control file. In the demo we write it.** It is the
  control file DI-10 recommends.

**File checks, before any record is processed:**

| Check | Action | Rule |
|---|---|---|
| The control file itself can't be read, or lacks `business_date` or `files` | reject the run | DQ-25 `CONTROL_INVALID` |
| A listed file is missing | reject the file | DQ-25 `CONTROL_FILE_MISSING` |
| The SHA-256 or the data-record count differs from the entry | reject the file | DQ-25 |
| The delivery folder holds a file the control file doesn't list (the control file itself is exempt) | reject that file | DQ-25 `FILE_NOT_IN_CONTROL` |
| `extracted_at` has no offset, and the source declares no zone | reject the file | DQ-25 `CONTROL_TIMESTAMP_INVALID` |
| The same path and SHA-256 were loaded by a succeeded run | skip the file (not a DQ failure; logged) | none |
| The same path was loaded with another SHA-256 | reject the file, unless the earlier copy was rejected | DQ-26 `FILE_NAME_REUSED` |
| The source is unknown, or the header fails | reject the file, or warn | DQ-01 to DQ-03 |

**Run lifecycle:**
1. **Prepare.** Run every DDL statement first, outside any transaction:
   - `sql/02_tables.sql`, and the country DDL rendered for every seed row, a new one included;
   - the views (`sql/70`) and, on Snowflake, the parsing functions (`sql/15`).

   Then load the reference data, and write `control.run_context`:
   - `run_id`: `R0001`, `R0002` and so on, a sequence per database;
   - `feed` and `delivery_id`;
   - `as_of_date`: the business date;
   - `run_ts`: the UTC clock, read once at the start, and injected by tests.
2. **Transaction 1.** Run the file checks. Land every listed file that is present and not
   already loaded, together with `control.run_file`. A rejected file stops after landing; its
   raw records stay there.
3. **Transaction 2**, DML and queries only. Type the records into candidates, with the parse
   rules' results (§7). Then run the shared SQL in this order:
   1. the row and key rules;
   2. quarantine and staging;
   3. DQ-24 and DQ-17;
   4. the feed's business date;
   5. `core.member_current`;
   6. the country tables, or, for a redemption delivery, the redemption upsert;
   7. reconciliation;
   8. the DQ summary.

   If reconciliation fails, transaction 2 rolls back: the run is `REJECTED`, nothing is
   published, and landing keeps the raw records.
4. Write the run's status and counts (§13).

**Why all DDL runs in the prepare step.** On Snowflake, any DDL (`CREATE`, `ALTER`, `DROP`, a
`CREATE ... AS SELECT`, a temporary table) commits the open transaction implicitly. The
statements after it then autocommit one by one, so a later rollback would undo nothing.
- DuckDB allows DDL inside a transaction, so local tests can't catch this.
- So the files that run in a transaction hold DML and queries only. Their header says
  `Runs in: transaction 1` or `Runs in: transaction 2`, and a lint test checks them (T-034).
- Work tables are CTEs or run-keyed tables, never temporary tables.
- In a Snowflake task, transaction 2 is an explicit `BEGIN TRANSACTION ... COMMIT`, because
  tasks run with AUTOCOMMIT on.
- On the trial account, V-10 checks that a forced rollback leaves every table unchanged.

**Re-runs.**
- Running the same delivery again skips every file and writes nothing. Its run log shows zero
  rows inserted or updated in every table (T-064).
- Re-running after a rejected run lands nothing twice. So does re-sending a byte-identical file
  whose earlier copy was rejected. Landing inserts only rows it doesn't have yet (§6), and
  typing reads a file's rows by (`source_file`, `file_sha256`). The final tables then equal a
  clean first run (T-066).

## 5. Sources and readers

**Decision.** Each source is described in `config/sources.toml`: format, key scope, country,
column mapping, mandatory flags and date formats. Fields are mapped by header name, never by
position (DI-01, DI-14). A new source that fits an existing format is a configuration change.

| Source | Format | `key_scope` | Country | Date formats |
|---|---|---|---|---|
| `FLAT` (SkyPoints member file, brief p.1–2) | pipe-delimited, leading pipe, `H`/`D` records | global | the `Country` field of each record | Enrollment and Last Flight `YYYYMMDD`; DOB `MMDDYYYY` (A4) |
| `AUS` (`AUS.xlsx`) | xlsx, sheet `Sheet1` | source | `AUS`, from config | `EXCEL_OR_YYYY-MM-DD` (DI-21) |
| `USA` (`USA.csv`) | CSV, CRLF | source | `USA`, from config | `MMDDYYYY`, 7-digit values padded (A5) |
| `IND` (`IND.csv`) | CSV, CRLF | source | `IND`, from config | `M/D/YYYY` (DI-26) |
| `REDEMPTIONS` (partner JSON, brief p.2) | JSON, one document per line; a top-level array is also accepted (A14) | global | none (DI-12) | `feed_date`, `txn_date`: `YYYYMMDD` |

Canonical member fields, with the brief's layout positions (p.2):
- `member_name` (1), `member_id` (2), `enrollment_date` (3), `last_flight_date` (4);
- `tier_code` (5), `agent_name` (6), `state` (7), `country` (8);
- `post_code` (9), `dob` (10), `active_member` (11);
- `member_type`, from IND's `Individual or Corporate` (A13).

These names replace the brief's staging example (`Mem_Id`, `County`, `FLAG`; DI-08).

Mapping notes:
- **Flat file.** The header names are `Member_Name`, `Member_Id`, `Enrollment_Date`,
  `Last_Flight_Date`, `Tier_Code`, `Agent_Name`, `State`, `Country`, `DOB` and `Is_Active`
  (brief p.2). Post Code is configured as `Post_Code`, which is optional and absent from the
  sample header (A18, DQ-02).
- **AUS:** `Unique ID`, `Member Name`, `Tier Type`, `Date of Birth`, `Date of Enrollment`,
  `Date of Flight`.
- **USA:** `ID`, `Name`, `TierCode`, `EnrollmentDate`, `FlightDate`. It has no DOB column, so
  USA members have no DOB (DI-16).
- **IND:** `ID`, `Name`, `DOB`, `TierCode`, `EnrollmentDate`, `Individual or Corporate`,
  `Flight Date`.
- **Null tokens:** `NULL` and the empty value (DQ-06).

**Readers.** A reader turns a file into physical records and does no typing:
- **CSV:** the standard `csv` module, which handles CRLF line endings (DI-20).
- **Flat file:** split on `|`. The reader checks the empty first field and the record type
  (DQ-04).
- **xlsx:** the standard library (`zipfile`, `xml.etree`), as in Phase 0. It returns each cell's
  stored text:
  - date serials stay digits (`44692`);
  - integral numbers are integer text (`1`, not `1.0`; DI-24);
  - shared strings are resolved;
  - the workbook's date system is read too (1900 unless `date1904` is set).
- **JSON:** the standard `json` module. Each line is one document; an array file gives one
  document per element.

## 6. Landing

**Decision.** Landing keeps one row per physical record, header records included, with the raw
text whole:
- `raw_record`: the line without its terminator. For xlsx, it is the row's canonical raw form:
  its cell texts as a JSON array on one line (for example
  `["1","Mike","PLT","NULL","44692","44774"]`).
  - One function writes it, for landing and for `xlsx-export`, so the record hash is the same
    on both engines (§22).
  - A comma needs no escaping inside a JSON string. A double quote becomes `\"` and a line
    break becomes `\n`, so every row stays on one line.
- Columns of `landing.member_record`: `run_id`, `delivery_id`, `source_id`, `source_file`,
  `file_sha256`, `file_row_number`, `raw_record`, `extracted_at`, `business_date`, `load_ts`,
  `record_hash`.
- `landing.redemption_record` has the same columns, plus `raw_json` (VARIANT). `raw_json` is NULL
  when the line isn't valid JSON, so an invalid document is kept for quarantine (DQ-18). This
  also meets `AGENTS.md`: JSON is stored as VARIANT.
- `file_row_number` is:
  - the physical line number, with the header as 1 (CSV, flat file);
  - the sheet row number (xlsx);
  - the line number, or the element's position in an array (JSON).

  These are the numbers `data_issues.md` cites.
- `record_hash` is the SHA-256 (hex) of `raw_record` in UTF-8.
- Rows are unique by (`source_file`, `file_sha256`, `file_row_number`). Neither engine enforces
  that: Snowflake doesn't enforce UNIQUE, and the DuckDB translation drops constraints. So
  landing inserts only rows whose key isn't there yet. Landing is never updated or deleted.
- Typing reads a file's landing rows by (`source_file`, `file_sha256`), not by `run_id`. On
  Snowflake, COPY INTO's load metadata (kept 64 days) skips a file it has already loaded, so a
  re-run lands nothing there, and the rows from the first attempt are the ones typed. Both
  engines then agree.

Nothing is dropped: unexpected columns (DQ-03), malformed records (DQ-04) and invalid JSON
(DQ-18) all stay in landing.

## 7. Typing and candidates

**Decision.** Typing turns each data record into a candidate. A candidate holds:
- `member_key` (ADR-0001);
- each canonical field, typed, next to its raw text (`dob_raw`, `dob`);
- the audit columns.

Typing writes the parse rules' results to `dq.dq_result`. It never drops a record: a record it
can't type still becomes a candidate, with a quarantine result. This step is engine-specific:
- **locally:** `src/skypoints/candidates.py`;
- **on Snowflake:** `sql/20_type_member_candidates.sql`, which uses the parsing functions in
  `sql/15_parse_functions.sql`, and `sql/21_type_redemption_candidates.sql`, which parses its
  `YYYYMMDD` dates inline.

| Format | Accepts | Notes |
|---|---|---|
| `YYYYMMDD` | exactly 8 digits | never padded (DQ-10): `2010112` is invalid |
| `MMDDYYYY` | 8 digits; 7 digits get one leading zero (DQ-10) | the length is checked before parsing: `strptime` would read `1052022` as 5 October (DI-25) |
| `M/D/YYYY` | a 1- or 2-digit month and day, and a 4-digit year | IND (DI-26) |
| `EXCEL_OR_YYYY-MM-DD` | all digits: an Excel serial in the workbook's date system; otherwise `YYYY-MM-DD` | AUS (DI-21). In the 1900 system, serial n from 61 up is 1899-12-30 plus n days (61 is 1900-03-01). Only serial 60 is Excel's fictitious 1900-02-29; serials 1 to 59 are real dates, 1900-01-01 to 1900-02-28, counted from 1899-12-31. Serials 1 to 60 are rejected anyway, as a decision: no member date falls in early 1900. In the 1904 system, serial n is 1904-01-01 plus n days, with no leap-year bug (`43230` is 2022-05-11). |

Every parse is strict. A date that doesn't exist (`2021-13-13`) is `INVALID_DATE` (DQ-09); it is
never rolled over to a valid one. Dates stay DATE values end to end (§20).

On Snowflake, typing splits a flat-file line on `|` and a CSV line on `,`. It parses an xlsx
row's canonical raw form with `PARSE_JSON` (V-15). Splitting is right for these sources: the
samples have no quoted fields, and the flat file has no quoting. It is not right for quoted CSV
in general. A source with quoted fields would load through a CSV file format
into its own landing table instead.

## 8. Staging: Age and Stale_Member

**Decision.** `staging.member` holds every candidate that passed the row and key rules. It adds
three columns:
- `age`: completed years on `as_of_date`. In SQL that is `YEAR(d) - YEAR(dob)`, minus 1 when
  `MONTH(d)*100 + DAY(d) < MONTH(dob)*100 + DAY(dob)`. A birthday counts on the day itself. For
  a member born on 29 February, the birthday in a non-leap year is reached on 1 March (A10).
  `DATEDIFF('year', ...)` isn't used: it counts year boundaries crossed (V-05). A NULL DOB gives
  NULL (DQ-07).
- `stale_member`: `(d - last_flight_date) > 90`, in calendar days. Exactly 90 days is not stale
  (A9). A missing flight date gives NULL (DQ-08).
- `as_of_date`: the `d` used, here the delivery's business date (ADR-0004).

Applied to the samples. These numbers were derived independently of the pipeline, by a
read-only script in Phase 1, and recomputed by the second AI reviewer; T-039 and T-076 assert
them:
- Vikas (IND line 2, last flight `6/15/2022`) is 90 days out on 2022-09-13 and 91 days out on
  2022-09-14.
- The latest sample flight is Sam's `8202022` (USA line 2), 2022-08-20, so neither date makes
  a sample flight "after `as_of_date`".

## 9. Member identity and latest record wins

**Decision (ADR-0001).** Identity is declared per source: `member_key = key_scope:member_id`.

| Record | `member_key` | Why |
|---|---|---|
| Elena, brief flat file | `GLOBAL:223457` | the flat file's IDs are global; the JSON joins on them |
| Mike, AUS row 2 | `AUS:1` | sample IDs are local to their source (DI-17) |
| Mike, USA line 4 | `USA:3` | a different person from `AUS:1` (DI-18) |

- **The ordering** per key: `extracted_at DESC`, then `last_flight_date DESC NULLS LAST`, then
  `source_file DESC, file_row_number DESC`. Load order never decides.
- **DQ-24.** Records of one key with the same `extracted_at` and different countries are all
  quarantined (`COUNTRY_CONFLICT`). That includes a record an earlier delivery already staged,
  which moves from staging to quarantine (O-3). That move is the one exception to "a staged row
  never changes" (ADR-0004), and it is audited:
  - the quarantine row records the run that moved it (`run_id`) and the run that staged it
    (`staged_run_id`);
  - `control.run_layer_count` counts the rows removed from staging.

  The member's current row becomes the latest record left in staging, or they have none.
- **DQ-17.** A global ID arriving with a Member Name that its earlier staged records don't have
  is applied, and warned (`IDENTITY_CONFLICT`; O-5).
- **Key-column uniqueness.** DQ-16 covers Member ID within a file (quarantine). DQ-27 covers
  Member Name within a file (warn; O-4).

## 10. The conformed table and the business date

**Decision (ADR-0004).**
- **`control.feed_state`** holds each feed's business date: the latest business date of its
  successfully loaded deliveries. A delivery with a rejected file, or a rejected run, doesn't
  move it.
- **Each run rebuilds `core.member_current` for the affected keys only:** the keys staged in this
  run, plus any key whose records DQ-24 moved. For each, the winner by the ordering above is
  merged in. A key with no staged records left is deleted.
- **Each current row's `as_of_date`** is the later of two dates: the feed's business date, and
  its winning record's own business date.
  - It is written as a `CASE`, not `GREATEST`, which treats NULLs differently on the two
    engines (§18).
  - Normally the two dates are equal, or the feed's is later.
  - After a partly rejected delivery, though, the records it published carry their own date, so
    days since flight and Age are never negative. Members not in that delivery stay at the
    frozen date (ADR-0004).
- **When the feed's business date moves,** every row's `age`, `stale_member` and `as_of_date` are
  recomputed. That is how Vikas becomes stale with no new Vikas record.
- **Only rows whose values change are written.** Changes are found with `IS DISTINCT FROM` on
  every column, and `control.run_layer_count` records rows inserted, updated and deleted per
  table. The affected keys come from CTEs, not temporary tables (§4).

## 11. Country routing

**Decision.** Routing is driven by metadata.

`ref.country` (from `seeds/country.csv`):

| `iso3` | `country_name` | `table_name` |
|---|---|---|
| AUS | Australia | `table_australia` |
| CAN | Canada | `table_canada` |
| IND | India | `table_india` |
| PHL | Philippines | `table_philippines` |
| USA | United States | `table_united_states` |

- **`ref.country_alias`:**
  - `AU` → `AUS`, the ISO alpha-2 code;
  - `PHIL` → `PHL`, a working decision (A7).

  A canonical code passes unchanged. An alias is standardised (DQ-12). Anything else, or no
  country at all, is quarantined (DQ-13), never sent to a default table.
- **Table names** follow the brief's `Table_India` (A8). Snowflake stores unquoted names in upper
  case, as `TABLE_INDIA`.
- **Templates.** Two templates, rendered once per country, hold the logic:
  - `sql/50_country_table_ddl.template.sql`: the table, with the same columns as
    `core.member_current`. It runs in the prepare step (§4);
  - `sql/55_country_table_refresh.template.sql`, a shared file that runs in transaction 2. It
    deletes members no longer in that country (movers), then merges new and changed rows.
- **Adding a country** means adding a seed row. The next run's prepare step creates its table,
  outside the run's transactions, with no code change (T-062).
- **The Snowflake versions are generated, never edited by hand.**
  - `sql/51_country_tables_ddl.sql`, `sql/56_country_tables_refresh.sql` and
    `sql/03_reference_data.sql` are rendered from the templates and the seeds.
  - They come in the same backlog heading as the templates, and CI checks that they are fresh
    (T-063).
- **Tables, not views:** D1 asks for country tables (ADR-0004, O-6).
- **All members are routed**, active or not (A16).

## 12. Redemptions, the join and the analytics views

**Decision.**

**Typing** (engine-specific) checks each document (DQ-18):
- it must parse;
- `member_id` must be a JSON string;
- `feed_date` must be a valid `YYYYMMDD`;
- `redemptions` must be an array.

Each redemption becomes a candidate with `member_id` (text), `feed_date`, `txn_id`, `txn_date`,
`partner`, `miles_redeemed` (integer) and `status`, plus `file_row_number` and `array_index`. A
redemption without `txn_id`, with an invalid `txn_date`, or whose `miles_redeemed` isn't a JSON
integer (`"12000"` and `12000.5` aren't) is quarantined (DQ-19). Its siblings continue.

**Shared SQL:**
- **DQ-20:** a `txn_id` repeated within one file quarantines every copy.
- **DQ-14:** a `status` outside `COMPLETED` and `PENDING` warns.
- **The upsert:** `core.redemption` takes one row per `txn_id`, and the latest version wins:
  `feed_date DESC`, then `extracted_at DESC`, then `source_file DESC, file_row_number DESC,
  array_index DESC`. Feeds may arrive in any order.
- **DQ-21:** a redemption whose `member_id` matches no `GLOBAL` member is kept and warned. Every
  redemption run counts the current orphans again, so an orphan stops counting once its member
  arrives.

**The join (D4).** `core.v_redemption_member` gives each redemption the member's current row:
`member_key`, `member_name`, `tier_code`, `country_code`, `country_name`, `table_name` and
`stale_member`, plus `is_orphan`.

```sql
FROM core.redemption AS r
LEFT JOIN core.member_current AS m
       ON m.key_scope = 'GLOBAL' AND m.member_id = r.member_id
LEFT JOIN ref.country AS c ON c.iso3 = m.country_code
```

- **Attribution: the member's current country.** There is no history table, so after Elena moves,
  all her redemptions count toward India. §26 shows how SCD2 history would attribute a redemption
  to the country on its `txn_date` instead.
- **Source-scoped members can't be joined:** the JSON names no source (ADR-0001).

**The analytics views** (`sql/70`, shared). They answer the reporting questions directly, from
each member's current country and tier (O-15):
- **`core.v_miles_by_country_tier_month`:** miles redeemed per country, tier and month.
  - The month is `txn_year` and `txn_month`, from `YEAR` and `MONTH`; `DATE_TRUNC` answers
    differently on the two engines (§18).
  - `COMPLETED` and `PENDING` miles are separate columns.
  - Orphan redemptions form their own rows (`is_orphan` true, with no country or tier), and are
    never dropped.
- **`core.v_stale_members_by_country`:** per country, the number of members and how many of them
  are stale, each at its own row's `as_of_date`.

On the demo (§15):
- India, PLT, 2024-01 has 12000 completed and 5000 pending miles after the first feed, then
  17000 and 0.
- Stale members are 10 of 13 after delivery 1, and 11 of 13 after delivery 2.

## 13. DQ, quarantine and the run log

The full rule list, with severities, reason codes and tests, is in `dq_rules.md`.

**Order of evaluation:**
1. file: DQ-25, DQ-26, DQ-01 to DQ-03;
2. record: DQ-04, DQ-18;
3. field: DQ-06, DQ-10, DQ-09, DQ-19, DQ-15, DQ-12;
4. row: DQ-05, DQ-07, DQ-08, DQ-11, DQ-13, DQ-14;
5. key: DQ-16, DQ-20, DQ-27, DQ-24, DQ-17;
6. reference: DQ-21;
7. run: DQ-22, DQ-23.

Every rule runs on every candidate, so one record can collect several results. A record with
any quarantine result is quarantined once per reason and never staged.

**Tables:**
- **`dq.dq_result`:** one row per rule result. Columns: `run_id`, `feed`, `rule_id`,
  `reason_code`, `action`, `source_id`, `source_file`, `file_row_number`, `record_key`
  (`member_key` or `txn_id`), `field`, `raw_value`.
- **`dq.quarantine`:** one row per quarantined record and reason. It has the `dq_result` columns,
  plus `raw_record`, `load_ts`, `record_hash` and `staged_run_id`. `staged_run_id` is the run
  that had staged the record, for a record DQ-24 moved out of staging (§9); otherwise it is
  NULL.
- **`dq.dq_summary`:** one row per rule per run, for every rule DQ-01 to DQ-27, zero counts
  included (O-13). This is "the DQ summary" every run emits.

**Reconciliation:**
- **DQ-22, row counts:**
  - per file, data records in landing = candidates = staged + quarantined records;
  - `core.member_current` = the sum of the country tables, country by country.
- **DQ-23, column counts:** per mapped field, the non-null raw values of the staged candidates,
  minus the `NULL_TOKEN` standardisations, equal the non-null staged values. This catches a
  staging load that loses a column's values, as the brief's staging example lost Agent Name in
  four of five rows (DI-07). Landing holds whole records, not fields, so the landing-to-candidate
  step is covered by DQ-22 and the typing tests (O-12).
- **A failure of either rejects the run** (§4).

**The run log:**

| Table | One row per | Columns |
|---|---|---|
| `control.run_log` | run | `run_id`, `feed`, `delivery_id`, `control_file`, `business_date`, `run_ts`, `status` (`SUCCEEDED`, `REJECTED`), `date_advanced`, `feed_business_date` |
| `control.run_file` | file per run | `run_id`, `path`, `staged_path` (the file actually loaded, when it differs: the converted AUS file on Snowflake, §22), `source_id`, `size_bytes`, `sha256`, `extracted_at`, `control_rows`, `data_records`, `status` (`LOADED`, `SKIPPED_ALREADY_LOADED`, `REJECTED`), `reason_code` |
| `control.run_layer_count` | table per run | `run_id`, `table_name`, `rows_inserted`, `rows_updated`, `rows_deleted` |

The run log and the DQ summary hold counts and file metadata only, never member values (§21).

## 14. Data model and audit columns

**Decision: the audit column names** (fixed here, as `.claude/rules/sql.md` asks). Every landing,
staging and target table has:
- `source_file`: the delivered path from the control file, on both engines. On Snowflake the
  orchestrator or the trial runbook supplies it, because `METADATA$FILENAME` names the staged
  file, which can be a converted one (§22);
- `file_row_number`: §6;
- `load_ts`: the run's timestamp, `TIMESTAMP_NTZ` in UTC;
- `record_hash`: SHA-256 of the raw record. Conformed and country rows carry the winning
  record's hash.

They also carry `run_id`. Landing and staging add `delivery_id`, `source_id`, `extracted_at` and
`business_date`.

**Types:**
- Text is VARCHAR with the layout's lengths:
  - Member Name 255, Member ID 18, Agent Name 255;
  - Tier Code 5, State 5, Country 5;
  - Active Member 1, member type 1.
- CHAR becomes VARCHAR, so values aren't padded (DI-09; V-06).
- Post Code is VARCHAR(10) in every layer: a stated deviation from INT(5) (A6, A19, O-1).
- Dates are DATE, timestamps `TIMESTAMP_NTZ` (UTC), flags BOOLEAN, `miles_redeemed` INTEGER, JSON
  VARIANT.

**Member columns** (`staging.member`, `core.member_current`, `core.table_<country>`):
- identity: `member_key`, `key_scope`, `member_id`;
- profile: `member_name`, `enrollment_date`, `last_flight_date`, `tier_code`, `agent_name`,
  `state`, `country_code`, `post_code`, `dob`, `active_member`, `member_type`;
- derived: `age`, `stale_member`, `as_of_date`;
- audit and lineage: `source_id`, `source_file`, `file_row_number`, `extracted_at`, `record_hash`,
  `load_ts`, `run_id`.

**Constraints:** primary keys are declared in the Snowflake DDL as documentation. Snowflake
doesn't enforce them, and the DuckDB translation drops them, so tests and DQ rules check
uniqueness instead.

## 15. Demo data and the demo sequence

`data/samples/` keeps the untouched originals. The demo deliveries live in `data/demo/`; an
early Phase 2 commit writes them, with the values below. `data/demo/README.md` gives each file's
provenance. The labels live there and in the control files, never inside the data files: a
comment line in a flat file would be quarantined by DQ-04, and JSON has no comments.

| Delivery folder | Business date | Files (source, rows, label) |
|---|---|---|
| `members_20220913/` | 2022-09-13 | `data/samples/AUS.xlsx` (AUS, 3), `data/samples/USA.csv` (USA, 3), `data/samples/IND.csv` (IND, 3), all "sample, untouched"; `members_20220913_brief.txt` (FLAT, 5, "transcribed from the brief, p.1-2") |
| `members_20220914/` | 2022-09-14 | `members_20220914_synthetic.txt` (FLAT, 1, "synthetic") |
| `redemptions_20240115/` | 2024-01-15 | `redemptions_20240115_brief.jsonl` (REDEMPTIONS, 1 document, "transcribed from the brief, p.1-2") |
| `redemptions_20240116/` | 2024-01-16 | `redemptions_20240116_synthetic.jsonl` (REDEMPTIONS, 1 document, "synthetic") |

- **`extracted_at`:**
  - 18:00:00 UTC on each member delivery's business date;
  - 2024-01-15T18:00:00Z and 2024-01-16T18:00:00Z for the redemption deliveries.
- **SHA-256 values:**
  - the samples' values are in `data_issues.md` §1;
  - the new files' values are computed when Phase 2 writes them.
- **Line endings:** every new file uses LF, and `.gitattributes` keeps `data/demo/**`
  byte-exact.

**Transcribed from the brief (p.2), exact values.** The header record is
`|H|Member_Name|Member_Id|Enrollment_Date|Last_Flight_Date|Tier_Code|Agent_Name|State|Country|DOB|Is_Active`,
on one line: the PDF's line wraps are layout, not data. Each detail record is `|D|` followed by
the ten values in header order, with no trailing pipe.

| Member_Name | Member_Id | Enrollment_Date | Last_Flight_Date | Tier_Code | Agent_Name | State | Country | DOB | Is_Active |
|---|---|---|---|---|---|---|---|---|---|
| Elena | 223457 | 20101012 | 20121013 | GLD | Sam | CA | USA | 03051985 | A |
| Ravi | 223458 | 20101012 | 20121013 | SLV | Sam | TN | IND | 03051985 | A |
| Mateo | 223459 | 20101012 | 20121013 | GLD | Sam | NCR | PHIL | 03051985 | A |
| Nora | 22345 | 20101012 | 20121013 | PLT | Sam | ONT | CAN | 03051985 | A |
| Jacob | 2256 | 20101012 | 20121013 | SLV | Sam | VIC | AU | 03051985 | A |

**The redemption document.** One document on one line (A14, O-8), with the brief's values:
- `member_id` `"223457"` and `feed_date` `"20240115"`, both strings;
- `RX10091`: `txn_date` `"20240110"`, `partner` `"AeroLink"`, `miles_redeemed` `12000` (a
  number), `status` `"COMPLETED"`;
- `RX10092`: `"20240113"`, `"SkyPoints"`, `5000`, `"PENDING"`.

**Synthetic (labelled so).** Every date is on or before its delivery's business date, so DQ-11
passes.
- **Members, 2022-09-14:** the brief's header, then
  `|D|Elena|223457|20101012|20121013|PLT|Sam|MH|IND|03051985|A`. Elena moves to India, so her
  Country becomes `IND`, her State `MH` and her tier `PLT`; every other value is as in the brief
  (O-9).
- **Redemptions, 2024-01-16:** `member_id` `"223457"`, `feed_date` `"20240116"`, and one
  redemption: `RX10092` with `txn_date` `"20240113"`, `partner` `"SkyPoints"` and
  `miles_redeemed` `5000`, now with `status` `"COMPLETED"`.

**The sequence** (`python tasks.py demo`, scripted in `DEMO.md`): delivery 1, delivery 2,
redemptions 1, redemptions 2, then delivery 1 again. Expected outcomes (T-076 asserts them):

After delivery 1 (`as_of_date` 2022-09-13):

| Table | Members (`member_key` name tier, age, stale) |
|---|---|
| `table_australia` (3) | `AUS:1` Mike PLT, NULL (DOB `NULL`), false (43 days); `AUS:3` Cristina SLV, 24, true; `GLOBAL:2256` Jacob SLV, 37, true |
| `table_canada` (1) | `GLOBAL:22345` Nora PLT, 37, true |
| `table_india` (4) | `IND:1` Vikas SLV, 23, **false (90 days)**; `IND:2` Rahul GLD, 40, true; `IND:3` Sameer GLD, 70, true; `GLOBAL:223458` Ravi SLV, 37, true |
| `table_philippines` (1) | `GLOBAL:223459` Mateo GLD, 37, true |
| `table_united_states` (4) | `USA:1` Sam PLT, NULL, false (24 days); `USA:2` John SLV, NULL, true; `USA:3` Mike GLD, NULL, true; `GLOBAL:223457` Elena GLD, 37, true |

- **Quarantine:** one row: `AUS:2` Jonnathan, DQ-09 `INVALID_DATE`, `enrollment_date`, raw
  `2021-13-13`, `data/samples/AUS.xlsx` row 3.
- **DQ summary, run R0001:**
  - DQ-02: 1 (the brief's header has no `Post_Code`);
  - DQ-06: 1 (AUS D2);
  - DQ-07: 4 (USA ×3, AUS Mike);
  - DQ-09: 1;
  - DQ-10: 4 (USA lines 2 and 3);
  - DQ-12: 2 (`PHIL`, `AU`);
  - every other rule: 0.
- **Stale members by country:** AUS 2 of 3, CAN 1 of 1, IND 3 of 4, PHL 1 of 1, USA 3 of 4: 10
  of 13.

After delivery 2 (`as_of_date` 2022-09-14 everywhere):
- `IND:1` Vikas is **stale (91 days)**, with no new Vikas record.
- `GLOBAL:223457` Elena is deleted from `table_united_states` (3 left) and inserted into
  `table_india` (5) as PLT. The other tables keep their members.
- **DQ summary, run R0002:** DQ-02: 1; every other rule: 0.
- **Stale members by country:** IND 5 of 5 and USA 2 of 3, the rest unchanged: 11 of 13.
- **`run_layer_count`, R0002:**
  - every conformed and country row is updated, since its `as_of_date` moved;
  - `table_united_states`: 1 delete;
  - `table_india`: 1 insert.

After the redemption feeds:
- `core.redemption` holds `RX10091` (`COMPLETED`, feed date 2024-01-15) and `RX10092`
  (`COMPLETED`, feed date 2024-01-16).
- `core.v_redemption_member` shows both for `GLOBAL:223457` Elena, PLT, India, `table_india`,
  with `is_orphan` false.
- **Miles by country, tier and month:** India, PLT, 2024-01 has 12000 completed and 5000
  pending miles after the first feed, then 17000 completed and 0 pending after the second.
- **DQ summaries, runs R0003 and R0004:** every rule 0.

Delivery 1 again (R0005): four files are `SKIPPED_ALREADY_LOADED`, zero rows are inserted or
updated in every table, and every DQ count is 0.

## 16. Scaling to billions of records a day

The brief expects billions of records a day across both feeds (p.3). Members number in the
millions (p.1), so the volume is mostly redemptions and repeated member deltas. What changes on
Snowflake:

- **Ingestion.**
  - Files land in Azure Data Lake Storage Gen2, one folder per source and date.
  - Event Grid notifications trigger Snowpipe auto-ingest. Snowpipe uses COPY INTO, so files
    already loaded are skipped.
  - Landing tables are append-only, with no updates.
  - Redemptions could use Snowpipe Streaming if the partners stream rather than batch.
- **Delivery runs.** The arrival of a control file triggers the run:
  - the orchestrator (§17) checks the files (DQ-25, DQ-26);
  - the run executes the typing SQL and then the shared SQL files, in one transaction per
    delivery (V-08).
- **Set-based, incremental work only:**
  - typing and the rules touch only the run's rows;
  - `core.member_current` is rebuilt only for affected keys, by MERGE;
  - the country tables take only changed rows, except once a day when the business date moves
    and every member row is rewritten. That is millions of rows, a cheap full rewrite.
- **Clustering:**
  - `staging.member` by `business_date`;
  - `core.member_current` by `country_code`, so country refreshes prune;
  - `core.redemption` by `txn_date`, with the upsert restricted to the incoming dates.
- **Redemptions at this volume.** An append-only redemption history with a `QUALIFY` view (or a
  dynamic table) for the latest version is cheaper than a MERGE into one huge table. We'd switch
  if MERGE cost grows (§26).
- **Warehouses:** separate warehouses for loading, transforming and querying; auto-suspend;
  multi-cluster for readers.
- **DQ at volume:**
  - every rule is a set-based query;
  - `dq.dq_summary` stays small;
  - `dq.dq_result` and `dq.quarantine` are partitioned by date, with a retention policy.
  - High-volume warnings, such as a missing optional DOB, can be stored as counts only.
- **Country tables or views.** The tables stay small (millions of rows). If the daily rewrite
  ever matters, views over `core.member_current` compute Age and Stale_Member at query time
  (ADR-0004).
- **Recovery:** Time Travel and zero-copy clones for replays and backfills. A replay re-runs the
  deliveries, and the result is the same because ordering never depends on load order.

## 17. Azure mapping

| Concern | Local (demo) | Azure and Snowflake (production) |
|---|---|---|
| Inbox | `data/` | ADLS Gen2 container, one folder per source and date; Snowflake external stage through a storage integration |
| Arrival | `python -m skypoints run <control.json>` | Event Grid → Snowpipe (members, redemptions); the control file's arrival triggers the run |
| Orchestration | the `skypoints` CLI | Azure Data Factory, which runs the Python orchestrator's steps as Azure Function activities, with Snowflake tasks for the scheduled SQL |
| Excel conversion | the Python xlsx reader | ADF orchestrates, and an Azure Function activity runs our tested converter: the same function as locally, writing each row's canonical raw form. ADF's own Excel reader is the alternative, once it is checked against the serial and integer-ID traps (DI-21, DI-24) (§22, O-14). |
| File checks | Python (`control.py`) | the orchestrator, on the delivered file before any conversion; ADF Get Metadata gives size and MD5 |
| Transformations | shared SQL on DuckDB | the same shared SQL on Snowflake (`EXECUTE IMMEDIATE FROM` a stage, V-08) |
| Secrets | none | Azure Key Vault; key-pair authentication to Snowflake |
| Monitoring | the run log printed by the CLI | run log and DQ summary tables in Snowflake; alerts through Azure Monitor (§23) |
| CI/CD | GitHub Actions | GitHub Actions or Azure DevOps; the parity checks against a dev Snowflake account, with credentials in CI secrets |

## 18. Running it locally, and keeping the SQL in sync

**Decision (ADR-0003).** `python -m skypoints` is the entry point:
- `run <control.json>`, `demo`, `show <schema.table>`, `reset`;
- `render-snowflake`, which writes the generated SQL;
- `xlsx-export`, which writes each AUS row's canonical raw form, one per line, for loading AUS on
  the Snowflake trial (§22).

The local database is `out/skypoints.duckdb` (gitignored). Tests use an in-memory DuckDB.

The SQL files, in run order:

| File | Engines | Runs in | Purpose |
|---|---|---|---|
| `sql/01_setup.sql` | Snowflake | setup | the database and schemas |
| `sql/02_tables.sql` | Snowflake; DuckDB through the translator | prepare | every table (D1) |
| `sql/03_reference_data.sql` | Snowflake, generated from `seeds/` | prepare | `ref.*` |
| `sql/10_stages_and_formats.sql` | Snowflake | setup | file formats and stages |
| `sql/11_copy_into_landing.sql` | Snowflake | transaction 1 | COPY INTO the landing tables, as raw lines, with the control file's metadata |
| `sql/15_parse_functions.sql` | Snowflake | prepare | SQL UDFs for the date formats of §7 |
| `sql/20_type_member_candidates.sql` | Snowflake | transaction 2 | landing → member candidates; DQ-04, DQ-06, DQ-09, DQ-10 |
| `sql/21_type_redemption_candidates.sql` | Snowflake | transaction 2 | `LATERAL FLATTEN` → redemption candidates; DQ-18, DQ-19 |
| `sql/30_member_dq.sql` | Snowflake, DuckDB | transaction 2 | row and key rules |
| `sql/31_member_staging.sql` | Snowflake, DuckDB | transaction 2 | quarantine, staging with Age and Stale_Member, DQ-24, DQ-17 |
| `sql/40_member_current.sql` | Snowflake, DuckDB | transaction 2 | business date, latest record wins, recompute |
| `sql/50_country_table_ddl.template.sql` | template (DDL) | prepare | one table per country |
| `sql/51_country_tables_ddl.sql` | Snowflake, generated | prepare | rendered from 50 |
| `sql/55_country_table_refresh.template.sql` | template (shared) | transaction 2 | per-country delete and merge |
| `sql/56_country_tables_refresh.sql` | Snowflake, generated | transaction 2 | rendered from 55 |
| `sql/60_redemption.sql` | Snowflake, DuckDB | transaction 2 | DQ-20, DQ-14, the upsert, DQ-21 |
| `sql/70_analytics_views.sql` | Snowflake, DuckDB | prepare | the D4 join view and the two analytics views (§12) |
| `sql/80_reconciliation.sql` | Snowflake, DuckDB | transaction 2 | DQ-22, DQ-23 |
| `sql/81_dq_summary.sql` | Snowflake, DuckDB | transaction 2 | `dq.dq_summary` |
| `sql/90_tasks.sql` | Snowflake | setup | pipes, streams and tasks for production (D7) |
| `sql/95_check_cases.sql` | Snowflake, generated | check | every case table on Snowflake, in a transaction it rolls back |
| `sql/96_check_golden.sql` | Snowflake, generated | check | the demo's golden outputs on Snowflake |
| `sql/99_trial_runbook.sql` | Snowflake | manual | the demo sequence on the trial account |

**How the two engines stay in sync:**
- **The same text.** Shared files run unchanged on both engines. Every sort key states
  `NULLS FIRST` or `NULLS LAST`. A lint test (T-033) rejects two kinds of construct in them:
  - constructs only one engine has;
  - functions both engines run but answer differently: `CONCAT`, `GREATEST`, `LEAST` and
    `DATE_TRUNC`.
- **The same parameters.** `control.run_context` supplies `run_id`, `as_of_date` and `run_ts`
  on both engines. Shared files read no session variables. The Snowflake-only load (`sql/11`)
  reads them; on the trial the runbook (`sql/99`) sets them, and in production the orchestrator
  does (§22).
- **The same schema.** `sql/02_tables.sql` is the only DDL: DuckDB gets it through the
  translator (T-028).
- **The same expectations.** `tests/cases/` and `tests/golden/` feed the pytest suite and,
  rendered, `sql/95` and `sql/96`. CI fails if a rendered file is stale (T-079).
  - Every case table includes NULL inputs, so `sql/95` would also catch NULL-handling
    differences that the lint doesn't know about.
  - `sql/95` runs the date-parsing cases through the Snowflake parsing functions. It runs the
    Age, Stale_Member and latest-record cases through the shared files themselves, inside a
    transaction that it rolls back (V-08).
- **On the trial account:** the owner runs `sql/99_trial_runbook.sql`, then `95` and `96`, and
  expects zero rows (V-16).

## 19. Tooling on Windows and Linux CI

**Checked on the owner's PC** (read-only, 2026-12-20):

| Command | Result |
|---|---|
| `python --version` | Python 3.13.5 |
| `py -0` | `-V:3.13 *`, the only version installed |
| `python -m pip --version` | pip 25.1.1 (Python 3.13) |
| `git --version` | 2.56.0.windows.4; `core.autocrlf=true` (system config) |
| `make --version` | not found |
| `winget --version` | v1.30.320 |
| duckdb | not installed |

**Decision.** A stdlib-only `tasks.py` is the task runner on every platform:
- `python tasks.py setup` creates `.venv` and installs the package with its pinned
  dependencies;
- `check` runs `ruff check`, `ruff format --check`, `mypy` and `pytest` with the venv's Python;
- `demo` runs the demo sequence; `clean` removes `out/` and the caches.

`tasks.py` calls the venv's interpreter directly, so Windows needs no activation script (whose
default PowerShell execution policy can block it). The `Makefile` targets `setup`, `check`,
`demo` and `clean` are one-line aliases for Linux and macOS. CI runs `python tasks.py check`,
the same command as locally.

**Python version. Decision:** keep the 3.11 floor; CI tests 3.11 and 3.13.
- 3.11 is the floor `AGENTS.md` and `python.md` already promise.
- The design needs it: `tomllib` reads the source configs, and it arrived in 3.11.
- Development happens on 3.13, where syntax that 3.11 rejects can slip in. Nested quotes in
  f-strings are one example. A CI job on 3.11 catches it, and ruff (`target-version = "py311"`)
  and mypy (`python_version = "3.11"`) flag much of it locally.
- Raising the floor to 3.13 would buy nothing the design needs, and it would shut out reviewers
  on 3.11 or 3.12.

**CI matrix:**
- Ubuntu with 3.11 and 3.13;
- Windows with 3.13 (O-7). GitHub's Windows runners set `core.autocrlf=true`, like this PC, so
  this job proves that the byte-exact demo files and their SHA-256 checks survive a Windows
  checkout.

**Dependencies:**

| Package | Kind | Why it is needed | Pinned |
|---|---|---|---|
| `duckdb` | runtime | the local engine for the shared SQL (ADR-0003); in-process, one wheel, no dependencies | `2.0.1`, the current release. It needs Python 3.11 or later (checked on PyPI, 2026-12-20). Python 3.11 installs its `cp311` wheel, and 3.12 or later its `cp312-abi3` wheel, on Windows and Linux. |
| `pytest` | dev | the test runner for the TDD workflow (`AGENTS.md`) | exact |
| `ruff` | dev | lint and format (`AGENTS.md`) | exact |
| `mypy` | dev | type checks (`AGENTS.md`) | exact |
| `setuptools` | build-time only | pip needs a build backend to install the package; the pinned one is used only in pip's temporary build environment, never at runtime | `84.2.1`, in `[build-system]` |

**Everything else is the standard library:**
- `csv`, `json`, `tomllib`, `zipfile` and `xml.etree` (the xlsx reader);
- `hashlib`, `argparse`, `datetime`, `pathlib`.

**Considered and not added:**
- **openpyxl:** it converts date cells to datetimes, which hides the raw serials DI-21 depends on.
- **pandas:** heavy, and its type inference is the DI-24 and DI-25 trap.
- **dbt** (ADR-0003).
- **SQLGlot:** not needed for a shared subset.
- **uv:** one more tool for reviewers to install, while venv and pip ship with Python.
- **tzdata** (§20).
- **snowflake-connector-python:** no credentials belong in this repo.

**To install before Phase 2: nothing.** Python 3.13.5, pip and Git are present. The first backlog
commit's `python tasks.py setup` installs the four packages into `.venv`. make, winget and a
second Python are optional; CI covers 3.11.

## 20. Time zones

**Dates:**
- **Every business field is a calendar date** (DOB, enrolment, last flight, `txn_date`,
  `feed_date`, the business date). It stays a DATE end to end and never passes through a
  timestamp, so no session time zone can shift it by a day.
- **In Python,** dates are `datetime.date` values.
- **In Snowflake,** the typing functions return DATE directly. They never use `TO_TIMESTAMP`
  followed by a cast.

**Timestamps:**
- **Extraction times come from separate source systems (A1),** so they are compared on one clock:
  control files give ISO 8601 times with an offset (`Z` in the demo), and the pipeline
  normalises them to UTC before comparing (A20).
  - A source that stamps local time without an offset must declare its IANA zone in its config.
  - That path is designed but not built: no source needs it, and on Windows `zoneinfo` needs the
    `tzdata` package (O-10).
  - A time with neither an offset nor a declared zone is rejected (DQ-25).
- **Load timestamps are UTC,** read once per run:
  - locally: `datetime.now(timezone.utc)`;
  - on Snowflake: `SYSDATE()`, which returns `TIMESTAMP_NTZ` in UTC, not `CURRENT_TIMESTAMP()`,
    which uses the session's zone (V-09).
- **Task and trigger schedules state their zone,** for example `USING CRON 0 6 * * * UTC`.

## 21. Personal data

- **What counts as personal data here:**
  - Member Name and Date of Birth;
  - State and Post Code, which are partly identifying.

  The repo holds only the brief's examples, the samples and synthetic rows, never real customer
  data.
- **Snowflake: a masking policy on `dob`.** This is a design note, not built: the Phase 1 brief
  asked for notes only. Roles without access would see NULL or the birth year only, while `age`
  stays visible. Masking policies are an Enterprise edition feature, and the owner's trial
  account is Enterprise.
- **Where personal data lives:**
  - `dq.quarantine` and `dq.dq_result` keep raw values, which can be personal data, so they live
    in a restricted `dq` schema.
  - The run log and the DQ summary hold counts and file metadata only.
- **Logs:** the library logs counts, file names and reason codes, never member values. Only the
  CLI's `show` and `demo` commands print table contents, and only from demo data.

## 22. Files Snowflake can't load

Snowflake's COPY INTO reads CSV, JSON, Avro, ORC, Parquet and XML, not .xlsx. So AUS.xlsx is
converted before it reaches Snowflake, and its lineage has to survive the conversion:
- **The file checks run on the delivered xlsx, before conversion:** its SHA-256 and its
  data-record count are checked against the control file.
- **The conversion writes the canonical raw form** of each row (§6): one JSON array per line,
  from the same function landing uses locally.
  - `python -m skypoints xlsx-export` does it on the trial. In production, Azure Data Factory
    orchestrates, and an Azure Function activity runs the same tested function (O-14).
  - On Snowflake, the converted file then loads as raw lines like any other, and typing parses
    each line with `PARSE_JSON`. `raw_record` and `record_hash` equal the local ones.
  - A comma or a quote in a cell is covered by JSON's own escaping.
- **`source_file` stays the delivered path** (`data/samples/AUS.xlsx`) on both engines. The
  converted file's name goes in `control.run_file.staged_path`. So the golden quarantine row
  (`data/samples/AUS.xlsx`, row 3) matches on Snowflake too (V-16).
- **ADF's own Excel reader is the alternative,** once it is checked against the two xlsx traps:
  - it must keep date serials, or turn them into the exact dates (DI-21);
  - it must write integral IDs as `1`, not `1.0` (DI-24).

  Even then its CSV or Parquet output would not be the local raw form, so record hashes would
  differ between the engines, although the business columns could match (O-14).
- **The trial account has no orchestrator.** `sql/99_trial_runbook.sql` supplies each file's
  control metadata as session variables, copied from its `control.json`: the delivered path,
  the SHA-256, `extracted_at` and the business date. The file checks don't run there.

## 23. Freshness and volume checks (production only)

Not built (`requirements.md` §11), because the samples can't exercise them. In production,
scheduled SQL over `control.run_log` would alert through Azure Monitor:
- **Freshness:** a feed's control file hasn't arrived by its cut-off (for example, business date
  plus 6 hours).
- **Volume:** a source's data-record count is more than ±50% from its 7-day median.
- **Quarantine rate:** a rule's daily count jumps well above its usual level.

## 24. VERIFY items

The owner ran the first checks by hand on a Snowflake trial account on 2026-12-21, and the items they
cleared carry that date. No file has been loaded there yet, so results on real data are still unchecked.

| ID | What to confirm | How |
|---|---|---|
| V-01 | DuckDB 2.0.1, the pinned version, runs `MERGE INTO` with `WHEN MATCHED AND ... THEN UPDATE` and `WHEN NOT MATCHED THEN INSERT` | the first MERGE test (T-054). If it fails, use DELETE + INSERT in one transaction. **Cleared** on DuckDB: it passes. |
| V-02 | Raw lines loaded from a CRLF file keep no trailing `\r` | `SELECT COUNT(*) FROM landing.member_record WHERE CONTAINS(raw_record, CHR(13))` returns 0 |
| V-03 | With a one-column, no-delimiter file format, `METADATA$FILE_ROW_NUMBER` is the physical line number (header = 1) | load USA.csv and compare with its line numbers |
| V-04 | `TRY_TO_DATE('6/15/2022', 'MM/DD/YYYY')` gives 2022-06-15, and `TRY_TO_DATE('2021-13-13', 'YYYY-MM-DD')` gives NULL | `sql/95_check_cases.sql`. **Cleared 2026-12-21:** run by hand, both gave these results. |
| V-05 | `DATEDIFF('year', '2020-12-31'::DATE, '2021-01-01'::DATE)` is 1, which is why Age doesn't use it | run it (from `requirements.md` §6). **Cleared 2026-12-21:** it gave 1. |
| V-06 | `SELECT LENGTH('a'::CHAR(5))` is 1: CHAR isn't padded | run it (DI-09). **Cleared 2026-12-21:** it gave 1. |
| V-07 | A stage's directory table gives `SIZE` and `MD5`, not SHA-256 | `SELECT * FROM DIRECTORY(@stage)` |
| V-08 | `EXECUTE IMMEDIATE FROM @stage/<file>.sql` runs a shared file unchanged, including inside an explicit transaction (as `sql/95` does) | run `sql/30_member_dq.sql` that way on the trial, once on its own and once inside `BEGIN TRANSACTION ... ROLLBACK`. Still open: on 2026-12-21 the files were pasted, not run from a stage. |
| V-09 | `SYSDATE()` is `TIMESTAMP_NTZ` in UTC; `CURRENT_TIMESTAMP()` is `TIMESTAMP_LTZ` in the session's zone | `SELECT SYSDATE(), CURRENT_TIMESTAMP(), SYSTEM$TYPEOF(SYSDATE())`. **Cleared in part, 2026-12-21:** `SYSDATE()` is `TIMESTAMP_NTZ(9)`. That it is UTC rests on Snowflake's documentation. No result is recorded for `CURRENT_TIMESTAMP()`, which no built file uses. |
| V-10 | A rollback of transaction 2 leaves every table unchanged on Snowflake, because its files hold no DDL (§4) | on the trial: snapshot the tables, `BEGIN TRANSACTION`, run the transaction-2 files, force a rollback, then compare every table with the snapshot. **Cleared 2026-12-21,** with no input data: the built files ran in one transaction, and `CURRENT_TRANSACTION()` showed it still open after the last one. After `ROLLBACK`, `control.feed_state` and `dq.dq_summary`, which they had written to, were empty again. So the files hold no DDL. |
| V-11 | A correlated `DELETE ... WHERE NOT EXISTS (...)` and a scalar subquery in `UPDATE ... SET` run on Snowflake | the country refresh and the recompute, on the trial. **Cleared 2026-12-21,** on empty tables, for what was built instead (`traceability.md`): a `DELETE ... NOT IN` and a MERGE both ran. |
| V-12 | Replacing a stage that a pipe reads gives `STOPPED_STAGE_DROPPED` | from `.claude/rules/sql.md` |
| V-13 | Snowflake sorts NULLs first on `DESC` by default, which is why every key states its NULL ordering | `SELECT x FROM (VALUES (1), (NULL)) AS t(x) ORDER BY x DESC`. **Cleared 2026-12-21:** the NULL came first. |
| V-14 | `TRY_PARSE_JSON` works inside a COPY transformation; if not, `raw_json` is computed in typing | load the redemption file on the trial |
| V-15 | `SPLIT('\|D\|Elena', '\|')` gives an empty first element, `ARRAY_POSITION` finds a header name, and `PARSE_JSON` reads an xlsx row's canonical raw form as an array | run them |
| V-16 | After the trial run, `sql/95_check_cases.sql` and `sql/96_check_golden.sql` return zero rows | `sql/99_trial_runbook.sql` |
| V-17 | MERGE's result row (rows inserted, rows updated) can feed `control.run_layer_count` | run a MERGE and read `RESULT_SCAN(LAST_QUERY_ID())` |

The README lists the open VERIFY items until they are cleared (`.claude/rules/sql.md`).

## 25. Phase 1 questions, decided

New questions from Phase 1. Each was decided on 2026-12-20 as its default, which the backlog
builds on.

| ID | Question | Decision |
|---|---|---|
| O-1 | Post Code's type and length | VARCHAR(10) in every layer, and DQ-15 at 10 characters (A6, A19). The layout says INT(5), which can't hold real postcodes (DI-09). |
| O-2 | Post Code's header name in the flat file | `Post_Code` (A18) |
| O-3 | DQ-24 across deliveries | a staged record moves to quarantine when a later delivery brings a conflicting record with the same `extracted_at`, so the outcome is the same in any load order |
| O-4 | Key-column uniqueness on Member Name | a new rule, DQ-27: a name repeated within a file warns, and isn't quarantined |
| O-5 | What DQ-17 compares | a global ID's name against its earlier staged records (warn) |
| O-6 | Country tables or views | tables (D1), refreshed from `core.member_current` by delete and merge |
| O-7 | A Windows CI job | yes, one job on Python 3.13 |
| O-8 | The framing of the brief's JSON in the fixture | one document on one line (A14): values exact, the PDF's layout not kept |
| O-9 | Elena's day-2 record | Country `IND`, State `MH`, tier `PLT`; everything else as in the brief; extracted 2022-09-14T18:00:00Z |
| O-10 | Local-time extraction stamps | an explicit offset is required; declared IANA zones are designed but not built |
| O-11 | SHA-256 on Snowflake | SHA-256 stays in the control file, and the orchestrator checks it (the directory table gives MD5, V-07) |
| O-12 | DQ-23's scope | staged candidates' raw values against staging; landing to candidate is covered by DQ-22 and the typing tests |
| O-13 | The DQ summary's rows | every rule on every run, zero counts included |
| O-14 | How AUS reaches Snowflake | Azure Data Factory orchestrates, and an Azure Function activity runs our tested converter, which writes each row's canonical raw form (a JSON array per line); `xlsx-export` does the same on the trial. The raw form, the hashes and the parsing then match the local pipeline. ADF's own Excel reader is the alternative, once it is checked against the serial and integer-ID traps (DI-21, DI-24) (§17, §22) |
| O-15 | One analytics view or two | two, because the grains differ: miles by country, tier and month, and stale members by country (§12) |

## 26. What we'd do next

- **History and point-in-time attribution (SCD2).**
  - A history table, `core.member_history`, would hold one row per member and validity
    interval: from the record's `extracted_at` to the next record's.
  - A redemption could then count toward the country the member lived in on its `txn_date`,
    joining on `member_key` and `txn_date` within the interval.
  - The extraction time only approximates when a move happened; the source would need to send
    an effective date.
  - In the demo both methods give India: Elena moves in September 2022 and redeems in January
    2024. A redemption dated before the move would show the difference.
  - `staging.member` already keeps every record, so the history can be derived from it when
    needed.
- **A business date per source**, so one source's rejected file freezes only its own members
  (ADR-0004).
- **dbt**, once there are more models, more sources and a team (ADR-0003).
- **Generate the Snowflake typing SQL from `config/sources.toml`**, so that a new source is a
  configuration change on Snowflake too.
- **Connect the orchestrator to Snowflake**, so the same Python runs production deliveries, and
  run the parity checks in CI against a dev account.
- **Declared IANA zones** for sources that stamp local time (adds `tzdata`).
- **A lockfile for transitive dependencies** (uv or pip-tools).
- **An append-only redemption history** with a latest-version view, if MERGE cost grows.
- **Freshness, volume and quarantine-rate alerts** (§23).
- **An XML feed**, if a partner sends one, would land as VARIANT through an XML file format and
  be read with `XMLGET` and `FLATTEN`, like the JSON.
- **The DOB masking policy** (§21).
- **A cheaper orphan count.** DQ-21 reads every redemption on each redemption run. At billions of rows,
  a table of open orphans, re-checked when a member arrives, would replace that scan.
- **A check on future enrolment dates.** DQ-11 covers DOB and Last Flight Date, because Age and
  Stale_Member depend on them. An Enrollment Date after the business date loads unflagged.
- **A per-field override** of the field-value policy (ADR-0002).
- **A global member key from the source system** (ADR-0001, option E).
