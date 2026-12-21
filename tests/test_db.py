"""The local DuckDB database, created from the Snowflake DDL."""

import re

import duckdb
import pytest

from skypoints.db import SQL_DIR, create_tables, translate_ddl

DDL = (SQL_DIR / "02_tables.sql").read_text(encoding="utf-8")


def read_ddl_columns() -> dict[str, list[str]]:
    """Read each table's column names from the DDL's own text: the first word of each line."""
    return {
        name: re.findall(r"^    (?!CONSTRAINT)(\w+) ", body, flags=re.MULTILINE)
        for name, body in re.findall(r"CREATE OR ALTER TABLE (\S+) \((.*?)\n\)", DDL, re.DOTALL)
    }


def test_t028_given_the_snowflake_ddl_when_created_twice_then_every_table_has_its_columns() -> None:
    con = duckdb.connect()

    create_tables(con)
    con.execute(
        "INSERT INTO control.run_context"
        " VALUES ('R0001', 'members', 'd1', '2022-09-13', '2022-09-14 06:00')"
    )
    create_tables(con)

    created: dict[str, list[str]] = {}
    for table, column in con.execute(
        "SELECT table_schema || '.' || table_name, column_name FROM information_schema.columns"
        " ORDER BY ordinal_position"
    ).fetchall():
        created.setdefault(table, []).append(column)
    assert created == read_ddl_columns()
    assert con.execute("SELECT COUNT(*) FROM control.run_context").fetchone() == (1,)


@pytest.mark.parametrize(
    ("snowflake", "duckdb_sql"),
    [
        ("CREATE OR ALTER TABLE a.b (x DATE);", "CREATE TABLE IF NOT EXISTS a.b (x DATE);"),
        ("x TIMESTAMP_NTZ NOT NULL,", "x TIMESTAMP NOT NULL,"),
        ("x VARIANT,", "x JSON,"),
        ("    x DATE,\n    CONSTRAINT pk_b PRIMARY KEY (x, y)\n);", "    x DATE\n);"),
        (")\nCOMMENT = 'raw; as received';", ");"),
        (")\nCOMMENT = 'the source''s own name';", ");"),
    ],
)
def test_t028_given_a_snowflake_construct_when_translated_then_duckdb_can_run_it(
    snowflake: str, duckdb_sql: str
) -> None:
    assert translate_ddl(snowflake) == duckdb_sql


def test_t028_given_the_ddl_when_read_then_every_data_table_has_the_audit_columns() -> None:
    audit_columns = {"source_file", "file_row_number", "load_ts", "record_hash"}

    missing = {
        table: audit_columns - set(columns)
        for table, columns in read_ddl_columns().items()
        if table.split(".")[0] in {"landing", "staging", "core"} and audit_columns - set(columns)
    }

    assert missing == {}
