"""Source configs: how each source's files are read and mapped (docs/design.md §5)."""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, TypeVar

Choice = TypeVar("Choice", bound=StrEnum)

# The repo root, which holds config/, sql/, seeds/ and, locally, the inbox (data/).
ROOT = Path(__file__).resolve().parents[2]

# The canonical fields that a source's columns may map to (docs/design.md §5, §12).
MEMBER_FIELDS = frozenset(
    {
        "member_name",
        "member_id",
        "enrollment_date",
        "last_flight_date",
        "tier_code",
        "agent_name",
        "state",
        "country",
        "post_code",
        "dob",
        "active_member",
        "member_type",
    }
)
REDEMPTION_FIELDS = frozenset(
    {"member_id", "feed_date", "txn_id", "txn_date", "partner", "miles_redeemed", "status"}
)
# The fields a record can't do without: DQ-05 for members, DQ-18 and DQ-19 for redemptions.
MANDATORY_MEMBER_FIELDS = frozenset({"member_name", "member_id", "enrollment_date"})
MANDATORY_REDEMPTION_FIELDS = REDEMPTION_FIELDS - {"partner", "status"}
DATE_FIELDS = frozenset({"enrollment_date", "last_flight_date", "dob", "feed_date", "txn_date"})


GLOBAL_SCOPE = "GLOBAL"


class ConfigError(Exception):
    """A source config that can't be used."""


class FileFormat(StrEnum):
    FLAT = "flat"
    XLSX = "xlsx"
    CSV = "csv"
    JSON = "json"


class KeyScope(StrEnum):
    """Whether a source's Member IDs identify a member everywhere, or only there (ADR-0001)."""

    GLOBAL = "global"
    SOURCE = "source"


class DateFormat(StrEnum):
    """The date formats that docs/design.md §7 defines."""

    YYYYMMDD = "YYYYMMDD"
    MMDDYYYY = "MMDDYYYY"
    M_D_YYYY = "M/D/YYYY"
    EXCEL_OR_ISO = "EXCEL_OR_YYYY-MM-DD"


@dataclass(frozen=True)
class ColumnConfig:
    """The canonical field that one of the source's columns maps to."""

    field: str
    mandatory: bool = False
    date_format: DateFormat | None = None


@dataclass(frozen=True)
class SourceConfig:
    source_id: str
    format: FileFormat
    key_scope: KeyScope
    country: str | None  # None when the records carry their own country, or have none
    columns: Mapping[str, ColumnConfig]  # by the source's own column name

    @property
    def member_scope(self) -> str:
        """The scope part of this source's member keys: GLOBAL, or its own ID (ADR-0001).

        Raises ConfigError for a source ID that would make its keys ambiguous.
        """
        if self.key_scope is KeyScope.GLOBAL:
            return GLOBAL_SCOPE
        if self.source_id == GLOBAL_SCOPE:
            raise ConfigError(f"{self.source_id}: its keys would pass for global ones")
        if ":" in self.source_id:
            raise ConfigError(f"{self.source_id}: ':' separates the parts of a member key")
        return self.source_id

    def column_for(self, field: str) -> str:
        """Return the source's own name for a canonical field that it maps."""
        return next(name for name, column in self.columns.items() if column.field == field)

    def date_format_for(self, field: str) -> DateFormat:
        """Return the format of a date field that the source maps."""
        date_format = self.columns[self.column_for(field)].date_format
        assert date_format is not None  # load_sources requires one for every date field
        return date_format


def load_sources(path: Path) -> dict[str, SourceConfig]:
    """Load every source config, by source ID.

    Raises ConfigError, naming the source and the column, if a config can't be used as written.
    """
    with path.open("rb") as file:
        try:
            sources = tomllib.load(file)
        except tomllib.TOMLDecodeError as error:
            raise ConfigError(f"{path}: not valid TOML: {error}") from error
    return {source_id: _build_source(source_id, source) for source_id, source in sources.items()}


def _build_source(source_id: str, source: dict[str, Any]) -> SourceConfig:
    _check_keys(
        source_id, source, required={"format", "key_scope", "columns"}, optional={"country"}
    )
    file_format = _parse_choice(source_id, "format", source["format"], FileFormat)
    is_json = file_format is FileFormat.JSON
    known_fields = REDEMPTION_FIELDS if is_json else MEMBER_FIELDS
    mandatory = MANDATORY_REDEMPTION_FIELDS if is_json else MANDATORY_MEMBER_FIELDS

    columns: dict[str, ColumnConfig] = {}
    mapped_from: dict[str, str] = {}
    for name, column in source["columns"].items():
        label = f"{source_id}, column '{name}'"
        config = _build_column(label, column, known_fields)
        if config.field in mapped_from:
            first = mapped_from[config.field]
            raise ConfigError(
                f"{label}: field '{config.field}' is already mapped from column '{first}'"
            )
        if config.field in mandatory and not config.mandatory:
            # Otherwise a file without this column would only warn (DQ-02), not be rejected.
            raise ConfigError(f"{label}: '{config.field}' needs mandatory = true")
        mapped_from[config.field] = name
        columns[name] = config

    key_scope = _parse_choice(source_id, "key_scope", source["key_scope"], KeyScope)

    if missing := mandatory - mapped_from.keys():
        fields = ", ".join(sorted(missing))
        raise ConfigError(f"{source_id}: no column maps to a mandatory field: {fields}")

    country = source.get("country")
    if not isinstance(country, str | None):
        raise ConfigError(f"{source_id}: country must be text")
    if not is_json and country is None and "country" not in mapped_from:
        raise ConfigError(f"{source_id}: no country, and no column maps to it")
    if country is not None and "country" in mapped_from:  # the config's would hide the record's
        raise ConfigError(
            f"{source_id}: a country, and a column that maps to it: which one routes a record?"
        )

    source_config = SourceConfig(
        source_id=source_id,
        format=file_format,
        key_scope=key_scope,
        country=country,
        columns=columns,
    )
    _ = source_config.member_scope  # raises here, not halfway through a run
    return source_config


def _build_column(label: str, column: object, known_fields: frozenset[str]) -> ColumnConfig:
    if not isinstance(column, dict):
        raise ConfigError(f"{label}: not a table")
    _check_keys(label, column, required={"field"}, optional={"mandatory", "date_format"})
    field = column["field"]
    if field not in known_fields:
        raise ConfigError(f"{label}: unknown field '{field}'")

    mandatory = column.get("mandatory", False)
    if not isinstance(mandatory, bool):
        raise ConfigError(f"{label}: mandatory must be true or false, without quotes")

    if field not in DATE_FIELDS:
        if "date_format" in column:
            raise ConfigError(f"{label}: a date format on '{field}', which is not a date field")
        return ColumnConfig(field, mandatory)
    if "date_format" not in column:
        raise ConfigError(f"{label}: no date format for the date field '{field}'")
    date_format = _parse_choice(label, "date format", column["date_format"], DateFormat)
    return ColumnConfig(field, mandatory, date_format)


def _check_keys(label: str, table: dict[str, Any], required: set[str], optional: set[str]) -> None:
    for key in table:
        if key not in required | optional:
            raise ConfigError(f"{label}: unknown key '{key}'")
    for key in sorted(required):
        if key not in table:
            raise ConfigError(f"{label}: missing key '{key}'")


def _parse_choice(label: str, setting: str, value: str, choices: type[Choice]) -> Choice:
    try:
        return choices(value)
    except ValueError as error:
        raise ConfigError(f"{label}: unknown {setting} '{value}'") from error
