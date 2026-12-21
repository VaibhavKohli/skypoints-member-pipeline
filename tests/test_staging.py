"""Staging: Age and Stale_Member, derived by the shared SQL at the delivery's business date."""

from datetime import date

import pytest

from skypoints.candidates import load_member_candidates
from skypoints.db import run_sql_file
from skypoints.landing import land_delivery
from support import (
    DEMO_DELIVERIES,
    RUN_TS,
    SOURCES,
    add_candidate,
    new_database,
    read_cases,
    start_run,
)


@pytest.mark.parametrize("case", read_cases("stale.csv"), ids=lambda case: case["case"])
def test_t037_given_a_last_flight_date_when_staged_then_stale_member_is_more_than_90_days(
    case: dict[str, str],
) -> None:
    con = new_database()
    start_run(con, as_of_date=case["as_of_date"])
    add_candidate(con, last_flight_date=case["last_flight_date"] or None)

    run_sql_file(con, "31_member_staging.sql")

    expected = {"true": True, "false": False, "": None}[case["stale_member"]]
    assert con.execute("SELECT stale_member FROM staging.member").fetchall() == [(expected,)]


@pytest.mark.parametrize("case", read_cases("age.csv"), ids=lambda case: case["case"])
def test_t038_given_a_date_of_birth_when_staged_then_age_is_the_completed_years(
    case: dict[str, str],
) -> None:
    con = new_database()
    start_run(con, as_of_date=case["as_of_date"])
    add_candidate(con, dob=case["dob"] or None)

    run_sql_file(con, "31_member_staging.sql")

    expected = int(case["age"]) if case["age"] else None
    assert con.execute("SELECT age FROM staging.member").fetchall() == [(expected,)]


def test_t039_given_delivery_1_when_staged_then_as_of_date_is_its_business_date() -> None:
    con = new_database()
    run, files = land_delivery(con, DEMO_DELIVERIES[0], SOURCES, RUN_TS)
    for file in files:
        if file.delivered.source_id != "AUS":  # AUS row 3 is quarantined, from T-043 on
            load_member_candidates(con, run, file)

    run_sql_file(con, "31_member_staging.sql")

    assert con.execute("SELECT DISTINCT as_of_date FROM staging.member").fetchall() == [
        (date(2022, 9, 13),)
    ]
    assert con.execute(
        "SELECT member_name, age, stale_member FROM staging.member WHERE member_key = 'IND:1'"
    ).fetchall() == [("Vikas", 23, False)]


def test_t039_given_a_file_that_runs_twice_when_staged_then_no_row_is_duplicated() -> None:
    con = new_database()
    start_run(con)
    add_candidate(con)

    run_sql_file(con, "31_member_staging.sql")
    run_sql_file(con, "31_member_staging.sql")

    assert con.execute("SELECT COUNT(*) FROM staging.member").fetchone() == (1,)
