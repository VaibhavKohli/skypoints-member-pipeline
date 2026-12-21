"""The run log: what each run did, per run, per file and per rule result (docs/design.md §13)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import duckdb

from skypoints.control import DeliveredFile, Delivery
from skypoints.db import RowCounts
from skypoints.rules import Finding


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
        " run_ts, status, date_advanced, feed_business_date) SELECT ?, ?, ?, ?, ?, ?, ?, FALSE,"
        " MAX(business_date) FROM control.feed_state WHERE feed = ?",
        [
            run.run_id,
            delivery.feed,
            delivery.delivery_id,
            control_file,
            delivery.business_date,
            run_ts,
            RunStatus.REJECTED,
            delivery.feed,
        ],
    )
    return run


def finish_run(con: duckdb.DuckDBPyConnection, run: Run, status: RunStatus) -> None:
    """Record how the run ended, and whether it moved its feed's business date."""
    con.execute(
        "UPDATE control.run_log SET status = ?,"
        " date_advanced = latest.business_date IS DISTINCT FROM feed_business_date,"
        " feed_business_date = latest.business_date"
        " FROM (SELECT MAX(business_date) AS business_date FROM control.feed_state"
        " WHERE feed = ?) AS latest WHERE run_id = ?",
        [status, run.delivery.feed, run.run_id],
    )


def find_loaded_sha256(con: duckdb.DuckDBPyConnection, path: str) -> str | None:
    """Return the SHA-256 of the content that a succeeded run loaded from a path, if any."""
    row = con.execute(
        "SELECT f.sha256 FROM control.run_file AS f"
        " JOIN control.run_log AS r ON r.run_id = f.run_id"
        " WHERE f.path = ? AND f.status = ? AND r.status = ?",
        [path, FileStatus.LOADED, RunStatus.SUCCEEDED],
    ).fetchone()
    return None if row is None else str(row[0])


@dataclass(frozen=True)
class LocatedFinding:
    """A finding, and the record it is about. A finding about a whole file has no row number."""

    finding: Finding
    file_row_number: int | None = None
    array_index: int | None = None
    record_key: str | None = None


def log_findings(
    con: duckdb.DuckDBPyConnection,
    run: Run,
    file: DeliveredFile,
    findings: Sequence[LocatedFinding],
) -> None:
    """Record rule results about one file in dq.dq_result."""
    if not findings:  # executemany refuses an empty list
        return
    con.executemany(
        "INSERT INTO dq.dq_result (run_id, feed, rule_id, reason_code, action, source_id,"
        " source_file, file_row_number, array_index, record_key, field, raw_value)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            [
                run.run_id,
                run.delivery.feed,
                located.finding.reason.rule_id,
                located.finding.reason.code,
                located.finding.reason.action,
                file.source_id,
                file.path,
                located.file_row_number,
                located.array_index,
                located.record_key,
                located.finding.field,
                located.finding.raw_value,
            ]
            for located in findings
        ],
    )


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


def log_layer_counts(
    con: duckdb.DuckDBPyConnection, run: Run, counts: Mapping[str, RowCounts]
) -> None:
    """Record how many rows a transaction wrote to each data table. The logs aren't data tables."""
    con.executemany(
        "INSERT INTO control.run_layer_count (run_id, table_name, rows_inserted, rows_updated,"
        " rows_deleted) VALUES (?, ?, ?, ?, ?)",
        [
            [run.run_id, table, count.inserted, count.updated, count.deleted]
            for table, count in sorted(counts.items())
            if not table.startswith("control.") and table not in {"dq.dq_result", "dq.dq_summary"}
        ],
    )


def rejects_run(con: duckdb.DuckDBPyConnection, run: Run) -> bool:
    """Whether reconciliation found something that rejects the run (DQ-22, DQ-23)."""
    return (
        con.execute(
            "SELECT 1 FROM dq.dq_result WHERE run_id = ? AND rule_id IN ('DQ-22', 'DQ-23') LIMIT 1",
            [run.run_id],
        ).fetchone()
        is not None
    )


def roll_back_run(con: duckdb.DuckDBPyConnection, run: Run) -> None:
    """Undo everything the open transaction published, but keep what the DQ rules found.

    A rejected run still says why it was rejected (`dq.dq_result`, `dq.dq_summary`).
    """
    kept = {}
    for table in ("dq.dq_result", "dq.dq_summary"):
        result = con.execute(f"SELECT * FROM {table} WHERE run_id = ?", [run.run_id])
        columns = [column[0] for column in result.description or []]
        kept[table] = (columns, result.fetchall())
    con.rollback()
    con.begin()
    for table, (columns, rows) in kept.items():  # never empty: the summary has a row per rule
        con.executemany(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
            rows,
        )
