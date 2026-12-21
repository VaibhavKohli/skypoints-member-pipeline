# ADR-0001: Member identity across sources, and what "latest" means

- **Status:** Accepted, 2026-12-20.
- **Built in this submission:** without DQ-24 and DQ-17, which are designed, not built
  (backlog C23). Instead, latest record wins still picks one winner in any load order, but it
  doesn't flag two same-time records that disagree on the country, or a global ID with a new name.
- **Deliverables:** D3 (routing with latest record wins), D4 (the JSON join), D5 (key uniqueness).
- **Evidence:** DI-02, DI-12, DI-13, DI-17, DI-18, DI-19.
- **Rules:** DQ-16, DQ-17, DQ-24, DQ-27. **Tests:** T-048, T-049, T-053 to T-056, T-061, T-065.

## Context

- The layout marks Member Name as the key column. Member ID is mandatory, VARCHAR(18), and not a
  key (brief p.2; DI-02).
- The redemption JSON can only join on `member_id`: it has no name and no country (brief p.2;
  DI-12). Its member, `223457`, is Elena in the brief's flat file (DI-13).
- In the brief's flat file, IDs and names are unique, and each record carries its Country.
- The three sample files reuse IDs `1`, `2` and `3` for different people. ID `1` is Mike (AUS),
  Sam (USA) and Vikas (IND) (DI-17). `Mike` is in AUS (ID 1, `PLT`) and USA (ID 3, `GLD`), with
  different enrolment dates (DI-18).
- Nothing in the samples says when a record was extracted (DI-19). The brief says files carry a
  date and time (p.1) but gives no file name.
- D3 needs a member who moves country to leave the old country's table and appear in the new
  one (brief p.3).

## Options

`requirements.md` §5 shows each option's effect on the samples.

| Option | Key | Verdict |
|---|---|---|
| A | Member ID alone | Merges Mike, Sam and Vikas into one member (DI-17). Rejected. |
| B | Member Name alone (the layout's key column) | Merges the two Mikes (DI-18), can't join the JSON, and namesakes are certain at millions of members. Rejected. |
| C | Member ID and Member Name | A name change creates a new member, and the JSON has no name to join on. Rejected. |
| D | Source and Member ID, for every source | A move between countries can never be detected, so D3's case can't happen. Rejected. |
| E | A global key from the source system | Not in the data. It is what we would ask for (Q1). |
| F | Declared per source: Member ID where IDs are global, source and Member ID where they are local | **Chosen.** |

## Decision

1. **Each source declares the scope of its Member IDs** in `config/sources.toml`, as `key_scope`:
   - `global`: the ID identifies the member across every global source. The SkyPoints flat file
     and the redemption JSON are global: the brief's IDs are unique, and the JSON joins on them.
   - `source`: the ID is unique only within that source. AUS, USA and IND are source-scoped
     (DI-17).
2. **The member key** is `member_key = key_scope || ':' || member_id`. `key_scope` is `GLOBAL` or
   the source ID, so the keys look like `GLOBAL:223457`, `AUS:1` and `USA:1`. A scope never
   contains `:`, so the key is unambiguous. `member_id` stays text and keeps any leading zeros.
3. **Latest record wins** per `member_key`, in this order:
   1. `extracted_at DESC`: the file's extraction time from its control file, in UTC (ADR-0004);
   2. `last_flight_date DESC NULLS LAST`;
   3. `source_file DESC, file_row_number DESC`: unique, so the result is deterministic.

   Load order never decides. No load timestamp, run ID or arrival order is in the ordering.
4. **Same extraction time, different country (DQ-24).** If records of one key share an
   `extracted_at` but disagree on the standardised country, none of them is applied:
   - they all go to quarantine with `COUNTRY_CONFLICT`, and the conflict is counted;
   - the member's current row becomes the latest record left in staging, or they have none;
   - Last Flight Date doesn't settle it: it says when the member flew, not where they live.

   The check also covers records an earlier delivery has already staged. They move to quarantine
   too, so the result doesn't depend on which delivery arrived first (O-3). The quarantine row
   records the run that moved the record and the run that staged it, and the run log counts the
   rows removed from staging (ADR-0004).
5. **Key-column uniqueness (D5).**
   - DQ-16 quarantines every row that shares a Member ID within one file.
   - DQ-27 warns when a Member Name repeats within one file. The layout flags Member Name as the
     key column, but namesakes are legitimate at millions of members, so a repeat is counted,
     not quarantined (O-4).
6. **A global ID with a new name (DQ-17)** is still applied by latest record wins, and it warns
   with `IDENTITY_CONFLICT`. It is either a real name change or a reused ID, and the data can't
   tell which.

## Consequences

- The samples keep nine members. The two Mikes keep separate keys (`AUS:1`, `USA:3`) and stay
  in their own country tables (DI-17, DI-18).
- A move between countries is detected for global sources, which carry Country on every record.
  Elena's synthetic move in the demo exercises it (`design.md` §15).
- A source-scoped member can't move country: their country is their file's. They also can't be
  joined to the JSON, which names no source, so their redemptions would be orphans (DQ-21).
- A wrong declaration merges members (a local source declared global) or splits them (a global
  source declared local). DQ-17 catches the first: a global ID arriving with another name warns.
- The JSON joins on `GLOBAL:<member_id>` (`design.md` §12).

## Revisit when

- The source system provides a global member key (option E). Then every source is global.
- A source's IDs turn out to be global after all, or local. Change its `key_scope` and rebuild
  `core.member_current` from staging.
