"""Landing: every physical record of a delivery, raw, with its audit columns (docs/design.md §6)."""

import hashlib
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import duckdb

from skypoints.config import ROOT, FileFormat, SourceConfig
from skypoints.control import DeliveredFile, DeliveryError, Feed, read_control, to_utc
from skypoints.db import RowCounts
from skypoints.header import check_header
from skypoints.readers import read_file, split_records
from skypoints.readers.records import RawFile, ReadError
from skypoints.rules import Action, Finding
from skypoints.runlog import (
    FileStatus,
    Run,
    find_loaded_sha256,
    log_file,
    log_layer_counts,
    start_run,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InboxFile:
    """A delivered file, read, with the findings of its file checks."""

    delivered: DeliveredFile
    source: SourceConfig | None  # None if the config doesn't define the file's source
    size_bytes: int
    sha256: str
    raw: RawFile
    data_records: int
    findings: Sequence[Finding]
    status: FileStatus

    @property
    def reject_reason(self) -> str | None:
        """The reason code of the first finding that rejects the file, if any does."""
        codes = (f.reason.code for f in self.findings if f.reason.action is Action.REJECT)
        return next(codes, None)


def land_delivery(
    con: duckdb.DuckDBPyConnection,
    control_path: Path,
    sources: Mapping[str, SourceConfig],
    run_ts: datetime,
    root: Path = ROOT,
) -> tuple[Run, list[InboxFile]]:
    """Read a delivery, start its run and land its files, all in one transaction.

    Every file is read and checked first, so a delivery that can't run lands nothing and raises
    DeliveryError. A rejected file's records still land; they go no further.
    """
    delivery = read_control(control_path)
    in_inbox = control_path.is_relative_to(root)
    control_file = (control_path.relative_to(root) if in_inbox else control_path).as_posix()
    files = [_read_inbox_file(con, file, delivery.feed, sources, root) for file in delivery.files]

    is_member_feed = delivery.feed is Feed.MEMBERS
    table = "landing.member_record" if is_member_feed else "landing.redemption_record"
    landed = RowCounts()
    con.begin()
    try:
        run = start_run(con, delivery, control_file, to_utc(run_ts))
        for file in files:
            if file.status is not FileStatus.SKIPPED:
                landed.inserted += _land_records(con, run, file, table)
            log_file(
                con,
                run,
                file.delivered,
                size_bytes=file.size_bytes,
                sha256=file.sha256,
                data_records=file.data_records,
                status=file.status,
                reason_code=file.reject_reason,
            )
            logger.info("%s: %s %s", run.run_id, file.delivered.path, file.status)
        log_layer_counts(con, run, {table: landed})
    except BaseException:
        con.rollback()
        raise
    con.commit()
    return run, files


def _read_inbox_file(
    con: duckdb.DuckDBPyConnection,
    delivered: DeliveredFile,
    feed: Feed,
    sources: Mapping[str, SourceConfig],
    root: Path,
) -> InboxFile:
    """Read one file, check its header, and decide whether it loads."""
    try:
        data = (root / delivered.path).read_bytes()
    except OSError as error:
        raise DeliveryError(f"{delivered.path}: can't be read: {error}") from error
    sha256 = hashlib.sha256(data).hexdigest()
    loaded_sha256 = find_loaded_sha256(con, delivered.path)
    if loaded_sha256 not in {None, sha256}:
        # Its records could tie with the first version's on every key of latest record wins.
        raise DeliveryError(f"{delivered.path}: already loaded with different content")

    source = sources.get(delivered.source_id)
    if source is not None and (source.format is FileFormat.JSON) != (feed is Feed.REDEMPTIONS):
        raise DeliveryError(f"{delivered.path}: {source.source_id} is not a source of {feed}")
    raw, data_records, findings = _read_records(delivered, data, source)

    if loaded_sha256 is not None:
        status = FileStatus.SKIPPED
        findings = []  # the run that loaded the file counted them
    elif any(finding.reason.action is Action.REJECT for finding in findings):
        status = FileStatus.REJECTED
    else:
        status = FileStatus.LOADED
    return InboxFile(delivered, source, len(data), sha256, raw, data_records, findings, status)


def _read_records(
    delivered: DeliveredFile, data: bytes, source: SourceConfig | None
) -> tuple[RawFile, int, list[Finding]]:
    """Read a file's records. Returns them, how many hold data, and the header findings.

    A file from an unknown source is rejected, but its lines still land. There is no config to tell
    a header from data, so every line counts.
    """
    try:
        raw = read_file(data, FileFormat.CSV if source is None else source.format)
    except ReadError as error:
        raise DeliveryError(f"{delivered.path}: {error}") from error
    if source is None:
        return raw, len(raw.records), check_header(None, None)
    if source.format is FileFormat.JSON:  # documents have no header
        return raw, len(raw.records), []
    table = split_records(raw.records, source.format)
    return raw, len(table.rows), check_header(source, table.header)


def _land_records(con: duckdb.DuckDBPyConnection, run: Run, file: InboxFile, table: str) -> int:
    """Insert the records that landing doesn't hold yet, and return how many.

    A rejected run may have landed them already.
    """
    landed = {
        row[0]
        for row in con.execute(
            f"SELECT file_row_number FROM {table} WHERE source_file = ? AND file_sha256 = ?",
            [file.delivered.path, file.sha256],
        ).fetchall()
    }
    rows = [
        [
            run.run_id,
            run.delivery.delivery_id,
            file.delivered.source_id,
            file.delivered.path,
            file.sha256,
            record.file_row_number,
            record.raw_record,
            file.delivered.extracted_at,
            run.delivery.business_date,
            run.run_ts,
            record.record_hash,
        ]
        for record in file.raw.records
        if record.file_row_number not in landed
    ]
    # A redemption record is also stored as JSON, which is NULL if its text ($7) isn't valid.
    is_json = table == "landing.redemption_record"
    json_column, json_value = (", raw_json", ", TRY_CAST($7 AS JSON)") if is_json else ("", "")
    if rows:  # executemany refuses an empty list
        con.executemany(
            f"INSERT INTO {table} (run_id, delivery_id, source_id, source_file, file_sha256,"
            " file_row_number, raw_record, extracted_at, business_date, load_ts, record_hash"
            f"{json_column}) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11{json_value})",
            rows,
        )
    return len(rows)
