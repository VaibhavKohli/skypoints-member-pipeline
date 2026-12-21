# DQ rules

The authoritative list of validation rules (D5). Phase 0 drafted DQ-01 to DQ-23
(`data_issues.md` §7). Phase 1 settled DQ-16 and DQ-17 (ADR-0001) and added DQ-24 to DQ-27. The
numbers are stable. The policy behind the actions is ADR-0002.

**Actions:**
- **reject:** the file or the run goes no further than landing. Raw records stay in landing, and the
  run keeps its DQ results and summary, which say why.
- **quarantine:** the record, document or redemption is withheld in `dq.quarantine` with its
  reason and raw values, and never reaches the targets.
- **standardise:** a documented change, counted. The raw value stays in landing and in the
  candidate.
- **warn:** the row passes unchanged and is counted.

**Severity** says how far a failure reaches:

| Severity | Meaning | Action |
|---|---|---|
| blocker | stops a file or the run | reject |
| error | stops one record | quarantine |
| warning | the record passes, flagged | warn |
| info | the record passes, with a value standardised | standardise |

**Runs in:**
- **file checks:** the orchestrator, which is Python locally and in production (`design.md` §4).
- **typing:** engine-specific: Python locally, and `sql/15`, `sql/20` and `sql/21` on Snowflake.
- **shared:** the shared SQL files, which run unchanged on DuckDB and Snowflake (ADR-0003).

Every rule records each result in `dq.dq_result`. Every run writes one row per rule to
`dq.dq_summary`, zero counts included. `design.md` §13 gives the order of evaluation.

**Designed, not built:** DQ-17, DQ-24, DQ-25 and DQ-26 (backlog C23 and C11, both EXTRA). The DQ
summary leaves them out, because a 0 would claim a check that never ran. Instead of DQ-25 and DQ-26,
these guards stop the run with an error that names the file, before anything lands (T-083, T-084,
T-093):
- an extraction time with no offset, or a control file that is unreadable or has a value of the wrong
  kind;
- a loaded path that arrives with different content;
- a listed file that is missing, or can't be read as its format;
- a path listed twice, or spelled in a way that could count one file twice;
- a source that belongs to the other feed.

## Rules

| DQ | Check | Severity | Action | Reason codes | Runs in | From | Tests |
|---|---|---|---|---|---|---|---|
| DQ-01 | The file's source has a config, and its header exists, repeats no name, and has every mandatory column | blocker | reject file | `SOURCE_UNKNOWN`, `SCHEMA_NO_HEADER`, `SCHEMA_DUPLICATE_COLUMN`, `SCHEMA_MISSING_MANDATORY_COLUMN` | file checks | DI-14 | T-010, T-011 |
| DQ-02 | A configured optional column is missing from the header, or an optional key from a redemption | warning | warn once per file, or per redemption; the field is NULL | `SCHEMA_MISSING_OPTIONAL_COLUMN` | file checks; typing for JSON | DI-01, DI-16 | T-012, T-050 |
| DQ-03 | A header column, or a key of a document or redemption, isn't in the config | warning | warn once per file, document or redemption; the value stays in landing, unmapped | `SCHEMA_UNEXPECTED_COLUMN` | file checks; typing for JSON | DI-14 | T-013 |
| DQ-04 | A flat-file record's type is `H` or `D`, and a data record (a `D` record, or a CSV or xlsx row) has as many fields as the header | error | quarantine the record | `RECORD_TYPE_UNKNOWN`, `RECORD_FIELD_COUNT` | typing | DI-01, DI-10 | T-021, T-086, T-087, T-089 |
| DQ-05 | Member Name, Member ID and Enrollment Date are present (after DQ-06) | error | quarantine | `MISSING_MANDATORY_FIELD` | shared | D5 | T-040 |
| DQ-06 | A null token (`NULL`, an empty value, or a JSON `null` in an optional field) becomes NULL | info | standardise | `NULL_TOKEN` | typing | DI-23 | T-008, T-036 |
| DQ-07 | DOB is missing, so Age is NULL | warning | warn | `DOB_MISSING` | shared | DI-16, DI-23 | T-041 |
| DQ-08 | Last Flight Date is missing, so Stale_Member is NULL | warning | warn | `FLIGHT_DATE_MISSING` | shared | D2, A9 | T-041 |
| DQ-09 | A date doesn't parse with its configured format | error | quarantine | `INVALID_DATE` | typing | DI-05, DI-21, DI-22, DI-25, DI-26 | T-005, T-007, T-036, T-043 |
| DQ-10 | A 7-digit value in an `MMDDYYYY` field gets one leading zero; a `YYYYMMDD` field is never padded | info | standardise, counted per value | `DATE_ZERO_PADDED` | typing | DI-06, DI-25 | T-004, T-006, T-036 |
| DQ-11 | DOB, Last Flight Date, or a redemption's `feed_date` or `txn_date`, is after the delivery's business date | error | quarantine | `DATE_AFTER_AS_OF` | shared | D2 | T-042, T-098 |
| DQ-12 | A country alias maps to its ISO alpha-3 code (`AU` → `AUS`, `PHIL` → `PHL`) | info | standardise | `COUNTRY_STANDARDISED` | shared | DI-04 | T-045 |
| DQ-13 | The country is missing, or neither a code nor an alias in `ref.country` | error | quarantine | `COUNTRY_UNKNOWN` | shared | DI-04, DI-15 | T-045 |
| DQ-14 | Tier Code, Active Member, member type or redemption status is outside its allowed set (`ref.allowed_value`) | warning | warn | `VALUE_NOT_ALLOWED` | shared | DI-12, DI-27, A11, A12 | T-046, T-071 |
| DQ-15 | A value is longer than its column: Member ID 18, Member Name 255, Agent Name 255, Tier Code 5, State 5, Country 5, Post Code 10, Active Member 1, member type 1 | error | quarantine | `LENGTH_EXCEEDED` | shared | DI-03, DI-09, DI-11 | T-047 |
| DQ-16 | Member ID is unique within a file (ADR-0001) | error | quarantine every row that shares it | `DUPLICATE_KEY` | shared | D5, DI-02, DI-17 | T-048 |
| DQ-17 | A global Member ID arrives with a Member Name that its earlier records don't have | warning | warn; latest record wins still applies | `IDENTITY_CONFLICT` | shared | DI-02, DI-17 | T-056 |
| DQ-18 | A JSON document parses (a repeated key, `NaN`, `Infinity` or half a surrogate pair makes it invalid), its `member_id` is a string and not a null token, its `feed_date` is a valid `YYYYMMDD`, and `redemptions` is an array | error | quarantine the document | `JSON_INVALID` | typing | DI-12 | T-023 |
| DQ-19 | A redemption has a `txn_id`, a valid `txn_date` (`YYYYMMDD`) and an integer `miles_redeemed` that fits a BIGINT, and its `partner` and `status` are text or missing | error | quarantine the redemption | `REDEMPTION_INVALID` | typing | DI-12 | T-068 |
| DQ-20 | `txn_id` is unique within a file, and across a delivery's files with the same feed date and extraction time | error | quarantine every redemption that shares it | `DUPLICATE_TXN` | shared | DI-12 | T-070, T-098 |
| DQ-21 | A redemption's `member_id` matches a global member in `core.member_current` | warning | warn; kept, and counted again on every redemption run | `ORPHAN_REDEMPTION` | shared | DI-13 | T-072 |
| DQ-22 | Row counts reconcile. Per member file, data records = candidates = staged + quarantined. Per redemption file, every document is typed, and every accepted redemption is kept, as itself or as a later version. `core.member_current` = the country tables, country by country | blocker | reject the run | `RECON_ROW_COUNT` | shared | DI-07, DI-10 | T-050, T-052, T-096, T-098 |
| DQ-23 | Per mapped field, the non-null raw values of staged candidates, net of `NULL_TOKEN`, equal the non-null staged values | blocker | reject the run | `RECON_COLUMN_LOSS` | shared | DI-07 | T-051 |
| DQ-24 | Records of one `member_key` with the same `extracted_at` agree on the country (ADR-0001) | error | quarantine all of them, including any staged by an earlier delivery (the quarantine row records the run that staged it and the run that moved it); the member's current row becomes the latest record left in staging, or none | `COUNTRY_CONFLICT` | shared | DI-19 | T-055 |
| DQ-25 | Every file matches its control-file entry: the file exists; its SHA-256 and data-record count match; the delivery folder holds no unlisted file (the control file itself is exempt); `extracted_at` has an offset or the source declares a zone | blocker | reject the file; an unreadable control file rejects the run. Either way the business date doesn't move. | `CONTROL_INVALID`, `CONTROL_FILE_MISSING`, `CONTROL_SHA256_MISMATCH`, `CONTROL_ROW_COUNT_MISMATCH`, `FILE_NOT_IN_CONTROL`, `CONTROL_TIMESTAMP_INVALID` | file checks | DI-10, DI-19 | T-025 to T-027 |
| DQ-26 | A path that a succeeded run loaded arrives with a different SHA-256 | blocker | reject the file | `FILE_NAME_REUSED` | file checks | ADR-0004 | T-031 |
| DQ-27 | A Member Name repeats within a file (the layout's key column, brief p.2) | warning | warn | `DUPLICATE_NAME` | shared | D5, DI-02, DI-18 | T-049 |

## Not rules

- **A file already loaded** (same path, same SHA-256) is skipped and logged in `control.run_file`
  as `SKIPPED_ALREADY_LOADED`. Skipping makes a re-run idempotent; it isn't a data-quality
  failure (ADR-0004).
- **Considered, with no rule:** enrolment after last flight, State against a reference list,
  whitespace, the characters in Member ID, exact duplicate rows (`data_issues.md` §8).
- **A file that can't be read as its format** (not UTF-8, not a workbook, a workbook with two sheets,
  an Excel error cell or an uncalculated formula) stops the run with an error that names the file,
  before anything lands. No rule covers it, and reading on would guess (T-087, T-090, T-091).
- **Production only, with no code:** freshness and volume checks (`design.md` §23).

## Expected counts on the demo deliveries

Each count below is derived from the evidence in `data_issues.md`; T-050 and T-076 assert them.

| Run | Delivery | Non-zero counts |
|---|---|---|
| R0001 | members, 2022-09-13 | DQ-02: 1; DQ-06: 1; DQ-07: 4; DQ-09: 1; DQ-10: 4; DQ-12: 2 |
| R0002 | members, 2022-09-14 | DQ-02: 1 |
| R0003 | redemptions, 2024-01-15 | none |
| R0004 | redemptions, 2024-01-16 | none |
| R0005 | members, 2022-09-13, again | none (four files skipped) |
