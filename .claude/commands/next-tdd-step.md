---
description: Builder for Phases 2–3. One red → green → refactor cycle on the next backlog item, then stop for review. Never commits.
disable-model-invocation: true
---
# Next TDD step (builder, Phases 2–3)

Read `AGENTS.md`, `docs/design.md` and `docs/backlog.md` first. Then do exactly one cycle:

1. Name the next unchecked item in `docs/backlog.md`: its ID, Given/When/Then, and the files
   you expect to touch. Don't pick a different item without asking. If the last commit is a
   red-only commit, see "Red-only commits" below.
2. Red: write the failing test. Run it and show that it fails for the expected reason
   (an assertion, not an import or syntax error).
3. Green: write the minimum code that makes it pass.
4. Refactor with the tests green. No behaviour change in this step.
5. Run pytest, ruff and mypy (`make check` once it exists). Everything passes.
6. Tick the item in `docs/backlog.md`, and update `docs/traceability.md` if files changed.
7. Review: give the `reviewer` subagent only the output of `git diff` and `git diff --staged`,
   the backlog item (ID and Given/When/Then), and the paths of all changed and new files.
   No explanation or defence of the code, so the review stays independent.
   Don't act on its findings yet.
8. Report:
   - the files changed, one line each on why;
   - the test and lint summary (counts and any failures);
   - deviations from `docs/design.md`, or "none";
   - the reviewer's findings, unedited;
   - a proposed conventional-commit message, e.g. `feat(staging): derive Age from DOB (T-014)`.
9. STOP. The owner reviews and commits. Don't start the next item.

## Red-only commits
If the owner wants the failing test committed on its own, stop after step 2 and report, with
a proposed message marked red, e.g. `test(staging): Age from DOB, failing (T-014, red)`.
The test stays genuinely red: no `xfail`, no `skip`. The owner pushes only after the green
commit, because GitHub Actions checks the last commit of a push.
After a red-only commit, the next run resumes the same item at step 3 (green) instead of
writing a new test: run the committed test, show it still fails, then continue.

## When something is wrong
- If a test, a review or the owner's feedback shows a flaw in the design or in earlier code:
  stop, explain it with evidence, and propose the fix as its own step and commit.
- If a backlog item is unclear or too big, say so and propose a split. Don't guess.

## Never
- Commit, push, amend, rebase, squash or rewrite history.
- Work on more than one backlog item, or skip ahead.
- Weaken, skip or delete a test to make it pass.
- Add a dependency without asking (say what it is and why).
- Introduce deliberate defects or fabricate history.
