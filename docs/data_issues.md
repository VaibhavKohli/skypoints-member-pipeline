# Data issues register

Phase 0. Every issue cites the file, row, column and exact value. The owner's notes were
treated as leads and checked against the original files; §9 lists which ones held. The
requirements and the working decisions `A1`–`A16` are in [`requirements.md`](requirements.md).

The evidence columns are facts. The handling column is a proposal for Phase 1, which
formalises the rules in `dq_rules.md`.

**What the pipeline does today** is in `dq_rules.md`. Four rules named below are designed, not built:
DQ-17 (DI-02, DI-17), DQ-24 (DI-19), DQ-25 (DI-10, DI-19) and DQ-26. So a control file's row counts and
SHA-256 values aren't checked in a run, and an identity or country conflict isn't flagged.

## 1. Evidence base

| File | Bytes | SHA-256 | What it is |
|---|---|---|---|
| `data/samples/AUS.xlsx` | 15,477 | `ab328255d707244f2e92f2644f9aa8a06000671a61a6fa6035871661819233b7` | Excel workbook: one visible sheet, `Sheet1`, range A1:F4 |
| `data/samples/USA.csv` | 129 | `f0f2817de311c0ce352182814938b20484713c7d5a4287b9a11b875db3300f05` | ASCII CSV, CRLF, a header and 3 rows |
| `data/samples/IND.csv` | 207 | `3165fee441e37fd17a2fe6d60fb75e68ea53d1c9609f7d6aeaeb0e27c3e3da5c` | ASCII CSV, CRLF, a header and 3 rows |
| `docs/brief/DE_Assessment_file.pdf` (local only) | 356,391 | `4b5d0d6103595e57a2be03bdeda8f8f223e9fa5400aca78adb12c5d1abcbe8c7` | The brief, 3 pages |

Each copy matches the original the owner supplied, byte for byte (size and SHA-256).

How the claims were checked (all read-only):
- byte dumps (`xxd`, `cat -A`), for delimiters, line endings and byte-order marks;
- `AUS.xlsx` read at XML level with the Python standard library (an .xlsx is a zip of XML
  parts), which gives each cell's type, style and number format rather than an export's
  rendering;
- every date parsed strictly under each candidate format;
- `json.loads` on the brief's JSON, transcribed with the PDF's line wraps kept.

The earlier exports (`AUS(Sheet1).csv`, `USA(in).csv`, `IND(in).csv`) were not used.

How rows are cited: CSV rows by line number, with the header as line 1. XLSX rows by cell
reference, with the header as row 1. The brief by page and by the record's member name.

## 2. Actions

| Action | Meaning |
|---|---|
| reject | The whole file, or the run, goes no further than landing. Its raw rows stay in landing, and the reason is counted once. |
| quarantine | The row goes to the quarantine table with its reason code and raw values. It never reaches staging or the targets. |
| standardise | A deterministic, documented change. The raw value stays in landing, and the row is counted. |
| warn | The row passes unchanged and is counted. |
| decision | No runtime rule. Design, a documented decision or an ADR handles the issue. |

Policy for field values, applied in this order:
- **Known fix.** A null token, a lost leading zero or a non-canonical country code is
  standardised and counted (DQ-06, DQ-10, DQ-12).
- **Missing mandatory value.** Quarantine the row (DQ-05).
- **Missing optional value.** Warn (DQ-07, DQ-08).
- **Present but can't be parsed or typed,** such as a bad date or a value too long for its
  column. Quarantine the row, or the JSON document (DQ-04, DQ-09, DQ-15, DQ-18, DQ-19), because
  it can't be loaded faithfully.
- **Parsed but impossible,** such as a DOB or Last Flight Date after `as_of_date`. Quarantine
  the row (DQ-11): no legitimate record has one, and Age or Stale_Member would be wrong.
- **Parsed but outside the known set** (Tier Code, Active Member, member type, redemption
  status). Warn (DQ-14), because new legitimate values appear. Country is the exception: it
  routes the row, so an unknown code leaves the row with no target table, and it is quarantined
  (DQ-13).

Checks on files, keys, references and runs (schema, uniqueness, orphans, reconciliation) take
the actions listed in §7. Every run reports a row count per rule (the DQ summary).

Phase 1 records this policy as an ADR, with the alternative it rejects (keep the row, set the
field to NULL and warn) and why.

## 3. Register

### 3.1 Brief: flat-file spec and staging example (pages 1–2)

| DI | Evidence | Why it matters | Handling | DQ |
|---|---|---|---|---|
| DI-01 | The layout table has 11 positions: 9 is `Post Code` (5, INT), 10 is `Date of Birth`, 11 is `Active Member`. The sample header record has 10 names, ending `Country`, `DOB`, `Is_Active`, with no Post Code. Each of the 5 detail records has 10 values. | Parsing by layout position would read DOB as Post Code and Is_Active as DOB. A feed that adds Post Code later would shift every field after State. | Map fields by header name, never by position. A detail record whose field count differs from the header's: quarantine. A missing optional column (Post Code): warn once per file. | DQ-04, DQ-02 |
| DI-02 | Layout: Member Name has Key Column `Y`. Member ID has `N`, although it is mandatory and VARCHAR(18). | Names aren't unique identifiers (DI-18), and the JSON joins on `member_id`. The key drives the uniqueness check and latest-record-wins. | ADR-0001: Member ID, scoped per source, is the identity key. A repeated Member ID within a file is quarantined (DQ-16); a repeated Member Name, the layout's key column, warns (DQ-27). | DQ-16, DQ-17, DQ-27 |
| DI-03 | Detail records, Member_Id: `223457`, `223458`, `223459` (6 characters), `22345` (Nora, 5), `2256` (Jacob, 4). | Valid under VARCHAR(18). But storing IDs as numbers on the way (as in DI-06 and DI-24) would strip leading zeros and change them. | IDs stay strings in every layer. Length ≤ 18 is enforced. No fixed length, because the spec gives none. | DQ-15 |
| DI-04 | Detail records, Country: `USA` (Elena), `IND` (Ravi) and `CAN` (Nora) are ISO 3166-1 alpha-3. `AU` (Jacob) is alpha-2. `PHIL` (Mateo) isn't an ISO code; the Philippines is `PHL`. The staging example repeats them under `County`. | Routing needs one code per country: this file's `AU` and AUS.xlsx's `AUS` must reach the same table. | Standardise through a country reference table. `AU`→`AUS` is an ISO mapping; `PHIL`→`PHL` is a working decision (A7). An unknown or missing code: quarantine, never a default table. | DQ-12, DQ-13 |
| DI-05 | Detail records: Enrollment_Date `20101012` and Last_Flight_Date `20121013` are YYYYMMDD (`13` can't be a month). DOB is `03051985` in all five rows, which reads as either MMDDYYYY (5 Mar 1985) or DDMMYYYY (3 May 1985). The brief lists YYYYMMDD as a file date format (p.1). | One record uses two date layouts. A wrong DOB order still gives a valid date, so nothing fails, but Age is wrong near birthdays. | The source config sets the date format of each field. DOB is read as MMDDYYYY (working decision A4), like the month-first USA.csv and IND.csv. Unparseable: quarantine. | DQ-09 |
| DI-06 | Staging example, DOB: `3051985` in all five rows, where the detail records hold `03051985`. `Enroll_Dt` and `Flight_Dt` are still undelimited numbers. | The staging load stored an 8-character date as a number and lost the leading zero. DI-25 shows the same thing in a source file. | Landing columns are VARCHAR, so nothing is lost before typing, and staging types dates as DATE. A test loads `03051985` and expects 1985-03-05. An MMDDYYYY value that arrives already damaged, like this DOB, is padded by DQ-10; a YYYYMMDD value never is. | decision; DQ-10 |
| DI-07 | Agent_Name is `Sam` in all five detail records. The staging example has `Sam` for Elena and blanks for Ravi, Mateo, Nora and Jacob. | A silent load defect. The row counts still match (5 and 5), so only a column-level check finds it. | Reconcile each mapped column's non-null count from landing to staging, net of counted standardisations. Any other difference fails the run. Row counts are reconciled too. | DQ-23, DQ-22 |
| DI-08 | Staging example headers: `County` for Country, `FLAG` for Is_Active, and `Mem_Id`, `Enroll_Dt`, `Flight_Dt`, `TIER`. | A county isn't a country, and ad hoc renames break the trail from file to table. | One canonical column mapping per source, fixed in `design.md`. Staging uses its names. | decision |
| DI-09 | Layout: Post Code is `INT`, length 5. Agent Name is `CHAR` 255. Tier Code, State and Country are `CHAR` 5. | INT drops leading zeros (Darwin's postcode `0800`, Boston ZIP codes such as `02108`). It can't hold Canada's `A1A 1A1` format or India's 6-digit PINs, and CAN and IND are both in the sample. Many databases pad CHAR with blanks. | Stated deviation: Post Code is VARCHAR(10) in every layer (A19), and the text columns are VARCHAR too. No sample has a Post Code value. Snowflake treats CHAR as VARCHAR without padding. VERIFY: `SELECT LENGTH('a'::CHAR(5));` (expect 1). **Cleared 2026-12-21** on a Snowflake trial account: it gave 1. | decision; DQ-15 |
| DI-10 | Every record starts with a pipe, then `H` or `D`. There is no trailer record, and no record count anywhere in the layout. | A naive split gives an empty first field, and record types must be checked. Without a trailer, a truncated file looks complete. | The parser drops the empty first field and checks the record type; an unknown type is quarantined. Each delivery comes with a control file giving every file's data-record count and SHA-256, which the pipeline checks (DQ-25). In production the source sends it; the demo writes its own (`design.md` §4). The pipeline also reconciles its own row counts (DQ-22). | DQ-04, DQ-22, DQ-25 |
| DI-11 | Detail records, State: `CA`, `TN`, `NCR`, `ONT`, `VIC`. `ONT` isn't the ISO 3166-2 or Canada Post code for Ontario, which is `ON`. | The conventions are mixed. Nothing in the brief uses State, and it gives no reference list. | Keep as received. Check only that the length is ≤ 5. | decision; DQ-15 |

### 3.2 Brief: redemption JSON (page 2)

| DI | Evidence | Why it matters | Handling | DQ |
|---|---|---|---|---|
| DI-12 | One object: `member_id` `"223457"` (a string), `feed_date` `"20240115"`, and a `redemptions` array of two. Their `txn_id` values are `RX10091` and `RX10092`, `txn_date` `20240110` and `20240113`, `miles_redeemed` `12000` and `5000` (numbers), `status` `COMPLETED` and `PENDING`. There is no country and no member name. | It needs one row per redemption, and its dates are strings. Its only join key is `member_id`, so the join depends on ADR-0001. The brief doesn't say how the file is framed: one array, or one object per line. | Flatten to one row per `txn_id`, with dates parsed strictly as YYYYMMDD. A malformed document, an invalid redemption or a duplicate `txn_id`: quarantine. An unknown status: warn (A14). | DQ-18, DQ-19, DQ-20, DQ-14 |
| DI-13 | `member_id` `223457` is Elena in the brief's flat file. The sample files have only IDs `1` to `3`. | A demo that loads only the sample files would report every redemption as an orphan. | Orphans warn and are kept, then re-checked on later runs, because a member can arrive after their redemptions. The demo also loads the brief's flat-file example (`design.md` §15). | DQ-21 |

### 3.3 Sample files: across files

| DI | Evidence | Why it matters | Handling | DQ |
|---|---|---|---|---|
| DI-14 | Headers. AUS row 1: `Unique ID`, `Member Name`, `Tier Type`, `Date of Birth`, `Date of Enrollment`, `Date of Flight`. USA line 1: `ID,Name,TierCode,EnrollmentDate,FlightDate`. IND line 1: `ID,Name,DOB,TierCode,EnrollmentDate,Individual or Corporate,Flight Date`. The brief's own header (`Member_Id`, `DOB`, `Is_Active`) also differs from its layout names (Member ID, Date of Birth, Active Member). | The same field has different names and positions (Flight Date, FlightDate, Date of Flight). A renamed or dropped column must be caught before any row is processed. | A source config per file with an explicit column mapping, and a header check per file (§5). | DQ-01, DQ-02, DQ-03 |
| DI-15 | No sample file has a Country column (headers above). The files are named `AUS`, `USA` and `IND`. | Routing needs a country, and for these files only the file name gives one. The flat file carries the country on every row. | The source config sets the country of a per-country file (A1). The flat file uses its Country column. | decision; DQ-12, DQ-13 |
| DI-16 | No sample file has Agent Name, State, Post Code or Active Member, nor Country. USA.csv also has no DOB. | These staging columns are empty because of the source, not because rows are bad. USA members can't get an Age. | Each source's config lists the columns it provides, and the rest are NULL in staging. A missing DOB gives Age NULL and one warning per row; DOB is optional (layout row 10: `N`). | DQ-07, DQ-02 |
| DI-17 | ID `1`: Mike (AUS B2), Sam (USA line 2), Vikas (IND line 2). ID `2`: Jonnathan (AUS B3), John (USA line 3), Rahul (IND line 3). ID `3`: Cristina (AUS B4), Mike (USA line 4), Sameer (IND line 4). | Member ID alone can't identify a member across files: keyed on ID, nine people become three. | ADR-0001: AUS, USA and IND IDs are scoped to their source (`AUS:1`, `USA:1`), so they never merge. A global ID arriving with a new name warns (DQ-17). | DQ-16, DQ-17 |
| DI-18 | `Mike` is in AUS B2 (ID 1, `PLT`, enrolled 2022-05-11) and USA line 4 (ID 3, `GLD`, enrolled `12282021`). | Keyed on Member Name (the spec's key column), the two merge, and latest-record-wins removes one from its country table. The different enrolment dates and tiers suggest two people, but the data can't prove it. | ADR-0001: the two Mikes have different keys (`AUS:1`, `USA:3`) and stay in their own country tables. A name repeated within one file warns (DQ-27). | DQ-16, DQ-27 |
| DI-19 | The file names `AUS.xlsx`, `USA.csv` and `IND.csv` carry no date or time, and no column says when a row last changed. The brief expects a date and time format for files (p.1) but gives no file name. | Latest-record-wins needs an order, and the samples give none. | ADR-0001 (A3): the extraction time from the delivery's control file (UTC), then Last Flight Date (latest first, missing last), then file name and row number. Load order never decides. Records with the same extraction time and different countries are quarantined (DQ-24). | decision; DQ-24 |
| DI-20 | In USA.csv and IND.csv every line, including the last, ends in `0D 0A` (4 of 4). There is no BOM and no non-ASCII byte. AUS is an .xlsx workbook (a zip). | A reader that splits on LF leaves `\r` on the last field (`FlightDate\r`), so the header check and date parsing fail. Git for Windows would have rewritten the line endings; `.gitattributes` now prevents that. | Each file type gets the reader its config names. CSVs are read with the csv module's newline handling. | decision |

### 3.4 AUS.xlsx

| DI | Evidence | Why it matters | Handling | DQ |
|---|---|---|---|---|
| DI-21 | Date cells are numbers with the stored format code `yyyy\-mm\-dd` (hyphens escaped with backslashes, displayed as 2022-05-11; style 1, numFmtId 164), in the 1900 date system (`date1904` off): E2 `44692` = 2022-05-11, F2 `44774` = 2022-08-01, D3 `35777` = 1997-12-13, F3 `44566` = 2022-01-05, D4 `35866` = 1998-03-12, E4 `44632` = 2022-03-12, F4 `44640` = 2022-03-20. E3, in the same column, is text. | An export shows ISO text. That hides two facts: the reader must convert serial numbers, and it must also handle text cells in a date column. | The xlsx reader converts numeric date cells (1900 system) and parses text cells with the configured ISO format. Failures go to DQ-09. | decision; DQ-09 |
| DI-22 | E3 (ID 2, Jonnathan), Date of Enrollment: the text `2021-13-13`. His DOB is 1997-12-13 (D3). Cristina enrolled on her birthday: DOB 1998-03-12 (D4), enrolled 2022-03-12 (E4). | Month 13 has no valid reading, and guessing one would invent data. Enrollment Date is mandatory. Context, not handling: `2021-13-13` may be a typo for 2021-12-13, which would put Jonnathan's enrolment on his birthday too. The pipeline still doesn't guess; this is a question for the data owner. | Quarantine the row and keep the raw value. | DQ-09 |
| DI-23 | D2 (ID 1, Mike), Date of Birth: the text `NULL` (a shared string). | Parsed as a date it fails, and the row would be quarantined, although the member is valid. DOB is optional. | Standardise the token to NULL. The missing DOB then warns, and Age is NULL. | DQ-06, DQ-07 |
| DI-24 | A2 to A4, Unique ID: numeric cells `1`, `2`, `3`. | IDs are strings (VARCHAR(18)). A reader that returns floats would give `1.0`. Any leading zeros were lost before the file reached us and can't be recovered. | Write integral numeric cells as integer text (`1`), with a test. | decision |

### 3.5 USA.csv

| DI | Evidence | Why it matters | Handling | DQ |
|---|---|---|---|---|
| DI-25 | EnrollmentDate: `6152022` (line 2), `1052022` (line 3), `12282021` (line 4). FlightDate: `8202022`, `1152022`, `12302021`. | 7-digit values fail a strict 8-digit parse. Worse, Python's `strptime('1052022', '%m%d%Y')` silently returns 2022-10-05, and `strptime('1152022', '%m%d%Y')` returns 2022-11-05, not dates in January. | Left-pad 7-digit values to 8 digits and parse as MMDDYYYY (standardise, counted). Padding is safe here only because the format starts with the month; DQ-10 never pads a YYYYMMDD field. Anything that still fails: quarantine. Check the length before parsing. See A5 and the analysis in §4. | DQ-10, DQ-09 |

### 3.6 IND.csv

| DI | Evidence | Why it matters | Handling | DQ |
|---|---|---|---|---|
| DI-26 | Dates are M/D/YYYY, unpadded. A day above 12 proves month-first in every column: DOB `8/13/1982` (line 3) and `8/13/1952` (line 4); EnrollmentDate `2/20/2022` (line 4); Flight Date `6/15/2022` (line 2) and `2/25/2022` (line 4). `12/1/1998`, `3/5/2022` and `3/10/2022` would also parse day-first. | Dates in India are usually written day-first, so a parser that guesses would read `3/5/2022` as 3 May. | The format is fixed per source in config (M/D/YYYY) and parsed strictly, one format per column. | DQ-09 |
| DI-27 | An extra column, `Individual or Corporate` (line 1, column 6), with values `I`, `C`, `I`. | It isn't in the spec. Dropping it loses information, and its `I` could be mistaken for an inactive flag. | Keep it in landing and map it to an optional staging column (A13). A value other than `I` or `C` warns. It is in IND's config, so the header check doesn't warn. | DQ-14 |

## 4. USA dates: does the lost-leading-zero theory hold?

Two theories:
- **A.** The source wrote MMDDYYYY (8 characters, matching the spec's DATE length of 8).
  Storing the value as a number dropped the leading zero of months 1 to 9.
- **B.** The source wrote M/D/YYYY without zero padding (like IND.csv), and the slashes were
  later removed.

| Line | Column | Value | Digits | Theory A | Theory B |
|---|---|---|---|---|---|
| 2 | EnrollmentDate | `6152022` | 7 | 2022-06-15 | 2022-06-15 |
| 2 | FlightDate | `8202022` | 7 | 2022-08-20 | 2022-08-20 |
| 3 | EnrollmentDate | `1052022` | 7 | 2022-01-05 | 2022-10-05 |
| 3 | FlightDate | `1152022` | 7 | 2022-01-15 | 2022-01-15 or 2022-11-05 |
| 4 | EnrollmentDate | `12282021` | 8 | 2021-12-28 | 2021-12-28 |
| 4 | FlightDate | `12302021` | 8 | 2021-12-30 | 2021-12-30 |

- **Order.** Month-first is proven: `12282021` can only be 28 Dec 2021. Day-first would give
  month 28.
- **6-digit values: none.** Under B, a date with a 1-digit month and a 1-digit day has 6
  digits (1/5/2022 becomes `152022`). None appear, which fits A, but six values are a small
  sample.
- **Do the 8-digit values zero-pad the day?** The file can't say. Both have two-digit days (28
  and 30). An 8-digit date with a day below 10 (such as `12052021`, possible only under A) would
  settle it, and so would any 6-digit date (possible only under B). The file has neither.
- **Only line 3 (John) depends on the theory.** The other four values read the same either way.
- **The cross-field check doesn't decide it.** Under A, every flight follows its enrolment (by
  66, 10 and 2 days). Under B, line 3 can also be consistent (5 Oct, then 5 Nov).
- **Corroboration.** The brief's own staging example shows the same mechanism: `03051985`
  became `3051985` (DI-06).
- **Verdict.** The data is consistent with A but doesn't prove it.
- **Proposed handling.**
  - Pad each 7-digit value with one leading zero (DQ-10, `DATE_ZERO_PADDED`, counted per value).
    This is safe only because the format starts with the month, so the only zero a number can
    lose is the month's. DQ-10 never pads a YYYYMMDD field: `2010112` would become `02010112`, a
    date in the year 201. A 7-digit value in a YYYYMMDD field is quarantined (DQ-09).
  - Then parse strictly as MMDDYYYY.
  - Any other length, or a date that is still invalid after padding: quarantine (DQ-09).
  - A5 in `requirements.md` records this as a working decision.
- **If B is right.** John's enrolment would be 5 Oct 2022, not 5 Jan, and his Stale_Member could
  flip. The DQ summary counts every padded value, so the exposure is visible.
- **Parser trap.** `strptime` accepts unpadded fields, so it silently applies B to `1052022`. The
  parser must check for exactly 8 digits before parsing. This needs a test.

## 5. Schema check per source

The check runs on the header, before any row is processed. Each source config lists its
expected columns, maps each one to a staging column and marks it mandatory or optional.

| Case | Example | Action | Reason code | DQ |
|---|---|---|---|---|
| No config matches the file name | `UK.csv`, with no `UK` config | reject file | `SOURCE_UNKNOWN` | DQ-01 |
| No header, or an empty file | a 0-byte `USA.csv` | reject file | `SCHEMA_NO_HEADER` | DQ-01 |
| A column name appears twice in the header | the USA header with `ID` twice | reject file | `SCHEMA_DUPLICATE_COLUMN` | DQ-01 |
| A mandatory column is missing (one that maps to Member Name, Member ID or Enrollment Date) | `USA.csv` without `ID` | reject file | `SCHEMA_MISSING_MANDATORY_COLUMN` | DQ-01 |
| An optional column is missing | `IND.csv` without `DOB` | warn once per file; the column is NULL | `SCHEMA_MISSING_OPTIONAL_COLUMN` | DQ-02 |
| A column that isn't in the config | a new `Email` column | warn once per file; kept in landing, not mapped | `SCHEMA_UNEXPECTED_COLUMN` | DQ-03 |
| The same columns in a different order | DOB is third in IND and fourth in AUS | pass: the mapping is by name | none | none |
| A flat-file detail record whose field count differs from the header's | 11 fields under a 10-name header | quarantine the record | `RECORD_FIELD_COUNT` | DQ-04 |
| A flat-file record type other than `H` or `D` | `T` | quarantine the record | `RECORD_TYPE_UNKNOWN` | DQ-04 |

- **Why reject a file with a missing mandatory column?** Every row would fail DQ-05 anyway.
  One reason at file level is clearer than thousands at row level, and it stops a broken extract
  early. The raw rows still land.
- **Why reject a repeated column name?** Mapping is by name, so a repeated name makes it
  ambiguous which column a value comes from.
- **Why only warn on an extra column?** New columns are usually additive. Landing keeps them, so
  nothing is lost.
- **Assumption.** Header names must match the config exactly, after surrounding spaces are
  trimmed. `FlightDate` and `Flight Date` count as different names; each source's config spells
  its own.

## 6. DQ coverage by dimension

| Dimension | Evidence (brief or samples) | Rules |
|---|---|---|
| Completeness | Mandatory per the layout: Member Name, Member ID, Enrollment Date (present in every sample row). Optional DOB missing: USA has no DOB column, and AUS D2 is `NULL`. The optional Last Flight Date drives Stale_Member. | DQ-05, DQ-06, DQ-07, DQ-08 |
| Validity: formats | AUS E3 `2021-13-13`; USA 7-digit dates; IND M/D/YYYY; the flat file's DOB alongside YYYYMMDD | DQ-09, DQ-10 |
| Validity: allowed values | Tier `GLD`/`SLV`/`PLT` in all four sources; Country `AU`, `PHIL`; Active Member `A`; IND `I`/`C`; JSON status `COMPLETED`/`PENDING` | DQ-12, DQ-13, DQ-14 |
| Validity: ranges | Age and Stale_Member need DOB and Last Flight Date on or before `as_of_date` (D2). No sample breaks this. | DQ-11 |
| Validity: lengths | Spec lengths: ID 18, name 255, codes 5, flag 1. No sample breaks them. | DQ-15 |
| Uniqueness | The brief asks for key-column uniqueness; `Mike` is in AUS and USA; IDs 1–3 are in every file | DQ-16, DQ-17, DQ-20, DQ-24, DQ-27 |
| Consistency across fields | Enrolment on or before last flight holds in all 8 parseable sample rows and in the brief's 5. DOB before enrolment holds wherever both exist. | none: no evidence of a violation (§8) |
| Referential integrity | The JSON's `member_id` `223457` exists only in the brief's flat file | DQ-21 |
| Reconciliation | The staging example lost Agent_Name in 4 of 5 rows; there is no trailer to check counts against | DQ-22, DQ-23 |
| Delivery completeness | No trailer or count anywhere (DI-10); file names carry no time (DI-19) | DQ-25, DQ-26 |
| Schema | Three schemas, none matching the spec; the layout has 11 fields and the sample 10 | DQ-01 to DQ-04 |
| Freshness, volume | Production only; nothing in the samples | a note in `design.md` (Phase 1), no code |

## 7. Proposed DQ rules (draft)

The Phase 0 draft. [`dq_rules.md`](dq_rules.md) is now the authoritative list. Phase 1 settled
DQ-16 and DQ-17 (ADR-0001) and added DQ-24 to DQ-27, shown at the end of this table. The
numbers are stable.

| DQ | Check | Action | Reason codes | From |
|---|---|---|---|---|
| DQ-01 | The file matches a source config, and its header has every mandatory column and no repeated name | reject file | `SOURCE_UNKNOWN`, `SCHEMA_NO_HEADER`, `SCHEMA_DUPLICATE_COLUMN`, `SCHEMA_MISSING_MANDATORY_COLUMN` | DI-14 |
| DQ-02 | A configured optional column is missing from the header | warn, once per file | `SCHEMA_MISSING_OPTIONAL_COLUMN` | DI-01, DI-16 |
| DQ-03 | A header column isn't in the config | warn, once per file | `SCHEMA_UNEXPECTED_COLUMN` | DI-14 |
| DQ-04 | A flat-file record type is `H` or `D`, and each detail record has as many fields as the header | quarantine row | `RECORD_TYPE_UNKNOWN`, `RECORD_FIELD_COUNT` | DI-01, DI-10 |
| DQ-05 | The mandatory fields are present: Member Name, Member ID, Enrollment Date | quarantine row | `MISSING_MANDATORY_FIELD` | D5 |
| DQ-06 | A null token (`NULL`, or an empty value) becomes NULL | standardise | `NULL_TOKEN` | DI-23 |
| DQ-07 | DOB is missing, so Age is NULL | warn | `DOB_MISSING` | DI-16, DI-23 |
| DQ-08 | Last Flight Date is missing, so Stale_Member is NULL | warn | `FLIGHT_DATE_MISSING` | D2, A9 |
| DQ-09 | A date doesn't parse with its configured format | quarantine row | `INVALID_DATE` | DI-05, DI-21, DI-22, DI-25, DI-26 |
| DQ-10 | A 7-digit value in a date field whose 8-digit format starts with the month or day (MMDDYYYY) is left-padded with one zero. Never a YYYYMMDD field: `2010112` would become `02010112`, a date in the year 201. | standardise | `DATE_ZERO_PADDED` | DI-06, DI-25 |
| DQ-11 | DOB or Last Flight Date is after `as_of_date` | quarantine row | `DATE_AFTER_AS_OF` | D2 |
| DQ-12 | A non-canonical country code is mapped to ISO alpha-3 | standardise | `COUNTRY_STANDARDISED` | DI-04 |
| DQ-13 | The country is missing or not in the reference table | quarantine row | `COUNTRY_UNKNOWN` | DI-04, DI-15 |
| DQ-14 | A value is outside its allowed set: Tier Code, Active Member, member type, redemption status | warn | `VALUE_NOT_ALLOWED` | DI-12, DI-27, A11, A12 |
| DQ-15 | A value is longer than its spec length | quarantine row | `LENGTH_EXCEEDED` | DI-03, DI-09, DI-11 |
| DQ-16 | Member ID is unique within a file (ADR-0001) | quarantine every row that shares it | `DUPLICATE_KEY` | D5, DI-17, DI-18 |
| DQ-17 | A global Member ID arrives with a Member Name that its earlier records don't have (ADR-0001) | warn | `IDENTITY_CONFLICT` | DI-02, DI-17 |
| DQ-18 | A JSON document parses and has `member_id` and a `redemptions` array | quarantine document | `JSON_INVALID` | DI-12 |
| DQ-19 | A redemption has a `txn_id`, a valid `txn_date` (YYYYMMDD) and an integer `miles_redeemed` | quarantine row | `REDEMPTION_INVALID` | DI-12 |
| DQ-20 | `txn_id` is unique within a feed | quarantine the duplicates | `DUPLICATE_TXN` | DI-12 |
| DQ-21 | A redemption's `member_id` matches a conformed member | warn, re-checked on the next run | `ORPHAN_REDEMPTION` | DI-13 |
| DQ-22 | Row counts reconcile: file to landing to staging plus quarantine, and conformed members to the country tables | reject run | `RECON_ROW_COUNT` | DI-07, DI-10 |
| DQ-23 | Each mapped column's non-null count reconciles from landing to staging, net of counted standardisations | reject run | `RECON_COLUMN_LOSS` | DI-07 |
| DQ-24 | Records of one member key with the same extraction time agree on the country (Phase 1) | quarantine all of them; the member's current row becomes the latest record left in staging, or none | `COUNTRY_CONFLICT` | DI-19 |
| DQ-25 | Every file matches its control-file entry: present, the same SHA-256 and data-record count, none unlisted apart from the control file itself, a valid extraction time (Phase 1) | reject file | `CONTROL_INVALID`, `CONTROL_FILE_MISSING`, `CONTROL_SHA256_MISMATCH`, `CONTROL_ROW_COUNT_MISMATCH`, `FILE_NOT_IN_CONTROL`, `CONTROL_TIMESTAMP_INVALID` | DI-10 |
| DQ-26 | A path already loaded arrives with a different SHA-256 (Phase 1) | reject file | `FILE_NAME_REUSED` | ADR-0004 |
| DQ-27 | A Member Name repeats within a file (Phase 1) | warn | `DUPLICATE_NAME` | DI-02, DI-18 |

## 8. Considered, no rule

- **Enrolment after last flight.** It doesn't happen in the samples or the brief, so there's no
  rule: the owner's bar is evidence or a brief requirement. Revisit if the business says it's invalid.
- **State codes against a reference list.** See DI-11.
- **Whitespace and encoding.** The CSVs have no leading or trailing spaces and no non-ASCII
  bytes, and AUS's shared strings have no padding. Nothing is trimmed, so nothing changes
  silently.
- **Member ID characters.** Every source uses digits only, but the spec says VARCHAR, so there's
  no digits-only rule.
- **Exact duplicate rows.** None in the samples. Idempotent re-runs come from the design (the
  file registry and keyed merges, ADR-0004), not from a DQ rule.

## 9. The owner's leads, checked

| Lead | Result | Where |
|---|---|---|
| The layout has 11 fields, with Post Code at 9; the header and detail records have 10 | Holds | DI-01 |
| The Key Column flag is on Member Name, not Member ID | Holds | DI-02 |
| Member ID lengths vary (223457, 22345, 2256) | Holds | DI-03 |
| Country codes are mixed: USA/IND/CAN, AU, PHIL | Holds | DI-04 |
| Enrollment and Flight dates are YYYYMMDD; DOB is MMDDYYYY | Partly. YYYYMMDD is confirmed by `20121013`. The DOB order isn't: `03051985` could also be DDMMYYYY. | DI-05 |
| The staging DOB `3051985` lost its leading zero | Holds | DI-06 |
| Staging has `County`, `FLAG`, and Agent_Name blank in rows 2–5 | Holds | DI-07, DI-08 |
| Agent Name is CHAR(255); Post Code is INT | Holds | DI-09 |
| Leading pipe, H/D records, no trailer | Holds | DI-10 |
| The JSON sample isn't valid: the first object is cut off | Doesn't hold. The PDF wraps each redemption onto a second line, between `"miles_redeemed":` and `12000`. JSON allows whitespace between tokens, and the transcription parses with `json.loads`. The PDF wraps other long lines too (on p.1 the header breaks inside `Country`), so text copied from it can look broken. | DI-12 |
| Three schemas, none matching the spec; no Country column; USA has no DOB; IND adds Individual or Corporate | Holds | DI-14 to DI-16, DI-27 |
| AUS uses ISO dates | Corrected. The dates are Excel serial numbers displayed as `yyyy-mm-dd`; only E3 is text. | DI-21 |
| IND uses M/D/YYYY | Holds; month-first is proven in every column | DI-26 |
| USA dates are undelimited and may have lost leading zeros; `1052022` and `1152022` are ambiguous | Holds. The data is consistent with lost zeros but doesn't prove it, and only line 3 is affected. | DI-25, §4 |
| AUS `2021-13-13` is invalid | Holds (E3, stored as text) | DI-22 |
| AUS has a literal `NULL` DOB | Holds (D2) | DI-23 |
| IDs 1–3 repeat in every file; Mike is in AUS (1) and USA (3) | Holds | DI-17, DI-18 |
| CRLF line endings; AUS arrives as .xlsx | Holds | DI-20 |

Found in the originals and not in the notes:
- the ambiguous DOB order (DI-05);
- the State codes (DI-11);
- the orphan redemption in a samples-only demo (DI-13);
- no recency signal (DI-19);
- dates stored as Excel serial numbers (DI-21);
- IDs stored as numbers (DI-24);
- the `strptime` trap (DI-25).
