"""Control files: what a delivery holds."""

import json
from datetime import date, datetime
from pathlib import Path

import pytest

from skypoints.control import DeliveredFile, Delivery, DeliveryError, Feed, read_control

ENTRY: dict[str, object] = {
    "path": "data/USA.csv",
    "source": "USA",
    "extracted_at": "2022-09-13T23:30:00+05:30",
    "rows": 3,
}


def write_control(folder: Path, **changes: object) -> Path:
    """Write a control file for one USA file, with some of its keys changed."""
    content = {
        "delivery_id": "members-20220913",
        "feed": "members",
        "business_date": "2022-09-13",
        "files": [ENTRY],
    } | changes
    path = folder / "control.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


def test_t083_given_a_control_file_when_read_then_extraction_times_are_in_utc(
    tmp_path: Path,
) -> None:
    assert read_control(write_control(tmp_path)) == Delivery(
        delivery_id="members-20220913",
        feed=Feed.MEMBERS,
        business_date=date(2022, 9, 13),
        files=(DeliveredFile("data/USA.csv", "USA", datetime(2022, 9, 13, 18, 0), rows=3),),
    )


@pytest.mark.parametrize("extracted_at", ["2022-09-13T18:00:00", "2022-09-13", "13/09/2022"])
def test_t083_given_a_time_with_no_offset_when_read_then_an_error_names_the_file(
    extracted_at: str, tmp_path: Path
) -> None:
    entry = ENTRY | {"extracted_at": extracted_at}

    with pytest.raises(DeliveryError, match=r"^data/USA\.csv: unusable extracted_at"):
        read_control(write_control(tmp_path, files=[entry]))


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        pytest.param({"feed": "partners"}, "unusable control file", id="unknown-feed"),
        pytest.param({"business_date": "13/09/2022"}, "unusable control file", id="bad-date"),
        pytest.param({"files": [{"source": "USA"}]}, "unusable control file", id="no-path"),
        pytest.param({"files": [ENTRY] * 2}, "lists data/USA.csv more than once", id="twice"),
    ],
)
def test_t083_given_an_unusable_control_file_when_read_then_an_error_names_it(
    changes: dict[str, object], problem: str, tmp_path: Path
) -> None:
    path = write_control(tmp_path, **changes)

    with pytest.raises(DeliveryError) as error:
        read_control(path)

    assert str(error.value).startswith(f"{path}: {problem}")


@pytest.mark.parametrize("text", [None, "{", "[]"], ids=["missing", "not-json", "not-an-object"])
def test_t083_given_no_readable_control_file_when_read_then_an_error_names_it(
    text: str | None, tmp_path: Path
) -> None:
    path = tmp_path / "control.json"
    if text is not None:
        path.write_text(text, encoding="utf-8")

    with pytest.raises(DeliveryError, match=r"control\.json: unusable control file"):
        read_control(path)


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"delivery_id": None}, id="no-delivery-id"),
        pytest.param({"files": [ENTRY | {"source": None}]}, id="no-source"),
        pytest.param({"files": [ENTRY | {"rows": "3"}]}, id="rows-as-text"),
        pytest.param({"files": [ENTRY | {"rows": 3.7}]}, id="part-of-a-row"),
        pytest.param({"files": [ENTRY | {"rows": -1}]}, id="negative-rows"),
        pytest.param({"files": [ENTRY | {"rows": True}]}, id="true-is-not-1-row"),
        pytest.param({"files": [ENTRY | {"path": "./data/USA.csv"}]}, id="another-spelling"),
        pytest.param({"files": [ENTRY | {"path": "data\\USA.csv"}]}, id="a-backslash"),
        pytest.param({"files": [ENTRY | {"path": "../USA.csv"}]}, id="outside-the-inbox"),
        pytest.param({"files": [ENTRY | {"path": "/data/USA.csv"}]}, id="an-absolute-path"),
        pytest.param({"files": [ENTRY | {"path": "C:/data/USA.csv"}]}, id="a-drive"),
    ],
)
def test_t093_given_a_value_of_the_wrong_kind_when_read_then_it_is_refused_not_converted(
    changes: dict[str, object], tmp_path: Path
) -> None:
    path = write_control(tmp_path, **changes)

    with pytest.raises(DeliveryError, match=r"control\.json: unusable control file"):
        read_control(path)


def test_t093_given_a_plain_path_with_dots_in_its_name_when_read_then_it_is_accepted(
    tmp_path: Path,
) -> None:
    path = write_control(tmp_path, files=[ENTRY | {"path": "data/USA..v2.csv"}])

    assert read_control(path).files[0].path == "data/USA..v2.csv"
