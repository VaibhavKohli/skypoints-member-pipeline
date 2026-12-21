"""Landing: raw records with audit columns, once per file."""

import hashlib
from datetime import date, datetime
from pathlib import Path

import duckdb
import pytest

from skypoints.config import ROOT
from skypoints.control import DeliveryError
from skypoints.landing import land_delivery
from skypoints.runlog import FileStatus, RunStatus, finish_run
from support import RUN_TS, SOURCES, new_database, write_delivery

DELIVERY_1 = ROOT / "data" / "demo" / "members_20220913" / "control.json"
USA = "ID,Name,TierCode,EnrollmentDate,FlightDate\r\n1,Sam,PLT,6152022,8202022\r\n"


def land(
    con: duckdb.DuckDBPyConnection, control: Path, root: Path, end: RunStatus = RunStatus.SUCCEEDED
) -> list[FileStatus]:
    """Land a delivery and end its run. Returns each file's status."""
    run, files = land_delivery(con, control, SOURCES, RUN_TS, root)
    finish_run(con, run, end)
    return [file.status for file in files]


def count_records(con: duckdb.DuckDBPyConnection) -> int:
    row = con.execute("SELECT COUNT(*) FROM landing.member_record").fetchone()
    assert row is not None
    return int(row[0])


def test_t029_given_delivery_1_when_landed_then_every_record_is_kept_raw() -> None:
    con = new_database()

    land(con, DELIVERY_1, ROOT)

    assert con.execute(
        "SELECT source_file, COUNT(*), MIN(file_row_number), MAX(file_row_number)"
        " FROM landing.member_record GROUP BY source_file ORDER BY source_file"
    ).fetchall() == [
        ("data/demo/members_20220913/members_20220913_brief.txt", 6, 1, 6),
        ("data/samples/AUS.xlsx", 4, 1, 4),
        ("data/samples/IND.csv", 4, 1, 4),
        ("data/samples/USA.csv", 4, 1, 4),
    ]
    raw_record = "2,John,SLV,1052022,1152022"
    assert con.execute(
        "SELECT * FROM landing.member_record"
        " WHERE source_file = 'data/samples/USA.csv' AND file_row_number = 3"
    ).fetchall() == [
        (
            "R0001",
            "members-20220913",
            "USA",
            "data/samples/USA.csv",
            "f0f2817de311c0ce352182814938b20484713c7d5a4287b9a11b875db3300f05",
            3,
            raw_record,
            datetime(2022, 9, 13, 18, 0),
            date(2022, 9, 13),
            RUN_TS.replace(tzinfo=None),
            hashlib.sha256(raw_record.encode()).hexdigest(),
        )
    ]
    assert con.execute(
        "SELECT raw_record FROM landing.member_record"
        " WHERE source_file = 'data/samples/AUS.xlsx' AND file_row_number = 2"
    ).fetchall() == [('["1","Mike","PLT","NULL","44692","44774"]',)]


def test_t030_given_a_loaded_file_when_the_delivery_runs_again_then_it_is_skipped(
    tmp_path: Path,
) -> None:
    con = new_database()
    control = write_delivery(tmp_path, "d1", {"USA.csv": ("USA", USA)})
    assert land(con, control, tmp_path) == [FileStatus.LOADED]

    assert land(con, control, tmp_path) == [FileStatus.SKIPPED]

    assert count_records(con) == 2
    assert con.execute(
        "SELECT run_id, path, status, control_rows, data_records FROM control.run_file"
        " ORDER BY run_id"
    ).fetchall() == [
        ("R0001", "USA.csv", "LOADED", 1, 1),
        ("R0002", "USA.csv", "SKIPPED_ALREADY_LOADED", 1, 1),
    ]


def test_t032_given_a_file_landed_by_a_rejected_run_when_it_lands_again_then_no_row_is_added(
    tmp_path: Path,
) -> None:
    con = new_database()
    control = write_delivery(tmp_path, "d1", {"USA.csv": ("USA", USA)})
    land(con, control, tmp_path, end=RunStatus.REJECTED)

    assert land(con, control, tmp_path) == [FileStatus.LOADED]

    assert count_records(con) == 2


def test_t032_given_a_rejected_file_when_landed_then_its_records_land_and_the_reason_is_logged(
    tmp_path: Path,
) -> None:
    con = new_database()
    no_id = USA.replace("ID,", "Id,")
    control = write_delivery(
        tmp_path, "d1", {"USA.csv": ("USA", no_id), "UK.csv": ("UK", USA), "IND.csv": ("IND", "")}
    )

    assert land(con, control, tmp_path) == [FileStatus.REJECTED] * 3

    assert count_records(con) == 2
    assert con.execute(
        "SELECT path, reason_code FROM control.run_file ORDER BY path"
    ).fetchall() == [
        ("IND.csv", "SCHEMA_NO_HEADER"),
        ("UK.csv", "SOURCE_UNKNOWN"),
        ("USA.csv", "SCHEMA_MISSING_MANDATORY_COLUMN"),
    ]


def test_t084_given_a_loaded_path_with_new_content_when_run_then_an_error_and_nothing_lands(
    tmp_path: Path,
) -> None:
    con = new_database()
    land(con, write_delivery(tmp_path, "d1", {"USA.csv": ("USA", USA)}), tmp_path)
    changed = {"IND.csv": ("IND", ""), "USA.csv": ("USA", USA.replace("Sam", "Sim"))}
    control = write_delivery(tmp_path, "d2", changed)

    with pytest.raises(DeliveryError, match=r"^USA\.csv: already loaded with different content"):
        land(con, control, tmp_path)

    assert count_records(con) == 2
    assert con.execute("SELECT run_id FROM control.run_log").fetchall() == [("R0001",)]


def test_t084_given_a_rejected_path_with_new_content_when_run_then_it_loads(
    tmp_path: Path,
) -> None:
    con = new_database()
    broken = {"USA.csv": ("USA", USA.replace("ID,", "Id,"))}
    assert land(con, write_delivery(tmp_path, "d1", broken), tmp_path) == [FileStatus.REJECTED]

    fixed = write_delivery(tmp_path, "d1", {"USA.csv": ("USA", USA)})

    assert land(con, fixed, tmp_path) == [FileStatus.LOADED]


@pytest.mark.parametrize(
    ("files", "feed", "problem"),
    [
        pytest.param({"AUS.xlsx": ("AUS", USA)}, "members", "AUS.xlsx: not a", id="unreadable"),
        pytest.param({"USA.csv": ("USA", USA)}, "redemptions", "USA.csv: USA", id="wrong-feed"),
    ],
)
def test_t084_given_a_file_that_cannot_be_processed_when_run_then_an_error_names_it(
    files: dict[str, tuple[str, str]], feed: str, problem: str, tmp_path: Path
) -> None:
    con = new_database()
    control = write_delivery(tmp_path, "d1", files, feed=feed)

    with pytest.raises(DeliveryError) as error:
        land(con, control, tmp_path)

    assert str(error.value).startswith(problem)
    assert con.execute("SELECT COUNT(*) FROM control.run_log").fetchone() == (0,)
