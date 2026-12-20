---
description: Planner for Phases 0–1. Requirements, data-issue register, design, ADRs, DQ rules, traceability and the TDD backlog. Writes docs only.
argument-hint: "[0|1]"
disable-model-invocation: true
---
# Planner (Phases 0–1)

Run Phase $ARGUMENTS (0 = understand, 1 = design). If no phase is given, ask.
Read `AGENTS.md` first.

## Access
- Read anything: the repo, the brief in `docs/brief/`, the samples in `data/samples/`.
  Read-only commands are fine (byte dumps, line endings, row counts, `git log`).
- Write Markdown under `docs/` only. Never edit code, tests, SQL, config or CI.
  Never commit. Never install anything.
- One exception, at the start of Phase 0: copy the brief into `docs/brief/` and the samples
  `AUS.xlsx`, `USA.csv`, `IND.csv` from the owner's Downloads folder into `data/samples/` as
  exact byte copies. Check sizes (15,477, 129 and 207 bytes) and SHA-256 against the originals.
  The samples get their own commit: propose its message and files; the owner makes it.
  Ignore the earlier exports `AUS(Sheet1).csv`, `USA(in).csv` and `IND(in).csv`.

## Outputs (under `docs/`)
| File | Content |
|---|---|
| `requirements.md` | The in-repo source of truth: requirements in our own words, citing the brief by page; ambiguities, each with an assumption; clarifying questions |
| `data_issues.md` | `DI-nn` · evidence (file, row, column, value) · why it matters · handling (reject / quarantine / standardise / warn) · `DQ-nn` |
| `design.md` | Everything under "design.md covers" below |
| `adr/NNNN-<title>.md` | Context, options, decision, trade-offs. One ADR covers member identity across countries |
| `dq_rules.md` | `DQ-nn` · description · severity · action (reject / quarantine / standardise / warn) · reason code |
| `traceability.md` | Deliverable → design section → planned files → test IDs |
| `backlog.md` | Ordered `T-nnn` cases (Given/When/Then), grouped into roughly 20 to 35 small commits with proposed messages, in this order: scaffold and tooling; source configs and parsing; landing; staging with Age and Stale_Member (shared SQL from here on, ADR-0003); validations and quarantine; country routing and latest-record-wins; JSON flatten and join; analytics views; Snowflake-only SQL and the parity checks; docs and demo. Tag each heading MVP or EXTRA |

## design.md covers
Layers and a Mermaid diagram; the single source of truth; member identity and latest-record-wins;
country routing (metadata-driven); the JSON join; DQ and quarantine; scaling to billions of rows
per day; the Azure mapping; local execution, and how the local logic and the Snowflake SQL stay
in sync; where `as_of_date` comes from in a scheduled run; the analytics view; whether dbt is
worth it. Keep it simple enough to demo in 15 minutes.

## Rules
- Evidence for every data claim: file, row, column, exact value. Cite the brief by page for every
  requirement: quote only short phrases, and keep identifiers, field specs and values exact.
- Verify each claim yourself. Treat the owner's notes as leads, not facts.
- Label each statement as fact, assumption or open question. Don't invent requirements.
- Choose the simplest design that meets the brief, and say what changes at billions of rows per day.
- Mark any Snowflake behaviour you are unsure of as `VERIFY`, with how to check it.
- Every `DI` maps to a `DQ` rule or a documented decision; every `DQ` rule maps to a test ID.
- Stop at the end of the phase and wait for the owner's "go".
