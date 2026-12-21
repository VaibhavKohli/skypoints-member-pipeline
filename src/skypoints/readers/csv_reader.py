"""CSV files: a header line, then one record per line."""

import csv
from collections.abc import Sequence

from skypoints.readers.records import RawRecord, Table, map_fields


def split_csv(records: Sequence[RawRecord]) -> Table:
    """Split CSV lines into fields. The first line holds the column names.

    A record is one line, on both engines, so a quoted line break isn't supported: its lines don't
    fit the header, and are quarantined (docs/design.md §7).
    """
    if not records:
        return Table(None, [])
    header = [name.strip() for name in _split_line(records[0].raw_record)]
    return Table(
        header,
        [map_fields(header, record, _split_line(record.raw_record)) for record in records[1:]],
    )


def _split_line(line: str) -> list[str]:
    try:
        return next(csv.reader([line], strict=True), [])
    except csv.Error:  # for example an unclosed quote: no fields, so the record can't be mapped
        return []
