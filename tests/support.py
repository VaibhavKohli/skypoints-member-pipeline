"""What several test modules share."""

import csv
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from skypoints.config import ROOT, load_sources
from skypoints.db import create_tables

SOURCES = load_sources(ROOT / "config" / "sources.toml")
CASES_DIR = Path(__file__).parent / "cases"
RUN_TS = datetime(2022, 9, 14, 6, 0, tzinfo=UTC)


def read_cases(name: str) -> list[dict[str, str]]:
    """Read a shared case table from tests/cases/ (docs/design.md §18)."""
    with (CASES_DIR / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def new_database() -> duckdb.DuckDBPyConnection:
    """Create an empty in-memory database with every table."""
    con = duckdb.connect()
    create_tables(con)
    return con


def write_delivery(
    root: Path,
    delivery_id: str,
    files: Mapping[str, tuple[str, str]],
    *,
    feed: str = "members",
    business_date: str = "2022-09-13",
    extracted_at: str | None = None,
) -> Path:
    """Write a delivery into an inbox: its files, as {path: (source, text)}, and its control file.

    `extracted_at` defaults to 18:00 UTC on the business date.
    """
    entries = []
    for path, (source, text) in files.items():
        (root / path).write_bytes(text.encode())
        entries.append(
            {
                "path": path,
                "source": source,
                "extracted_at": extracted_at or f"{business_date}T18:00:00Z",
                "rows": 1,
            }
        )
    control = root / f"{delivery_id}.json"
    control.write_text(
        json.dumps(
            {
                "delivery_id": delivery_id,
                "feed": feed,
                "business_date": business_date,
                "files": entries,
            }
        ),
        encoding="utf-8",
    )
    return control
