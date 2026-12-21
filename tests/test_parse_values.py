"""Null tokens and text values."""

from datetime import date

import pytest

from skypoints.config import DateFormat
from skypoints.parse import Parsed, parse_date, parse_text
from skypoints.rules import NULL_TOKEN


@pytest.mark.parametrize("raw", ["NULL", ""])
def test_t008_given_a_null_token_when_typed_then_null_and_the_raw_value_is_kept(raw: str) -> None:
    assert parse_text(raw) == Parsed[str](raw, None, NULL_TOKEN)
    assert parse_date(raw, DateFormat.EXCEL_OR_ISO) == Parsed[date](raw, None, NULL_TOKEN)


@pytest.mark.parametrize("raw", ["00123", "null", " Sam "])
def test_t009_given_any_other_text_when_typed_then_it_is_unchanged(raw: str) -> None:
    # A Member ID keeps its leading zeros (DI-03), and nothing is trimmed or re-cased silently.
    assert parse_text(raw) == Parsed(raw, raw)
