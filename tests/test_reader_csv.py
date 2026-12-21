"""The CSV reader."""

import pytest

from skypoints.readers.csv_reader import split_csv
from skypoints.readers.records import RawRecord, Row, read_lines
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
        pytest.param('2,"John,SLV', id="an-unclosed-quote"),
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
