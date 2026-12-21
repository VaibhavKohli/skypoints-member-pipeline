"""The SkyPoints flat file: pipe-delimited lines that start with a pipe (brief p.1-2)."""

from collections.abc import Sequence

from skypoints.readers.records import RawRecord, Row, Table, map_fields
from skypoints.rules import RECORD_TYPE_UNKNOWN, Finding


def split_flat(records: Sequence[RawRecord]) -> Table:
    """Split flat-file lines into fields. The H record holds the column names.

    If the file has several H records, their names are joined, so a repeated one shows in the
    header check. The records after it may have another column order.
    """
    header_records = [record for record in records if record.raw_record.startswith("|H|")]
    header = [name.strip() for record in header_records for name in _values(record)]
    rows = [_split_detail(header, record) for record in records if record not in header_records]
    return Table(header or None, rows)


def _split_detail(header: Sequence[str], record: RawRecord) -> Row:
    if not record.raw_record.startswith("|D|"):
        record_type = record.raw_record.removeprefix("|").split("|")[0]
        return Row(record, finding=Finding(RECORD_TYPE_UNKNOWN, raw_value=record_type))
    return map_fields(header, record, _values(record))


def _values(record: RawRecord) -> list[str]:
    """Drop the empty field before the leading pipe, and the record type."""
    return record.raw_record.split("|")[2:]
