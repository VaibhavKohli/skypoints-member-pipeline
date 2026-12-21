"""What several test modules share."""

import csv
from pathlib import Path

from skypoints.config import load_sources

ROOT = Path(__file__).parents[1]
SOURCES = load_sources(ROOT / "config" / "sources.toml")
CASES_DIR = Path(__file__).parent / "cases"


def read_cases(name: str) -> list[dict[str, str]]:
    """Read a shared case table from tests/cases/ (docs/design.md §18)."""
    with (CASES_DIR / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))
