# ADR-0004: Deliveries, the business date, and derived columns over time

- **Status:** Accepted, 2026-12-20.
- **Built in this submission:** without the control-file checks (DQ-25 and DQ-26, backlog
  C11) and the date freeze on a rejected file (C38), which are designed, not built. Instead, these
  guards stop the run before anything lands, with an error that names the file:
  - an extraction time with no offset;
  - a loaded path that arrives with different content;
  - a listed file that is missing, or can't be read as its format;
  - a path listed twice, or one that isn't plain and relative to the inbox;
  - a source that belongs to the other feed;
  - a control file that can't be read, or has a value of the wrong kind.

  The business date moves even if a file is rejected, and a SHA-256 or row count that differs from the
  control file isn't noticed.
- **Deliverables:** D2, D3, D7. **Rules:** DQ-11, DQ-22, DQ-23, DQ-25, DQ-26.
- **Tests:** T-024 to T-027, T-030 to T-032, T-039, T-057 to T-062, T-064 to T-066.

## Context

- Age and Stale_Member depend on a date, so they change with no new record. A member who stops
  flying becomes stale on the 91st day after their last flight (brief p.3: days since
  Flight_Date > 90).
- D2 asks staging to carry both. `AGENTS.md`: `as_of_date` is injected, never read from the
  clock, and stored next to them.
- The owner's Phase 1 decisions:
  - `as_of_date` is the feed's business date, per feed;
  - deliveries may arrive out of order, and the final tables must not depend on load order;
  - each delivery comes with a control file giving each file's row count and SHA-256.
- The brief doesn't say whether the daily member files are full snapshots or changes only.

## Decision

1. **A delivery is one control file** (JSON). It gives the delivery's ID, its feed (members or
   redemptions) and its business date. For each file it gives:
   - the path, the source and the row count;
   - the SHA-256;
   - `extracted_at`, in ISO 8601 with an offset (UTC in the demo);
   - a provenance label.

   In production the source system sends the control file. In the demo we write it ourselves.
   One run processes one delivery, and the run's `as_of_date` is the delivery's business date.
2. **Member files are deltas** (A17). A member missing from a delivery is unchanged, and nothing
   is deleted: the brief gives no deletion signal.
3. **Staging** derives Age and Stale_Member at the delivery's business date (D2), and stores that
   date as `as_of_date`. DQ-11 uses the same date. A staged row never changes afterwards, with
   one exception: DQ-24 moves an already-staged record to quarantine (ADR-0001). The quarantine
   row records the run that staged the record and the run that moved it, and the run log counts
   the rows removed from staging.
4. **The conformed table and the country tables** derive them at **the feed's business date**:
   the latest business date among the feed's deliveries that loaded successfully
   (`control.feed_state`). When that date moves, every member's Age, Stale_Member and
   `as_of_date` are recomputed. This is how a member who stops flying becomes stale with no new
   file. One refinement: each row uses the later of the feed's date and its winning record's own
   business date. So a record published while the date is frozen (decision 5) never shows
   negative days since flight, or an Age of -1.
5. **"Loaded successfully"** means the run committed and no file in the delivery was rejected:
   - a rejected file doesn't stop the delivery's other files, because rejection is per file,
     but the date doesn't move;
   - a rejected run (DQ-22, DQ-23) publishes nothing from its delivery beyond landing.
6. **A late delivery**, whose business date is earlier than the feed's, loads normally. Its
   records compete by `extracted_at` (ADR-0001), and it never moves the date back.
7. **An empty delivery** is valid and moves the date: a control file that lists no files, or
   only files with no data records. A source with no changes still reports its day.
8. **Re-runs:**
   - a file already loaded (same path, same SHA-256) is skipped;
   - the same path with another SHA-256 is rejected (DQ-26), unless the earlier copy was itself
     rejected, in which case the new copy loads;
   - a re-run that changes nothing writes nothing: its run log shows zero rows inserted or
     updated;
   - landing inserts only rows it doesn't have yet, and typing reads a file's rows by
     (`source_file`, `file_sha256`). So a re-run after a rejected run, or a byte-identical
     re-send of a rejected file, never lands a record twice (`design.md` §6).

## Trade-off: freeze the date, or advance it

- **Chosen: freeze.** One rejected file freezes the date, and so Age and Stale_Member, for every
  member until a clean delivery arrives. The derived columns never claim a date whose delivery
  is incomplete.
  - The records the partial delivery did publish carry their own business date (decision 4).
  - Everyone else stays at the frozen date.
  - Recovery: the fixed file is re-sent, and the delivery runs again. The good files are
    skipped, the fixed file loads, and the date moves.
- **Alternative: advance anyway**, and flag the source as behind. Everyone else gets fresher
  derived columns, but the failing source's members get stale flags computed without their
  latest records.
- **What we'd do next:** a business date per source, so a source's failure freezes only its own
  members (`design.md` §26).

## Snapshots or deltas

- **Deltas (chosen):** one row per change, which suits billions of records a day. Members never
  disappear by omission.
- **Full snapshots:** they would allow deletions (absent means left the programme). But they cost
  a full comparison per source per day, and they need a rule for absence that the brief doesn't
  give.

## Country tables: tables or views

- **Tables (chosen):** D1 asks for country tables. They are refreshed from the conformed table on
  every run:
  - rows of members who left the country are deleted;
  - new and changed rows are merged;
  - unchanged rows aren't written.

  When the business date moves, every row changes (its `as_of_date` at least), so every row is
  rewritten. That is one rewrite a day of millions of members, which is cheap in Snowflake. The
  refresh is DML only and runs inside the run's transaction; a new country's table is created
  in the prepare step before it (`design.md` §4).
- **Views (the alternative at scale):** views over the conformed table would compute Age and
  Stale_Member from the stored dates and the feed's business date. There would be no daily
  rewrite, but they would be views, not the tables D1 asks for (`design.md` §16, O-6).
