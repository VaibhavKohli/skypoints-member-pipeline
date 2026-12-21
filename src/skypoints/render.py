"""SQL generated from the seeds, run locally and written for Snowflake (docs/design.md §11)."""

import csv
from pathlib import Path

from skypoints.config import ROOT, ConfigError

SEEDS_DIR = ROOT / "seeds"
REFERENCE_TABLES = ("country", "country_alias", "allowed_value")


def render_reference_data(seeds_dir: Path = SEEDS_DIR) -> str:
    """Render the statements that make the ref tables equal to the seed files."""
    statements = ["BEGIN TRANSACTION;"]
    for table in REFERENCE_TABLES:
        with (seeds_dir / f"{table}.csv").open(encoding="utf-8", newline="") as file:
            header, *rows = csv.reader(file, strict=True)
        if any(len(row) != len(header) or "" in row for row in rows):
            raise ConfigError(f"seeds/{table}.csv: a row doesn't have a value for every column")
        values = ",\n".join(f"    ({', '.join(map(_quote, row))})" for row in rows)
        statements.append(
            f"DELETE FROM ref.{table};\n"
            f"INSERT INTO ref.{table} ({', '.join(header)})\nVALUES\n{values};"
        )
    statements.append("COMMIT;")
    return "\n\n".join(statements) + "\n"


def _quote(text: str) -> str:
    """Write a SQL string literal."""
    return "'" + text.replace("'", "''") + "'"
