# Demo script

About 13 minutes, plus questions. Everything runs locally on DuckDB, with no credentials.

## Before the call

```
python tasks.py setup
python tasks.py demo
```

- Run the demo once, so that a missing package or a slow first start shows up now.
- Make the terminal at least 125 characters wide.
- Have these open: `config/sources.toml`, `sql/31_member_staging.sql`, `sql/40_member_current.sql`,
  `docs/dq_rules.md`, `AGENTS.md`.

## 1. The problem (1 minute)

> SkyPoints wants its members split into one table per country, with two derived columns and the
> redemption feed joined on. The hard part is the data. The three sample files have three schemas and
> three date formats, and ID 1 is a different person in each.

Show the start of the README: the diagram and the four decisions.

## 2. Run it (30 seconds)

```
python tasks.py demo
```

It resets the local database, runs four deliveries in order, then runs the first one again. Scroll back
to the top and walk down.

## 3. Delivery 1: the samples and the brief's flat file (4 minutes)

**14 records become 13 members in five country tables.** Point at "Rows written".

**The DQ summary.** 6 of the 23 rules found something. Pick two:

| Rule | What to say |
|---|---|
| DQ-10, 4 dates padded | USA sends `1052022`. Python's `strptime` reads it as 5 October. We read it as 5 January with the leading zero lost, as in the brief's own staging example. The data fits that, but doesn't prove it, so every padded date is counted. |
| DQ-09, 1 invalid date | Jonnathan's enrolment is `2021-13-13`. There is no month 13, and we don't guess. |

**The quarantine.** Jonnathan's row is there, with its rule, field, raw value, file and row number.
Nothing disappears.

**Identity.** In `core.table_australia` and `core.table_united_states` there are two Mikes: `AUS:1` and
`USA:3`. Keyed on name, one would overwrite the other. Show `key_scope` in `config/sources.toml`.

**The boundary.** In `core.table_india`, Vikas last flew on 15 June. On 13 September that is exactly 90
days, so he is not stale. The rule is more than 90.

Then show `sql/31_member_staging.sql`: Age and Stale_Member. This is Snowflake SQL that DuckDB runs
unchanged.

## 4. Delivery 2: one record, one day later (2 minutes)

The file holds one synthetic record. Two things happen:

- **Elena moves.** She leaves `core.table_united_states` (1 deleted) and joins `core.table_india`
  (1 inserted). That is "latest record wins".
- **Vikas turns stale, and he isn't in the file.** Stale_Member depends on the date, so it is recomputed
  when the business date moves.

Show the `ORDER BY` in `sql/40_member_current.sql`: extraction time, then last flight, then file and row.
Load order isn't in it. A test runs both member deliveries in either order and compares the landing,
staging, quarantine, member and country tables.

## 5. The redemptions (1 minute 30 seconds)

- **Delivery 3** is the brief's JSON, flattened to one row per transaction. Elena's miles show under
  India, because she has moved.
- **Delivery 4** sends `RX10092` again, now `COMPLETED`. It is still one row.
- The JSON has no country and no name, only a member ID. That is why identity had to be settled first.

## 6. Run delivery 1 again (30 seconds)

> Four files skipped, nothing written.

A repeated file is recognised by its path and SHA-256. If a run fails halfway, only the raw records and
the run's log stay, and the next run finishes the job.

## 7. Break something (1 minute 30 seconds, optional)

Show what a broken control file does. Copy the first delivery's control file, remove the `Z` from one
`extracted_at`, and run it:

```
.venv\Scripts\python -m skypoints run out\broken.json
```

It stops before anything loads, and names the file. Without an offset we would have to guess the time
zone, and a wrong guess could pick the wrong latest record.

## 8. At scale (1 minute)

> Members are millions, redemptions are the billions. In the design, files arrive through Snowpipe, and
> the rules read only the run's own rows. When the date moves, every member row is rewritten once a day,
> which is millions of rows. The part I'd change first is the orphan count: it reads every redemption.

**Say this before they ask:** on Snowflake, it has run only without input data. Every SQL file except the
load (`sql/11`) ran on a trial account, but no file has been loaded there, so no result on real data has
been checked. The shared SQL is tested on DuckDB, and the README lists what is still open. The pipes, the
tasks and member typing on Snowflake are designed, not built.

## 9. The AI workspace (1 minute)

- **`AGENTS.md`:** the rules every session follows. No silent coercion, tests first, one commit per step.
- **`.claude/commands/`:** planning and building are separate, and only I can start them.
- **`.claude/agents/reviewer.md`:** a reviewer that sees the diff and the test cases, but never an
  explanation. It found a real bug: a quoted line break in a CSV could create a member who doesn't exist.
- **`.claude/settings.json`:** commands that rewrite history or throw work away are blocked. One of those
  blocks stopped a run, and the lesson became a rule.
- **`docs/AI_USAGE.md`:** what I accepted, what I rejected, and the mistakes.

## If they ask to see more

| Question | Show |
|---|---|
| "What if a file is missing a column?" | `docs/dq_rules.md`, DQ-01 and DQ-02 |
| "How do I add a country?" | One row in `seeds/country.csv`; then `sql/55_country_table_refresh.template.sql` |
| "How do you know nothing got lost?" | `sql/80_reconciliation.sql`; the brief's staging example loses Agent_Name in 4 of 5 rows, and this catches it |
| "Can I see the history?" | `git log --oneline`; the four `test(...)` commits marked `red` come before their code |
| "What would you do next?" | The end of the README |
