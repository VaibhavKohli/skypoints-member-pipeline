"""The row rules on mandatory fields, missing optional values and future dates."""

import duckdb
import pytest

from skypoints.candidates import load_member_candidates
from skypoints.db import run_sql_file
from skypoints.landing import land_delivery
from support import (
    DEMO_DELIVERIES,
    RUN_TS,
    SOURCES,
    add_candidate,
    add_result,
    new_database,
    read_results,
    start_run,
)


def check(con: duckdb.DuckDBPyConnection, *rule_ids: str) -> list[tuple[object, ...]]:
    """Run the row and key rules, and return what the given rules found."""
    run_sql_file(con, "30_member_dq.sql")
    return read_results(con, *rule_ids)


@pytest.mark.parametrize("field", ["member_name", "member_id", "enrollment_date"])
@pytest.mark.parametrize("raw", ["NULL", "", None])
def test_t040_given_no_value_in_a_mandatory_field_when_checked_then_it_is_quarantined(
    field: str, raw: str | None
) -> None:
    con = new_database()
    start_run(con)
    add_candidate(con, **{field: None, f"{field}_raw": raw})
    key = None if field == "member_id" else "GLOBAL:1"

    assert check(con, "DQ-05", "DQ-07", "DQ-08") == [
        ("DQ-05", "MISSING_MANDATORY_FIELD", "quarantine", 2, key, field, raw)
    ]


def test_t040_given_a_value_that_typing_could_not_read_when_checked_then_it_is_not_missing() -> (
    None
):
    con = new_database()
    start_run(con)
    # A date that doesn't parse, and a record that couldn't be split into fields.
    add_candidate(con, enrollment_date=None, enrollment_date_raw="2021-13-13")
    add_result(con, rule_id="DQ-09", file_row_number=2, field="enrollment_date")
    nothing = {field: None for field in ("member_name", "enrollment_date", "dob", "country")}
    add_candidate(con, member_id=None, last_flight_date=None, **nothing)
    add_result(con, rule_id="DQ-04", file_row_number=3, field=None)

    assert check(con, "DQ-05", "DQ-07", "DQ-08", "DQ-13") == []


def test_t041_given_no_dob_or_no_flight_date_when_staged_then_the_row_passes_with_a_warning() -> (
    None
):
    con = new_database()
    start_run(con)
    add_candidate(con, member_id="1", dob=None, dob_raw="NULL")
    add_candidate(con, member_id="2", last_flight_date=None)

    assert check(con, "DQ-05", "DQ-07", "DQ-08") == [
        ("DQ-07", "DOB_MISSING", "warn", 2, "GLOBAL:1", "dob", "NULL"),
        ("DQ-08", "FLIGHT_DATE_MISSING", "warn", 3, "GLOBAL:2", "last_flight_date", None),
    ]
    run_sql_file(con, "31_member_staging.sql")
    assert con.execute(
        "SELECT member_id, age, stale_member FROM staging.member ORDER BY member_id"
    ).fetchall() == [("1", None, True), ("2", 37, None)]


def test_t041_given_delivery_1_when_checked_then_4_members_have_no_dob() -> None:
    con = new_database()
    run, files = land_delivery(con, DEMO_DELIVERIES[0], SOURCES, RUN_TS)
    for file in files:
        load_member_candidates(con, run, file)

    results = check(con, "DQ-05", "DQ-07", "DQ-08", "DQ-11")

    assert [(rule_id, key) for rule_id, _, _, _, key, *_ in results] == [
        ("DQ-07", "AUS:1"),
        ("DQ-07", "USA:1"),
        ("DQ-07", "USA:2"),
        ("DQ-07", "USA:3"),
    ]


@pytest.mark.parametrize("field", ["dob", "last_flight_date"])
def test_t042_given_a_date_after_the_business_date_when_checked_then_it_is_quarantined(
    field: str,
) -> None:
    con = new_database()
    start_run(con, as_of_date="2022-09-13")
    add_candidate(con, member_id="1", **{field: "2022-09-13"})
    add_candidate(con, member_id="2", **{field: "2022-09-14", f"{field}_raw": "9/14/2022"})

    assert check(con, "DQ-11") == [
        ("DQ-11", "DATE_AFTER_AS_OF", "quarantine", 3, "GLOBAL:2", field, "9/14/2022")
    ]


def test_t042_given_the_rules_run_twice_when_checked_then_no_result_is_duplicated() -> None:
    con = new_database()
    start_run(con)
    add_candidate(con, dob=None)
    add_result(con, rule_id="DQ-06", file_row_number=2, field="dob")  # typing's, so it stays

    check(con)
    results = check(con, "DQ-06", "DQ-07")

    assert [rule_id for rule_id, *_ in results] == ["DQ-06", "DQ-07"]
