"""The partner redemption feed: JSON documents, one per member and feed date (brief p.2)."""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, NoReturn

from skypoints.config import SourceConfig
from skypoints.parse import parse_date, parse_text
from skypoints.readers.records import RawRecord, decode_text, read_lines
from skypoints.rules import JSON_INVALID, Finding

SPACE = re.compile(r"[ \t\n\r]*")


@dataclass(frozen=True)
class Document:
    """One redemption document, or the finding that says why it can't be used."""

    record: RawRecord
    member_id: str = ""
    feed_date: str = ""
    redemptions: Sequence[Any] = ()
    unexpected_keys: Sequence[str] = ()  # not in the source's config; landing keeps them
    finding: Finding | None = None


def read_json(data: bytes) -> list[RawRecord]:
    """Read one document per line, or one per element if the file is a single array (A14)."""
    text = decode_text(data)
    try:
        is_array = isinstance(json.loads(text), list)
    except (ValueError, RecursionError):  # more than one line of JSON, or not JSON at all
        is_array = False
    return _read_elements(text) if is_array else read_lines(data)


def parse_document(record: RawRecord, source: SourceConfig) -> Document:
    """Parse a document and check its structure (DQ-18). Its values stay as received.

    The array is always named `redemptions`: it is the feed's structure, not a column to map.
    """
    invalid = Document(record, finding=Finding(JSON_INVALID))
    try:
        content = json.loads(
            record.raw_record,
            object_pairs_hook=_reject_repeated_keys,
            parse_constant=_reject_constant,
        )
        json.dumps(content, ensure_ascii=False).encode()  # fails on half an emoji ("\\ud83d")
    except (ValueError, RecursionError):  # RecursionError: nested too deeply to read
        return invalid
    if not isinstance(content, dict):
        return invalid

    member_key, date_key = source.column_for("member_id"), source.column_for("feed_date")
    member_id, feed_date = content.get(member_key), content.get(date_key)
    redemptions = content.get("redemptions")
    if not (
        isinstance(member_id, str)
        and parse_text(member_id).value is not None
        and isinstance(feed_date, str)
        and parse_date(feed_date, source.date_format_for("feed_date")).value is not None
        and isinstance(redemptions, list)
    ):
        return invalid
    unexpected = [key for key in content if key not in {member_key, date_key, "redemptions"}]
    return Document(record, member_id, feed_date, redemptions, unexpected)


def _read_elements(array: str) -> list[RawRecord]:
    """Cut a valid array into its elements, keeping each one's text exactly as received."""
    decoder = json.JSONDecoder()
    records: list[RawRecord] = []
    position = _skip_space(array, array.index("[") + 1)
    while array[position] != "]":
        _, end = decoder.raw_decode(array, position)
        records.append(RawRecord(len(records) + 1, array[position:end]))
        position = _skip_space(array, end)
        if array[position] == ",":
            position = _skip_space(array, position + 1)
    return records


def _skip_space(text: str, position: int) -> int:
    match = SPACE.match(text, position)
    return match.end() if match else position


def _reject_repeated_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Refuse {"a": 1, "a": 2}: json.loads would keep the last value and drop the first silently."""
    content = dict(pairs)
    if len(content) != len(pairs):
        raise ValueError("a repeated key")
    return content


def _reject_constant(name: str) -> NoReturn:
    """Refuse NaN and Infinity, which json.loads accepts but JSON doesn't allow."""
    raise ValueError(f"{name} is not JSON")
