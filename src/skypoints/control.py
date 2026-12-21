"""Control files: the files, business date and extraction times of a delivery (docs/design.md §4).

The checks against a file's SHA-256 and row count (DQ-25) are designed, not built.
"""

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any


class DeliveryError(Exception):
    """A delivery that can't run. It is raised before anything lands."""


class Feed(StrEnum):
    MEMBERS = "members"
    REDEMPTIONS = "redemptions"


@dataclass(frozen=True)
class DeliveredFile:
    """One file's entry in the control file."""

    path: str  # relative to the inbox root, and the source_file audit value everywhere
    source_id: str
    extracted_at: datetime  # UTC, without tzinfo, as the database stores it
    rows: int


@dataclass(frozen=True)
class Delivery:
    delivery_id: str
    feed: Feed
    business_date: date
    files: tuple[DeliveredFile, ...]


def read_control(path: Path) -> Delivery:
    """Read a control file. Raises DeliveryError if it can't be used as written."""
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
        delivery = Delivery(
            delivery_id=_read_text(content, "delivery_id"),
            feed=Feed(content["feed"]),
            business_date=date.fromisoformat(content["business_date"]),
            files=tuple(_read_entry(entry) for entry in content["files"]),
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise DeliveryError(f"{path}: unusable control file: {error!r}") from error

    paths = [file.path for file in delivery.files]
    for file_path in paths:
        if paths.count(file_path) > 1:  # its records would be staged twice
            raise DeliveryError(f"{path}: lists {file_path} more than once")
    return delivery


def to_utc(moment: datetime) -> datetime:
    """Convert a time to UTC and drop its zone. Raises ValueError if it has none to convert from."""
    if moment.utcoffset() is None:
        raise ValueError(f"{moment.isoformat()} has no UTC offset")
    return moment.astimezone(UTC).replace(tzinfo=None)


def _read_entry(entry: dict[str, Any]) -> DeliveredFile:
    path = _read_text(entry, "path")
    plain = PurePosixPath("/", path)
    if "\\" in path or ":" in path or ".." in plain.parts or plain.as_posix() != f"/{path}":
        # Two spellings of one path would count as two files, and load the same records twice.
        raise ValueError(f"path {path!r} is not a plain path relative to the inbox root")
    rows = entry["rows"]
    if type(rows) is not int or rows < 0:  # not isinstance: true is an int in Python
        raise ValueError(f"rows {rows!r} is not a row count")
    try:
        extracted_at = to_utc(datetime.fromisoformat(entry["extracted_at"]))
    except ValueError as error:  # a guessed zone could pick the wrong latest record (ADR-0001)
        raise DeliveryError(f"{path}: unusable extracted_at: {error}") from error
    return DeliveredFile(path, _read_text(entry, "source"), extracted_at, rows)


def _read_text(entry: dict[str, Any], key: str) -> str:
    """Read a value that must be text. Nothing is converted silently."""
    value = entry[key]
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} {value!r} is not text")
    return value
