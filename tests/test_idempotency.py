"""Re-runs change nothing, and the load order doesn't matter."""

import contextlib
from datetime import date
from pathlib import Path

import duckdb
import pytest

from skypoints.pipeline import run_delivery
from skypoints.runlog import RunStatus
from support import DEMO_DELIVERIES, LOSE_A_MEMBER, RUN_TS, break_staging, connect

DELIVERY_1, DELIVERY_2 = DEMO_DELIVERIES[:2]
Tables = dict[str, list[tuple[object, ...]]]


def read_tables(con: duckdb.DuckDBPyConnection, *, business_columns_only: bool = False) -> Tables:
    """Read every data table. The run that wrote a row, and when, aren't business columns."""
    audit = "EXCLUDE (run_id, load_ts)" if business_columns_only else ""
    names = con.execute(
        "SELECT table_schema || '.' || table_name FROM information_schema.tables"
        " WHERE table_type = 'BASE TABLE'"
        " AND (table_schema IN ('landing', 'staging', 'core') OR table_name = 'quarantine')"
        " ORDER BY 1"
    ).fetchall()
    return {
        name: con.execute(f"SELECT * {audit} FROM {name} ORDER BY ALL").fetchall()
        for (name,) in names
    }


def test_t064_given_delivery_1_run_twice_when_read_then_the_second_run_wrote_nothing() -> None:
    con = connect()
    run_delivery(con, DELIVERY_1, RUN_TS)
    after_first_run = read_tables(con)

    result = run_delivery(con, DELIVERY_1, RUN_TS)

    assert result.status is RunStatus.SUCCEEDED
    assert read_tables(con) == after_first_run
    assert con.execute(
        "SELECT status, COUNT(*) FROM control.run_file WHERE run_id = 'R0002' GROUP BY status"
    ).fetchall() == [("SKIPPED_ALREADY_LOADED", 4)]
    counts = con.execute(
        "SELECT table_name, rows_inserted + rows_updated + rows_deleted"
        " FROM control.run_layer_count WHERE run_id = 'R0002'"
    ).fetchall()
    # Every table that a member delivery writes is listed, with a zero.
    member_tables = [name for name in after_first_run if "redemption" not in name]
    assert dict(counts) == dict.fromkeys(member_tables, 0)
    assert con.execute(
        "SELECT SUM(result_count) FROM dq.dq_summary WHERE run_id = 'R0002'"
    ).fetchone() == (0,)


def test_t065_given_two_deliveries_in_either_order_when_read_then_the_tables_are_equal() -> None:
    in_order, reversed_order = connect(), connect()

    for control in (DELIVERY_1, DELIVERY_2):
        run_delivery(in_order, control, RUN_TS)
    for control in (DELIVERY_2, DELIVERY_1):
        run_delivery(reversed_order, control, RUN_TS)

    assert read_tables(in_order, business_columns_only=True) == read_tables(
        reversed_order, business_columns_only=True
    )


@pytest.mark.parametrize(
    ("statement", "raises"),
    [
        pytest.param(LOSE_A_MEMBER, False, id="rejected"),
        pytest.param("SELECT no_column;", True, id="crashed"),
    ],
)
def test_t066_given_a_failed_first_run_when_the_delivery_runs_again_then_it_equals_a_clean_run(
    statement: str, raises: bool, tmp_path: Path
) -> None:
    con, clean = connect(), connect()
    run_delivery(clean, DELIVERY_1, RUN_TS)
    crashes = pytest.raises(duckdb.Error) if raises else contextlib.nullcontext()
    with crashes:
        run_delivery(con, DELIVERY_1, RUN_TS, sql_dir=break_staging(tmp_path, statement))
    assert con.execute("SELECT status FROM control.run_log").fetchall() == [("REJECTED",)]

    result = run_delivery(con, DELIVERY_1, RUN_TS)

    assert (result.run_id, result.status) == ("R0002", RunStatus.SUCCEEDED)
    assert read_tables(con, business_columns_only=True) == read_tables(
        clean, business_columns_only=True
    )
    assert con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT (source_file, file_row_number)) FROM landing.member_record"
    ).fetchone() == (18, 18)


def test_t097_given_a_good_run_when_the_next_one_is_rejected_then_what_it_published_stays(
    tmp_path: Path,
) -> None:
    con = connect()
    run_delivery(con, DELIVERY_1, RUN_TS)
    published = read_tables(con)

    result = run_delivery(con, DELIVERY_2, RUN_TS, sql_dir=break_staging(tmp_path, LOSE_A_MEMBER))

    assert result.status is RunStatus.REJECTED
    after = read_tables(con)
    assert len(after.pop("landing.member_record")) == len(published["landing.member_record"]) + 2
    assert after == {name: rows for name, rows in published.items() if name in after}
    assert con.execute(
        "SELECT date_advanced, feed_business_date FROM control.run_log WHERE run_id = 'R0002'"
    ).fetchall() == [(False, date(2022, 9, 13))]
