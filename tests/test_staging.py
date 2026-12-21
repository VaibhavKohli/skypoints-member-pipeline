"""Staging: Age and Stale_Member, derived by the shared SQL at the delivery's business date."""

from datetime import date, datetime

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


def test_t095_given_two_runs_when_staged_then_each_record_is_there_once_and_the_history_stays() -> (
    None
):
    con = new_database()
    start_run(con, run_id="R0001", as_of_date="2022-09-13")
    add_candidate(con, member_id="1")
    run_sql_file(con, "31_member_staging.sql")
    start_run(con, run_id="R0002", as_of_date="2022-09-14")
    add_candidate(con, member_id="2")

    run_sql_file(con, "31_member_staging.sql")

    assert con.execute(
        "SELECT run_id, member_id, as_of_date FROM staging.member ORDER BY run_id"
    ).fetchall() == [("R0001", "1", date(2022, 9, 13)), ("R0002", "2", date(2022, 9, 14))]


def test_t095_given_a_candidate_when_staged_then_every_value_lands_in_its_own_column() -> None:
    con = new_database()
    start_run(con)
    candidate = {
        "source_id": "FLAT",
        "source_file": "members.txt",
        "file_row_number": 7,
        "extracted_at": datetime(2022, 9, 13, 18, 0),
        "record_hash": "f" * 64,
        "member_id": "007",
        "member_name": "Sam",
        "enrollment_date": date(2020, 1, 1),
        "last_flight_date": date(2022, 9, 1),
        "tier_code": "GLD",
        "agent_name": "Lee",
        "state": "CA",
        "post_code": "02108",
        "dob": date(1990, 1, 1),
        "active_member": "A",
        "member_type": "I",
    }
    add_candidate(con, country="AU", **candidate)

    run_sql_file(con, "31_member_staging.sql")

    staged = con.execute("SELECT * FROM staging.member")
    columns = [column[0] for column in staged.description or []]
    assert [dict(zip(columns, row, strict=True)) for row in staged.fetchall()] == [
        candidate
        | {
            "member_key": "GLOBAL:007",
            "key_scope": "GLOBAL",
            "country_code": "AUS",
            "age": 32,
            "stale_member": False,
            "as_of_date": date(2022, 9, 13),
            "delivery_id": "d1",
            "business_date": date(2022, 9, 13),
            "load_ts": RUN_TS.replace(tzinfo=None),
            "run_id": "R0001",
        }
    ]
