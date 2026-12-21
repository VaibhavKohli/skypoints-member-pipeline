"""Redemptions: one current row per transaction, and the rules that check them."""

import json
from datetime import date
from pathlib import Path

import duckdb
import pytest

from skypoints.pipeline import RunResult, run_delivery
from skypoints.runlog import RunStatus
from support import DEMO_DELIVERIES, RUN_TS, break_staging, connect, write_delivery

MEMBERS_1, _, FEED_1, FEED_2 = DEMO_DELIVERIES


def redeem(txn_id: str, **changes: object) -> dict[str, object]:
    return {
        "txn_id": txn_id,
        "txn_date": "20240110",
        "partner": "AeroLink",
        "miles_redeemed": 100,
        "status": "COMPLETED",
    } | changes


def run_feed(
    con: duckdb.DuckDBPyConnection,
    root: Path,
    *documents: tuple[str, list[dict[str, object]]],
    name: str = "r1",
    feed_date: str = "2024-01-15",
) -> RunResult:
    """Run a redemption delivery of one file, with the given (member ID, redemptions) documents."""
    text = "".join(
        json.dumps(
            {
                "member_id": member_id,
                "feed_date": feed_date.replace("-", ""),
                "redemptions": redemptions,
            }
        )
        + "\n"
        for member_id, redemptions in documents
    )
    files = {f"{name}.jsonl": ("REDEMPTIONS", text)}
    control = write_delivery(root, name, files, feed="redemptions", business_date=feed_date)
    return run_delivery(con, control, RUN_TS, root=root)


def read_results(con: duckdb.DuckDBPyConnection, rule_id: str) -> list[tuple[object, ...]]:
    return con.execute(
        "SELECT run_id, reason_code, action, record_key, array_index, raw_value FROM dq.dq_result"
        " WHERE rule_id = ? ORDER BY run_id, record_key, array_index",
        [rule_id],
    ).fetchall()


def read_txn_ids(con: duckdb.DuckDBPyConnection) -> list[object]:
    return [t for (t,) in con.execute("SELECT txn_id FROM core.redemption ORDER BY 1").fetchall()]


@pytest.mark.parametrize(
    "feeds", [[FEED_1, FEED_2], [FEED_2, FEED_1]], ids=["in-order", "reversed"]
)
def test_t069_given_two_versions_of_a_transaction_when_run_in_either_order_then_the_later_wins(
    feeds: list[Path],
) -> None:
    con = connect()

    for feed in feeds:
        assert run_delivery(con, feed, RUN_TS).status is RunStatus.SUCCEEDED

    assert con.execute(
        "SELECT txn_id, status, feed_date, member_id, txn_date, partner, miles_redeemed"
        " FROM core.redemption ORDER BY txn_id"
    ).fetchall() == [
        ("RX10091", "COMPLETED", date(2024, 1, 15), "223457", date(2024, 1, 10), "AeroLink", 12000),
        ("RX10092", "COMPLETED", date(2024, 1, 16), "223457", date(2024, 1, 13), "SkyPoints", 5000),
    ]


def test_t069_given_a_feed_run_twice_when_read_then_the_second_run_wrote_nothing() -> None:
    con = connect()
    run_delivery(con, FEED_1, RUN_TS)

    run_delivery(con, FEED_1, RUN_TS)

    assert con.execute(
        "SELECT table_name, rows_inserted, rows_updated, rows_deleted FROM control.run_layer_count"
        " WHERE table_name LIKE '%redemption%' ORDER BY run_id, table_name"
    ).fetchall() == [
        ("core.redemption", 2, 0, 0),
        ("landing.redemption_record", 1, 0, 0),
        ("staging.redemption_candidate", 2, 0, 0),
        ("core.redemption", 0, 0, 0),
        ("landing.redemption_record", 0, 0, 0),
        ("staging.redemption_candidate", 0, 0, 0),
    ]


def test_t070_given_one_txn_id_twice_in_a_file_when_run_then_both_copies_are_quarantined(
    tmp_path: Path,
) -> None:
    con = connect()

    result = run_feed(
        con,
        tmp_path,
        ("1", [redeem("RX1"), redeem("RX2"), redeem("RX1", miles_redeemed=200)]),
        ("2", [redeem("RX2"), redeem("RX3")]),
    )

    assert result.status is RunStatus.SUCCEEDED
    assert read_results(con, "DQ-20") == [
        ("R0001", "DUPLICATE_TXN", "quarantine", "RX1", 0, "RX1"),
        ("R0001", "DUPLICATE_TXN", "quarantine", "RX1", 2, "RX1"),
        ("R0001", "DUPLICATE_TXN", "quarantine", "RX2", 0, "RX2"),
        ("R0001", "DUPLICATE_TXN", "quarantine", "RX2", 1, "RX2"),
    ]
    assert read_txn_ids(con) == ["RX3"]
    assert con.execute("SELECT COUNT(*) FROM dq.quarantine").fetchone() == (4,)


def test_t071_given_an_unknown_status_when_run_then_the_redemption_is_kept_with_a_warning(
    tmp_path: Path,
) -> None:
    con = connect()

    run_feed(con, tmp_path, ("1", [redeem("RX1", status="CANCELLED"), redeem("RX2", status=None)]))

    assert read_results(con, "DQ-14") == [
        ("R0001", "VALUE_NOT_ALLOWED", "warn", "RX1", 0, "CANCELLED")
    ]
    assert read_txn_ids(con) == ["RX1", "RX2"]


def test_t072_given_a_redemption_without_a_member_when_run_then_it_warns_until_they_arrive(
    tmp_path: Path,
) -> None:
    con = connect()
    run_feed(con, tmp_path, ("999999", [redeem("RX1")]))
    assert read_results(con, "DQ-21") == [
        ("R0001", "ORPHAN_REDEMPTION", "warn", "RX1", 0, "999999")
    ]
    assert read_txn_ids(con) == ["RX1"]
    # Every redemption run counts the current orphans again, not only its own.
    run_feed(con, tmp_path, name="r2", feed_date="2024-01-16")
    assert [run_id for run_id, *_ in read_results(con, "DQ-21")] == ["R0001", "R0002"]

    header = "|H|Member_Name|Member_Id|Enrollment_Date|Country"
    members = {"new.txt": ("FLAT", f"{header}\n|D|Zoe|999999|20200101|IND\n")}
    run_delivery(con, write_delivery(tmp_path, "m1", members), RUN_TS, root=tmp_path)
    run_feed(con, tmp_path, name="r3", feed_date="2024-01-17")

    assert [run_id for run_id, *_ in read_results(con, "DQ-21")] == ["R0001", "R0002"]


def test_t072_given_a_source_scoped_member_with_that_id_when_run_then_it_is_still_an_orphan(
    tmp_path: Path,
) -> None:
    con = connect()
    run_delivery(con, MEMBERS_1, RUN_TS)  # AUS, USA and IND each have a member 1

    run_feed(con, tmp_path, ("1", [redeem("RX1")]))

    assert [key for _, _, _, key, *_ in read_results(con, "DQ-21")] == ["RX1"]


def test_t069_given_invalid_and_empty_documents_when_run_then_every_document_reconciles(
    tmp_path: Path,
) -> None:
    con = connect()

    result = run_feed(
        con,
        tmp_path,
        ("", [redeem("RX1")]),  # no member ID: DQ-18
        ("2", []),
        ("3", [redeem("RX3"), redeem("RX4", miles_redeemed="12000")]),
    )

    assert result.status is RunStatus.SUCCEEDED
    assert read_txn_ids(con) == ["RX3"]
    assert con.execute(
        "SELECT rule_id, file_row_number, array_index, record_key FROM dq.quarantine ORDER BY 1"
    ).fetchall() == [("DQ-18", 1, None, None), ("DQ-19", 3, 1, "RX4")]


@pytest.mark.parametrize(
    ("statement", "detail"),
    [
        pytest.param(
            "DELETE FROM core.redemption WHERE txn_id = 'RX10092';",
            "accepted redemptions 2, kept 1",
            id="a-redemption-lost",
        ),
        pytest.param(
            "DELETE FROM staging.redemption_candidate;",
            "data records 1, documents typed 0",
            id="a-document-lost",
        ),
    ],
)
def test_t052_given_a_redemption_step_that_loses_data_when_the_run_ends_then_it_is_rejected(
    statement: str, detail: str, tmp_path: Path
) -> None:
    con = connect()
    sql_dir = break_staging(tmp_path, statement, after="60_redemption.sql")

    result = run_delivery(con, FEED_1, RUN_TS, sql_dir=sql_dir)

    assert result.status is RunStatus.REJECTED
    assert read_results(con, "DQ-22")[0][-1] == detail
    assert read_txn_ids(con) == []


def test_t069_given_a_redemption_run_when_logged_then_it_moves_its_own_feeds_date() -> None:
    con = connect()
    run_delivery(con, MEMBERS_1, RUN_TS)

    run_delivery(con, FEED_1, RUN_TS)

    assert con.execute(
        "SELECT feed, business_date FROM control.feed_state ORDER BY feed"
    ).fetchall() == [("members", date(2022, 9, 13)), ("redemptions", date(2024, 1, 15))]
    assert con.execute("SELECT DISTINCT as_of_date FROM core.member_current").fetchall() == [
        (date(2022, 9, 13),)
    ]


def run_files(
    con: duckdb.DuckDBPyConnection,
    root: Path,
    name: str,
    files: dict[str, tuple[str, dict[str, object]]],
    **delivery: str,
) -> RunResult:
    """Run a redemption delivery whose files each hold one (feed date, redemption) of member 1."""
    texts = {
        path: (
            "REDEMPTIONS",
            json.dumps({"member_id": "1", "feed_date": feed_date, "redemptions": [redemption]}),
        )
        for path, (feed_date, redemption) in files.items()
    }
    control = write_delivery(
        root, name, texts, feed="redemptions", business_date="2024-01-16", **delivery
    )
    return run_delivery(con, control, RUN_TS, root=root)


def test_t098_given_one_txn_id_in_two_files_at_the_same_time_when_run_then_both_are_quarantined(
    tmp_path: Path,
) -> None:
    con = connect()

    run_files(
        con,
        tmp_path,
        "r1",
        {
            "a.jsonl": ("20240116", redeem("RX1", miles_redeemed=100)),
            "b.jsonl": ("20240116", redeem("RX1", miles_redeemed=200)),
        },
    )

    assert [(key, action) for _, _, action, key, *_ in read_results(con, "DQ-20")] == [
        ("RX1", "quarantine"),
        ("RX1", "quarantine"),
    ]
    assert read_txn_ids(con) == []


def test_t098_given_one_txn_id_in_two_files_of_different_feed_dates_when_run_then_the_later_wins(
    tmp_path: Path,
) -> None:
    con = connect()

    run_files(
        con,
        tmp_path,
        "r1",
        {
            "a.jsonl": ("20240116", redeem("RX1", status="COMPLETED")),
            "b.jsonl": ("20240115", redeem("RX1", status="PENDING")),
        },
    )

    assert read_results(con, "DQ-20") == []
    assert con.execute("SELECT status FROM core.redemption").fetchall() == [("COMPLETED",)]


@pytest.mark.parametrize("order", [(0, 1), (1, 0)], ids=["in-order", "reversed"])
def test_t098_given_one_feed_date_sent_twice_when_run_then_the_later_extraction_wins(
    order: tuple[int, int], tmp_path: Path
) -> None:
    con = connect()
    versions = [
        ("z.jsonl", "PENDING", "2024-01-16T06:00:00Z"),
        ("a.jsonl", "COMPLETED", "2024-01-16T18:00:00Z"),
    ]

    for index in order:
        path, status, extracted_at = versions[index]
        files = {path: ("20240116", redeem("RX1", status=status))}
        run_files(con, tmp_path, f"r{index}", files, extracted_at=extracted_at)

    assert con.execute("SELECT status, source_file FROM core.redemption").fetchall() == [
        ("COMPLETED", "a.jsonl")
    ]


def test_t098_given_a_valid_and_an_invalid_copy_when_run_then_neither_is_kept(
    tmp_path: Path,
) -> None:
    con = connect()

    run_feed(con, tmp_path, ("1", [redeem("RX1"), redeem("RX1", miles_redeemed="100")]))

    assert read_txn_ids(con) == []
    assert con.execute(
        "SELECT rule_id, array_index FROM dq.quarantine ORDER BY 1, 2"
    ).fetchall() == [
        ("DQ-19", 1),
        ("DQ-20", 0),
        ("DQ-20", 1),
    ]


@pytest.mark.parametrize("field", ["feed_date", "txn_date"])
def test_t098_given_a_date_after_the_business_date_when_run_then_it_is_quarantined(
    field: str, tmp_path: Path
) -> None:
    con = connect()
    feed_date = "20250115" if field == "feed_date" else "20240116"
    txn_date = "20250115" if field == "txn_date" else "20240110"

    run_files(con, tmp_path, "r1", {"a.jsonl": (feed_date, redeem("RX1", txn_date=txn_date))})

    # Kept, a feed dated 2025 would beat every later correction of 2024.
    assert read_results(con, "DQ-11") == [
        ("R0001", "DATE_AFTER_AS_OF", "quarantine", "RX1", 0, "2025-01-15")
    ]
    assert read_txn_ids(con) == []


def test_t098_given_an_older_version_kept_by_mistake_when_the_run_ends_then_it_is_rejected(
    tmp_path: Path,
) -> None:
    con = connect()
    keep_an_old_version = (
        "UPDATE core.redemption SET feed_date = '2024-01-14' WHERE txn_id = 'RX10092';"
    )
    sql_dir = break_staging(tmp_path, keep_an_old_version, after="60_redemption.sql")

    result = run_delivery(con, FEED_1, RUN_TS, sql_dir=sql_dir)

    assert result.status is RunStatus.REJECTED
    assert read_results(con, "DQ-22")[0][-1] == "accepted redemptions 2, kept 1"


def test_t098_given_a_rejected_redemption_run_when_it_runs_again_then_it_equals_a_clean_run(
    tmp_path: Path,
) -> None:
    con = connect()
    lose_all = break_staging(tmp_path, "DELETE FROM core.redemption;", after="60_redemption.sql")
    assert run_delivery(con, FEED_1, RUN_TS, sql_dir=lose_all).status is RunStatus.REJECTED

    assert run_delivery(con, FEED_1, RUN_TS).status is RunStatus.SUCCEEDED

    assert read_txn_ids(con) == ["RX10091", "RX10092"]
    assert con.execute("SELECT COUNT(*) FROM landing.redemption_record").fetchone() == (1,)


def test_t098_given_an_array_file_and_an_unknown_source_when_run_then_each_is_accounted_for(
    tmp_path: Path,
) -> None:
    con = connect()
    document = {"member_id": "1", "feed_date": "20240115", "redemptions": [redeem("RX1")]}
    other = document | {"redemptions": [redeem("RX2")]}
    files = {
        "array.json": ("REDEMPTIONS", json.dumps([document, other], indent=1)),
        "other.jsonl": ("PARTNER_X", json.dumps(document)),
    }
    control = write_delivery(tmp_path, "r1", files, feed="redemptions", business_date="2024-01-15")

    result = run_delivery(con, control, RUN_TS, root=tmp_path)

    assert result.status is RunStatus.SUCCEEDED
    assert read_txn_ids(con) == ["RX1", "RX2"]
    assert con.execute(
        "SELECT source_file, COUNT(*), COUNT(raw_json) FROM landing.redemption_record"
        " GROUP BY source_file ORDER BY source_file"
    ).fetchall() == [("array.json", 2, 2), ("other.jsonl", 1, 1)]
    assert [code for _, code, *_ in read_results(con, "DQ-01")] == ["SOURCE_UNKNOWN"]
