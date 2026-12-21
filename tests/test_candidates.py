"""Typing: landing records to member candidates, with the parse rules' results."""

import hashlib
from datetime import date, datetime
from pathlib import Path

import duckdb
import pytest

from skypoints.candidates import build_member_key, load_member_candidates, type_member
from skypoints.config import ROOT, ConfigError, FileFormat, KeyScope, SourceConfig
from skypoints.landing import land_delivery
from skypoints.readers.records import RawRecord, Row
from skypoints.rules import NULL_TOKEN, RECORD_FIELD_COUNT, Finding
from skypoints.runlog import FileStatus, RunStatus, finish_run
from support import DEMO_DELIVERIES, RUN_TS, SOURCES, new_database, write_delivery

DELIVERY_1 = DEMO_DELIVERIES[0]


@pytest.fixture(scope="module")
def typed() -> duckdb.DuckDBPyConnection:
    """Delivery 1, landed and typed."""
    con = new_database()
    run, files = land_delivery(con, DELIVERY_1, SOURCES, RUN_TS)
    for file in files:
        load_member_candidates(con, run, file)
    return con


def test_t035_given_delivery_1_when_typed_then_every_data_record_is_a_candidate_with_its_key(
    typed: duckdb.DuckDBPyConnection,
) -> None:
    assert typed.execute(
        "SELECT source_id, LIST(member_key ORDER BY file_row_number)"
        " FROM staging.member_candidate GROUP BY source_id ORDER BY source_id"
    ).fetchall() == [
        ("AUS", ["AUS:1", "AUS:2", "AUS:3"]),
        (
            "FLAT",
            [
                "GLOBAL:223457",
                "GLOBAL:223458",
                "GLOBAL:223459",
                "GLOBAL:22345",
                "GLOBAL:2256",
            ],
        ),
        ("IND", ["IND:1", "IND:2", "IND:3"]),
        ("USA", ["USA:1", "USA:2", "USA:3"]),
    ]


def test_t035_given_delivery_1_when_typed_then_values_are_typed_next_to_their_raw_text(
    typed: duckdb.DuckDBPyConnection,
) -> None:
    columns = (
        "member_name, enrollment_date_raw, enrollment_date, last_flight_date_raw, last_flight_date,"
        " dob_raw, dob, country, member_type, agent_name, post_code_raw, post_code"
    )
    rows = typed.execute(
        f"SELECT {columns} FROM staging.member_candidate"
        " WHERE member_key IN ('AUS:1', 'USA:2', 'IND:1', 'GLOBAL:223459') ORDER BY member_key"
    ).fetchall()

    mike, mateo, vikas, john = rows
    assert mike == (
        ("Mike", "44692", date(2022, 5, 11), "44774", date(2022, 8, 1), "NULL", None)
        + ("AUS", None, None, None, None)
    )
    assert mateo == (
        ("Mateo", "20101012", date(2010, 10, 12), "20121013", date(2012, 10, 13))
        + ("03051985", date(1985, 3, 5), "PHIL", None, "Sam", None, None)
    )
    assert vikas == (
        ("Vikas", "1/1/2022", date(2022, 1, 1), "6/15/2022", date(2022, 6, 15))
        + ("12/1/1998", date(1998, 12, 1), "IND", "I", None, None, None)
    )
    assert john == (
        ("John", "1052022", date(2022, 1, 5), "1152022", date(2022, 1, 15), None, None)
        + ("USA", None, None, None, None)
    )


def test_t036_given_delivery_1_when_typed_then_the_parse_results_are_recorded(
    typed: duckdb.DuckDBPyConnection,
) -> None:
    assert typed.execute(
        "SELECT rule_id, reason_code, action, source_id, file_row_number, record_key, field,"
        " raw_value FROM dq.dq_result ORDER BY rule_id, file_row_number, field"
    ).fetchall() == [
        ("DQ-06", "NULL_TOKEN", "standardise", "AUS", 2, "AUS:1", "dob", "NULL"),
        ("DQ-09", "INVALID_DATE", "quarantine", "AUS", 3, "AUS:2", "enrollment_date", "2021-13-13"),
        (
            "DQ-10",
            "DATE_ZERO_PADDED",
            "standardise",
            "USA",
            2,
            "USA:1",
            "enrollment_date",
            "6152022",
        ),
        (
            "DQ-10",
            "DATE_ZERO_PADDED",
            "standardise",
            "USA",
            2,
            "USA:1",
            "last_flight_date",
            "8202022",
        ),
        (
            "DQ-10",
            "DATE_ZERO_PADDED",
            "standardise",
            "USA",
            3,
            "USA:2",
            "enrollment_date",
            "1052022",
        ),
        (
            "DQ-10",
            "DATE_ZERO_PADDED",
            "standardise",
            "USA",
            3,
            "USA:2",
            "last_flight_date",
            "1152022",
        ),
    ]


def test_t035_given_no_member_id_or_an_unreadable_record_when_typed_then_there_is_no_key() -> None:
    no_id = Row(RawRecord(2, ""), {"ID": "NULL", "Name": "Sam"})
    unreadable = Row(RawRecord(3, "1,Sam"), finding=Finding(RECORD_FIELD_COUNT))

    candidates = [type_member(SOURCES["USA"], row, date1904=False) for row in (no_id, unreadable)]

    assert [candidate.member_key for candidate in candidates] == [None, None]
    assert candidates[0].findings == [Finding(NULL_TOKEN, "member_id", "NULL")]
    assert candidates[1].findings == [Finding(RECORD_FIELD_COUNT)]


def make_source(source_id: str, key_scope: KeyScope) -> SourceConfig:
    return SourceConfig(source_id, FileFormat.CSV, key_scope, "USA", {})


def test_t035_given_a_member_id_when_the_key_is_built_then_it_carries_the_sources_scope() -> None:
    assert build_member_key(make_source("USA", KeyScope.SOURCE), "001") == "USA:001"
    assert build_member_key(make_source("FLAT", KeyScope.GLOBAL), "001") == "GLOBAL:001"
    assert build_member_key(make_source("FLAT", KeyScope.GLOBAL), None) is None


@pytest.mark.parametrize("source_id", ["US:A", "GLOBAL"])
def test_t035_given_a_source_id_that_makes_keys_ambiguous_when_the_key_is_built_then_an_error(
    source_id: str,
) -> None:
    with pytest.raises(ConfigError, match=source_id):
        build_member_key(make_source(source_id, KeyScope.SOURCE), "1")


def test_t094_given_a_corrected_control_file_when_typed_then_its_values_win_over_landings(
    tmp_path: Path,
) -> None:
    con = new_database()
    usa = {"USA.csv": ("USA", "ID,Name,TierCode,EnrollmentDate,FlightDate\n1,Sam,,6152022,\n")}
    first = write_delivery(tmp_path, "d1", usa, extracted_at="2022-09-13T01:00:00Z")
    land_delivery(con, first, SOURCES, RUN_TS, tmp_path)  # never finished, so it counts as rejected
    second = write_delivery(tmp_path, "d1", usa, extracted_at="2022-09-13T18:00:00Z")

    run, files = land_delivery(con, second, SOURCES, RUN_TS, tmp_path)
    load_member_candidates(con, run, files[0])

    # Landing is never updated, so it keeps the first attempt's time. Latest record wins must not.
    assert con.execute("SELECT DISTINCT extracted_at FROM landing.member_record").fetchall() == [
        (datetime(2022, 9, 13, 1, 0),)
    ]
    assert con.execute("SELECT extracted_at FROM staging.member_candidate").fetchall() == [
        (datetime(2022, 9, 13, 18, 0),)
    ]


def test_t095_given_a_skipped_or_rejected_file_when_typed_then_it_has_no_candidates(
    tmp_path: Path,
) -> None:
    con = new_database()
    usa = "ID,Name,TierCode,EnrollmentDate,FlightDate\n1,Sam,PLT,6152022,8202022\n"
    loaded = write_delivery(tmp_path, "d1", {"USA.csv": ("USA", usa)})
    run, files = land_delivery(con, loaded, SOURCES, RUN_TS, tmp_path)
    finish_run(con, run, RunStatus.SUCCEEDED)
    no_id = usa.replace("ID,", "Id,")
    again = write_delivery(tmp_path, "d2", {"USA.csv": ("USA", usa), "USA2.csv": ("USA", no_id)})

    run, files = land_delivery(con, again, SOURCES, RUN_TS, tmp_path)
    for file in files:
        load_member_candidates(con, run, file)

    assert [file.status for file in files] == [FileStatus.SKIPPED, FileStatus.REJECTED]
    assert con.execute("SELECT COUNT(*) FROM staging.member_candidate").fetchone() == (0,)


def test_t095_given_delivery_1_when_typed_then_a_candidate_carries_its_whole_lineage(
    typed: duckdb.DuckDBPyConnection,
) -> None:
    raw_record = "|D|Mateo|223459|20101012|20121013|GLD|Sam|NCR|PHIL|03051985|A"
    path = "data/demo/members_20220913/members_20220913_brief.txt"

    assert typed.execute(
        "SELECT run_id, delivery_id, source_id, source_file, file_sha256, file_row_number,"
        " raw_record, extracted_at, business_date, load_ts, record_hash, key_scope, member_id_raw,"
        " member_id, tier_code, state, country_raw, active_member FROM staging.member_candidate"
        " WHERE member_key = 'GLOBAL:223459'"
    ).fetchall() == [
        ("R0001", "members-20220913", "FLAT", path)
        + (hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), 4, raw_record)
        + (datetime(2022, 9, 13, 18, 0), date(2022, 9, 13), RUN_TS.replace(tzinfo=None))
        + (hashlib.sha256(raw_record.encode()).hexdigest(), "GLOBAL", "223459", "223459")
        + ("GLD", "NCR", "PHIL", "A")
    ]
