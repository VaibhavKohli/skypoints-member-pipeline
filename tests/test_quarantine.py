"""Quarantine: a record with a result whose action is quarantine never reaches staging."""

import duckdb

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
    start_run,
)


def stage(con: duckdb.DuckDBPyConnection) -> None:
    run_sql_file(con, "30_member_dq.sql")
    run_sql_file(con, "31_member_staging.sql")


def test_t043_given_delivery_1_when_run_then_only_jonnathan_is_quarantined() -> None:
    con = new_database()
    run, files = land_delivery(con, DEMO_DELIVERIES[0], SOURCES, RUN_TS)
    for file in files:
        load_member_candidates(con, run, file)

    stage(con)

    assert con.execute(
        "SELECT record_key, rule_id, reason_code, field, raw_value, source_file, file_row_number,"
        " raw_record FROM dq.quarantine"
    ).fetchall() == [
        (
            "AUS:2",
            "DQ-09",
            "INVALID_DATE",
            "enrollment_date",
            "2021-13-13",
            "data/samples/AUS.xlsx",
            3,
            '["2","Jonnathan","GLD","35777","2021-13-13","44566"]',
        )
    ]
    assert con.execute(
        "SELECT source_id, LIST(member_id ORDER BY file_row_number) FROM staging.member"
        " GROUP BY source_id ORDER BY source_id"
    ).fetchall() == [
        ("AUS", ["1", "3"]),
        ("FLAT", ["223457", "223458", "223459", "22345", "2256"]),
        ("IND", ["1", "2", "3"]),
        ("USA", ["1", "2", "3"]),
    ]


def test_t044_given_two_reasons_when_run_then_the_quarantine_has_a_row_for_each() -> None:
    con = new_database()
    start_run(con)
    add_candidate(con, member_name=None, last_flight_date=None, last_flight_date_raw="13/13/2022")
    add_result(con, rule_id="DQ-09", file_row_number=2, field="last_flight_date")
    add_candidate(con, member_id="2")

    stage(con)
    stage(con)  # a second run of the files changes nothing

    reasons = [("DQ-05", "member_name"), ("DQ-09", "last_flight_date")]
    for table in ("dq.dq_result", "dq.quarantine"):
        assert (
            con.execute(f"SELECT rule_id, field FROM {table} ORDER BY rule_id").fetchall()
            == reasons
        )
    assert con.execute("SELECT member_id FROM staging.member").fetchall() == [("2",)]
