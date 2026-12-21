"""The demo deliveries match their control files. DQ-25 would check this in a run (EXTRA)."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from skypoints.config import ROOT, FileFormat
from skypoints.readers.csv_reader import split_csv
from skypoints.readers.flat_reader import split_flat
from skypoints.readers.json_reader import read_json
from skypoints.readers.records import read_lines
from skypoints.readers.xlsx_reader import read_xlsx, split_xlsx
from support import SOURCES

DEMO = ROOT / "data" / "demo"
DELIVERIES = [
    "members_20220913",
    "members_20220914",
    "redemptions_20240115",
    "redemptions_20240116",
]
LABELS = {"sample, untouched", "transcribed from the brief, p.1-2", "synthetic"}


def count_data_records(data: bytes, file_format: FileFormat) -> int:
    match file_format:
        case FileFormat.CSV:
            return len(split_csv(read_lines(data)).rows)
        case FileFormat.FLAT:
            return len(split_flat(read_lines(data)).rows)
        case FileFormat.XLSX:
            return len(split_xlsx(read_xlsx(data).records).rows)
        case FileFormat.JSON:
            return len(read_json(data))


def test_t024_given_the_demo_folder_when_listed_then_it_holds_the_four_deliveries() -> None:
    assert sorted(path.name for path in DEMO.iterdir() if path.is_dir()) == DELIVERIES


@pytest.mark.parametrize("delivery", DELIVERIES)
def test_t024_given_a_demo_delivery_when_read_then_it_matches_its_control_file(
    delivery: str,
) -> None:
    control = json.loads((DEMO / delivery / "control.json").read_text(encoding="utf-8"))

    for entry in control["files"]:
        data = (ROOT / entry["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], entry["path"]
        assert count_data_records(data, SOURCES[entry["source"]].format) == entry["rows"]
        assert datetime.fromisoformat(entry["extracted_at"]).tzinfo == UTC
        assert entry["label"] in LABELS

    listed = {ROOT / entry["path"] for entry in control["files"]}
    delivered = {path for path in (DEMO / delivery).iterdir() if path.name != "control.json"}
    assert delivered <= listed, "the folder holds a file that its control file doesn't list"
    assert control["business_date"].replace("-", "") == Path(delivery).name.split("_")[1]
