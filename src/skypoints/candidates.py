"""Typing: landing records to candidates (docs/design.md §7).

A record that can't be typed still becomes a candidate, with a finding that quarantines it. The
Snowflake version of this step is designed, not built, for members (sql/20).
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import cast

import duckdb

from skypoints.config import (
    MEMBER_FIELDS,
    REDEMPTION_FIELDS,
    ColumnConfig,
    SourceConfig,
)
from skypoints.landing import InboxFile
from skypoints.parse import Parsed, parse_date, parse_text
from skypoints.readers import split_records
from skypoints.readers.json_reader import Document, parse_document
from skypoints.readers.records import RawRecord, Row
from skypoints.rules import (
    NULL_TOKEN,
    REDEMPTION_INVALID,
    SCHEMA_MISSING_OPTIONAL_COLUMN,
    SCHEMA_UNEXPECTED_COLUMN,
    Finding,
)
from skypoints.runlog import FileStatus, LocatedFinding, Run, log_findings

# The column order of the inserts below. Each member field has a raw and a typed column.
LINEAGE_COLUMNS = (
    "run_id, delivery_id, source_id, source_file, file_sha256, file_row_number, raw_record,"
    " extracted_at, business_date, load_ts, record_hash"
)
FIELDS = sorted(MEMBER_FIELDS)
REDEMPTION_COLUMNS = sorted(REDEMPTION_FIELDS)
DOCUMENT_FIELDS = frozenset({"member_id", "feed_date"})  # the document's, not each redemption's
MAX_BIGINT = 2**63 - 1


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
        for row in split_records(
            _read_landed(con, file, "landing.member_record"), file.source.format
        ).rows
    ]
    if candidates:  # executemany refuses an empty list
        columns = [column for name in FIELDS for column in (f"{name}_raw", name)]
        con.executemany(
            f"INSERT INTO staging.member_candidate ({LINEAGE_COLUMNS}, key_scope, member_key,"
            f" {', '.join(columns)}) VALUES ({', '.join('?' * (13 + len(columns)))})",
            [_member_row(run, file, candidate) for candidate in candidates],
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


@dataclass(frozen=True)
class RedemptionCandidate:
    """A redemption, typed, with what the parse rules found.

    A document that is invalid or has no redemptions is one candidate too, without an array index,
    so that every document is accounted for.
    """

    record: RawRecord
    array_index: int | None = None
    values: Mapping[str, object] = field(default_factory=dict)  # by canonical field
    findings: Sequence[Finding] = ()


def type_document(source: SourceConfig, document: Document) -> list[RedemptionCandidate]:
    """Flatten a document to one candidate per redemption."""
    if document.finding is not None:
        return [RedemptionCandidate(document.record, findings=[document.finding])]
    shared = {
        "member_id": document.member_id,
        "feed_date": parse_date(document.feed_date, source.date_format_for("feed_date")).value,
    }
    if not document.redemptions:
        return [RedemptionCandidate(document.record, values=shared)]
    candidates = []
    for index, redemption in enumerate(document.redemptions):
        values, findings = type_redemption(source, redemption)
        candidates.append(RedemptionCandidate(document.record, index, shared | values, findings))
    return candidates


def type_redemption(
    source: SourceConfig, redemption: object
) -> tuple[dict[str, object], list[Finding]]:
    """Type one redemption (DQ-19). A value of the wrong JSON type is never converted (ADR-0002)."""
    if not isinstance(redemption, dict):
        return {}, [Finding(REDEMPTION_INVALID, raw_value=_as_json(redemption))]
    values: dict[str, object] = {}
    findings: list[Finding] = []
    for name, column in source.columns.items():
        if column.field in DOCUMENT_FIELDS:
            continue
        raw = redemption.get(name)
        value = values[column.field] = _type_redemption_value(column, raw)
        if value is not None:
            continue
        if not column.mandatory and name not in redemption:
            findings.append(Finding(SCHEMA_MISSING_OPTIONAL_COLUMN, column.field, name))
        elif not column.mandatory and (raw is None or isinstance(raw, str)):
            # Text that types to NULL is a null token, and so is JSON's own null.
            findings.append(Finding(NULL_TOKEN, column.field, "null" if raw is None else raw))
        else:
            sent = _as_json(raw) if name in redemption else None
            findings.append(Finding(REDEMPTION_INVALID, column.field, sent))
    expected = {
        name for name, column in source.columns.items() if column.field not in DOCUMENT_FIELDS
    }
    findings.extend(
        Finding(SCHEMA_UNEXPECTED_COLUMN, raw_value=name)
        for name in redemption
        if name not in expected
    )
    return values, findings


def _type_redemption_value(column: ColumnConfig, raw: object) -> object:
    """Type one JSON value, or return None if it isn't what its field needs."""
    if column.field == "miles_redeemed":
        return raw if type(raw) is int and abs(raw) <= MAX_BIGINT else None  # true is no integer
    if not isinstance(raw, str):
        return None
    if column.date_format is not None:
        return parse_date(raw, column.date_format).value
    return parse_text(raw).value


def load_redemption_candidates(con: duckdb.DuckDBPyConnection, run: Run, file: InboxFile) -> int:
    """Type a landed file's redemptions into staging.redemption_candidate. Returns how many rows."""
    if file.status is not FileStatus.LOADED or file.source is None:
        return 0
    documents = [
        parse_document(record, file.source)
        for record in _read_landed(con, file, "landing.redemption_record")
    ]
    candidates = [
        candidate for document in documents for candidate in type_document(file.source, document)
    ]
    if candidates:  # executemany refuses an empty list
        con.executemany(
            f"INSERT INTO staging.redemption_candidate ({LINEAGE_COLUMNS}, array_index,"
            f" {', '.join(REDEMPTION_COLUMNS)})"
            f" VALUES ({', '.join('?' * (12 + len(REDEMPTION_COLUMNS)))})",
            [
                [
                    *_lineage(run, file, candidate.record),
                    candidate.array_index,
                    *(candidate.values.get(name) for name in REDEMPTION_COLUMNS),
                ]
                for candidate in candidates
            ],
        )
    findings = [
        LocatedFinding(
            finding,
            candidate.record.file_row_number,
            candidate.array_index,
            record_key=cast("str | None", candidate.values.get("txn_id")),
        )
        for candidate in candidates
        for finding in candidate.findings
    ]
    findings += [
        LocatedFinding(
            Finding(SCHEMA_UNEXPECTED_COLUMN, raw_value=key), document.record.file_row_number
        )
        for document in documents
        for key in document.unexpected_keys
    ]
    log_findings(con, run, file.delivered, findings)
    return len(candidates)


def _as_json(value: object) -> str:
    """Write a value as JSON, so that "12000" and 12000 look different in a finding."""
    return json.dumps(value, ensure_ascii=False)


def _read_landed(con: duckdb.DuckDBPyConnection, file: InboxFile, table: str) -> list[RawRecord]:
    """Read a file's records back from landing, whichever run landed them."""
    return [
        RawRecord(number, raw_record)
        for number, raw_record in con.execute(
            f"SELECT file_row_number, raw_record FROM {table}"
            " WHERE source_file = ? AND file_sha256 = ? ORDER BY file_row_number",
            [file.delivered.path, file.sha256],
        ).fetchall()
    ]


def _lineage(run: Run, file: InboxFile, record: RawRecord) -> list[object]:
    """Return a candidate's audit values, in the order of LINEAGE_COLUMNS.

    The extraction time and business date come from this run's control file. Landing may hold the
    ones of an earlier, rejected run.
    """
    return [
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


def _member_row(run: Run, file: InboxFile, candidate: MemberCandidate) -> list[object]:
    """Lay a member candidate out in the insert's column order."""
    assert file.source is not None
    row = _lineage(run, file, candidate.record)
    row += [file.source.member_scope, candidate.member_key]
    for name in FIELDS:
        parsed = candidate.values.get(name)
        row += [None, None] if parsed is None else [parsed.raw, parsed.value]
    return row
