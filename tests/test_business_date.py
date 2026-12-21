"""Age and Stale_Member move with the feed's business date, even without a new record."""

from datetime import date
from pathlib import Path

import duckdb
import pytest

from skypoints.db import run_sql_file
from skypoints.pipeline import run_delivery
from support import (
    DEMO_DELIVERIES,
    RUN_TS,
    add_candidate,
    connect,
    new_database,
    read_cases,
    start_run,
    write_delivery,
)

DELIVERY_1, DELIVERY_2 = DEMO_DELIVERIES[:2]


def read_vikas(con: duckdb.DuckDBPyConnection) -> tuple[object, ...]:
    """Read Vikas (IND:1), whose last flight was 2022-06-15."""
    (row,) = con.execute(
        "SELECT stale_member, age, as_of_date, source_file, file_row_number"
        " FROM core.member_current WHERE member_key = 'IND:1'"
    ).fetchall()
    return tuple(row)


def test_t057_given_a_second_delivery_without_vikas_when_run_then_he_turns_stale() -> None:
    con = connect()

    run_delivery(con, DELIVERY_1, RUN_TS)
    after_delivery_1 = read_vikas(con)
    run_delivery(con, DELIVERY_2, RUN_TS)

    record = ("data/samples/IND.csv", 2)
    assert after_delivery_1 == (False, 23, date(2022, 9, 13), *record)  # 90 days
    assert read_vikas(con) == (True, 23, date(2022, 9, 14), *record)  # 91 days
    assert con.execute(
        "SELECT as_of_date, COUNT(*) FROM core.member_current GROUP BY as_of_date"
    ).fetchall() == [(date(2022, 9, 14), 13)]


def test_t059_given_the_later_delivery_first_when_run_then_the_date_never_moves_back() -> None:
    con = connect()

    run_delivery(con, DELIVERY_2, RUN_TS)
    run_delivery(con, DELIVERY_1, RUN_TS)

    assert con.execute("SELECT feed, business_date FROM control.feed_state").fetchall() == [
        ("members", date(2022, 9, 14))
    ]
    assert read_vikas(con)[:3] == (True, 23, date(2022, 9, 14))
    assert con.execute(
        "SELECT country_code, tier_code, run_id FROM core.member_current"
        " WHERE member_key = 'GLOBAL:223457'"
    ).fetchall() == [("IND", "PLT", "R0001")]  # Elena's later record, loaded first
    assert con.execute(
        "SELECT run_id, business_date, date_advanced, feed_business_date FROM control.run_log"
        " ORDER BY run_id"
    ).fetchall() == [
        ("R0001", date(2022, 9, 14), True, date(2022, 9, 14)),
        ("R0002", date(2022, 9, 13), False, date(2022, 9, 14)),
    ]


@pytest.mark.parametrize("case", read_cases("stale.csv"), ids=lambda case: case["case"])
def test_t057_given_a_stale_case_when_conformed_then_it_matches_staging(
    case: dict[str, str],
) -> None:
    con = conform(case["as_of_date"], last_flight_date=case["last_flight_date"] or None)

    expected = {"true": True, "false": False, "": None}[case["stale_member"]]
    assert con.execute("SELECT stale_member FROM core.member_current").fetchall() == [(expected,)]


@pytest.mark.parametrize("case", read_cases("age.csv"), ids=lambda case: case["case"])
def test_t057_given_an_age_case_when_conformed_then_it_matches_staging(
    case: dict[str, str],
) -> None:
    con = conform(case["as_of_date"], dob=case["dob"] or None)

    expected = int(case["age"]) if case["age"] else None
    assert con.execute("SELECT age FROM core.member_current").fetchall() == [(expected,)]


def test_t057_given_an_empty_delivery_when_run_then_the_date_still_moves(tmp_path: Path) -> None:
    con = connect()
    run_delivery(con, DELIVERY_1, RUN_TS)
    empty = write_delivery(tmp_path, "d2", {}, business_date="2022-09-14")

    run_delivery(con, empty, RUN_TS, root=tmp_path)

    assert read_vikas(con)[:3] == (True, 23, date(2022, 9, 14))


def conform(as_of_date: str, **values: object) -> duckdb.DuckDBPyConnection:
    """Stage one member, then move the feed's date to `as_of_date` in a run without a new record."""
    con = new_database()
    start_run(con, run_id="R0001", as_of_date="1999-12-31")
    add_candidate(con, **values)
    run_sql_file(con, "31_member_staging.sql")
    run_sql_file(con, "40_member_current.sql")
    start_run(con, run_id="R0002", as_of_date=as_of_date)
    run_sql_file(con, "40_member_current.sql")
    return con
