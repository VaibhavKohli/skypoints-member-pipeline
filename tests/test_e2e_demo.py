"""The demo sequence, end to end, against outputs written by hand from docs/design.md §15."""

import csv
from pathlib import Path

import duckdb
import pytest

from skypoints.pipeline import run_delivery
from skypoints.runlog import RunStatus
from support import DEMO_DELIVERIES, RUN_TS, connect

GOLDEN = Path(__file__).parent / "golden"
TABLES = {
    "quarantine": "dq.quarantine",
    "dq_summary": "dq.dq_summary",
}


@pytest.fixture(scope="module")
def after_delivery_1() -> duckdb.DuckDBPyConnection:
    con = connect()
    assert run_delivery(con, DEMO_DELIVERIES[0], RUN_TS).status is RunStatus.SUCCEEDED
    return con


@pytest.fixture(scope="module")
def after_the_demo() -> duckdb.DuckDBPyConnection:
    con = connect()
    for control in DEMO_DELIVERIES:
        assert run_delivery(con, control, RUN_TS).status is RunStatus.SUCCEEDED
    return con


def compare(con: duckdb.DuckDBPyConnection, golden: Path) -> None:
    """Compare a table's business columns, which are the golden file's columns, with that file."""
    with golden.open(encoding="utf-8", newline="") as file:
        columns, *expected = csv.reader(file)
    table = TABLES.get(golden.stem, f"core.{golden.stem}")
    selected = ", ".join(f"COALESCE(CAST({column} AS VARCHAR), '')" for column in columns)

    actual = con.execute(f"SELECT {selected} FROM {table}").fetchall()

    assert sorted(actual) == sorted(tuple(row) for row in expected)


@pytest.mark.parametrize("golden", sorted((GOLDEN / "after_d1").iterdir()), ids=lambda p: p.stem)
def test_t076_given_delivery_1_when_run_then_each_country_table_equals_its_golden_file(
    golden: Path, after_delivery_1: duckdb.DuckDBPyConnection
) -> None:
    compare(after_delivery_1, golden)


@pytest.mark.parametrize("golden", sorted((GOLDEN / "final").iterdir()), ids=lambda p: p.stem)
def test_t076_given_the_four_deliveries_when_run_then_every_output_equals_its_golden_file(
    golden: Path, after_the_demo: duckdb.DuckDBPyConnection
) -> None:
    compare(after_the_demo, golden)


@pytest.mark.parametrize("folder", ["after_d1", "final"])
def test_t076_given_the_golden_files_when_listed_then_they_cover_every_country(
    folder: str, after_the_demo: duckdb.DuckDBPyConnection
) -> None:
    tables = after_the_demo.execute("SELECT table_name FROM ref.country").fetchall()

    covered = {path.stem for path in (GOLDEN / folder).glob("table_*.csv")}
    assert covered == {table for (table,) in tables}
