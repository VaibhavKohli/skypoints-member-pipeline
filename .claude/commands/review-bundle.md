---
description: Write a plain-text review bundle for the owner's external reviewer to review/bundle-<label>.txt.
argument-hint: "[label, e.g. phase-s]"
disable-model-invocation: true
---
# Review bundle

Label: $ARGUMENTS. If it is empty, ask for one. Write `review/bundle-$ARGUMENTS.txt`, plain text
(overwrite it if it exists, and say so). Change no other file.

Build FILES, CHECKS and INPUT EVIDENCE with shell commands that write straight into the bundle
(`cat`, `git`, tool output). Never retype, summarise or shorten them, and never use "...".

Sections, in this order, each starting with its name in capitals on its own line:

1. HEADER: phase or step, backlog IDs, the date (from the shell), and once git exists the branch
   (`git branch --show-current`) and the last commit (`git log -1 --format="%h %s"`).
2. SUMMARY (written by you, short): what was done and why; decisions waiting for the owner's
   approval; deviations from `docs/design.md`, or "none"; open questions.
3. FILES:
   - Before the first commit: the full contents of every workspace file, meaning every file
     not excluded by `.gitignore` (with git: `git ls-files --cached --others --exclude-standard`).
   - After it: `git status --short`, the full `git diff HEAD`, and the full contents of every
     untracked file (`git ls-files --others --exclude-standard`).
   - Wrap each file in `===== FILE: {path} =====` and `===== END: {path} =====`. Wrap the
     status and the diff the same way, with `git status --short` and `git diff HEAD` as the path.
   - For a binary file, give its size in bytes and its SHA-256 instead of its contents.
4. CHECKS: run pytest, `ruff check`, `ruff format --check` and mypy (or `python tasks.py check`),
   plus `python tasks.py demo` once it exists. For each, give the command, its exit code and its
   raw output.
   If a tool or its config doesn't exist yet, write `NOT RUN` and why.
5. REVIEWER: the `reviewer` subagent's findings for this step, verbatim, or `NOT RUN`.
6. INPUT EVIDENCE (Phases 0 and 1 only; otherwise write "Not applicable"):
   - Each sample CSV in `data/samples/` exactly as stored, one numbered line per raw line, with
     line endings, any BOM and any non-ASCII bytes visible (e.g. Python printing `repr()` of
     each raw line).
   - Every cell of every sheet in `data/samples/AUS.xlsx`: sheet, cell reference, stored value,
     stored type (the cell's `t` attribute; none means number), formula if any, and the number
     format of its style. Resolve a shared string (`t="s"`) to its text, keeping the index.
     Show a number with a date format both raw and as a date, e.g. `44692 -> 2022-05-11`, using
     the workbook's date system (1900, or 1904 if `xl/workbook.xml` sets `date1904`).
     Read it with the standard library (`zipfile`, `xml.etree`), so no dependency is added.

When done, report the bundle's path, size and line count. Don't paste the bundle into the chat.
