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
- `.claude/settings.json`: denies `git commit`, `push`, `rebase`, `reset`, `clean`, `restore`,
  `checkout`, `stash` and `switch`, so Claude can't commit or throw away uncommitted work.
- The owner reviews every diff and makes every commit.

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
