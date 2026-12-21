"""The xlsx reader, on workbooks built here from their XML parts."""

import io
import json
import zipfile
from datetime import date
from xml.sax.saxutils import escape

import pytest

from skypoints.config import DateFormat
from skypoints.parse import parse_date
from skypoints.readers.records import RawRecord, ReadError, Row
from skypoints.readers.xlsx_reader import read_xlsx, split_xlsx, write_raw_form
from skypoints.rules import RECORD_FIELD_COUNT, Finding

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
SHARED = ["Unique ID", "Date of Enrollment", "2021-13-13", 'Lee, "Sam"\nJr']
HEADER = '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'


def build_xlsx(rows: str, workbook: str = "<workbookPr/>", sheets: int = 1) -> bytes:
    """Build the parts of a workbook that the reader needs."""
    sheet_list = "".join(
        f'<sheet name="Sheet{n}" sheetId="{n}" r:id="rId{n}"/>' for n in range(1, sheets + 1)
    )
    relationships = "".join(
        f'<Relationship Id="rId{n}" Type="{RELS}/worksheet" Target="worksheets/sheet{n}.xml"/>'
        for n in range(1, sheets + 1)
    )
    strings = "".join(f'<si><t xml:space="preserve">{escape(text)}</t></si>' for text in SHARED)
    parts = {
        "xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="{RELS}">{workbook}'
        f"<sheets>{sheet_list}</sheets></workbook>",
        "xl/_rels/workbook.xml.rels": "<Relationships xmlns="
        f'"http://schemas.openxmlformats.org/package/2006/relationships">{relationships}'
        "</Relationships>",
        "xl/sharedStrings.xml": f'<sst xmlns="{MAIN}">{strings}</sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{MAIN}"><sheetData>{rows}</sheetData>'
        "</worksheet>",
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def cells(raw_record: str) -> list[str]:
    return [str(cell) for cell in json.loads(raw_record)]


def test_t016_given_serials_and_text_dates_when_read_then_each_row_is_its_raw_cell_texts() -> None:
    workbook = build_xlsx(
        HEADER + '<row r="2"><c r="A2"><v>1</v></c><c r="B2" s="1"><v>44692</v></c></row>'
        '<row r="3"><c r="A3"><v>2</v></c><c r="B3" t="s"><v>2</v></c></row>'
    )

    records = read_xlsx(workbook).records

    assert [(record.file_row_number, cells(record.raw_record)) for record in records] == [
        (1, ["Unique ID", "Date of Enrollment"]),
        (2, ["1", "44692"]),
        (3, ["2", "2021-13-13"]),
    ]


@pytest.mark.parametrize(
    ("stored", "text"),
    [("1", "1"), ("2.0", "2"), ("3E0", "3"), ("123456789012345000", "123456789012345000")],
)
def test_t017_given_an_integral_numeric_id_when_read_then_it_is_integer_text(
    stored: str, text: str
) -> None:
    records = read_xlsx(build_xlsx(f'<row r="1"><c r="A1"><v>{stored}</v></c></row>')).records

    assert cells(records[0].raw_record) == [text]


@pytest.mark.parametrize("flag", ["1", "true"])
def test_t018_given_the_1904_date_system_when_read_then_serials_count_from_1904(flag: str) -> None:
    workbook = build_xlsx(HEADER, workbook=f'<workbookPr date1904="{flag}"/>')

    date1904 = read_xlsx(workbook).date1904

    assert date1904
    parsed = parse_date("43230", DateFormat.EXCEL_OR_ISO, date1904=date1904)
    assert parsed.value == date(2022, 5, 11)
    assert not read_xlsx(build_xlsx(HEADER)).date1904


def test_t019_given_a_comma_a_quote_and_a_line_break_when_written_then_the_row_is_one_line() -> (
    None
):
    workbook = build_xlsx(
        '<row r="2"><c r="A2"><v>1</v></c><c r="B2" t="s"><v>3</v></c><c r="C2" t="s"><v>2</v></c>'
        "</row>"
    )

    assert read_xlsx(workbook).records == [RawRecord(2, r'["1","Lee, \"Sam\"\nJr","2021-13-13"]')]
    assert write_raw_form(["1", 'Lee, "Sam"\nJr', "é"]) == r'["1","Lee, \"Sam\"\nJr","é"]'


def test_t087_given_blank_cells_when_split_then_they_are_empty_values_in_their_own_columns() -> (
    None
):
    header = "".join(
        f'<c r="{column}1" t="inlineStr"><is><t>{name}</t></is></c>'
        for column, name in zip("ABC", ["ID", "Name", "Tier"], strict=True)
    )
    workbook = build_xlsx(
        f'<row r="1">{header}</row>'
        '<row r="2"><c r="A2"><v>1</v></c><c r="C2" t="s"><v>2</v></c><c r="D2" s="1"/></row>'
        '<row r="3"><c r="A3" s="1"/></row>'
        '<row r="4"><c r="A4"><v>2</v></c></row>'
        '<row r="5"><c r="A5"><v>3</v></c><c r="D5"><v>9</v></c></row>'
    )

    table = split_xlsx(read_xlsx(workbook).records)

    assert table.header == ["ID", "Name", "Tier"]
    assert table.rows == [
        Row(
            RawRecord(2, '["1","","2021-13-13"]'),
            {"ID": "1", "Name": "", "Tier": "2021-13-13"},
        ),
        Row(RawRecord(4, '["2"]'), {"ID": "2", "Name": "", "Tier": ""}),
        Row(RawRecord(5, '["3","","","9"]'), finding=Finding(RECORD_FIELD_COUNT)),
    ]


def test_t090_given_cells_without_references_when_read_then_a_blank_one_keeps_its_place() -> None:
    workbook = build_xlsx("<row><c><v>1</v></c><c/><c><v>44692</v></c></row>")

    assert read_xlsx(workbook).records == [RawRecord(1, '["1","","44692"]')]


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        pytest.param(b"ID,Name", "not a readable .xlsx workbook", id="not-a-zip"),
        pytest.param(build_xlsx(HEADER, sheets=2), "the workbook has 2 sheets", id="two-sheets"),
        pytest.param(
            build_xlsx('<row r="1"><c r="A1" t="s"><v>99</v></c></row>'),
            "not a readable .xlsx workbook",
            id="a-string-that-does-not-exist",
        ),
        pytest.param(
            build_xlsx('<row r="1"><c r="A1" t="e"><v>#N/A</v></c></row>'),
            "cell A1 holds an error",
            id="an-error-cell",
        ),
        pytest.param(
            build_xlsx('<row r="1"><c r="A1"><f>B1+30</f></c></row>'),
            "cell A1 holds a formula with no saved value",
            id="a-formula-never-calculated",
        ),
    ],
)
def test_t087_given_a_file_that_is_not_a_one_sheet_workbook_when_read_then_read_error(
    data: bytes, problem: str
) -> None:
    with pytest.raises(ReadError, match=problem):
        read_xlsx(data)
