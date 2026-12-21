"""The local DuckDB database: the Snowflake DDL, translated (ADR-0003)."""

import re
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


def run_sql_file(con: duckdb.DuckDBPyConnection, name: str, sql_dir: Path = SQL_DIR) -> None:
    """Run a shared SQL file, unchanged, statement by statement."""
    for statement in con.extract_statements((sql_dir / name).read_text(encoding="utf-8")):
        con.execute(statement)
