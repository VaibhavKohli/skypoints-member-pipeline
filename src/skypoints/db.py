"""The local DuckDB database: the Snowflake DDL, translated (ADR-0003)."""

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import duckdb

from skypoints.config import ROOT

SQL_DIR = ROOT / "sql"
SCHEMAS = ("control", "landing", "staging", "core", "dq", "ref")

# Snowflake DDL to DuckDB DDL. NOT NULL stays, because both engines enforce it.
DDL_TRANSLATIONS = (
    (r"\bCREATE OR ALTER TABLE\b", "CREATE TABLE IF NOT EXISTS"),
    (r"\bTIMESTAMP_NTZ\b", "TIMESTAMP"),
    (r"\bVARIANT\b", "JSON"),
    (r",\s*CONSTRAINT \w+ PRIMARY KEY \([^)]*\)", ""),
    (r"\)\s*COMMENT = '(?:[^']|'')*';", ");"),
)

# A write in a shared SQL file, which starts its line, and the table it writes.
WRITE_STATEMENT = re.compile(
    r"^(INSERT INTO|UPDATE|DELETE FROM|MERGE INTO)\s+([\w.]+)", re.MULTILINE
)


def connect(database: Path) -> duckdb.DuckDBPyConnection:
    """Open the local database file, creating it and its folder if needed."""
    database.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(database))


def translate_ddl(sql: str) -> str:
    """Turn Snowflake table DDL into DDL that DuckDB runs."""
    for pattern, replacement in DDL_TRANSLATIONS:
        sql = re.sub(pattern, replacement, sql)
    return sql


def create_tables(con: duckdb.DuckDBPyConnection, sql_dir: Path = SQL_DIR) -> None:
    """Create the schemas and every table that doesn't exist yet."""
    for schema in SCHEMAS:
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    con.execute(translate_ddl((sql_dir / "02_tables.sql").read_text(encoding="utf-8")))


@dataclass
class RowCounts:
    """How many rows of one table a run wrote."""

    inserted: int = 0
    updated: int = 0
    deleted: int = 0


LayerCounts = defaultdict[str, RowCounts]  # by table name


def run_sql_file(
    con: duckdb.DuckDBPyConnection,
    name: str,
    sql_dir: Path = SQL_DIR,
    counts: LayerCounts | None = None,
) -> None:
    """Run a shared SQL file, unchanged. Adds the rows it writes to `counts`."""
    run_sql(con, (sql_dir / name).read_text(encoding="utf-8"), counts)


def run_sql(con: duckdb.DuckDBPyConnection, sql: str, counts: LayerCounts | None = None) -> None:
    """Run shared SQL statement by statement. Adds the rows it writes to `counts`."""
    for statement in con.extract_statements(sql):
        write = WRITE_STATEMENT.search(statement.query)
        if write is None or counts is None:
            con.execute(statement)
            continue
        kind, table = write.groups()
        rows_before = count_rows(con, table) if kind == "MERGE INTO" else 0
        changed = _read_count(con.execute(statement))
        if kind == "INSERT INTO":
            counts[table].inserted += changed
        elif kind == "UPDATE":
            counts[table].updated += changed
        elif kind == "DELETE FROM":
            counts[table].deleted += changed
        else:  # MERGE counts inserts and updates together, so the table's growth tells them apart
            inserted = count_rows(con, table) - rows_before
            counts[table].inserted += inserted
            counts[table].updated += changed - inserted


def count_rows(con: duckdb.DuckDBPyConnection, table: str) -> int:
    return _read_count(con.execute(f"SELECT COUNT(*) FROM {table}"))


def _read_count(result: duckdb.DuckDBPyConnection) -> int:
    row = result.fetchone()
    assert row is not None  # COUNT(*) and every write return one row
    return int(row[0])
