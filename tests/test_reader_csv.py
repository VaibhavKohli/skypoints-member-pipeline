"""The CSV reader."""

import pytest

from skypoints.readers.csv_reader import split_csv
from skypoints.readers.records import RawRecord, ReadError, Row, read_lines
from skypoints.rules import RECORD_FIELD_COUNT, Finding

# USA.csv's bytes: every line ends in CRLF, the last one included (DI-20).
USA_CSV = (
    b"ID,Name,TierCode,EnrollmentDate,FlightDate\r\n"
    b"1,Sam,PLT,6152022,8202022\r\n"
    b"2,John,SLV,1052022,1152022\r\n"
    b"3,Mike,GLD,12282021,12302021\r\n"
)


def test_t014_given_crlf_line_endings_when_read_then_no_field_keeps_a_carriage_return() -> None:
    table = split_csv(read_lines(USA_CSV))

    assert table.header == ["ID", "Name", "TierCode", "EnrollmentDate", "FlightDate"]
    assert table.rows[2].record.file_row_number == 4
    assert table.rows[2].fields["FlightDate"] == "12302021"


def test_t015_given_a_csv_when_read_then_each_record_keeps_its_raw_text_and_line_number() -> None:
    assert read_lines(USA_CSV) == [
        RawRecord(1, "ID,Name,TierCode,EnrollmentDate,FlightDate"),
        RawRecord(2, "1,Sam,PLT,6152022,8202022"),
        RawRecord(3, "2,John,SLV,1052022,1152022"),
        RawRecord(4, "3,Mike,GLD,12282021,12302021"),
    ]


def test_t086_given_quoted_fields_when_split_then_the_quotes_and_commas_are_read_as_csv() -> None:
    table = split_csv(read_lines(b'ID,Name\n1,"Lee, ""Sam"""\n'))

    assert table.rows[0].fields == {"ID": "1", "Name": 'Lee, "Sam"'}


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("2,John", id="a-field-missing"),
        pytest.param("2,John,SLV,extra", id="a-field-too-many"),
        pytest.param("", id="a-blank-line"),
    ],
)
def test_t086_given_a_line_that_does_not_fit_the_header_when_split_then_only_it_is_quarantined(
    line: str,
) -> None:
    table = split_csv(read_lines(f"ID,Name,TierCode\n1,Sam,PLT\n{line}\n3,Mike,GLD\n".encode()))

    assert table.rows == [
        Row(RawRecord(2, "1,Sam,PLT"), {"ID": "1", "Name": "Sam", "TierCode": "PLT"}),
        Row(RawRecord(3, line), finding=Finding(RECORD_FIELD_COUNT)),
        Row(RawRecord(4, "3,Mike,GLD"), {"ID": "3", "Name": "Mike", "TierCode": "GLD"}),
    ]


@pytest.mark.parametrize(
    "broken_lines",
    [
        pytest.param(['2,"John', 'Jr, MD",SLV'], id="a-quoted-line-break"),
        pytest.param(['2,"John', "4,Sam,PLT", 'Jr",SLV'], id="a-whole-record-inside-the-quotes"),
        pytest.param(['2,"John"Jr,SLV'], id="text-after-a-closing-quote"),
    ],
)
def test_t089_given_lines_inside_an_open_quote_when_split_then_none_becomes_a_member(
    broken_lines: list[str],
) -> None:
    lines = ["ID,Name,TierCode", "1,Sam,PLT", *broken_lines, "3,Mike,GLD"]

    rows = split_csv(read_lines("\n".join(lines).encode())).rows

    assert [row.record.raw_record for row in rows] == lines[1:]
    assert [row.fields.get("ID") for row in rows] == ["1", *[None] * len(broken_lines), "3"]
    assert all(row.finding == Finding(RECORD_FIELD_COUNT) for row in rows[1:-1])


def test_t089_given_a_quote_that_never_closes_when_split_then_the_rest_is_quarantined() -> None:
    rows = split_csv(read_lines(b'ID,Name\n1,Sam\n2,"John\n3,Mike\n')).rows

    assert [row.finding for row in rows] == [None, *[Finding(RECORD_FIELD_COUNT)] * 2]


def test_t011_given_an_empty_csv_when_split_then_there_is_no_header() -> None:
    assert split_csv(read_lines(b"")).header is None


def test_t014_given_a_byte_order_mark_and_padded_names_when_read_then_the_names_are_clean() -> None:
    assert split_csv(read_lines(b"\xef\xbb\xbfID, Name \r\n")).header == ["ID", "Name"]


def test_t091_given_bytes_that_are_not_utf_8_when_read_then_read_error() -> None:
    with pytest.raises(ReadError, match="not UTF-8 text"):
        read_lines(b"ID,Name\n1,Jos\xe9\n")
