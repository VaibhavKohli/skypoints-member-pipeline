"""Typing: landing records to candidates (docs/design.md §7).

A record that can't be typed still becomes a candidate, with a finding that quarantines it. The
Snowflake version of this step is designed, not built, for members (sql/20).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import duckdb

from skypoints.config import MEMBER_FIELDS, SourceConfig
from skypoints.landing import InboxFile
from skypoints.parse import Parsed, parse_date, parse_text
from skypoints.readers import split_records
from skypoints.readers.records import RawRecord, Row
from skypoints.rules import Finding
from skypoints.runlog import FileStatus, LocatedFinding, Run, log_findings

# The column order of the insert below. Each field has a raw and a typed column.
FIELDS = sorted(MEMBER_FIELDS)


@dataclass(frozen=True)
class MemberCandidate:
    """A data record, typed, with what the parse rules found."""

    record: RawRecord
    member_key: str | None
    values: Mapping[
        str, Parsed[str] | Parsed[date]
    ]  # by canonical field; no file values if unreadable
    findings: Sequence[Finding]


def build_member_key(source: SourceConfig, member_id: str | None) -> str | None:
    """Build the key that identifies a member across deliveries (ADR-0001)."""
    scope = source.member_scope
    return None if member_id is None else f"{scope}:{member_id}"


def type_member(source: SourceConfig, row: Row, *, date1904: bool) -> MemberCandidate:
    """Type one data record by its source's config."""
    values: dict[str, Parsed[str] | Parsed[date]] = {}
    for name, raw in row.fields.items():
        column = source.columns.get(name)
        if column is None:  # DQ-03 warned about it once, for the file
            continue
        if column.date_format is None:
            values[column.field] = parse_text(raw)
        else:
            values[column.field] = parse_date(raw, column.date_format, date1904=date1904)
    if source.country is not None:  # a per-country file: its config names the country (DI-15)
        values["country"] = Parsed(source.country, source.country)

    findings = [
        Finding(parsed.reason, field, parsed.raw)
        for field, parsed in values.items()
        if parsed.reason is not None
    ]
    if row.finding is not None:
        findings.insert(0, row.finding)
    member_id = values["member_id"].value if "member_id" in values else None
    assert isinstance(member_id, str | None)  # it has no date format, so it is text
    return MemberCandidate(row.record, build_member_key(source, member_id), values, findings)


def load_member_candidates(con: duckdb.DuckDBPyConnection, run: Run, file: InboxFile) -> int:
    """Type a landed file's data records into staging.member_candidate. Returns how many.

    A skipped file was typed by the run that loaded it, and a rejected one goes no further than
    landing, so neither has candidates.
    """
    if file.status is not FileStatus.LOADED or file.source is None:
        return 0
    candidates = [
        type_member(file.source, row, date1904=file.raw.date1904)
        for row in split_records(_read_landed(con, file), file.source.format).rows
    ]
    if candidates:  # executemany refuses an empty list
        columns = [name for field in FIELDS for name in (f"{field}_raw", field)]
        con.executemany(
            "INSERT INTO staging.member_candidate (run_id, delivery_id, source_id, source_file,"
            " file_sha256, file_row_number, raw_record, extracted_at, business_date, load_ts,"
            f" record_hash, key_scope, member_key, {', '.join(columns)})"
            f" VALUES ({', '.join('?' * (13 + len(columns)))})",
            [_candidate_row(run, file, candidate) for candidate in candidates],
        )
    log_findings(
        con,
        run,
        file.delivered,
        [
            LocatedFinding(
                finding, candidate.record.file_row_number, record_key=candidate.member_key
            )
            for candidate in candidates
            for finding in candidate.findings
        ],
    )
    return len(candidates)


def _read_landed(con: duckdb.DuckDBPyConnection, file: InboxFile) -> list[RawRecord]:
    """Read a file's records back from landing, whichever run landed them."""
    return [
        RawRecord(number, raw_record)
        for number, raw_record in con.execute(
            "SELECT file_row_number, raw_record FROM landing.member_record"
            " WHERE source_file = ? AND file_sha256 = ? ORDER BY file_row_number",
            [file.delivered.path, file.sha256],
        ).fetchall()
    ]


def _candidate_row(run: Run, file: InboxFile, candidate: MemberCandidate) -> list[object]:
    """Lay a candidate out in the insert's column order.

    The extraction time and business date come from this run's control file. Landing may hold the
    ones of an earlier, rejected run.
    """
    assert file.source is not None
    row: list[object] = [
        run.run_id,
        run.delivery.delivery_id,
        file.source.source_id,
        file.delivered.path,
        file.sha256,
        candidate.record.file_row_number,
        candidate.record.raw_record,
        file.delivered.extracted_at,
        run.delivery.business_date,
        run.run_ts,
        candidate.record.record_hash,
        file.source.member_scope,
        candidate.member_key,
    ]
    for field in FIELDS:
        parsed = candidate.values.get(field)
        row += [None, None] if parsed is None else [parsed.raw, parsed.value]
    return row
