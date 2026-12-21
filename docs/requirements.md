# Requirements

The in-repo source of truth for what this pipeline must do. Written in Phase 0 from the brief
(`docs/brief/DE_Assessment_file.pdf`, 3 pages, local only) and the samples in `data/samples/`.

The brief is paraphrased here with page references. Its identifiers, field specs and sample
values are kept exactly as printed. It is Incubyte's document and stays out of this public repo,
so it isn't quoted at length.

**Labels.** **Fact**: stated in the brief or visible in a file. **Assumption**: our reading,
adopted as a working decision (§9). **Proposal**: a design choice for the owner to approve.
**Open**: not decided yet; Phase 1 decides it, in an ADR or `design.md`.
Data issues (`DI-nn`) are in [`data_issues.md`](data_issues.md), and the rules (`DQ-nn`) in
[`dq_rules.md`](dq_rules.md).

## 1. Problem (brief p.1, p.3)

- **Fact.** SkyPoints is a global airline loyalty programme. All of its members (millions) are in
  one database, and the owner wants them split into per-country tables.
- **Fact.** Every day the source system sends two feeds: a flat file of member profiles, and a
  semi-structured JSON feed of mileage redemptions from partner airlines.
- **Fact.** The process must be designed for billions of records per day across both feeds (p.3).
- **Fact.** Incubyte assesses how we think, design and use AI. It expects production-quality code
  and tests, and asks for incremental commits (p.1).

## 2. Deliverables (brief p.3)

Numbered as in `AGENTS.md`.

| # | What the brief asks for, in our words | Brief | Notes |
|---|---|---|---|
| D1 | DDL for the raw/landing table, the staging table and the per-country target tables, for example in Snowflake. | p.3, item 1 | We add a conformed member table and redemption tables (the layers in `AGENTS.md`). |
| D2 | Load staging with two derived columns: `Age` from DOB, and `Stale_Member` when days since `Flight_Date` > 90. | p.3, item 2 | §6. |
| D3 | SQL and/or Python that splits members into per-country tables, applying "latest record wins" when a member has moved countries. Members related to India go to `Table_India`, and so on for each country. | p.3, item 3 and first bullet | §5, §7. Member identity: ADR-0001. |
| D4 | Flatten the JSON redemption feed into a queryable table, and describe how it joins back to the member profiles. | p.3, item 4 | The JSON's only join key is `member_id` (§3.2): it joins to global members (ADR-0001, `design.md` §12). |
| D5 | Validations: mandatory fields, key-column uniqueness, and checks for the kinds of issue visible in the sample data. | p.3, item 5 | `data_issues.md`: mandatory fields DQ-05, key uniqueness DQ-16, sample issues DI-01 to DI-27. |
| D6 | A live demonstration at interview. | p.3, item 6 | Our choice, not the brief's: `python tasks.py demo` (`make demo` on Linux and macOS) runs locally on the samples, with no credentials (`design.md` §19). |
| D7 | A process designed for billions of records per day across both feeds. | p.3, second bullet | `design.md` §16. |

## 3. Inputs

### 3.1 Member flat file (brief p.1–2)

**Fact.** The brief's layout table, restated:

| Pos | Column | Length | Type | Mandatory | Key column |
|---|---|---|---|---|---|
| 1 | Member Name | 255 | VARCHAR | Y | Y |
| 2 | Member ID | 18 | VARCHAR | Y | N |
| 3 | Enrollment Date | 8 | DATE | Y | N |
| 4 | Last Flight Date | 8 | DATE | N | N |
| 5 | Tier Code | 5 | CHAR | N | N |
| 6 | Agent Name | 255 | CHAR | N | N |
| 7 | State | 5 | CHAR | N | N |
| 8 | Country | 5 | CHAR | N | N |
| 9 | Post Code | 5 | INT | N | N |
| 10 | Date of Birth | 8 | DATE | N | N |
| 11 | Active Member | 1 | CHAR | N | N |

- **Fact.** Records are pipe-delimited and each starts with a pipe. `H` marks the header record,
  which holds the column names. `D` marks a detail record. The sample has one `H` record with
  10 names (`Member_Name` … `Country`, `DOB`, `Is_Active`; no Post Code) and five `D` records
  (Elena, Ravi, Mateo, Nora, Jacob). There is no trailer record. See DI-01 and DI-10.
- **Fact.** Only three fields are mandatory: Member Name, Member ID and Enrollment Date.
  DOB and Last Flight Date are optional.
- **Proposal.** A row missing a mandatory field is quarantined (DQ-05).
- **Fact.** The brief says its design documents give a file-name specification and the file's
  date and time format (examples: YYYYMMDD, HHMMSSTT). It gives no actual file name. See DI-19.

### 3.2 Redemption JSON feed (brief p.2)

- **Fact.** The example is one object with `member_id` (the string `"223457"`), `feed_date` (the
  string `"20240115"`) and a `redemptions` array. Each redemption has `txn_id`, `txn_date`
  (a YYYYMMDD string), `partner`, `miles_redeemed` (a JSON number) and `status` (`COMPLETED`,
  `PENDING`). There is no country and no member name. See DI-12.
- **Fact.** The example is valid JSON. The PDF wraps its long lines, but nothing is missing.
- **Fact.** `member_id` `223457` is Elena in the brief's flat file. No sample file has that ID
  (DI-13).
- **Assumption A14.** A daily file holds many such objects, one per line. A top-level array is
  also accepted. `txn_id` identifies a redemption, so a later feed may resend one with a new
  `status`.

### 3.3 Staging example (brief p.2)

**Fact.** The brief shows an intermediate staging table with the columns `Name`, `Mem_Id`,
`Enroll_Dt`, `Flight_Dt`, `TIER`, `Agent_Name`, `State`, `County`, `DOB` and `FLAG`. It holds
defects to catch, not to copy:
- DOB `3051985` has lost its leading zero (DI-06).
- `Agent_Name` is blank in four of the five rows, although the file has `Sam` in all five (DI-07).
- `County` stands in for Country (DI-08).

### 3.4 Sample files (`data/samples/`; the brief doesn't mention them)

| File | Format | Data rows | Columns |
|---|---|---|---|
| `AUS.xlsx` | Excel workbook, one sheet | 3 | Unique ID, Member Name, Tier Type, Date of Birth, Date of Enrollment, Date of Flight |
| `USA.csv` | CSV, CRLF | 3 | ID, Name, TierCode, EnrollmentDate, FlightDate |
| `IND.csv` | CSV, CRLF | 3 | ID, Name, DOB, TierCode, EnrollmentDate, Individual or Corporate, Flight Date |

- **Fact.** None of the three has a Country column, and none matches the flat-file layout. Each
  uses its own column names and date format (DI-14 to DI-27).
- **Assumption A1.** Each file is a per-country extract from a separate source system. The country
  comes from the file (`AUS`, `USA` and `IND` are ISO 3166-1 alpha-3 codes), and the files feed
  the same pipeline as the flat file. Q2 is the question we would ask.

## 4. Engineering standards

These standards are ours, set in `AGENTS.md`, not the brief's:
- an injectable `as_of_date`;
- idempotent re-runs;
- audit columns on every landing, staging and target table;
- Member IDs kept as strings;
- no silent coercion: every bad value gets its rule's action and is counted.

## 5. Member identity and "latest record wins" (D3, D4)

**Decision (Phase 1, accepted 2026-12-20).** [ADR-0001](adr/0001-member-identity-and-latest-record.md)
chooses option F below. The flat file's and the JSON's IDs are global (`GLOBAL:223457`), while
AUS, USA and IND IDs are local to their source (`AUS:1`). Q1 stays the question we would ask.

Evidence:
- **Fact.** The layout marks Member Name as the key column. Member ID is mandatory but not a key
  (p.2). See DI-02.
- **Fact.** In the brief's flat file the IDs (`223457`, `223458`, `223459`, `22345`, `2256`) are
  unique, and so are the names. The JSON can only join on `member_id`: it has no name or country.
- **Fact.** IDs `1`, `2` and `3` appear in all three sample files, for different people. ID `1` is
  Mike in AUS, Sam in USA and Vikas in IND (DI-17).
- **Fact.** `Mike` appears in AUS (ID 1, tier PLT, enrolled 2022-05-11) and in USA (ID 3, tier GLD,
  enrolled 2021-12-28). See DI-18.
- **Fact.** Within each file, both ID and name are unique. Across all nine sample rows, only the
  pair (source, ID) is unique.
- **Fact.** No sample shows a member who moved countries. Nothing records how recent a row is:
  the file names have no timestamp and there is no updated-at column (DI-19).

**Which key does the evidence support?**
- Within one source: Member ID. It is unique, mandatory, and the JSON's join key.
- Across sources: none.
  - Member ID alone merges different people, and so does Member Name.
  - Member Name can't join the JSON.
  - The pair (source, Member ID) is the only key unique across the samples, but it can never
    detect a move.

Options and their effect on latest-record-wins (LRW):

| Option | Key | Sample rows to members | A move between countries | JSON join | Main risk |
|---|---|---|---|---|---|
| A | Member ID alone | 9 → 3 (Mike, Sam and Vikas become ID 1) | Detected, if IDs are global, as the brief's flat file and JSON imply | Direct | Wrong merges when a source reuses IDs. Needs the ID/name conflict check (DQ-17). |
| B | Member Name alone (the spec's key column) | 9 → 8: the two Mikes merge and LRW drops one from its country table | Detected only if names are unique, which fails at millions of members | Impossible: the JSON has no name | Namesakes merge silently. A spelling change splits a member in two. |
| C | Member ID + Member Name | 9 → 9 | Detected only if ID and name match in both countries | `member_id` only, ambiguous if IDs repeat | A name change creates a new member. |
| D | Source + Member ID | 9 → 9 | Never: in a new country the member has a new key | Needs a country the JSON lacks | Can't meet D3's "moved countries". |
| E | A global key from the source system, for example a card number | Not in the data | Detected | Works if the JSON carries the key | Needs data Incubyte hasn't given. |
| F | Declared per source in config: Member ID where IDs are global (the flat file), source + ID where they are local (the samples) | 9 → 9 | Detected for sources with global IDs | Direct for global IDs | A wrong declaration merges or splits members. |

What "latest" means (A3) is decided in ADR-0001: the extraction time first, then Last Flight
Date, then file name and row number. The candidates considered:
- The file's extraction timestamp. Chosen as the first key: each delivery's control file
  supplies it for every file, samples included (ADR-0004).
- Last Flight Date. It is optional, so it can be NULL. Chosen as the second key, NULLs last.
- Load time. Rejected: re-runs would not be deterministic, and a backfilled old file would win.

The last tie-breaker must be unique: file name plus row number.

## 6. Derived columns (D2) and edge cases for the backlog

`as_of_date` is injected, never read from the clock, and stored next to both columns.

**Age**
- **Fact.** Age is computed from DOB (p.3). DOB is optional (layout row 10: `N`).
- **Assumption A10.** Age is the number of whole years completed on `as_of_date`. A birthday counts
  on the day itself. For someone born on 29 February, a non-leap year's birthday is reached on
  1 March.
- Edge cases:
  - The day before the birthday gives n−1; the birthday itself gives n.
  - DOB equal to `as_of_date` gives 0.
  - DOB on 29 February: not yet on 28 February of a non-leap year, reached on 1 March.
  - DOB after `as_of_date`: quarantine (DQ-11).
  - DOB missing or `NULL`: Age is NULL, with a counted warning (DQ-06, DQ-07).
- **VERIFY.** Snowflake documents `DATEDIFF('year', …)` as counting year boundaries crossed, not
  birthdays, so it can't compute Age on its own. Check with
  `SELECT DATEDIFF('year', '2020-12-31'::DATE, '2021-01-01'::DATE);` (expect 1).
  **Cleared 2026-12-21** on a Snowflake trial account: it gave 1. The SQL must
  compare month and day the way the Python does. Run the cases above against both.

**Stale_Member**
- **Fact.** A member is stale when days since Flight_Date > 90 (p.3). Last Flight Date is
  optional (layout row 4: `N`).
- **Assumption A15.** Flight_Date means Last Flight Date. The staging example calls it `Flight_Dt`.
- **Assumption A9.** Days are calendar days, `as_of_date` minus Last Flight Date. Stale means
  strictly more than 90.
- Edge cases:
  - 90 days gives false; 91 days gives true.
  - A flight on `as_of_date` gives 0 days: false.
  - Across a leap day: from 2023-12-01, 2024-02-29 is 90 days (false) and 2024-03-01 is
    91 days (true).
  - From 2022-12-01, 2023-03-01 is 90 days: false.
  - Last Flight Date missing: NULL, with a counted warning (DQ-08).
  - Flight after `as_of_date`: quarantine (DQ-11).

**`as_of_date` in practice**
- **Fact.** Every sample flight date is in 2021 or 2022. As of today (2026-12-20), every sample
  member is stale, and the brief's members (last flight 2012-10-13) always are.
- **Decision (`design.md` §15).** The demo's member deliveries have business dates 2022-09-13
  and 2022-09-14. Vikas (IND, last flight 2022-06-15) is 90 days out after the first (not
  stale) and 91 days out after the second (stale), with no new Vikas record.
- **Decision (ADR-0004).** `as_of_date` is the delivery's business date, from its control file.
  Staging derives Age and Stale_Member at that date. The conformed and country tables derive
  them at the feed's latest successfully loaded business date (or at a record's own business
  date, when that is later), so a member becomes stale with no new record.

## 7. Routing and target table names (D3)

- **Fact.** The brief's example target is `Table_India`: a country name, not a code (p.3).
- **Proposal (A8).** Follow the brief and use `Table_<country name>`: `Table_India`,
  `Table_Australia`, `Table_United_States`, `Table_Canada`, `Table_Philippines`. A country
  reference table maps each accepted code to a canonical ISO alpha-3 code and a table name, so
  adding a country means adding a row. Snowflake stores unquoted names in upper case
  (`TABLE_INDIA`). Q4 is the question we would ask.
- **Fact.** For the flat file, the country comes from its `Country` column. For the sample files,
  it comes only from the file (DI-15).
- **Assumption A7.** `AU` is standardised to `AUS` and `PHIL` to `PHL` (DQ-12). An unknown code is
  quarantined (DQ-13), never sent to a default table.
- **Assumption A16.** All members are routed, active or not. The brief gives no filter on Active
  Member.
- **Fact (`AGENTS.md`).** Country tables are built from the conformed member table, never
  directly from staging.

## 8. DOB handling

- **Fact.** DOB is optional (layout row 10: Mandatory `N`), so a missing DOB must not drop a member.
- **Fact.** `USA.csv` has no DOB column. In `AUS.xlsx`, cell D2 (Mike) holds the text `NULL`.
- **Proposal.**
  - The text `NULL` is standardised to a real NULL (DQ-06).
  - A missing DOB gives Age NULL, the row still loads, and each such row is counted as a warning
    (DQ-07). In the samples that is 4 rows: 3 in USA and 1 in AUS.
  - `Table_United_States` keeps all three USA members.

## 9. Ambiguities and working decisions

Each assumption below is a working decision: the pipeline is built on it, without waiting for an
answer. Phase 3's README lists them, with how to change each one.

| # | Ambiguity | Evidence | Working decision | Question we would ask |
|---|---|---|---|---|
| A1 | What the three sample files are | Not in the brief; named by country | Per-country source extracts; the country comes from the file | Q2 |
| A2 | Member identity across countries | §5 | Declared per source (ADR-0001): global IDs for the flat file and the JSON, source-scoped IDs for AUS, USA and IND | Q1 |
| A3 | What "latest" means | No timestamp anywhere (DI-19) | Extraction timestamp from the control file (UTC), then Last Flight Date (latest first, missing last), then file name and row number; never load order (ADR-0001) | Q1 |
| A4 | DOB order in the flat file | `03051985` could be 5 Mar or 3 May (DI-05) | MMDDYYYY, like USA.csv and IND.csv | Q3 |
| A5 | 7-digit USA dates | `1052022`, `1152022` (DI-25) | MMDDYYYY with a lost leading zero; pad to 8 digits | Q3 |
| A6 | Post Code | In the layout but not in the sample (DI-01); INT can't hold real postcodes (DI-09) | Optional; stored as VARCHAR(10), a stated deviation (A18, A19) | none |
| A7 | Country code set | `AU` and `PHIL` next to alpha-3 codes (DI-04) | Canonical ISO alpha-3; `AU`→`AUS`, `PHIL`→`PHL` | Q4 |
| A8 | Target table names | `Table_India` (p.3) | `Table_<country name>` | Q4 |
| A9 | Stale boundary; missing flight date | `> 90` (p.3); the field is optional | Strictly more than 90; NULL when missing | Q5 |
| A10 | Age convention, 29 February | Not specified | Completed years; 1 March in non-leap years | none |
| A11 | Tier Code values | `GLD`, `SLV`, `PLT` in all four sources | A closed set; any other value warns (DQ-14) | none |
| A12 | Active Member values | Only `A` appears (brief p.2) | `A` and `I`; any other value warns (DQ-14) | none |
| A13 | `Individual or Corporate` (IND only) | `I`, `C`, `I` (DI-27) | A member type, kept as an optional column; values `I` or `C` | none |
| A14 | JSON framing; `txn_id` | One object shown (DI-12) | One object per line, or an array; `txn_id` is unique per redemption | none |
| A15 | `Flight_Date` in D2 | Staging example `Flight_Dt` | It means Last Flight Date | none |
| A16 | Routing of inactive members | The brief gives no filter | Every member is routed | none |
| A17 | Full snapshots or changes only | The brief says the source sends two feeds every day (p.1), nothing more | Member files are deltas: a member missing from a delivery is unchanged, and nothing is deleted (ADR-0004) | none |
| A18 | Post Code's header name | The layout calls it Post Code (p.2); the sample header has no such field and joins words with underscores, as in `Member_Name` (DI-01) | `Post_Code`, optional | Q2 |
| A19 | Post Code's length | The layout says INT, length 5 (p.2); real postcodes don't fit (DI-09) | VARCHAR(10) in every layer; DQ-15 at 10 characters | none |
| A20 | Time zone of extraction times | The brief gives a date and time format but no zone (p.1); the sources are separate systems (A1) | Control files give ISO 8601 times with an offset (UTC in the demo), compared in UTC | none |

## 10. Questions we would ask

We aren't sending these. They are what we would confirm first with Incubyte; until then, the
working decisions in §9 stand in for the answers.

1. **Member identity.** Is Member ID unique across countries? The layout marks Member Name as the
   key, the JSON joins on `member_id`, and the sample files reuse IDs 1–3 for different people.
   When a member moves country, what links the two records, and what makes one the latest: the
   file timestamp, Last Flight Date, or something else?
2. **Sample files.** Are AUS.xlsx, USA.csv and IND.csv per-country extracts that feed the same
   pipeline as the flat file, with the country taken from the file? And is Post Code part of the
   feed? It is in the layout table but not in the sample records.
3. **Dates.** Is DOB in the flat file MMDDYYYY (`03051985` = 5 March 1985)? And are the USA.csv
   dates MMDDYYYY with the leading zero dropped (`1052022` = 5 January 2022, not 5 October)?
4. **Countries and tables.** We plan to map country codes to ISO alpha-3 (`AU`→`AUS`,
   `PHIL`→`PHL`) and to name tables by country (`Table_Australia`, `Table_United_States`).
   Is that what you expect?
5. **Derived columns.** Should Age and Stale_Member be computed as of the feed's business date?
   Is a member whose last flight was exactly 90 days ago not stale? And what should Stale_Member
   be when Last Flight Date is empty?

## 11. Out of scope

- Freshness and volume-anomaly checks: production only, so they get a short note in `design.md`
  (§23) and no code.
- Checking State codes against a reference list (DI-11).
- Real customer data and secrets.

## 12. Handed to Phase 1

- **ADR-0001:** member identity (§5) and what "latest" means.
- **`design.md`:**
  - the Post Code and text column types (DI-09);
  - the scheduled `as_of_date`;
  - demo inputs: the brief's flat-file and JSON examples become demo fixtures, because the JSON's
    member exists only in the brief's flat file (DI-13);
  - per-country tables versus views at billions of rows per day;
  - a trailer or control count from the source (DI-10).
- **ADR, field-value actions:** the policy in `data_issues.md` §2, with the alternative it
  rejects (keep the row, set the field to NULL and warn) and why.
- **`dq_rules.md`:** formalise DQ-01 to DQ-23, with severities and test IDs.

**Phase 1 outcome.** ADR-0001 to ADR-0004, `design.md`, `dq_rules.md`, `traceability.md` and
`backlog.md` settle every item above. Phase 1 added the working decisions A17 to A20 (§9). Its
new questions were decided on 2026-12-20, each as its default (`design.md` §25).
