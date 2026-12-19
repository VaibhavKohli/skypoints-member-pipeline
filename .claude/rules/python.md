---
paths: ["**/*.py"]
---
# Python standards

## Language and tooling
- Python 3.11+. Type hints on every function signature.
- Code is clean under `ruff check`, `ruff format --check` and `mypy` (settings in `pyproject.toml`).
- Standard library first. Ask the owner before adding a dependency, and say why.
- No secrets, credentials or network calls in code or tests.

## Design
- Small, pure functions for parsing, validation and derivation: values in, values out.
  File and database I/O stays at the edges (readers, writers, CLI).
- Config-driven parsing: each source (AUS, USA, IND, the flat file, the JSON feed) is described
  in config: column mapping, date formats, delimiter, file type. A new source is a config change.
- Never call `date.today()` or `datetime.now()` in business logic. Take `as_of_date: date`,
  and store the value used next to `Age` and `Stale_Member`.
- Every bad or missing value gets the action its rule defines in `docs/dq_rules.md`
  (reject / quarantine / standardise / warn) and is counted in the DQ summary.
  Nothing is changed or dropped silently.
- Member IDs stay `str`. Never cast them to `int`.
- Raise specific exceptions; no bare `except`. Library code logs; only the CLI prints.
- Prefer clarity over cleverness. Take names from the domain (member, tier, redemption).

## Tests (pytest)
- Test files: `tests/test_<module>.py`. One behaviour per test.
- Name each test after its backlog ID, in Given/When/Then form:
  `test_t003_given_iso_date_when_parsed_then_returns_date`.
- Body follows Arrange / Act / Assert, matching Given / When / Then.
- Use a fixed `as_of_date`. Never depend on the wall clock, the network or credentials.
- Prefer small inline inputs. Use the sample files only in end-to-end tests.
- Cover business rules and edge cases (bad dates, "NULL" strings, leading zeros, ties in
  latest-record-wins), not coverage numbers. Use `pytest.mark.parametrize` for format variants.
- Never weaken, skip or delete a test to make it pass.
