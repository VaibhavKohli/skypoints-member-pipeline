"""The demo sequence, end to end, against outputs written by hand from docs/design.md §15."""

import csv
from pathlib import Path

import duckdb
import pytest

from skypoints.pipeline import run_delivery
from skypoints.runlog import RunStatus
from support import DEMO_DELIVERIES, RUN_TS, connect

GOLDEN = Path(__file__).parent / "golden"
COUNTRY_TABLES = {
    "table_australia",
    "table_canada",
    "table_india",
    "table_philippines",
    "table_united_states",
}
AFTER_DELIVERY_1 = {f"after_d1/{table}.csv" for table in COUNTRY_TABLES}
AT_THE_END = {f"final/{table}.csv" for table in COUNTRY_TABLES} | {
    "final/quarantine.csv",
    "final/redemption.csv",
    "final/v_redemption_member.csv",
    "final/dq_summary.csv",
}
# What a golden file may leave out: which run wrote the row and when, the hash of the raw record
# (T-029 checks it), and the wording of a rule.
NOT_COMPARED = {"run_id", "load_ts", "record_hash", "rule_name"}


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
    """Compare a table with its golden file, which writes a missing value as NULL."""
    with golden.open(encoding="utf-8", newline="") as file:
        columns, *expected = csv.reader(file)
    schema = "dq" if golden.stem in {"quarantine", "dq_summary"} else "core"
    selected = ", ".join(f"COALESCE(CAST({column} AS VARCHAR), 'NULL')" for column in columns)

    table = con.execute(f"SELECT * FROM {schema}.{golden.stem} LIMIT 0")
    all_columns = {column[0] for column in table.description or []}
    table.fetchall()
    actual = con.execute(f"SELECT {selected} FROM {schema}.{golden.stem}").fetchall()

    assert all_columns - set(columns) <= NOT_COMPARED
    assert sorted(actual) == sorted(tuple(row) for row in expected)


@pytest.mark.parametrize("name", sorted(AFTER_DELIVERY_1))
def test_t076_given_delivery_1_when_run_then_each_country_table_equals_its_golden_file(
    name: str, after_delivery_1: duckdb.DuckDBPyConnection
) -> None:
    compare(after_delivery_1, GOLDEN / name)


@pytest.mark.parametrize("name", sorted(AT_THE_END))
def test_t076_given_the_four_deliveries_when_run_then_every_output_equals_its_golden_file(
    name: str, after_the_demo: duckdb.DuckDBPyConnection
) -> None:
    compare(after_the_demo, GOLDEN / name)


def test_t076_given_the_golden_folder_when_listed_then_every_file_in_it_is_compared(
    after_the_demo: duckdb.DuckDBPyConnection,
) -> None:
    tables = after_the_demo.execute("SELECT table_name FROM ref.country").fetchall()
    files = {path.relative_to(GOLDEN).as_posix() for path in GOLDEN.rglob("*.csv")}

    assert files == AFTER_DELIVERY_1 | AT_THE_END
    # A country added to the seeds needs no golden file while the demo has no member there.
    for (table,) in tables:
        if table not in COUNTRY_TABLES:
            rows = after_the_demo.execute(f"SELECT COUNT(*) FROM core.{table}").fetchall()
            assert rows == [(0,)], f"{table} has members but no golden file"


def test_t099_given_the_demo_when_delivery_1_runs_again_then_it_writes_nothing() -> None:
    con = connect()
    for control in (*DEMO_DELIVERIES, DEMO_DELIVERIES[0]):
        run_delivery(con, control, RUN_TS)

    # The fifth run (docs/design.md section 15): Elena stays in India.
    for name in sorted(AT_THE_END - {"final/dq_summary.csv"}):
        compare(con, GOLDEN / name)
    assert con.execute(
        "SELECT status, COUNT(*) FROM control.run_file WHERE run_id = 'R0005' GROUP BY status"
    ).fetchall() == [("SKIPPED_ALREADY_LOADED", 4)]
    assert con.execute(
        "SELECT SUM(rows_inserted + rows_updated + rows_deleted) FROM control.run_layer_count"
        " WHERE run_id = 'R0005'"
    ).fetchone() == (0,)
    assert con.execute(
        "SELECT SUM(result_count) FROM dq.dq_summary WHERE run_id = 'R0005'"
    ).fetchone() == (0,)
