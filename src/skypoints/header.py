"""Header checks: a file's column names against its source config (DQ-01 to DQ-03)."""

from collections import Counter
from collections.abc import Sequence

from skypoints.config import SourceConfig
from skypoints.rules import (
    SCHEMA_DUPLICATE_COLUMN,
    SCHEMA_MISSING_MANDATORY_COLUMN,
    SCHEMA_MISSING_OPTIONAL_COLUMN,
    SCHEMA_NO_HEADER,
    SCHEMA_UNEXPECTED_COLUMN,
    SOURCE_UNKNOWN,
    Finding,
)


def check_header(source: SourceConfig | None, header: Sequence[str] | None) -> list[Finding]:
    """Check a header by column name, in any order. A finding with action reject rejects the file.

    `source` is None when the config doesn't define the file's source, and `header` is None when
    the file has none.
    """
    if source is None:
        return [Finding(SOURCE_UNKNOWN)]
    if not header:
        return [Finding(SCHEMA_NO_HEADER)]

    findings = [
        Finding(SCHEMA_DUPLICATE_COLUMN, raw_value=name)
        for name, count in Counter(header).items()
        if count > 1
    ]
    for name, column in source.columns.items():
        if name not in header:
            missing = (
                SCHEMA_MISSING_MANDATORY_COLUMN
                if column.mandatory
                else SCHEMA_MISSING_OPTIONAL_COLUMN
            )
            findings.append(Finding(missing, column.field, name))
    findings.extend(
        Finding(SCHEMA_UNEXPECTED_COLUMN, raw_value=name)
        for name in dict.fromkeys(header)
        if name not in source.columns
    )
    return findings
