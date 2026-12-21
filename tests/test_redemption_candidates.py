"""Typing: redemption documents to one candidate per redemption."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from skypoints.candidates import load_redemption_candidates
from skypoints.config import ROOT
from skypoints.landing import land_delivery
from support import DEMO_DELIVERIES, RUN_TS, SOURCES, new_database, write_delivery

GOOD = {
    "txn_id": "RX1",
    "txn_date": "20240110",
    "partner": "AeroLink",
    "miles_redeemed": 12000,
    "status": "COMPLETED",
}


def type_delivery(control: Path, root: Path) -> duckdb.DuckDBPyConnection:
    con = new_database()
    run, files = land_delivery(con, control, SOURCES, RUN_TS, root)
    for file in files:
        load_redemption_candidates(con, run, file)
    return con


def type_redemptions(tmp_path: Path, *redemptions: object) -> duckdb.DuckDBPyConnection:
    """Land and type one document with the given redemptions."""
    document = {"member_id": "007", "feed_date": "20240115", "redemptions": redemptions}
    return type_documents(tmp_path, json.dumps(document))


def type_documents(tmp_path: Path, *lines: str) -> duckdb.DuckDBPyConnection:
    text = "".join(f"{line}\n" for line in lines)
    control = write_delivery(tmp_path, "r1", {"r.jsonl": ("REDEMPTIONS", text)}, feed="redemptions")
    return type_delivery(control, tmp_path)


def read_findings(con: duckdb.DuckDBPyConnection) -> list[tuple[Any, ...]]:
    return con.execute(
        "SELECT rule_id, reason_code, action, file_row_number, array_index, record_key, field,"
        " raw_value FROM dq.dq_result ORDER BY file_row_number, array_index, field"
    ).fetchall()


def test_t067_given_the_briefs_document_when_flattened_then_one_candidate_per_redemption() -> None:
    con = type_delivery(DEMO_DELIVERIES[2], ROOT)

    assert con.execute(
        "SELECT member_id, feed_date, array_index, txn_id, txn_date, partner, miles_redeemed,"
        " status, file_row_number FROM staging.redemption_candidate ORDER BY array_index"
    ).fetchall() == [
        ("223457", date(2024, 1, 15), 0, "RX10091", date(2024, 1, 10))
        + ("AeroLink", 12000, "COMPLETED", 1),
        ("223457", date(2024, 1, 15), 1, "RX10092", date(2024, 1, 13))
        + ("SkyPoints", 5000, "PENDING", 1),
    ]
    assert read_findings(con) == []
    assert con.execute(
        "SELECT source_file, raw_json ->> 'member_id' FROM landing.redemption_record"
    ).fetchall() == [("data/demo/redemptions_20240115/redemptions_20240115_brief.jsonl", "223457")]


@pytest.mark.parametrize(
    ("changes", "field", "raw_value"),
    [
        pytest.param({"txn_id": None}, "txn_id", "null", id="no-txn-id"),
        pytest.param({"txn_id": ""}, "txn_id", '""', id="an-empty-txn-id"),
        pytest.param({"txn_id": 10091}, "txn_id", "10091", id="a-numeric-txn-id"),
        pytest.param({"txn_date": "20240132"}, "txn_date", '"20240132"', id="32-january"),
        pytest.param({"txn_date": 20240110}, "txn_date", "20240110", id="a-numeric-date"),
        pytest.param({"miles_redeemed": "12000"}, "miles_redeemed", '"12000"', id="text-miles"),
        pytest.param({"miles_redeemed": 12000.5}, "miles_redeemed", "12000.5", id="half-a-mile"),
        pytest.param({"miles_redeemed": True}, "miles_redeemed", "true", id="true-miles"),
        pytest.param({"miles_redeemed": 2**63}, "miles_redeemed", str(2**63), id="too-many"),
        pytest.param({"partner": {"id": 1}}, "partner", '{"id": 1}', id="a-partner-object"),
    ],
)
def test_t068_given_an_invalid_redemption_when_flattened_then_only_it_is_quarantined(
    changes: dict[str, object], field: str, raw_value: str, tmp_path: Path
) -> None:
    bad = {"txn_id": "RX2"} | changes
    con = type_redemptions(tmp_path, GOOD, GOOD | bad, GOOD | {"txn_id": "RX3"})

    key = bad["txn_id"] if field != "txn_id" else None
    assert read_findings(con) == [
        ("DQ-19", "REDEMPTION_INVALID", "quarantine", 1, 1, key, field, raw_value)
    ]
    assert con.execute(
        "SELECT txn_id, member_id FROM staging.redemption_candidate WHERE array_index <> 1"
        " ORDER BY array_index"
    ).fetchall() == [("RX1", "007"), ("RX3", "007")]


def test_t068_given_a_missing_key_or_no_object_when_flattened_then_it_is_quarantined(
    tmp_path: Path,
) -> None:
    no_miles = {key: value for key, value in GOOD.items() if key != "miles_redeemed"}

    con = type_redemptions(tmp_path, no_miles, "RX2", None)

    assert read_findings(con) == [
        ("DQ-19", "REDEMPTION_INVALID", "quarantine", 1, 0, "RX1", "miles_redeemed", None),
        ("DQ-19", "REDEMPTION_INVALID", "quarantine", 1, 1, None, None, '"RX2"'),
        ("DQ-19", "REDEMPTION_INVALID", "quarantine", 1, 2, None, None, "null"),
    ]


@pytest.mark.parametrize(
    ("changes", "finding"),
    [
        pytest.param({"status": "NULL"}, ("DQ-06", "status", "NULL"), id="a-null-token"),
        pytest.param({"status": None}, ("DQ-06", "status", "null"), id="a-json-null"),
        pytest.param({"status": ...}, ("DQ-02", "status", "status"), id="no-such-key"),
        pytest.param({"channel": "app"}, ("DQ-03", None, "channel"), id="an-unknown-key"),
        pytest.param({"member_id": "9"}, ("DQ-03", None, "member_id"), id="a-second-member-id"),
    ],
)
def test_t098_given_an_optional_key_missing_or_an_unknown_one_when_flattened_then_it_is_counted(
    changes: dict[str, object], finding: tuple[str, str | None, str], tmp_path: Path
) -> None:
    redemption = {k: v for k, v in (GOOD | changes).items() if v is not ...}

    con = type_redemptions(tmp_path, redemption)

    assert [
        (rule_id, field, raw_value)
        for rule_id, _, _, _, _, _, field, raw_value in read_findings(con)
    ] == [finding]
    rows = con.execute("SELECT txn_id, status FROM staging.redemption_candidate").fetchall()
    assert rows == [("RX1", None if "status" in changes else "COMPLETED")]


def test_t098_given_an_unknown_key_in_the_document_when_flattened_then_it_is_counted_once(
    tmp_path: Path,
) -> None:
    document = {"member_id": "1", "feed_date": "20240115", "country": "IND", "redemptions": [GOOD]}

    con = type_documents(tmp_path, json.dumps(document))

    assert read_findings(con) == [
        ("DQ-03", "SCHEMA_UNEXPECTED_COLUMN", "warn", 1, None, None, None, "country")
    ]


def test_t067_given_an_invalid_and_an_empty_document_when_flattened_then_each_is_one_row(
    tmp_path: Path,
) -> None:
    con = type_documents(
        tmp_path, "{oops", '{"member_id": "1", "feed_date": "20240115", "redemptions": []}'
    )

    assert con.execute(
        "SELECT file_row_number, array_index, member_id, txn_id FROM staging.redemption_candidate"
        " ORDER BY file_row_number"
    ).fetchall() == [(1, None, None, None), (2, None, "1", None)]
    assert read_findings(con) == [
        ("DQ-18", "JSON_INVALID", "quarantine", 1, None, None, None, None)
    ]
    assert con.execute(
        "SELECT raw_record, raw_json IS NULL FROM landing.redemption_record ORDER BY 1 DESC LIMIT 1"
    ).fetchall() == [("{oops", True)]
