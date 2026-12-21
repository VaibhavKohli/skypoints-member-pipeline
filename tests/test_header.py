"""Header checks: each file's header against its source config."""

import pytest

from skypoints.header import check_header
from skypoints.rules import (
    SCHEMA_DUPLICATE_COLUMN,
    SCHEMA_MISSING_MANDATORY_COLUMN,
    SCHEMA_MISSING_OPTIONAL_COLUMN,
    SCHEMA_NO_HEADER,
    SCHEMA_UNEXPECTED_COLUMN,
    SOURCE_UNKNOWN,
    Action,
    Finding,
)
from support import SOURCES

USA_HEADER = ["ID", "Name", "TierCode", "EnrollmentDate", "FlightDate"]
IND_HEADER = list(SOURCES["IND"].columns)
# Brief p.2: no Post_Code (DI-01).
FLAT_HEADER = [name for name in SOURCES["FLAT"].columns if name != "Post_Code"]


def test_t010_given_a_usa_header_without_id_when_checked_then_the_file_is_rejected() -> None:
    findings = check_header(SOURCES["USA"], ["Name", "TierCode", "EnrollmentDate", "FlightDate"])

    assert findings == [Finding(SCHEMA_MISSING_MANDATORY_COLUMN, "member_id", "ID")]
    assert findings[0].reason.action is Action.REJECT


@pytest.mark.parametrize(
    ("source_id", "header", "expected"),
    [
        pytest.param(
            "USA", ["ID", *USA_HEADER], Finding(SCHEMA_DUPLICATE_COLUMN, None, "ID"), id="id-twice"
        ),
        pytest.param("USA", None, Finding(SCHEMA_NO_HEADER), id="empty-file"),
        pytest.param("UK", USA_HEADER, Finding(SOURCE_UNKNOWN), id="source-not-in-the-config"),
    ],
)
def test_t011_given_an_unusable_header_or_source_when_checked_then_the_file_is_rejected(
    source_id: str, header: list[str] | None, expected: Finding
) -> None:
    findings = check_header(SOURCES.get(source_id), header)

    assert findings == [expected]
    assert expected.reason.action is Action.REJECT


def test_t012_given_the_briefs_header_without_post_code_when_checked_then_one_warning() -> None:
    findings = check_header(SOURCES["FLAT"], FLAT_HEADER)

    assert findings == [Finding(SCHEMA_MISSING_OPTIONAL_COLUMN, "post_code", "Post_Code")]
    assert findings[0].reason.action is Action.WARN


def test_t013_given_an_extra_column_when_checked_then_one_warning() -> None:
    assert check_header(SOURCES["IND"], [*IND_HEADER, "Email"]) == [
        Finding(SCHEMA_UNEXPECTED_COLUMN, None, "Email")
    ]


def test_t013_given_the_columns_in_another_order_when_checked_then_no_warning() -> None:
    assert check_header(SOURCES["IND"], IND_HEADER[::-1]) == []
