"""The key rules: Member ID and Member Name within one file."""

import duckdb
import pytest
from support import add_candidate, new_database, read_results, start_run

from skypoints.db import run_sql_file


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    con = new_database()
    start_run(con)
    return con


def check(con: duckdb.DuckDBPyConnection, *rule_ids: str) -> list[tuple[object, ...]]:
    """Run the rules and stage the rest. Returns what the given rules found."""
    run_sql_file(con, "30_member_dq.sql")
    run_sql_file(con, "31_member_staging.sql")
    return read_results(con, *rule_ids)


def read_staged_names(con: duckdb.DuckDBPyConnection) -> list[object]:
    rows = con.execute("SELECT member_name FROM staging.member ORDER BY file_row_number").fetchall()
    return [name for (name,) in rows]


def test_t048_given_one_member_id_twice_in_a_file_when_checked_then_both_rows_are_quarantined(
    con: duckdb.DuckDBPyConnection,
) -> None:
    for member_id, name in [("1", "Ann"), ("2", "Bob"), ("1", "Cid")]:
        add_candidate(con, member_id=member_id, member_name=name)

    assert check(con, "DQ-16") == [
        ("DQ-16", "DUPLICATE_KEY", "quarantine", 2, "GLOBAL:1", "member_id", "1"),
        ("DQ-16", "DUPLICATE_KEY", "quarantine", 4, "GLOBAL:1", "member_id", "1"),
    ]
    assert read_staged_names(con) == ["Bob"]


def test_t048_given_one_member_id_in_two_sources_when_checked_then_it_is_no_duplicate(
    con: duckdb.DuckDBPyConnection,
) -> None:
    add_candidate(con, member_id="1", member_name="Mike", key_scope="AUS", source_file="AUS.xlsx")
    add_candidate(con, member_id="1", member_name="Sam", key_scope="USA", source_file="USA.csv")

    assert check(con, "DQ-16") == []
    assert read_staged_names(con) == ["Mike", "Sam"]


def test_t048_given_records_without_a_member_id_when_checked_then_they_are_no_duplicates(
    con: duckdb.DuckDBPyConnection,
) -> None:
    add_candidate(con, member_id=None, member_name=None)
    add_candidate(con, member_id=None, member_name=None)

    assert check(con, "DQ-16", "DQ-27") == []


def test_t049_given_one_name_twice_in_a_file_when_checked_then_both_are_staged_with_a_warning(
    con: duckdb.DuckDBPyConnection,
) -> None:
    for member_id, name in [("1", "Mike"), ("2", "Sam"), ("3", "Mike")]:
        add_candidate(con, member_id=member_id, member_name=name)

    assert check(con, "DQ-16", "DQ-27") == [
        ("DQ-27", "DUPLICATE_NAME", "warn", 2, "GLOBAL:1", "member_name", "Mike"),
        ("DQ-27", "DUPLICATE_NAME", "warn", 4, "GLOBAL:3", "member_name", "Mike"),
    ]
    assert read_staged_names(con) == ["Mike", "Sam", "Mike"]


def test_t049_given_one_name_in_two_files_when_checked_then_there_is_no_warning(
    con: duckdb.DuckDBPyConnection,
) -> None:
    add_candidate(con, member_id="1", member_name="Mike", key_scope="AUS", source_file="AUS.xlsx")
    add_candidate(con, member_id="3", member_name="Mike", key_scope="USA", source_file="USA.csv")

    assert check(con, "DQ-27") == []
