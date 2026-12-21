"""Strict date parsing, one configured format per field."""

from datetime import date

import pytest

from skypoints.config import DateFormat
from skypoints.parse import Parsed, parse_date
from skypoints.rules import DATE_ZERO_PADDED, INVALID_DATE
from support import read_cases


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1052022", date(2022, 1, 5)), ("1152022", date(2022, 1, 15))],
)
def test_t004_given_a_7_digit_mmddyyyy_date_when_parsed_then_it_is_padded_not_misread(
    raw: str, expected: date
) -> None:
    # strptime(raw, "%m%d%Y") returns 2022-10-05 and 2022-11-05 (DI-25).
    assert parse_date(raw, DateFormat.MMDDYYYY) == Parsed(expected, DATE_ZERO_PADDED)


@pytest.mark.parametrize(
    "case", read_cases("date_parse.csv"), ids=lambda case: f"{case['format']}-{case['raw']}"
)
def test_t005_given_a_date_case_when_parsed_then_the_date_and_the_outcome_match(
    case: dict[str, str],
) -> None:
    parsed = parse_date(case["raw"], DateFormat(case["format"]))

    assert (
        parsed.value.isoformat() if parsed.value else "",
        parsed.reason.code if parsed.reason else "OK",
    ) == (case["parsed"], case["outcome"])


def test_t006_given_a_7_digit_yyyymmdd_date_when_parsed_then_it_is_invalid_never_padded() -> None:
    # Padded, 2010112 would become 02010112, a date in the year 201 (DQ-10).
    assert parse_date("2010112", DateFormat.YYYYMMDD) == Parsed(None, INVALID_DATE)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param("44692", Parsed(date(2022, 5, 11)), id="serial"),
        pytest.param("61", Parsed(date(1900, 3, 1)), id="first-serial-accepted"),
        pytest.param("2958465", Parsed(date(9999, 12, 31)), id="last-serial"),
        pytest.param("2958466", Parsed(None, INVALID_DATE), id="serial-after-the-last-date"),
        pytest.param("9" * 5000, Parsed(None, INVALID_DATE), id="serial-too-long-for-int"),
        pytest.param("60", Parsed(None, INVALID_DATE), id="excels-false-leap-day"),
        pytest.param("1", Parsed(None, INVALID_DATE), id="early-1900"),
        pytest.param("44692.5", Parsed(None, INVALID_DATE), id="a-time-of-day"),
        pytest.param("2021-13-13", Parsed(None, INVALID_DATE), id="text"),
    ],
)
def test_t007_given_an_excel_or_iso_column_when_parsed_then_only_a_whole_modern_serial_is_a_date(
    raw: str, expected: Parsed[date]
) -> None:
    assert parse_date(raw, DateFormat.EXCEL_OR_ISO) == expected
