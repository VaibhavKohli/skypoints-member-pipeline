"""The row rules on countries, allowed values and lengths."""

import duckdb
import pytest

from skypoints.db import run_sql_file
from support import add_candidate, add_result, new_database, read_results, start_run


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


def read_staged(con: duckdb.DuckDBPyConnection, column: str) -> list[object]:
    rows = con.execute(f"SELECT {column} FROM staging.member ORDER BY file_row_number").fetchall()
    return [value for (value,) in rows]


def test_t045_given_a_country_alias_when_checked_then_it_is_standardised(
    con: duckdb.DuckDBPyConnection,
) -> None:
    for number, country in enumerate(["AU", "PHIL", "AUS"], start=1):
        add_candidate(con, member_id=str(number), country=country)

    assert check(con, "DQ-12", "DQ-13") == [
        ("DQ-12", "COUNTRY_STANDARDISED", "standardise", 2, "GLOBAL:1", "country", "AU"),
        ("DQ-12", "COUNTRY_STANDARDISED", "standardise", 3, "GLOBAL:2", "country", "PHIL"),
    ]
    assert read_staged(con, "country_code") == ["AUS", "PHL", "AUS"]


@pytest.mark.parametrize(
    ("country", "raw"), [("GBR", "GBR"), ("usa", "usa"), (None, "NULL"), (None, None)]
)
def test_t045_given_an_unknown_country_or_none_when_checked_then_it_is_quarantined(
    country: str | None, raw: str | None, con: duckdb.DuckDBPyConnection
) -> None:
    add_candidate(con, country=country, country_raw=raw)

    assert check(con, "DQ-12", "DQ-13") == [
        ("DQ-13", "COUNTRY_UNKNOWN", "quarantine", 2, "GLOBAL:1", "country", raw)
    ]
    assert read_staged(con, "country_code") == []


@pytest.mark.parametrize(
    ("field", "value"), [("tier_code", "GOLD"), ("active_member", "X"), ("member_type", "Z")]
)
def test_t046_given_a_value_outside_its_known_set_when_checked_then_it_is_staged_with_a_warning(
    field: str, value: str, con: duckdb.DuckDBPyConnection
) -> None:
    add_candidate(con, **{field: value})
    add_candidate(con, member_id="2", **{field: None})

    assert check(con, "DQ-14") == [
        ("DQ-14", "VALUE_NOT_ALLOWED", "warn", 2, "GLOBAL:1", field, value)
    ]
    assert read_staged(con, field) == [value, None]


@pytest.mark.parametrize(
    ("field", "max_length"),
    [
        ("member_id", 18),
        ("member_name", 255),
        ("agent_name", 255),
        ("tier_code", 5),
        ("state", 5),
        ("country", 5),
        ("post_code", 10),
        ("active_member", 1),
        ("member_type", 1),
    ],
)
def test_t047_given_a_value_longer_than_its_column_when_checked_then_it_is_quarantined(
    field: str, max_length: int, con: duckdb.DuckDBPyConnection
) -> None:
    fits, too_long = "9" * max_length, "9" * (max_length + 1)
    add_candidate(con, **{"member_id": "1", "member_key": "GLOBAL:1", field: fits})
    add_candidate(con, **{"member_id": "2", "member_key": "GLOBAL:2", field: too_long})

    assert check(con, "DQ-15") == [
        ("DQ-15", "LENGTH_EXCEEDED", "quarantine", 3, "GLOBAL:2", field, too_long)
    ]
    assert "GLOBAL:2" not in read_staged(con, "member_key")


def test_t047_given_an_unreadable_record_when_checked_then_it_has_no_other_result(
    con: duckdb.DuckDBPyConnection,
) -> None:
    add_candidate(con, member_id=None, country=None)
    add_result(con, rule_id="DQ-04", file_row_number=2, field=None)

    assert check(con, "DQ-05", "DQ-12", "DQ-13", "DQ-14", "DQ-15") == []
