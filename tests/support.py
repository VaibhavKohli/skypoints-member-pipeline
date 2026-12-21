"""What several test modules share."""

import csv
import json
import shutil
from collections.abc import Mapping
from datetime import UTC, datetime, time
from pathlib import Path

import duckdb

from skypoints.config import MEMBER_FIELDS, ROOT, load_sources
from skypoints.db import SQL_DIR, create_tables
from skypoints.render import render_reference_data

SOURCES = load_sources(ROOT / "config" / "sources.toml")
CASES_DIR = Path(__file__).parent / "cases"
DEMO_DELIVERIES = [
    ROOT / "data" / "demo" / name / "control.json"
    for name in (
        "members_20220913",
        "members_20220914",
        "redemptions_20240115",
        "redemptions_20240116",
    )
]
# A statement that makes staging lose a record, which reconciliation finds.
LOSE_A_MEMBER = "DELETE FROM staging.member WHERE member_name = 'Elena';"
RUN_TS = datetime(2022, 9, 14, 6, 0, tzinfo=UTC)


def read_cases(name: str) -> list[dict[str, str]]:
    """Read a shared case table from tests/cases/ (docs/design.md §18)."""
    with (CASES_DIR / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def connect() -> duckdb.DuckDBPyConnection:
    """Open an empty in-memory database. One thread is the fastest for a handful of rows."""
    return duckdb.connect(config={"threads": 1})


def new_database() -> duckdb.DuckDBPyConnection:
    """Create an in-memory database with every table and the reference data."""
    con = connect()
    create_tables(con)
    con.execute(render_reference_data())
    return con


def write_delivery(
    root: Path,
    delivery_id: str,
    files: Mapping[str, tuple[str, str]],
    *,
    feed: str = "members",
    business_date: str = "2022-09-13",
    extracted_at: str | None = None,
) -> Path:
    """Write a delivery into an inbox: its files, as {path: (source, text)}, and its control file.

    `extracted_at` defaults to 18:00 UTC on the business date.
    """
    entries = []
    for path, (source, text) in files.items():
        (root / path).write_bytes(text.encode())
        entries.append(
            {
                "path": path,
                "source": source,
                "extracted_at": extracted_at or f"{business_date}T18:00:00Z",
                "rows": 1,
            }
        )
    control = root / f"{delivery_id}.json"
    control.write_text(
        json.dumps(
            {
                "delivery_id": delivery_id,
                "feed": feed,
                "business_date": business_date,
                "files": entries,
            }
        ),
        encoding="utf-8",
    )
    return control


def start_run(
    con: duckdb.DuckDBPyConnection,
    *,
    run_id: str = "R0001",
    feed: str = "members",
    as_of_date: str = "2022-09-13",
) -> None:
    """Set the current run's parameters, which the shared SQL reads."""
    con.execute("DELETE FROM control.run_context")
    con.execute(
        "INSERT INTO control.run_context (run_id, feed, delivery_id, as_of_date, run_ts)"
        " VALUES (?, ?, 'd1', ?, ?)",
        [run_id, feed, as_of_date, RUN_TS.replace(tzinfo=None)],
    )


def add_candidate(con: duckdb.DuckDBPyConnection, **values: object) -> None:
    """Insert a candidate of the current run. It is valid, except for the values given here."""
    run = con.execute(
        "SELECT run_id, delivery_id, as_of_date, run_ts FROM control.run_context"
    ).fetchone()
    count = con.execute("SELECT COUNT(*) FROM staging.member_candidate").fetchone()
    assert run is not None
    assert count is not None
    run_id, delivery_id, as_of_date, run_ts = run
    row: dict[str, object] = {
        "run_id": run_id,
        "delivery_id": delivery_id,
        "source_id": "FLAT",
        "source_file": "members.txt",
        "file_sha256": "0" * 64,
        "file_row_number": count[0] + 2,
        "raw_record": "",
        "extracted_at": datetime.combine(as_of_date, time(18)),
        "business_date": as_of_date,
        "load_ts": run_ts,
        "record_hash": "0" * 64,
        "key_scope": "GLOBAL",
        "member_id": "1",
        "member_name": "Sam",
        "enrollment_date": "2020-01-01",
        "last_flight_date": "2012-10-13",
        "tier_code": "GLD",
        "agent_name": "Lee",
        "state": "CA",
        "country": "USA",
        "dob": "1985-03-05",
        "active_member": "A",
    } | values
    for field in MEMBER_FIELDS:
        row.setdefault(f"{field}_raw", row.get(field))
    if row["member_id"] is not None:
        row.setdefault("member_key", f"{row['key_scope']}:{row['member_id']}")
    con.execute(
        f"INSERT INTO staging.member_candidate ({', '.join(row)})"
        f" VALUES ({', '.join('?' * len(row))})",
        list(row.values()),
    )


def add_result(
    con: duckdb.DuckDBPyConnection, *, rule_id: str, file_row_number: int, field: str | None
) -> None:
    """Insert a result of typing about one of add_candidate's records."""
    con.execute(
        "INSERT INTO dq.dq_result (run_id, feed, rule_id, reason_code, action, source_id,"
        " source_file, file_row_number, field)"
        " SELECT run_id, feed, ?, 'TEST', ?, 'FLAT', 'members.txt', ?, ? FROM control.run_context",
        [rule_id, "standardise" if rule_id == "DQ-06" else "quarantine", file_row_number, field],
    )


def read_results(con: duckdb.DuckDBPyConnection, *rule_ids: str) -> list[tuple[object, ...]]:
    """Read what the given rules found in the current run, in rule and row order."""
    return con.execute(
        "SELECT r.rule_id, r.reason_code, r.action, r.file_row_number, r.record_key, r.field,"
        " r.raw_value FROM dq.dq_result AS r"
        " INNER JOIN control.run_context AS ctx ON ctx.run_id = r.run_id"
        " WHERE LIST_CONTAINS(?, r.rule_id)"
        " ORDER BY r.rule_id, r.source_file, r.file_row_number, r.field",
        [list(rule_ids)],
    ).fetchall()


def break_staging(tmp_path: Path, statement: str, after: str = "31_member_staging.sql") -> Path:
    """Copy the SQL files, with a statement added at the end of one that breaks the run."""
    sql_dir = tmp_path / "sql"
    shutil.copytree(SQL_DIR, sql_dir)
    with (sql_dir / after).open("a", encoding="utf-8") as file:
        file.write(f"\n{statement}\n")
    return sql_dir
