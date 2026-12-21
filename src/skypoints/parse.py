"""Typing one raw value: dates, null tokens and IDs (docs/design.md §7)."""

from dataclasses import dataclass
from datetime import date
from typing import Generic, TypeVar

from skypoints.config import DateFormat
from skypoints.rules import INVALID_DATE, Reason

Value = TypeVar("Value")


@dataclass(frozen=True)
class Parsed(Generic[Value]):
    """A typed value, and the parse rule that applied to it, if any."""

    value: Value | None
    reason: Reason | None = None


def parse_date(raw: str, date_format: DateFormat) -> Parsed[date]:
    """Parse a raw date strictly by its configured format."""
    return Parsed(None, INVALID_DATE)  # no format is implemented yet
