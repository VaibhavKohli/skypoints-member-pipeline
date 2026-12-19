---
description: Add an honest entry to docs/AI_USAGE.md for the last milestone or real correction.
disable-model-invocation: true
---
Run this in the main session, after the reviewer's findings are in. Add one entry for a
milestone (for example, the end of a phase) or for a real correction, not for every TDD step.

Add it at the end of the Log in `docs/AI_USAGE.md`, using the entry template in that file:

- **Step:** the phase, backlog IDs, and the commit message (or "not committed yet").
- **Prompt:** the command or prompt used; quote its key instruction in one line.
- **Accepted:** what the AI produced that was kept. Mark the AI's own decisions
  "AI proposed, owner approved" only once the owner has approved them.
- **Rejected / corrected:** what was changed, removed or overruled, by whom, and why.
  If nothing was, write "nothing". Never invent a correction to look rigorous.
- **Verification:** how correctness was checked: the tests and their result, the reviewer's
  findings and how they were handled, manual checks, Snowflake trial runs.
  Write "the owner reviewed" only when the owner did.

Rules:
- Record only what actually happened, as shown by this session, the diff or the git log.
  If you don't know who changed something, ask the owner.
- Be brief and factual. Don't edit earlier entries.
- Show the owner the entry; the owner commits it.
