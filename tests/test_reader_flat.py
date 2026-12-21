"""The flat-file reader."""

import pytest

from skypoints.readers.flat_reader import split_flat
from skypoints.readers.records import RawRecord, Row, read_lines
from skypoints.rules import RECORD_FIELD_COUNT, RECORD_TYPE_UNKNOWN, Finding

HEADER = (
    "|H|Member_Name|Member_Id|Enrollment_Date|Last_Flight_Date|Tier_Code|Agent_Name|State|Country"
    "|DOB|Is_Active"
)
ELENA = "|D|Elena|223457|20101012|20121013|GLD|Sam|CA|USA|03051985|A"
NORA = "|D|Nora|22345|20101012|20121013|PLT|Sam|ONT|CAN|03051985|A"


def test_t020_given_the_briefs_flat_file_when_read_then_each_record_maps_by_name() -> None:
    table = split_flat(read_lines(f"{HEADER}\n{ELENA}\n{NORA}\n".encode()))

    assert table.header is not None
    assert len(table.header) == 10
    assert table.rows[0] == Row(
        RawRecord(2, ELENA),
        {
            "Member_Name": "Elena",
            "Member_Id": "223457",
            "Enrollment_Date": "20101012",
            "Last_Flight_Date": "20121013",
            "Tier_Code": "GLD",
            "Agent_Name": "Sam",
            "State": "CA",
            "Country": "USA",
            "DOB": "03051985",
            "Is_Active": "A",
        },
    )


@pytest.mark.parametrize(
    ("line", "finding"),
    [
        pytest.param("|T|1", Finding(RECORD_TYPE_UNKNOWN, raw_value="T"), id="a-trailer"),
        pytest.param(f"{ELENA}|extra", Finding(RECORD_FIELD_COUNT), id="11-fields"),
        pytest.param(ELENA[1:], Finding(RECORD_TYPE_UNKNOWN, raw_value="D"), id="no-leading-pipe"),
        pytest.param("", Finding(RECORD_TYPE_UNKNOWN, raw_value=""), id="a-blank-line"),
    ],
)
def test_t021_given_a_record_that_cannot_be_split_when_read_then_only_it_is_quarantined(
    line: str, finding: Finding
) -> None:
    table = split_flat(read_lines(f"{HEADER}\n{line}\n{NORA}\n".encode()))

    assert table.rows[0] == Row(RawRecord(2, line), finding=finding)
    assert table.rows[1].fields["Member_Name"] == "Nora"


def test_t021_given_a_second_header_record_when_read_then_its_names_repeat() -> None:
    # Two files joined into one: the header check then rejects it (SCHEMA_DUPLICATE_COLUMN),
    # because the records after the second header may have another column order.
    table = split_flat(read_lines(f"{HEADER}\n{ELENA}\n{HEADER}\n{NORA}\n".encode()))

    assert table.header is not None
    assert table.header.count("Member_Id") == 2


def test_t021_given_no_header_record_when_read_then_there_is_no_header() -> None:
    assert split_flat(read_lines(f"{ELENA}\n".encode())).header is None
