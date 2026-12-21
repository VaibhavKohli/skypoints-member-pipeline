"""The redemption JSON reader."""

import json

import pytest

from skypoints.readers.json_reader import parse_document, read_json
from skypoints.readers.records import RawRecord, ReadError
from skypoints.rules import JSON_INVALID, Finding
from support import SOURCES

# The brief's document (p.2), on one line.
BRIEF = (
    '{"member_id": "223457", "feed_date": "20240115", "redemptions": ['
    '{"txn_id": "RX10091", "txn_date": "20240110", "partner": "AeroLink",'
    ' "miles_redeemed": 12000, "status": "COMPLETED"},'
    ' {"txn_id": "RX10092", "txn_date": "20240113", "partner": "SkyPoints",'
    ' "miles_redeemed": 5000, "status": "PENDING"}]}'
)
OTHER = '{"member_id": "223458", "feed_date": "20240115", "redemptions": []}'


def test_t022_given_the_briefs_document_on_one_line_when_read_then_one_document() -> None:
    records = read_json(f"{BRIEF}\n".encode())
    document = parse_document(records[0], SOURCES["REDEMPTIONS"])

    assert records == [RawRecord(1, BRIEF)]
    assert (document.member_id, document.feed_date) == ("223457", "20240115")
    assert [redemption["txn_id"] for redemption in document.redemptions] == ["RX10091", "RX10092"]
    assert document.finding is None


def test_t023_given_a_top_level_array_when_read_then_each_element_is_a_document_as_sent() -> None:
    records = read_json(f"[\n  {BRIEF},\n  {OTHER}\n]\n".encode())

    assert records == [RawRecord(1, BRIEF), RawRecord(2, OTHER)]
    assert read_json(b"[]") == []


@pytest.mark.parametrize(
    "line",
    [
        pytest.param('{"member_id": "223457", ', id="invalid-json"),
        pytest.param("", id="a-blank-line"),
        pytest.param('"223457"', id="not-an-object"),
        pytest.param("[" * 100_000, id="nested-too-deeply"),
        pytest.param(OTHER.replace("[]", "[{},]"), id="a-trailing-comma"),
        pytest.param(OTHER.replace("[]", '[{"partner": "Caf\\ud83d"}]'), id="half-an-emoji"),
        pytest.param('{"member_id": "1", "feed_date": "20240115"}', id="no-redemptions"),
        pytest.param(OTHER.replace("[]", "{}"), id="redemptions-not-an-array"),
        pytest.param(OTHER.replace('"223458"', "223458"), id="a-numeric-member-id"),
        pytest.param(OTHER.replace("223458", ""), id="an-empty-member-id"),
        pytest.param(OTHER.replace("20240115", "20240132"), id="an-impossible-feed-date"),
        pytest.param(OTHER.replace('"20240115"', "20240115"), id="a-numeric-feed-date"),
        pytest.param(OTHER.replace("[]", '[], "member_id": "2"'), id="a-repeated-key"),
        pytest.param(OTHER.replace("[]", "[NaN]"), id="nan-which-json-does-not-allow"),
    ],
)
def test_t023_given_an_unusable_document_when_read_then_only_it_is_invalid(line: str) -> None:
    records = read_json(f"{BRIEF}\n{line}\n{OTHER}\n".encode())

    documents = [parse_document(record, SOURCES["REDEMPTIONS"]) for record in records]

    assert [document.record.raw_record for document in documents] == [BRIEF, line, OTHER]
    assert [document.finding for document in documents] == [None, Finding(JSON_INVALID), None]


def test_t091_given_bytes_that_are_not_utf_8_when_read_then_read_error() -> None:
    with pytest.raises(ReadError, match="not UTF-8 text"):
        read_json(b'{"partner": "Jos\xe9"}')


def test_t023_given_an_array_cut_off_in_transit_when_read_then_no_document_is_lost() -> None:
    records = read_json(f"[{BRIEF},\n{OTHER}".encode())

    findings = [parse_document(record, SOURCES["REDEMPTIONS"]).finding for record in records]

    assert findings == [Finding(JSON_INVALID), None]
    assert json.loads(records[1].raw_record)["member_id"] == "223458"
