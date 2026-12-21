"""CSV files: a header line, then one record per line."""

import csv
from collections.abc import Sequence

from skypoints.readers.records import RawRecord, Row, Table, map_fields
from skypoints.rules import RECORD_FIELD_COUNT, Finding


def split_csv(records: Sequence[RawRecord]) -> Table:
    """Split CSV lines into fields. The first line holds the column names.

    A record is one line, on both engines. If a quoted field runs on over more lines, every one of
    them is quarantined (DQ-04): read on its own, a line inside the quotes could pass for a member.
    """
    header: list[str] | None = None
    rows: list[Row] = []
    reader = csv.reader((record.raw_record for record in records), strict=True)
    while (start := reader.line_num) < len(records):
        try:
            values = next(reader)
        except csv.Error:  # for example a quote that never closes
            values = []
        lines = records[start : reader.line_num]
        if header is None:
            header = [name.strip() for name in values]
        elif len(lines) == 1:
            rows.append(map_fields(header, lines[0], values))
        else:
            rows.extend(Row(line, finding=Finding(RECORD_FIELD_COUNT)) for line in lines)
    return Table(header, rows)
