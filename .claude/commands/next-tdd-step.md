---
description: Builder for Phases 2–3. One run builds every remaining MVP heading, section by section, with commits, a review, a push and a CI check per section, then finishes Phase 3. Stops only when it matters.
disable-model-invocation: true
---
# Next TDD step (builder, Phases 2–3)

Read `AGENTS.md`, `docs/design.md`, `docs/backlog.md` and, if it exists, `review/progress.md`.
Then build every remaining MVP heading, in backlog order, section by section, through C37, and
finish Phase 3. Work on your own, and stop early only for the reasons under "Stop early".

Never build a heading tagged EXTRA. It is designed, not built, and the README lists it.

## Start or resume
- Start at the first MVP heading in `docs/backlog.md` with an unticked box.
- If a section's headings are all ticked but `review/progress.md` has no report for it, or its last
  commit isn't on `origin/main`, finish that section's end first.
- If the last commit is a red-first test, resume that case at green.
- If the working tree has changes, find out what they are before you build on them. Keep work that
  belongs to the heading. If the changes aren't yours, stop and ask.

## For each heading
1. Name it: its ID (C-nn), its cases and the files you expect to touch.
2. For each case, in order:
   - **Red:** write the failing test. Run it, and see it fail for the expected reason (an assertion,
     not an import or syntax error).
   - **Green:** write the minimum code that makes it pass.
   - **Refactor** with the tests green. No behaviour change.
3. A case marked (red-first) comes first. Commit its failing test alone, with the red message given
   under the heading, then carry on at green. The test stays genuinely red: no `xfail`, no `skip`.
4. A heading without cases has no cycle: write its files.
5. Run `python tasks.py check`. Everything passes.
6. Tick the heading's boxes in `docs/backlog.md`, and update `docs/traceability.md` if files changed.
7. Stage exactly the heading's files, by name (never `git add .` or `-A`), read
   `git diff --staged`, and commit with the heading's message. Change the message only if the work
   differs, and note it.

## At the end of each section
1. **Review, once.** Give the `reviewer` subagent only the section's diff (`git diff` from the commit
   before the section's first heading to `HEAD`), its headings (each ID, and each case's ID and
   Given/When/Then) and the paths of all changed files. Don't explain or defend the code.
2. **Sort the findings yourself:**
   - **Fix now,** in a fix commit, with a test (the next free `T-nnn`) where behaviour changes:
     - a bug on the sample or demo data;
     - silent data loss, duplicates or a wrong result;
     - a small fix in the section's own code.
   - **Defer** the rest. Note each one under the later heading where it belongs, or in `design.md`
     §26. Never defer silent data loss, duplicates or a wrong result.
   - **Reject** a finding that is wrong, and say why. What a missing EXTRA heading leaves out is a
     known cut that the owner approved, not a finding.
3. **Report.** Append to `review/progress.md` (local only):
   - per heading: the commit hash, the message and the test counts;
   - every finding, with what you did: fixed (commit), deferred (where) or rejected (why);
   - the choices you made on your own.
4. **Push,** with `git push origin main` and nothing else. The last commit must be green, because
   GitHub Actions checks the last commit of a push.
5. **Check CI** for that commit. Call curl exactly like this, because the allow rule in
   `.claude/settings.json` matches this form: one query parameter, no quotes, no other options.
   `curl -s https://api.github.com/repos/VaibhavKohli/skypoints-member-pipeline/actions/runs?head_sha=<sha> | grep -E '"(status|conclusion)"'`
   - `<sha>` is the full commit hash. No output means the run hasn't been registered yet.
   - Poll at most once a minute until `status` is `completed`: GitHub allows 60 unauthenticated API
     calls an hour.
   - If `conclusion` isn't `success`, fix it with a new commit and push again. Don't start the next
     section until CI is green.

## After C37: finish Phase 3
1. **Self-review** against D1 to D7, every `DI` and the brief's expectations. Fix gaps in fix commits.
2. **AI log:** bring `docs/AI_USAGE.md` up to date: how the AI is constrained now, and one entry for
   Phases 2 and 3, by the rules in `.claude/commands/update-ai-usage.md`.
3. **Clean-clone run,** in a new temp folder, after a push:
   - `git clone https://github.com/VaibhavKohli/skypoints-member-pipeline.git /tmp/skypoints-<short commit>`
   - `python /tmp/skypoints-<short commit>/tasks.py setup`, then `check`, then `demo`.
4. **Interview prep:** write `notes/interview-prep.md` (local only).
5. Push, check CI, and append the last report to `review/progress.md`.
6. **Stop,** with a final report for the owner to take to the second AI reviewer: what was built, the
   test and CI results, deviations from `docs/design.md`, the open findings, the choices you made,
   and what is designed but not built.

## Stop early
Stop, explain with evidence, and ask the owner, only for:
- a new dependency (say what it is and why);
- a change to `docs/design.md` or an ADR (noting a deferred finding in §26 isn't one);
- a wrong-data problem you can't fix;
- checks or CI that you can't make pass after two real attempts;
- a case so unclear that its readings would behave differently.

Also stop if a permission is denied: say which command, and don't look for a way around it.

For any smaller choice, pick what best fits the design, note it in `review/progress.md`, and carry
on.

## Never
- Force-push, amend, rebase, reset, squash or rewrite history. Fix a mistake with a new commit.
- Push anywhere but `origin main`, or push a red commit as the last one.
- Build an EXTRA heading, or skip ahead.
- Weaken, skip or delete a test to make it pass.
- Edit `.claude/` or `AGENTS.md` during a run.
- Introduce deliberate defects or fabricate history.
