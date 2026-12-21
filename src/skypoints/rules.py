"""The DQ rules that Python applies: file checks and typing (docs/dq_rules.md).

The row, key, reference and run rules are in the shared SQL (ADR-0003).
"""

from dataclasses import dataclass
from enum import StrEnum


class Action(StrEnum):
    """What a rule does with what it finds (ADR-0002)."""

    REJECT = "reject"
    QUARANTINE = "quarantine"
    STANDARDISE = "standardise"
    WARN = "warn"


@dataclass(frozen=True)
class Reason:
    """One reason code, with the rule it belongs to and that rule's action."""

    rule_id: str
    code: str
    action: Action


@dataclass(frozen=True)
class Finding:
    """One result of a rule: the reason, and the field and raw value it is about."""

    reason: Reason
    field: str | None = None
    raw_value: str | None = None


SOURCE_UNKNOWN = Reason("DQ-01", "SOURCE_UNKNOWN", Action.REJECT)
SCHEMA_NO_HEADER = Reason("DQ-01", "SCHEMA_NO_HEADER", Action.REJECT)
SCHEMA_DUPLICATE_COLUMN = Reason("DQ-01", "SCHEMA_DUPLICATE_COLUMN", Action.REJECT)
SCHEMA_MISSING_MANDATORY_COLUMN = Reason("DQ-01", "SCHEMA_MISSING_MANDATORY_COLUMN", Action.REJECT)
SCHEMA_MISSING_OPTIONAL_COLUMN = Reason("DQ-02", "SCHEMA_MISSING_OPTIONAL_COLUMN", Action.WARN)
SCHEMA_UNEXPECTED_COLUMN = Reason("DQ-03", "SCHEMA_UNEXPECTED_COLUMN", Action.WARN)
RECORD_TYPE_UNKNOWN = Reason("DQ-04", "RECORD_TYPE_UNKNOWN", Action.QUARANTINE)
RECORD_FIELD_COUNT = Reason("DQ-04", "RECORD_FIELD_COUNT", Action.QUARANTINE)
JSON_INVALID = Reason("DQ-18", "JSON_INVALID", Action.QUARANTINE)
REDEMPTION_INVALID = Reason("DQ-19", "REDEMPTION_INVALID", Action.QUARANTINE)
NULL_TOKEN = Reason("DQ-06", "NULL_TOKEN", Action.STANDARDISE)
INVALID_DATE = Reason("DQ-09", "INVALID_DATE", Action.QUARANTINE)
DATE_ZERO_PADDED = Reason("DQ-10", "DATE_ZERO_PADDED", Action.STANDARDISE)
