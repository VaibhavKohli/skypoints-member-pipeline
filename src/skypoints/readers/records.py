"""What every reader returns."""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from skypoints.rules import RECORD_FIELD_COUNT, Finding


class ReadError(Exception):
    """A file that can't be read as its configured format."""


@dataclass(frozen=True)
class RawRecord:
    """One physical record as received, without its line terminator."""

    file_row_number: int  # the line, sheet row or array position in the file, counted from 1
    raw_record: str

    @property
    def record_hash(self) -> str:
        """The SHA-256 of the raw record in UTF-8: the record_hash audit column."""
        return hashlib.sha256(self.raw_record.encode()).hexdigest()


@dataclass(frozen=True)
class RawFile:
    """A file's physical records, and the date system of its serial dates (xlsx only)."""

    records: Sequence[RawRecord]
    date1904: bool = False


@dataclass(frozen=True)
class Row:
    """A data record split into its fields, by column name, or the finding that says why not."""

    record: RawRecord
    fields: Mapping[str, str] = field(default_factory=dict)
    finding: Finding | None = None


@dataclass(frozen=True)
class Table:
    """The records of one file, split: the column names, and one row per data record."""

    header: Sequence[str] | None  # None if the file has no header
    rows: Sequence[Row]


def decode_text(data: bytes) -> str:
    """Decode a text file, dropping a byte-order mark. Raises ReadError if it isn't UTF-8."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:  # another encoding: a guess could change names silently
        raise ReadError(f"not UTF-8 text: {error}") from error


def read_lines(data: bytes) -> list[RawRecord]:
    """Split a text file into its lines, blank ones included, so that nothing goes missing."""
    lines = decode_text(data).split("\n")  # not splitlines(), which splits on more
    if lines[-1] == "":
        lines.pop()  # what follows the last line's terminator isn't a line
    return [
        RawRecord(number, line.removesuffix("\r"))  # CRLF line endings (DI-20)
        for number, line in enumerate(lines, start=1)
    ]


def map_fields(header: Sequence[str], record: RawRecord, values: Sequence[str]) -> Row:
    """Map a data record's values to the column names.

    A record with too few or too many values can't be mapped, because there is no telling which
    value is missing or extra (DQ-04).
    """
    if len(values) != len(header):
        return Row(record, finding=Finding(RECORD_FIELD_COUNT))
    return Row(record, dict(zip(header, values, strict=True)))
