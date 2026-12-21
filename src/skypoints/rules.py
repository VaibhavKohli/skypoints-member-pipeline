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


NULL_TOKEN = Reason("DQ-06", "NULL_TOKEN", Action.STANDARDISE)
INVALID_DATE = Reason("DQ-09", "INVALID_DATE", Action.QUARANTINE)
DATE_ZERO_PADDED = Reason("DQ-10", "DATE_ZERO_PADDED", Action.STANDARDISE)
