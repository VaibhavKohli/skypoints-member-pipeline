"""Excel workbooks (.xlsx): a zip of XML parts, read with the standard library.

A library such as openpyxl would turn date cells into datetimes and hide what is stored (DI-21).
"""

import json
import re
import zipfile
import zlib
from collections.abc import Iterator, Sequence
from decimal import Decimal, InvalidOperation
from io import BytesIO
from posixpath import normpath
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

from skypoints.readers.records import RawFile, RawRecord, ReadError, Table, map_fields

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
UNREADABLE = (zipfile.BadZipFile, zlib.error, KeyError, IndexError, ValueError)
RELATIONSHIP_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def read_xlsx(data: bytes) -> RawFile:
    """Read the rows of a one-sheet workbook as stored, not as Excel displays them (DI-21).

    A row that holds no value is only formatting, so it isn't a record. Raises ReadError if the
    file isn't such a workbook.
    """
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
            sheet = ElementTree.fromstring(archive.read(_find_sheet(archive, workbook)))
            rows = list(_rows(sheet, _read_shared_strings(archive)))
    except (*UNREADABLE, ElementTree.ParseError) as error:
        raise ReadError(f"not a readable .xlsx workbook: {error}") from error

    properties = workbook.find(f"{MAIN}workbookPr")
    date1904 = properties is not None and properties.get("date1904") in {"1", "true"}
    records = [RawRecord(number, write_raw_form(cells)) for number, cells in rows]
    return RawFile(records, date1904)


def write_raw_form(cells: Sequence[str]) -> str:
    """Write a row in its canonical raw form: its cell texts, as a JSON array on one line."""
    return json.dumps(cells, ensure_ascii=False, separators=(",", ":"))


def split_xlsx(records: Sequence[RawRecord]) -> Table:
    """Split rows in canonical raw form. The first row holds the column names."""
    if not records:
        return Table(None, [])
    header = [name.strip() for name in json.loads(records[0].raw_record)]
    rows = []
    for record in records[1:]:
        cells = json.loads(record.raw_record)
        cells += [""] * (len(header) - len(cells))  # a row ends at its last cell with a value
        rows.append(map_fields(header, record, cells))
    return Table(header, rows)


def _find_sheet(archive: zipfile.ZipFile, workbook: Element) -> str:
    """Return the path of the workbook's only sheet."""
    sheets = workbook.findall(f"{MAIN}sheets/{MAIN}sheet")
    if len(sheets) != 1:  # reading only the first would drop the others silently
        raise ReadError(f"the workbook has {len(sheets)} sheets, not one")
    relationships = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {item.get("Id"): item.get("Target", "") for item in relationships}
    target = targets[sheets[0].get(RELATIONSHIP_ID)]
    return target.lstrip("/") if target.startswith("/") else normpath(f"xl/{target}")


def _read_shared_strings(archive: zipfile.ZipFile) -> list[str]:
    """Read the strings that cells refer to by position. A workbook without text has none."""
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    strings = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
    return [_text(item) for item in strings.findall(f"{MAIN}si")]


def _text(item: Element) -> str:
    """Join the runs of a string item. A phonetic guide (rPh) isn't part of its text."""
    runs = [item, *item.findall(f"{MAIN}r")]
    return "".join(text.text or "" for run in runs for text in run.findall(f"{MAIN}t"))


def _rows(sheet: Element, shared: Sequence[str]) -> Iterator[tuple[int, list[str]]]:
    """Yield each row that holds a value: its number, and its texts up to the last value."""
    number = 0
    for row in sheet.iterfind(f"{MAIN}sheetData/{MAIN}row"):
        number = int(row.get("r", number + 1))
        cells: list[str] = []
        column = -1
        for cell in row.findall(f"{MAIN}c"):
            column = _column_index(cell.get("r"), default=column + 1)
            text = _cell_text(cell, shared)
            if text:
                cells += [""] * (column - len(cells))
                cells.append(text)
        if cells:
            yield number, cells


def _column_index(reference: str | None, default: int) -> int:
    """Return the position of a cell reference's column: 0 for A2, 27 for AB2."""
    if reference is None:
        return default
    index = 0
    for letter in re.sub("[^A-Z]", "", reference):
        index = index * 26 + ord(letter) - ord("A") + 1
    return index - 1


def _cell_text(cell: Element, shared: Sequence[str]) -> str:
    """Return a cell's stored text: a date stays its serial, and an integral number an integer.

    Raises ReadError for an Excel error, or a formula nobody calculated. As text, #N/A would pass
    for a name, and a missing result for a value the source never sent.
    """
    cell_type = cell.get("t", "n")
    if cell_type == "e":
        raise ReadError(f"cell {cell.get('r')} holds an error: {cell.findtext(f'{MAIN}v')}")
    if cell.find(f"{MAIN}f") is not None and cell.find(f"{MAIN}v") is None:
        raise ReadError(f"cell {cell.get('r')} holds a formula with no saved value")
    if cell_type == "inlineStr":
        inline = cell.find(f"{MAIN}is")
        return "" if inline is None else _text(inline)
    value = cell.findtext(f"{MAIN}v") or ""
    if cell_type == "s" and value:
        return shared[int(value)]
    if cell_type == "b" and value:
        return "TRUE" if value == "1" else "FALSE"
    if cell_type == "n":
        return _number_text(value)
    return value


def _number_text(value: str) -> str:
    """Write an integral number as an integer: an ID stored as 1.0 is 1 (DI-24)."""
    try:
        number = Decimal(value)
    except InvalidOperation:
        return value
    if not number.is_finite() or number != number.to_integral_value():
        return value
    return f"{number.to_integral_value():f}"
