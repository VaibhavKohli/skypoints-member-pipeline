"""Readers: a file's bytes to physical records, and records to fields. No typing here.

Reading and splitting are separate steps, because landing keeps each record whole and typing
splits what landing holds (docs/design.md §5, §6). A split record that doesn't fit its format gets
a finding (DQ-04, DQ-18).
"""

from collections.abc import Sequence

from skypoints.config import FileFormat
from skypoints.readers.csv_reader import split_csv
from skypoints.readers.flat_reader import split_flat
from skypoints.readers.json_reader import read_json
from skypoints.readers.records import RawFile, RawRecord, Table, read_lines
from skypoints.readers.xlsx_reader import read_xlsx, split_xlsx


def read_file(data: bytes, file_format: FileFormat) -> RawFile:
    """Read a file's physical records. Raises ReadError if it can't be read in its format."""
    match file_format:
        case FileFormat.XLSX:
            return read_xlsx(data)
        case FileFormat.JSON:
            return RawFile(read_json(data))
        case FileFormat.CSV | FileFormat.FLAT:
            return RawFile(read_lines(data))


def split_records(records: Sequence[RawRecord], file_format: FileFormat) -> Table:
    """Split the records of a member file into its header and its data rows."""
    split = {FileFormat.CSV: split_csv, FileFormat.FLAT: split_flat, FileFormat.XLSX: split_xlsx}
    return split[file_format](records)
