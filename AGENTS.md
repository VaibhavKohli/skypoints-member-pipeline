# AGENTS.md: SkyPoints member pipeline (Incubyte Data Craftsperson assessment)

Read this file at the start of every session. It overrides your defaults.

## Goal
Build a small, well-tested data pipeline for the SkyPoints airline loyalty program.
In-repo source of truth: `docs/requirements.md` (written in Phase 0 from the brief).
The brief PDF stays local in `docs/brief/` (gitignored). When you rely on it, cite it by page,
quote only short phrases, and keep identifiers, field specs and values exact.
The untouched sample files are committed under `data/samples/`, and the demo deliveries under
`data/demo/`, so `python tasks.py demo` works on a fresh clone.
Reviewers read the commit history, code, tests and docs, then watch a live demo.
Optimise for correctness, clarity and decisions the owner can explain, not for volume.
Deliver D1–D7 end to end first. Add an extra only when it is cheap and strengthens a
deliverable; otherwise list it under what's next. Keep ADRs to the decisions the owner would
defend in an interview (roughly 3 to 6); smaller choices go in `docs/design.md`.

## Deliverables
1. Snowflake DDL for the raw/landing table, the staging table and the per-country target tables.
2. Staging load with derived `Age` (from DOB) and `Stale_Member` ("days since Flight_Date > 90").
3. Routing to per-country tables ("All members related to India will go to Table_India"),
   applying "latest record wins" when a member has moved countries.
4. The JSON redemption feed flattened into a queryable table, plus how it joins to members.
5. Validations: mandatory fields, key-column uniqueness, and a check for every issue in the samples.
6. A live demo (brief: "we would like to see a live demonstration"). Our choice, not the
   brief's: `python tasks.py demo` (`make demo` on Linux and macOS) runs end to end on the
   samples, locally, with no credentials.
7. A design that scales to billions of records per day across both feeds.

## Data layers
- Landing: raw values as strings (JSON as VARIANT) plus file metadata. Nothing is dropped.
- Staging: typed and standardised, with derived `Age` and `Stale_Member`.
- Conformed member table: one current row per member (plus a history table if `docs/design.md`
  adds SCD2). This is the single source of truth.
- Per-country targets: built only from the conformed table, never straight from staging.
- Redemptions: JSON landing, then one flattened row per transaction.
- DQ: every rule records its results, and each failure gets the action its rule defines.

## Workflow
- Phases S, 0, 1, 2, 3. Phases S, 0 and 1 each stopped for the owner's "go". Phases 2 and 3 run to
  the end on their own, and stop early only for the reasons listed in `/next-tdd-step`.
- Phases 0–1: `/planner`. Phases 2–3: `/next-tdd-step`. One run builds every remaining MVP heading
  in `docs/backlog.md`, section by section, then finishes Phase 3. EXTRA headings are designed, not
  built.
- TDD: red, green, refactor, for each case. The failing test of a case marked (red-first) is
  committed alone, before the code. A red commit stays genuinely red (no `xfail`), and is never the
  last commit of a push, because that is the one GitHub Actions checks.
- One logical change per commit, with a conventional-commit message.
- Claude commits and pushes only in a `/next-tdd-step` run, or when the owner asks. It stages files by
  name, pushes only with a plain `git push origin main`, and checks that push's CI run.
- Never force-push, amend, rebase, reset, squash or rewrite history. Fix a mistake with a new commit.
- At the end of each section, the `reviewer` subagent gets the section's diff from the main session.
  Its findings come back there, to be fixed, deferred or rejected. Silent data loss, duplicates and
  wrong results are never deferred.
- `review/progress.md` holds a report per section: commits, test counts, findings and choices.
- `/update-ai-usage` runs in the main session at milestones and after real corrections,
  not after every review.
- Project rules live in this repo (this file, `.claude/rules/`, `docs/`), never in an
  assistant's auto memory. To keep a new rule, propose an edit to this file.

## Non-negotiables
- Never silently coerce bad data. Every bad or missing value gets the action its rule defines in
  `docs/dq_rules.md` (reject / quarantine / standardise / warn) and is counted in the DQ summary.
  Nothing is changed or dropped silently. Every run emits the DQ summary (row count per rule).
- Business logic takes an injectable `as_of_date` (the delivery's business date, ADR-0004);
  never today()/now()/CURRENT_DATE inside it. Store the `as_of_date` used next to `Age` and
  `Stale_Member`. The run timestamp is read once per run, in UTC, and injected the same way.
- Re-runs are idempotent: the same inputs give the same outputs, with no duplicates.
- Every landing, staging and target table carries audit columns: source file, file row number,
  load timestamp, record hash.
- Member IDs are strings and keep their leading zeros (the brief types Member ID as VARCHAR(18)).
- Member identity follows ADR-0001: each source declares whether its Member IDs are global or
  local, and the key is `key_scope:member_id`. Never assume Member ID alone is unique across
  files.
- No secrets and no real customer data. Sample data only.
- Ask the owner before adding any dependency, and say why it is needed.
- Don't invent requirements. State the assumption, flag it, and cite evidence (file, row, value).
- Don't deviate from `docs/design.md` without flagging it and asking. The one approved exception:
  what the backlog tags EXTRA is designed, not built, and the README says so.
- If you're not sure something works in Snowflake, say so and say how to verify it.

## Tooling
`pyproject.toml` (ruff, mypy, pytest; the one runtime dependency is DuckDB 2.0.1, ADR-0003) ·
`tasks.py` (`setup`, `check`, `demo`, `clean`: standard library only, the same on Windows and
Linux) · `Makefile` (thin aliases for `tasks.py`) · GitHub Actions in `.github/workflows/`,
running `python tasks.py check` on push (Python 3.11 and 3.13 on Ubuntu, 3.13 on Windows).

## Definition of done
- README: problem, architecture, how to run, deliverable-to-file map, data-issue summary,
  assumptions, scaling, Azure mapping, how the AI workspace was used, what is designed but not
  built, what's next.
- `docs/adr/`, `docs/AI_USAGE.md`, and `DEMO.md` (a 10–15 minute script, including a
  one-minute walkthrough of the AI workspace).
- A self-review against every deliverable, every `DI` and the brief's expectations.
- A clean-clone run: clone, `python tasks.py setup`, `python tasks.py demo` (or `make setup`,
  `make demo`).
- The 10 most likely interview questions, each with a short answer, in `notes/interview-prep.md`
  (local only, gitignored: interview prep stays out of the public repo).

## IDs (use them in docs, tests and SQL comments)
`DI-nn` data issue · `DQ-nn` validation rule · `ADR-nnnn` decision · `T-nnn` backlog test case

## Where things live
- Rules: `.claude/rules/python.md`, `.claude/rules/sql.md` (load when a matching file is used).
- Commands, run only by the owner (`.claude/commands/`): `/planner`, `/next-tdd-step`,
  `/update-ai-usage`, and `/review-bundle <label>`, which writes a plain-text bundle for the
  owner's external reviewer to `review/bundle-<label>.txt`.
- Subagent: `reviewer` (`.claude/agents/`). Git permissions: `.claude/settings.json`.
- Requirements, data issues, design, ADRs, DQ rules, backlog: `docs/` (written in Phases 0–1).
- Samples: `data/samples/`. Demo deliveries: `data/demo/`. CI: `.github/workflows/`.
- SQL: `sql/`, numbered in run order. Files whose header says `Engines: Snowflake, DuckDB` run
  unchanged on both engines (ADR-0003).
- Local only (gitignored): `notes/` (interview prep), `review/` (review bundles and the progress
  report).
- AI log: `docs/AI_USAGE.md`. One honest entry per milestone and per real correction.
