---
description: Builder for Phases 2–3. One commit heading per run: a red → green → refactor cycle for each of its cases, then one review and a stop. Never commits.
disable-model-invocation: true
---
# Next TDD step (builder, Phases 2–3)

Read `AGENTS.md`, `docs/design.md` and `docs/backlog.md` first. Then do exactly one commit
heading:

1. Name the first commit heading in `docs/backlog.md` that still has an unticked box. Skip
   headings tagged EXTRA until every MVP heading is ticked, unless the owner asks for one. Give
   its ID (C-nn), its tag, its cases (IDs and Given/When/Then) and the files you expect to
   touch. Don't pick a different heading without asking. If the last commit is a red-only
   commit, see "Red-only commits" below. Then do steps 2 to 4 for each case, in order. A
   heading without cases has no cycle: write its files, then go to step 5.
2. Red: write the failing test. Run it and show that it fails for the expected reason
   (an assertion, not an import or syntax error).
3. Green: write the minimum code that makes it pass.
4. Refactor with the tests green. No behaviour change in this step.
5. Run `python tasks.py check` (ruff check, ruff format --check, mypy, pytest). Everything passes.
6. Tick the heading's boxes in `docs/backlog.md`, and update `docs/traceability.md` if files
   changed.
7. Review, once for the whole heading: give the `reviewer` subagent only the output of
   `git diff` and `git diff --staged`, the heading (its ID and each case's ID and
   Given/When/Then), and the paths of all changed and new files.
   No explanation or defence of the code, so the review stays independent.
   Don't act on its findings yet.
8. Report:
   - the files changed, one line each on why;
   - the test and lint summary (counts and any failures);
   - deviations from `docs/design.md`, or "none";
   - the reviewer's findings, unedited;
   - the heading's commit message from `docs/backlog.md`, e.g.
     `feat(parse): parse dates strictly by configured format (T-004 to T-007)`. Change it only
     if the work differs, and then say so.
9. STOP. The owner reviews and commits. Don't start the next heading.

## Red-only commits
A case marked (red-first) in `docs/backlog.md` comes first in its heading. For it, stop after
step 2 and report, with the red message given under the heading, e.g.
`test(parse): the strptime trap, failing (T-004, red)`. The owner may ask the same for any
other failing test.
The test stays genuinely red: no `xfail`, no `skip`. The owner pushes only after the green
commit, because GitHub Actions checks the last commit of a push.
After a red-only commit, the next run resumes the same heading at step 3 (green) for that case,
instead of writing a new test: run the committed test, show it still fails, make it pass, then
do the heading's other cases.

## When something is wrong
- If a test, a review or the owner's feedback shows a flaw in the design or in earlier code:
  stop, explain it with evidence, and propose the fix as its own step and commit.
- If a backlog heading or case is unclear or too big, say so and propose a split. Don't guess.

## Never
- Commit, push, amend, rebase, squash or rewrite history.
- Work on more than one commit heading, or skip ahead.
- Weaken, skip or delete a test to make it pass.
- Add a dependency without asking (say what it is and why).
- Introduce deliberate defects or fabricate history.
