"""Typing one raw value: dates, null tokens and IDs (docs/design.md §7)."""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Generic, TypeVar

from skypoints.config import DateFormat
from skypoints.rules import DATE_ZERO_PADDED, INVALID_DATE, NULL_TOKEN, Reason

Value = TypeVar("Value")

NULL_TOKENS = frozenset({"NULL", ""})

# The exact shape of each format. The value must match it in full before any digit is read, so
# nothing is guessed: strptime would read 1052022 as 5 October (DI-25).
DATE_SHAPES = {
    DateFormat.YYYYMMDD: re.compile("(?P<year>[0-9]{4})(?P<month>[0-9]{2})(?P<day>[0-9]{2})"),
    DateFormat.MMDDYYYY: re.compile("(?P<month>[0-9]{2})(?P<day>[0-9]{2})(?P<year>[0-9]{4})"),
    DateFormat.M_D_YYYY: re.compile("(?P<month>[0-9]{1,2})/(?P<day>[0-9]{1,2})/(?P<year>[0-9]{4})"),
    DateFormat.EXCEL_OR_ISO: re.compile("(?P<year>[0-9]{4})-(?P<month>[0-9]{2})-(?P<day>[0-9]{2})"),
}

# Excel's day 0 in the 1900 system, for the serials after its false leap day, 60 (1900-02-29).
# Serials 1 to 60 are rejected by decision: no member date falls in early 1900.
EXCEL_1900_EPOCH = date(1899, 12, 30)
FIRST_1900_SERIAL = 61
EXCEL_1904_EPOCH = date(1904, 1, 1)  # the other system's day 0; it has no false leap day


@dataclass(frozen=True)
class Parsed(Generic[Value]):
    """A raw value, what it was typed as, and the parse rule that applied to it, if any."""

    raw: str
    value: Value | None
    reason: Reason | None = None


def parse_text(raw: str) -> Parsed[str]:
    """Keep a raw value as text, whatever it looks like: a Member ID is never a number."""
    if raw in NULL_TOKENS:
        return Parsed(raw, None, NULL_TOKEN)
    return Parsed(raw, raw)


def parse_date(raw: str, date_format: DateFormat, *, date1904: bool = False) -> Parsed[date]:
    """Parse a raw date strictly by its configured format.

    `date1904` says which date system a workbook's serial numbers count in.
    """
    if raw in NULL_TOKENS:
        return Parsed(raw, None, NULL_TOKEN)
    # DQ-10: a number that lost its leading zero. Only safe where the format starts with the month.
    padded = date_format is DateFormat.MMDDYYYY and re.fullmatch("[0-9]{7}", raw) is not None
    if date_format is DateFormat.EXCEL_OR_ISO and re.fullmatch("[0-9]+", raw):
        value = _serial_date(raw, date1904)
    else:
        value = _match_date(f"0{raw}" if padded else raw, date_format)
    if value is None:
        return Parsed(raw, None, INVALID_DATE)
    return Parsed(raw, value, DATE_ZERO_PADDED if padded else None)


def _match_date(text: str, date_format: DateFormat) -> date | None:
    match = DATE_SHAPES[date_format].fullmatch(text)
    if match is None:
        return None
    try:
        return date(int(match["year"]), int(match["month"]), int(match["day"]))
    except ValueError:  # the right shape, but no such date
        return None


def _serial_date(raw: str, date1904: bool) -> date | None:
    """Convert an Excel serial number, or return None if it isn't one we accept."""
    if len(raw) > 7:  # the last date, 9999-12-31, has 7 digits
        return None
    serial = int(raw)
    if not date1904 and serial < FIRST_1900_SERIAL:
        return None
    try:
        return (EXCEL_1904_EPOCH if date1904 else EXCEL_1900_EPOCH) + timedelta(days=serial)
    except OverflowError:  # after 9999-12-31
        return None
