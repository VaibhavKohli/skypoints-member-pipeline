"""Strict date parsing, one configured format per field."""

from datetime import date

import pytest

from skypoints.config import DateFormat
from skypoints.parse import Parsed, parse_date
from skypoints.rules import DATE_ZERO_PADDED


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1052022", date(2022, 1, 5)), ("1152022", date(2022, 1, 15))],
)
def test_t004_given_a_7_digit_mmddyyyy_date_when_parsed_then_it_is_padded_not_misread(
    raw: str, expected: date
) -> None:
    # strptime(raw, "%m%d%Y") returns 2022-10-05 and 2022-11-05 (DI-25).
    assert parse_date(raw, DateFormat.MMDDYYYY) == Parsed(expected, DATE_ZERO_PADDED)
