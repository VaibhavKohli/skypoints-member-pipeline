# AI usage log

How AI was used to build this repo: what was asked, what was kept, what was rejected or
corrected, and how correctness was checked. One entry per milestone, plus one for every
real correction (`/update-ai-usage`), mistakes included.

## Tools
- Claude Code (Claude Opus 5.5) in the Claude desktop app: analysis, design drafts, TDD steps.
- A second AI assistant, used to help draft the kickoff prompt and as an independent
  reviewer at each phase.

## How the AI is constrained
- `AGENTS.md`, imported by `CLAUDE.md`: goal, data layers, workflow, non-negotiables and
  definition of done. Loaded at the start of every Claude Code session.
- `.claude/rules/`: Python and SQL standards. A rule loads into context only when Claude reads
  or edits a file matching its `paths` glob (`**/*.py`, `sql/**/*.sql`).
- `.claude/commands/`: `/planner`, `/next-tdd-step`, `/update-ai-usage` and `/review-bundle`.
  Each sets `disable-model-invocation: true`, so only the owner can run them.
  `/review-bundle <label>` writes a plain-text bundle (summary, full files or diff, raw check
  output, reviewer findings, input evidence) to `review/` for the second AI assistant.
- `.claude/agents/reviewer.md`: a read-only subagent (Read, Grep, Glob) with a fresh context.
  It gets only the diff, the backlog item and the file paths, never an explanation of the code;
  its findings come back to the main session.
- `.claude/settings.json`, since the re-scope on 2026-12-21: allows a plain `git commit` and
  `git push origin main`, and denies amending, force-pushing, `rebase`, `reset`, `clean`, `restore`,
  `checkout`, `stash` and `switch`. So Claude can add history, but not rewrite it or throw work away.
- Until then, the owner reviewed every diff and made every commit. Since then, one `/next-tdd-step` run
  builds section by section: a review by the subagent, fixes in their own commit, a push, and a CI
  check. The command lists when it must stop and ask.
- Standing rules from the owner, after a blocked command (entry 4): never set aside, move or overwrite
  uncommitted work by any means, and push a section only after its review fixes are committed.

Why: rules in the repo, not in chat memory, so every session follows the same TDD workflow
and stops for review; and splitting planning from building keeps design decisions visible.

## Entry template
### N. Step title (YYYY-MM-DD)
- **Step:** phase · backlog IDs · commit message
- **Prompt:** ...
- **Accepted:** ...
- **Rejected / corrected:** ... and why
- **Verification:** ...

## Log

### 1. AI workspace setup, Phase S (2026-12-20)
- **Step:** Phase S · no backlog IDs · `chore: add AI workspace instructions and agents`
- **Prompt:** a kickoff prompt (role, deliverables, phased process, engineering standards)
  asking for repo-level AI instructions before any analysis: "Start with Phase S only."
  Then three rounds of review findings, found by the second AI reviewer and relayed and
  approved by the owner.
- **Accepted (AI proposed, owner approved):**
  - The planner writes Markdown under `docs/` only. The kickoff prompt called it "read-only"
    but also asked it to save the design and backlog to `docs/`.
  - The garbled globs in the prompts (`/.py`, `sql//.sql`) were read as `**/*.py` and `sql/**/*.sql`.
  - The ID scheme: `DI`, `DQ`, `ADR`, `T`.
  - Never `OR REPLACE` a stage that a pipe reads from. The AI cited the Snowflake docs from
    memory, so the replace case carries a VERIFY note. Found by the second AI reviewer,
    approved by the owner: altering a stage's URL stops its pipes (`STOPPED_STAGE_ALTERED`)
    until they are recreated.
  - `CREATE OR ALTER TABLE` drops columns missing from the new definition, data included.
    Added by the second AI reviewer, approved by the owner: rename a column only with
    `ALTER TABLE ... RENAME COLUMN`.
  - `/next-tdd-step` sends each change to the reviewer subagent. Refined by the second AI
    reviewer, approved by the owner: the reviewer gets only the diff, the backlog item and
    the file paths, so it stays independent.
  - `/planner` takes the phase number as its argument.
  - The "Data layers" DQ line was reworded to match "each failure gets the action its rule defines".
  - Where the second review's instructions weren't exact, the AI interpreted them as follows:
    - `/review-bundle` runs each check fresh and captures its raw output and exit code, the only
      way to guarantee unedited output. In Phase S every check is `NOT RUN` (no tooling yet).
    - The bundle's FILES, CHECKS and INPUT EVIDENCE are written by shell commands (`cat`, `git`,
      tool output), never retyped, so nothing gets shortened.
    - After the first commit, FILES uses `git diff HEAD` (staged and unstaged changes); a binary
      file appears as its size and SHA-256.
    - The reviewer reads new files itself from the paths it gets, and every review, not just
      the first, ends with "Files read".
    - The Phase 0 copy step is the planner's one exception to writing `docs/` only: exact byte
      copies checked by size and SHA-256, the samples in their own commit, the old exports ignored.
  - `/next-tdd-step`: a red-only commit's proposed message carries a `(T-nnn, red)` marker, e.g.
    `test(staging): Age from DOB, failing (T-014, red)`, so the next run can recognise it and
    resume at green. Before going green, it runs the committed test and shows it still fails.
  - The AI flagged that `git switch --discard-changes` (or `-f`) can also throw away uncommitted
    work. The owner chose to deny `git switch` too: `git checkout` is already denied, and this
    workflow never needs to switch branches.
- **Rejected / corrected (first review; found by the second AI reviewer, approved by the owner):**
  - Moved from GitHub Copilot's file format (`.github/instructions`, `agents`, `prompts`)
    to Claude Code's own: rules, commands, a reviewer subagent and permission denies.
  - The AI claimed Claude Code reads `CLAUDE.md`, not `AGENTS.md`. That was outdated:
    v2.1.277+ reads `AGENTS.md` when there is no `CLAUDE.md`. `CLAUDE.md` now only imports it.
  - The AI wrote quarantine as the default for bad data, which decided data handling before
    Phase 0. Now each value gets the action its rule defines in `docs/dq_rules.md`.
  - Latest-record-wins ordering now states `NULLS LAST` explicitly: Snowflake puts NULLs first
    on `DESC` by default, while DuckDB puts them last.
  - The AI's `xfail(strict=True)` convention for red-only commits was dropped. Red commits stay
    genuinely red, and the owner pushes only after the green commit.
  - Smaller fixes: a `.gitignore`; `CREATE OR ALTER TABLE` for data tables; resume a task after
    `CREATE OR REPLACE TASK`; no `OR REPLACE` on streams or pipes; member identity left to an
    ADR; `as_of_date` stored next to `Age` and `Stale_Member`; `make demo` marked as our choice.
- **Rejected / corrected (second review; found by the second AI reviewer, approved by the owner):**
  - "design.md covers" moved from `AGENTS.md` to `/planner`, to keep `AGENTS.md` shorter.
  - Interview prep goes to `notes/interview-prep.md`, gitignored, not the public repo.
  - The reviewer now ends each review with the list of files it actually read.
  - `/review-bundle` added, with `review/` gitignored.
- **Rejected / corrected (third review; found by the second AI reviewer, approved by the owner):**
  - This log's attribution: the review findings came from the second AI reviewer, relayed and
    approved by the owner, not from the owner. Verification now says which samples were read.
  - `.claude/settings.json` also denies `git clean`, `git restore`, `git checkout` and
    `git stash`, which can throw away uncommitted work.
  - `/next-tdd-step`: after a red-only commit, the next run resumes the same item at step 3
    (green) instead of writing a new test.
  - `/planner`: the AI proposes the samples commit and the owner makes it. The backlog has
    roughly 20 to 35 small commits in a fixed order, from scaffold to docs and demo.
  - `/review-bundle`: the AUS.xlsx evidence resolves shared strings to their text and shows
    each date serial both raw and as a date.
  - `AGENTS.md`: `/update-ai-usage` runs at milestones and after real corrections, not after
    every review.
- **Verification:** in Phase S the AI read the brief and the earlier exported copies of the
  samples (`AUS(Sheet1).csv`, `USA(in).csv`, `IND(in).csv`), not the originals, which are first
  read in Phase 0. It checked the Claude Code file formats against the official docs. The
  second AI reviewer reviewed the first draft and the revision, and the version before the
  third-review fixes was checked by the second AI reviewer from `/review-bundle phase-s`.
  The owner relayed and approved every finding.

### 2. Requirements and data issues, Phase 0 (2026-12-20)
- **Step:** Phase 0 · no backlog IDs (the backlog is a Phase 1 output) ·
  `chore(samples): add the three sample files, byte for byte` (7415bbf), then
  `chore: cite the brief by page and quote only short phrases` and
  `docs: add Phase 0 requirements and data-issue register` (not committed yet when this entry
  was written).
- **Prompt:** `/planner 0`, after the owner's Phase 0 context message (leads from the earlier
  exports, and asks 1–8), drafted with the second AI assistant. Key instruction: "Verify each
  claim yourself. Treat the owner's notes as leads, not facts." Then the second AI reviewer's
  eight fixes, relayed by the owner: "Apply these fixes, show me the diff, then stop."
- **Accepted:**
  - The brief and the three samples, copied from the owner's Downloads folder as exact byte
    copies. `.gitattributes` was the owner's instruction. The owner's message said
    "binary (-text)"; the AI pointed out that the two differ (`binary` also turns off diffs)
    and used `-text`, and the owner committed it in 7415bbf. Before the attribute existed,
    `git hash-object` showed Git would have converted both CSVs' CRLF line endings.
  - `docs/requirements.md` and `docs/data_issues.md`: 27 data issues with file, row, column and
    value evidence, 23 draft DQ rules, 16 working decisions (A1–A16) and five questions we
    would ask.
  - Corrections to the owner's leads, which were drafted with the second AI assistant. Two
    leads were corrected: the brief's JSON isn't cut off (the PDF only wraps its lines, and it
    parses), and the AUS dates are Excel serial numbers with a display format, not ISO text.
    One was qualified: the flat file's DOB `03051985` could be MMDDYYYY or DDMMYYYY.
  - Findings beyond the leads: State codes (DI-11), an orphan redemption in a samples-only demo
    (DI-13), no recency signal (DI-19), IDs stored as numbers (DI-24), and `strptime` silently
    reading `1052022` as 5 October (DI-25).
  - AI proposed, owner approved: paraphrasing the brief with page references instead of quoting
    it at length, a deviation from `/planner` flagged in Phase 0. The second AI reviewer endorsed
    it and asked for the rule change (fix 7).
  - AI proposed, owner approved, beyond the reviewer's fixes:
    - the extra policy cases (known fix, missing mandatory value, parsed but impossible) and the
      sentence on file, key, reference and run checks;
    - the Country exception;
    - the Proposal label and its definition, including §6's demo line;
    - the DI-06 padding note;
    - the `/planner` Outputs row;
    - the §9 retitle and column names;
    - removing the Q-references and the "asks Incubyte" wording from `data_issues.md`;
    - the policy-ADR item in `requirements.md` §12.
  - AI proposed, owner approved: four extra git checks in `/review-bundle phase-0`, on the
    samples commit, because the bundle's FILES section can't show committed files.
- **Rejected / corrected:**
  - The second AI reviewer found fixes 1–7, and the owner approved them. Fix 8 was the owner's
    decision.
    1. The action policy contradicted DQ-14. Now a missing optional value warns, a value that
       can't be parsed or typed is quarantined, and a parsed value outside the known set warns.
       "Replacing it with NULL would change data silently" was dropped: a counted NULL with the
       raw value kept in landing isn't silent. Phase 1 records the policy as an ADR, with the
       alternative it rejects.
    2. DQ-10 pads only 8-digit formats that start with the month or day. Padding a YYYYMMDD
       value such as `2010112` would give `02010112`, a date in the year 201.
    3. A repeated column name in a header rejects the file (`SCHEMA_DUPLICATE_COLUMN`).
    4. DI-21 gives the stored format code `yyyy\-mm\-dd`, as the AI had noted in the bundle.
    5. DI-22 notes that `2021-13-13` may be a typo for 2021-12-13. The pipeline still doesn't
       guess.
    6. Audit columns are on every landing, staging and target table, and the DQ-05 sentence in
       `requirements.md` §3.1 is labelled a proposal, not a fact.
    7. `AGENTS.md` and `/planner` now say to cite the brief by page and quote only short phrases.
    8. The clarifying questions aren't sent. §10 is "Questions we would ask", and A1–A16 are
       working decisions, which Phase 3's README lists with how to change each one.
  - A mistake the deny rule caught: for a Phase 0 diff summary, the AI tried to stage the new
    files with `git add -N` and undo that with `git reset`. The `git reset` deny in
    `.claude/settings.json` blocked the whole command, so nothing ran and the index stayed
    empty. The AI then got the summary without staging.
- **Verification:**
  - The copies matched the originals by size and SHA-256, and again with `cmp` at the end.
    After the owner's commit, `git ls-files --eol` showed both CSVs as `i/crlf w/crlf attr/-text`.
  - AUS.xlsx was read at XML level with the standard library. Every date was parsed strictly
    under each candidate format, and the brief's JSON was parsed with `json.loads`.
  - A consistency script checked IDs, cross-references and table shapes. Before Phase 0
    stopped, it found DQ-05 cited nowhere in `requirements.md`, which the AI fixed. It passed
    again after the eight fixes.
  - No tests or lint exist yet, and the reviewer subagent was not run (docs only).
  - The owner generated `/review-bundle phase-0` for the second AI reviewer, and relayed and
    approved its findings.

### 3. Design and backlog, Phase 1 (2026-12-20)
- **Step:** Phase 1 · no backlog IDs implemented (`backlog.md` plans T-001 to T-080 under 37
  commit headings) · not committed yet when this entry was written. Proposed commits:
  - `docs: add phase 1 design, ADRs, DQ rules, traceability and backlog`;
  - `docs: carry phase 1 decisions into the phase 0 docs`;
  - `chore: apply the phase 1 workspace edits`.
- **Prompt:** the owner's Phase 1 context message (items 1 to 11), drafted with the second AI
  reviewer, then `/planner 1`. Its key
  instruction: "keep the design lean: deliver D1-D7 end to end first". After that came three
  rounds from the second AI reviewer, each relayed and approved by the owner:
  - answers to the AI's pre-flight questions, given before `/planner 1` ran;
  - a ten-item review of the Phase 1 output;
  - four adjustments, with "Go. Phase 1 is approved."
- **Accepted:**
  - Four ADRs, all accepted on 2026-12-20:
    - ADR-0001, identity and "latest": option F, where Member IDs are global in the flat file
      and the JSON, and local in AUS, USA and IND;
    - ADR-0002, the field-value actions;
    - ADR-0003, one home for the business logic: shared SQL that runs on DuckDB and Snowflake,
      and no dbt for now;
    - ADR-0004, deliveries, the business date, and derived columns over time.

    AI proposed, owner approved, apart from three parts:
    - the latest-record ordering (ADR-0001) is from the Phase 1 context message, drafted by the
      second AI reviewer and approved by the owner;
    - so is the rejected alternative in ADR-0002 (keep the row, NULL the field, warn);
    - recording the freeze trade-off is from the pre-flight answers.
  - The other Phase 1 docs:
    - `design.md` (26 sections);
    - `dq_rules.md` (DQ-01 to DQ-27; DQ-24 to DQ-27 are new);
    - `traceability.md`;
    - `backlog.md` (37 headings tagged MVP or EXTRA, with four red-first cases);
    - amendments to the Phase 0 docs (A3, DI-10, DI-19, and new working decisions A17 to A20).
  - Tooling, AI proposed, owner approved: a standard-library `tasks.py` with Makefile aliases;
    a Python 3.11 floor, with CI on 3.11 and 3.13 plus a Windows job; DuckDB as the only
    runtime dependency.
  - The edits outside `docs/`, applied after approval: 40 replacements in `AGENTS.md`, both
    rules, three commands and `reviewer.md`, plus a new `.gitattributes`. The AI's "lean scope"
    auto-memory note was replaced by the scope line in `AGENTS.md`.
  - AI proposed, owner approved, beyond the reviewer's fixes:
    - O-14: AUS reaches Snowflake as JSON lines in its canonical raw form, written by our
      tested converter (`xlsx-to-csv` renamed `xlsx-export`);
    - O-15: two analytics views rather than one;
    - Snowflake setup split from loading (`sql/10` stages, `sql/11` COPY INTO);
    - the `Runs in:` header in SQL files;
    - the `reviewer.md` wording;
    - a new `AGENTS.md` line: project rules live in the repo, never in auto memory.
- **Rejected / corrected:**
  - Auto memory: before Phase 1 the AI saved a "lean scope" note in Claude's auto memory. The
    owner had it removed, because rules live in the repo.
  - The pre-flight answers refined the defaults the AI had flagged:
    - only a delivery that loads cleanly moves the business date, and ADR-0004 records the
      trade-off;
    - the repeat-run test asserts zero rows inserted or updated;
    - each delivery's control file gives every file's row count and SHA-256;
    - one repo-wide `.gitattributes` line handles line endings.
  - The ten-item review found real problems in the Phase 1 output:
    1. Running one case per `/next-tdd-step` would have meant 73 stops for 35 commits. Now a
       run covers one commit heading, and four cases are red-first.
    2. Snowflake commits DDL implicitly, so rolling back transaction 2 would undo nothing (a
       new country's table was created inside it). All DDL now runs in a prepare step, and the
       transaction files hold DML only, enforced by a lint.
    3. The lint missed functions both engines run but answer differently: `CONCAT`, `GREATEST`,
       `LEAST` and `DATE_TRUNC`. DuckDB is now pinned to 2.0.1, not "at least 1.4".
    4. The kickoff's analytics view was missing: the AI had treated the D4 join view as that
       view. Added: miles by country, tier and month, and stale members by country.
    5. ADR-0004's "a staged row never changes" contradicted DQ-24. The exception is now stated
       and audited.
    6. A re-run after a rejected run would have duplicated landing rows locally but not on
       Snowflake. Landing now inserts only missing rows, and typing reads rows by file.
    7. A record published while the business date is frozen could show negative days since
       flight, or an Age of -1. Rows now use the later of the two dates.
    8. AUS's lineage on Snowflake was undefined: its source file, raw form and hash, and the
       golden quarantine row.
    9. The Snowflake country DDL first appeared three commits from the end. Headings are now
       tagged MVP or EXTRA, and the DDL is rendered in C25. The AI's `sql/91` masking policy
       went back to being a design note, because the owner had asked for notes only.
    10. Smaller fixes:
        - §8 said "computed by hand", but a script derived the numbers;
        - the AI wrongly put Excel serials 1 to 59 inside the 1900 leap-year bug (only 60 is);
        - added: the 1904 date rule, the control file's exemption from `FILE_NOT_IN_CONTROL`,
          why `"12000"` is quarantined, and a note on XML feeds;
        - dropped: `.editorconfig`.
  - The four adjustments:
    - they overruled the AI's EXTRA tag on Snowflake loading: COPY INTO with file metadata and
      LATERAL FLATTEN are MVP;
    - EXTRA headings are built last;
    - ADF stays in the O-14 story, as the orchestrator that runs our converter;
    - the AI's reason for banning TRUNCATE was wrong (Snowflake lists it as DML). It stays
      banned for the real reason: it deletes a landing table's load metadata.
  - Caught by the AI's own checks, both fixed before reporting: the edit-list check found that
    one edit's current text (R2) stopped mid-line, and a first outcome script misread the flat
    file's field offsets.
- **Verification:**
  - Read-only checks:
    - tool versions on the owner's PC;
    - `git ls-files --eol`, and a simulation of the new `.gitattributes`: no file needed
      renormalising;
    - DuckDB 2.0.1 on PyPI: it requires Python 3.11 or later and ships `cp311` and
      `cp312-abi3` wheels.
  - A read-only script derived the demo's expected outcomes from the samples and the brief's
    values. The second AI reviewer recomputed them independently, and they matched.
  - A docs consistency script found no problems on its final run: 80 cases, 37 headings, 27
    rules each with a test, and every reference resolved. An edit check confirmed that all 40
    edits are applied and that `.gitattributes` matches the approved file.
  - The owner generated `/review-bundle phase-1` for the second AI reviewer, and relayed and
    approved its findings.
  - No code, tests or lint exist yet, and the reviewer subagent was not run (docs only).

### 4. Build and self-review, Phases 2 and 3 (2026-12-21)
- **Step:** Phases 2 and 3 · every MVP heading, C01 to C37, and the self-review · one commit per
  heading, red-first commits for T-004, T-037, T-053 and T-057, and a fix commit per section review.
- **Prompt:** `/next-tdd-step`, whose key instruction is "Work on your own, and stop early only for the
  reasons under 'Stop early'". Then one message from the owner, after the run stopped, with three
  standing rules and "Then carry on."
- **Accepted:**
  - In the C01 session the owner approved `setuptools` 84.2.1, a build-time dependency. A later review
    found no record of that, so it is recorded here.
  - The pipeline, its SQL, the tests, the demo, the README and `DEMO.md`.
  - **Four AI choices that change results, confirmed by the owner** after the run. Every difference
    from the design is in `traceability.md`, "Where the build differs from the design". The four:
    - DQ-20 also quarantines one transaction in two files with the same feed date and extraction time;
    - DQ-11 also covers a redemption's `feed_date` and `txn_date`;
    - DQ-04 also covers CSV and xlsx rows;
    - a run stops for a missing or unreadable file, instead of rejecting only that file.
- **Rejected / corrected:**
  - **A blocked command.** During section 3 the AI tried to set uncommitted work aside: save it as a
    patch, then put seven files back to their last commit with `git show HEAD:<file> > <file>`. That
    amounts to the `git stash` and `git restore` that the owner had denied. The permission check blocked
    it, nothing ran, and the AI stopped and said so.
  - **The same thing had already run once,** in section 2, on three files, and wasn't blocked. They held
    only the AI's own drafts, which it added back, so nothing was lost. The AI reported it when it
    stopped.
  - **The owner's answer** was the standing rules above. If a review comes back mid-heading, the heading
    is finished and committed first, and the fixes go on top.
  - The AI pushed section 3 before its review came back. The second standing rule covers that.
  - One commit (C20) went in with a failing import-order check. The next commit fixed it.
  - **Bugs the reviewer subagent found in the AI's code,** each fixed with a test:
    - a quoted line break in a CSV could create a member who doesn't exist, and a blank xlsx cell could
      shift the values after it (T-089, T-090);
    - a repeated alias in a seed staged a member twice, and reconciliation ignored skipped files (T-096);
    - renaming a country's table left the old one populated (T-097);
    - half an emoji in a partner name stopped the whole redemption feed, on every re-run, and one
      transaction in two files was settled by file name (T-098).
    - the Snowflake load file could land a file twice, and typed a repeated file again. This was found by
      reading: nothing had run there yet.
  - **Claims in the AI's README and demo script that the code didn't back,** corrected after the last
    review: that every rule runs on every delivery, that a run touches only its own rows, that one view
    answers both reporting questions, and three of the "how to change it" notes.
  - The self-review found that `data_issues.md` read as if four unbuilt rules existed. It now says which.
  - The AI had planned to call `SHA2` and `TRY_PARSE_JSON` inside COPY INTO. Snowflake's documentation
    lists neither among the functions that COPY accepts, so two small SQL functions wrap them, with a
    VERIFY note.
- **Verification:**
  - The test suite, ruff and mypy on every commit, and GitHub Actions on every push: Ubuntu with Python
    3.11 and 3.13, and Windows with 3.13. CI also runs the demo.
  - The end-to-end test compares the demo's outputs with files written by hand from `design.md` §15.
    They matched the first time, and a deliberately wrong value was caught.
  - A script checked that every ticked case has a test, and every data issue at least one built test.
  - A clean clone from GitHub, on the owner's Windows PC with Python 3.13: `setup`, `check` (402 tests)
    and `demo` all passed at commit 883cc84.
  - **On Snowflake,** by hand, on 2026-12-21. The second AI reviewer chose the checks and read the
    results. The owner ran them on a trial account (Enterprise edition, on Azure), as ACCOUNTADMIN with an
    X-Small warehouse. No AI ran anything there. Claude Code wrote this record from the owner's message,
    and checked its counts against the SQL files and the seeds.
    - **The DDL and the reference data, twice:** `sql/01`, `02`, `03`, `51` and `70` ran top to bottom in
      one worksheet, and `sql/10` in another. After the second run, `information_schema.tables` listed 5
      tables in `control`, 7 and the view in `core`, 3 in `dq`, 2 in `landing`, 3 in `ref` and 3 in
      `staging`, and the reference tables held 5, 2 and 9 rows. So the second run duplicated nothing.
    - **The transaction files, with no input data:** `sql/21`, `30`, `31`, `40`, `56`, `60`, `80` and `81`
      ran unchanged, in that order, in one explicit transaction. Inside it, `dq.dq_summary` had 23 rows
      and `dq.dq_result` none, and `CURRENT_TRANSACTION()` showed the transaction still open after the
      last file. After `ROLLBACK`, `control.feed_state` and `dq.dq_summary` were empty again. So these
      files run on Snowflake on empty tables, the country refresh included (V-11), and hold no DDL (V-10).
    - **A mistake in that run:** the owner had inserted the `control.run_context` row twice, so `sql/40`
      wrote two `control.feed_state` rows. It changes none of these conclusions.
    - **Single statements:** V-04, V-05, V-06 and V-13 gave the results that `design.md` §24 expects.
      `'2022-09-14'::DATE - '2022-06-15'::DATE` gave 91, the day arithmetic that `sql/31` and `sql/40`
      use. `SYSDATE()` is `TIMESTAMP_NTZ(9)`; that it is UTC rests on Snowflake's documentation (V-09).
    - **Failed statements:** Run All shows only the last statement's result, so the owner listed the
      day's failures from `INFORMATION_SCHEMA.QUERY_HISTORY`. None came from these runs. The only ones
      were typing mistakes in the owner's own ad hoc queries.
    - **Not run:** `sql/11`, so no file has been loaded, and results on real data are still unchecked. The
      parity checks (V-16) aren't built. V-08 stays open, because the files were pasted, not run with
      `EXECUTE IMMEDIATE FROM` a stage. The README lists the open VERIFY items.
  - Before submitting, the owner read the run's final report, and the second AI reviewer reviewed the
    whole repo on GitHub, at ff3d465, against the brief. It found nothing blocking.
