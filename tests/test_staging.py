"""Staging: Age and Stale_Member, derived by the shared SQL at the delivery's business date."""

import pytest

from skypoints.db import run_sql_file
from support import add_candidate, new_database, read_cases, start_run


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
