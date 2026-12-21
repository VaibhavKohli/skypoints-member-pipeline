"""The run log: one row per run, and one per file per run (docs/design.md §13)."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import duckdb

from skypoints.control import DeliveredFile, Delivery


class RunStatus(StrEnum):
    SUCCEEDED = "SUCCEEDED"
    REJECTED = "REJECTED"


class FileStatus(StrEnum):
    LOADED = "LOADED"
    SKIPPED = "SKIPPED_ALREADY_LOADED"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class Run:
    run_id: str
    run_ts: datetime  # UTC, without tzinfo
    delivery: Delivery


def start_run(
    con: duckdb.DuckDBPyConnection, delivery: Delivery, control_file: str, run_ts: datetime
) -> Run:
    """Log a new run and make it the current one.

    It counts as REJECTED until it commits, so a run that crashes is never taken for a success.
    """
    row = con.execute(
        "SELECT COALESCE(MAX(CAST(SUBSTR(run_id, 2) AS INTEGER)), 0) + 1 FROM control.run_log"
    ).fetchone()
    assert row is not None  # an aggregate always returns a row
    run = Run(f"R{row[0]:04d}", run_ts, delivery)

    con.execute("DELETE FROM control.run_context")
    con.execute(
        "INSERT INTO control.run_context (run_id, feed, delivery_id, as_of_date, run_ts)"
        " VALUES (?, ?, ?, ?, ?)",
        [run.run_id, delivery.feed, delivery.delivery_id, delivery.business_date, run_ts],
    )
    con.execute(
        "INSERT INTO control.run_log (run_id, feed, delivery_id, control_file, business_date,"
        " run_ts, status, date_advanced) VALUES (?, ?, ?, ?, ?, ?, ?, FALSE)",
        [
            run.run_id,
            delivery.feed,
            delivery.delivery_id,
            control_file,
            delivery.business_date,
            run_ts,
            RunStatus.REJECTED,
        ],
    )
    return run


def finish_run(con: duckdb.DuckDBPyConnection, run: Run, status: RunStatus) -> None:
    """Record how the run ended."""
    con.execute("UPDATE control.run_log SET status = ? WHERE run_id = ?", [status, run.run_id])


def find_loaded_sha256(con: duckdb.DuckDBPyConnection, path: str) -> str | None:
    """Return the SHA-256 of the content that a succeeded run loaded from a path, if any."""
    row = con.execute(
        "SELECT f.sha256 FROM control.run_file AS f"
        " JOIN control.run_log AS r ON r.run_id = f.run_id"
        " WHERE f.path = ? AND f.status = ? AND r.status = ?",
        [path, FileStatus.LOADED, RunStatus.SUCCEEDED],
    ).fetchone()
    return None if row is None else str(row[0])


def log_file(
    con: duckdb.DuckDBPyConnection,
    run: Run,
    file: DeliveredFile,
    *,
    size_bytes: int,
    sha256: str,
    data_records: int,
    status: FileStatus,
    reason_code: str | None,
) -> None:
    """Record what the run did with one file."""
    con.execute(
        "INSERT INTO control.run_file (run_id, path, source_id, size_bytes, sha256, extracted_at,"
        " control_rows, data_records, status, reason_code) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            run.run_id,
            file.path,
            file.source_id,
            size_bytes,
            sha256,
            file.extracted_at,
            file.rows,
            data_records,
            status,
            reason_code,
        ],
    )
