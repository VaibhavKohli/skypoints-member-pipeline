"""A whole run: the counts reconcile, the run log says what happened, or the run is rejected."""

import shutil
from pathlib import Path

import duckdb
import pytest

from skypoints.config import ConfigError
from skypoints.db import SQL_DIR
from skypoints.pipeline import run_delivery
from skypoints.runlog import RunStatus
from support import DEMO_DELIVERIES, RUN_TS, connect, write_delivery

# The brief's flat file has five members with Agent_Name Sam. Its own staging example keeps one.
LOSE_AGENT_NAMES = "UPDATE staging.member SET agent_name = NULL WHERE member_name <> 'Elena';"
LOSE_A_MEMBER = "DELETE FROM staging.member WHERE member_name = 'Elena';"


def break_staging(tmp_path: Path, statement: str) -> Path:
    """Copy the SQL files, with a statement added that breaks the staging step."""
    sql_dir = tmp_path / "sql"
    shutil.copytree(SQL_DIR, sql_dir)
    with (sql_dir / "31_member_staging.sql").open("a", encoding="utf-8") as file:
        file.write(f"\n{statement}\n")
    return sql_dir


def read_summary(con: duckdb.DuckDBPyConnection, run_id: str) -> dict[str, int]:
    return dict(
        con.execute(
            "SELECT rule_id, result_count FROM dq.dq_summary WHERE run_id = ? ORDER BY rule_id",
            [run_id],
        ).fetchall()
    )


def test_t050_given_delivery_1_when_the_run_ends_then_the_summary_has_a_count_for_every_rule() -> (
    None
):
    con = connect()

    result = run_delivery(con, DEMO_DELIVERIES[0], RUN_TS)

    assert result.status is RunStatus.SUCCEEDED
    built_rules = [n for n in range(1, 28) if n not in {17, 24, 25, 26}]
    found = {"DQ-02": 1, "DQ-06": 1, "DQ-07": 4, "DQ-09": 1, "DQ-10": 4, "DQ-12": 2}
    assert read_summary(con, "R0001") == dict.fromkeys(
        [f"DQ-{number:02d}" for number in built_rules], 0
    ) | (found)


def test_t050_given_delivery_1_when_the_run_ends_then_the_run_log_tables_are_written() -> None:
    con = connect()

    run_delivery(con, DEMO_DELIVERIES[0], RUN_TS)

    assert con.execute(
        "SELECT run_id, feed, delivery_id, control_file, status FROM control.run_log"
    ).fetchall() == [
        (
            "R0001",
            "members",
            "members-20220913",
            "data/demo/members_20220913/control.json",
            "SUCCEEDED",
        )
    ]
    assert con.execute(
        "SELECT source_id, status, control_rows, data_records FROM control.run_file ORDER BY 1"
    ).fetchall() == [
        ("AUS", "LOADED", 3, 3),
        ("FLAT", "LOADED", 5, 5),
        ("IND", "LOADED", 3, 3),
        ("USA", "LOADED", 3, 3),
    ]
    counts = con.execute(
        "SELECT table_name, rows_inserted, rows_updated, rows_deleted FROM control.run_layer_count"
        " WHERE table_name NOT LIKE 'core.%' ORDER BY table_name"
    ).fetchall()
    assert counts == [
        ("dq.quarantine", 1, 0, 0),
        ("landing.member_record", 18, 0, 0),
        ("staging.member", 13, 0, 0),
        ("staging.member_candidate", 14, 0, 0),
    ]


@pytest.mark.parametrize(
    ("statement", "rule_id", "reason_code", "field", "detail"),
    [
        pytest.param(
            LOSE_AGENT_NAMES,
            "DQ-23",
            "RECON_COLUMN_LOSS",
            "agent_name",
            "raw values 5, null tokens 0, staged values 1",
            id="t051-agent-names-lost",
        ),
        pytest.param(
            LOSE_A_MEMBER,
            "DQ-22",
            "RECON_ROW_COUNT",
            "row_count",
            "data records 5, candidates 5, staged 4, quarantined 0",
            id="t052-a-member-lost",
        ),
    ],
)
def test_t051_t052_given_a_staging_step_that_loses_data_when_the_run_ends_then_it_is_rejected(
    statement: str, rule_id: str, reason_code: str, field: str, detail: str, tmp_path: Path
) -> None:
    con = connect()

    result = run_delivery(
        con, DEMO_DELIVERIES[0], RUN_TS, sql_dir=break_staging(tmp_path, statement)
    )

    assert result.status is RunStatus.REJECTED
    assert con.execute(
        "SELECT run_id, status, date_advanced, feed_business_date FROM control.run_log"
    ).fetchall() == [("R0001", "REJECTED", False, None)]
    # Nothing beyond landing is kept, but the run still says why.
    for table in (
        "staging.member_candidate",
        "staging.member",
        "dq.quarantine",
        "core.member_current",
        "control.feed_state",
    ):
        assert con.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (0,), table
    assert con.execute("SELECT COUNT(*) FROM landing.member_record").fetchone() == (18,)
    assert con.execute("SELECT table_name FROM control.run_layer_count").fetchall() == [
        ("landing.member_record",)
    ]
    assert con.execute(
        "SELECT rule_id, reason_code, source_id, field, raw_value FROM dq.dq_result"
        " WHERE action = 'reject'"
    ).fetchall() == [(rule_id, reason_code, "FLAT", field, detail)]
    summary = read_summary(con, "R0001")
    assert (summary[rule_id], summary["DQ-07"], len(summary)) == (1, 4, 23)


def test_t050_given_a_null_token_when_reconciled_then_it_is_no_lost_value(tmp_path: Path) -> None:
    con = connect()
    header = "ID,Name,TierCode,EnrollmentDate,FlightDate"
    usa = f"{header}\n1,Sam,NULL,6152022,\n2,Ann,GLD,1052022,NULL\n"
    control = write_delivery(tmp_path, "d1", {"USA.csv": ("USA", usa)})

    result = run_delivery(con, control, RUN_TS, root=tmp_path)

    assert result.status is RunStatus.SUCCEEDED
    summary = read_summary(con, "R0001")
    assert (summary["DQ-06"], summary["DQ-08"], summary["DQ-23"]) == (3, 2, 0)


def test_t050_given_a_rejected_file_when_the_run_ends_then_the_others_load(tmp_path: Path) -> None:
    con = connect()
    usa = "ID,Name,TierCode,EnrollmentDate,FlightDate\n1,Sam,PLT,6152022,8202022\n"
    files = {"USA.csv": ("USA", usa), "UK.csv": ("UK", usa)}

    result = run_delivery(con, write_delivery(tmp_path, "d1", files), RUN_TS, root=tmp_path)

    assert result.status is RunStatus.SUCCEEDED
    assert con.execute("SELECT member_key FROM staging.member").fetchall() == [("USA:1",)]
    assert con.execute(
        "SELECT rule_id, reason_code, source_id, source_file, file_row_number FROM dq.dq_result"
        " WHERE action = 'reject'"
    ).fetchall() == [("DQ-01", "SOURCE_UNKNOWN", "UK", "UK.csv", None)]


def test_t003_given_a_bad_config_when_a_run_starts_then_it_stops_before_reading_the_delivery(
    tmp_path: Path,
) -> None:
    config = tmp_path / "sources.toml"
    config.write_text("[NZL]\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="^NZL: missing key"):
        run_delivery(connect(), tmp_path / "no-such-control.json", RUN_TS, config_path=config)


def test_t050_given_a_delivery_with_no_files_when_run_then_it_succeeds_with_zero_counts(
    tmp_path: Path,
) -> None:
    con = connect()

    result = run_delivery(con, write_delivery(tmp_path, "d1", {}), RUN_TS, root=tmp_path)

    assert result.status is RunStatus.SUCCEEDED
    assert con.execute(
        "SELECT table_name, rows_inserted + rows_updated + rows_deleted"
        " FROM control.run_layer_count WHERE table_name NOT LIKE 'core.%' ORDER BY table_name"
    ).fetchall() == [
        ("dq.quarantine", 0),
        ("landing.member_record", 0),
        ("staging.member", 0),
        ("staging.member_candidate", 0),
    ]


def test_t050_given_an_error_in_the_sql_when_the_run_stops_then_it_counts_as_rejected(
    tmp_path: Path,
) -> None:
    con = connect()

    with pytest.raises(duckdb.Error):
        run_delivery(
            con, DEMO_DELIVERIES[0], RUN_TS, sql_dir=break_staging(tmp_path, "SELECT no_column;")
        )

    assert con.execute("SELECT run_id, status FROM control.run_log").fetchall() == [
        ("R0001", "REJECTED")
    ]
    assert con.execute("SELECT COUNT(*) FROM staging.member").fetchone() == (0,)
