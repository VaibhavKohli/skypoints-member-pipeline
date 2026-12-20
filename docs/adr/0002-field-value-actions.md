# ADR-0002: What happens to a bad or missing field value

- **Status:** Accepted, 2026-12-20.
- **Deliverables:** D5. **Evidence:** `data_issues.md` §2. **Rules:** `dq_rules.md`.

## Context

`AGENTS.md` forbids silent coercion: every bad or missing value gets the action its rule
defines, and the run counts it. Phase 0 drafted a policy for field values (`data_issues.md` §2).
This ADR records it, with the alternative it rejects.

The actions:
- **reject:** the file or the run goes no further than landing;
- **quarantine:** the row, record or JSON document is withheld, with its reason and raw values;
- **standardise:** a documented fix, counted, with the raw value kept in landing;
- **warn:** the row passes unchanged and is counted.

## Options

1. **Quarantine the row when a value that is present can't be parsed or is impossible.** Warn
   when an optional value is missing or outside its known set, and standardise known fixes.
   This is the Phase 0 policy.
2. **Keep the row, set the bad field to NULL, and warn.** The row reaches the targets with a
   NULL where the bad value was, and the raw value stays in landing.
3. **Reject the whole file** when any value is bad.
4. **Coerce silently:** guess a date, drop a field. Never: it breaks a non-negotiable.

## Decision

Option 1. Each value meets these cases in order:

| Case | Example | Action | Rules |
|---|---|---|---|
| A known fix | the `NULL` token, a lost leading zero, `AU` | standardise | DQ-06, DQ-10, DQ-12 |
| A mandatory value is missing | no Member ID | quarantine | DQ-05 |
| An optional value is missing | no DOB | warn | DQ-07, DQ-08 |
| Present, but can't be parsed or typed | `2021-13-13`, a 19-character ID | quarantine | DQ-04, DQ-09, DQ-15, DQ-18, DQ-19 |
| Parsed, but impossible | a DOB after `as_of_date` | quarantine | DQ-11 |
| Parsed, but outside the known set | tier `GOLD` | warn | DQ-14 |
| The exception: Country routes the row | `GBR`, which has no table | quarantine | DQ-13 |

File, key, reference and run checks take the actions listed in `dq_rules.md`.

## Why not option 2 (keep the row, NULL the field, warn)

- **NULL would mean two things.** A NULL DOB would mean "not provided" for a USA member and
  "provided but unreadable" for another. Age would be NULL for both. A reader of `Table_India`
  couldn't tell a gap in the source from a defect.
- **A value that can't be parsed often means the record is wrong, not just the field.** A DOB in
  an unexpected shape can mean a shifted column (DI-01) or a misread date layout (DI-05).
  Quarantine stops the whole record instead of publishing a member with silently shifted fields.
- **Quarantine is visible and recoverable.** The row keeps its raw values and reason code. Once
  the source fixes the record and sends it again, the corrected record wins by latest record
  wins (ADR-0001).
- **Option 2 is a standardisation in disguise.** Replacing a value with NULL changes data. Even
  when counted, it publishes a guess: that the field is unknown.

## Why `"12000"` is quarantined while USA dates are padded

A JSON value of the wrong type is a contract break, not a damaged value. USA's 7-digit dates
lost a leading zero in a known, reversible way, so DQ-10 pads them. A string `"12000"` in
`miles_redeemed` means the partner changed its feed. Miles carry value, so a guessed conversion
could misstate a member's balance (DQ-19).

## Trade-offs

- A valid member with one bad optional value, such as an unreadable DOB, is kept out of the
  country tables until the source corrects it. The DQ summary shows the count on every run, so
  a source problem is visible on the day it starts.
- Option 3 would block thousands of good rows for one bad one. Rejection stays for file-level
  problems: the schema, the control file, reconciliation.

## Revisit when

- Quarantine volume for one optional field becomes material. Then add a per-field override
  (not built now) that switches that field to option 2, with its own reason code, rather than
  changing the policy for every field.
