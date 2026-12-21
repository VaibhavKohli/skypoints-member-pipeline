"""Source configs, loaded from TOML."""

from pathlib import Path

import pytest

from skypoints.config import (
    ColumnConfig,
    ConfigError,
    DateFormat,
    FileFormat,
    KeyScope,
    SourceConfig,
    load_sources,
)

SOURCES_TOML = Path(__file__).parents[1] / "config" / "sources.toml"
NZL_SETTINGS = 'format = "csv"\nkey_scope = "source"\ncountry = "NZL"'


def load_nzl(tmp_path: Path, columns: str, settings: str = NZL_SETTINGS) -> None:
    """Load a config file that holds one made-up source, NZL."""
    sources_toml = tmp_path / "sources.toml"
    sources_toml.write_text(f"[NZL]\n{settings}\n[NZL.columns]\n{columns}\n", encoding="utf-8")
    load_sources(sources_toml)


def test_t002_given_sources_toml_when_loaded_then_every_source_is_defined() -> None:
    sources = load_sources(SOURCES_TOML)

    assert sources == {
        "FLAT": SourceConfig(
            source_id="FLAT",
            format=FileFormat.FLAT,
            key_scope=KeyScope.GLOBAL,
            country=None,
            columns={
                "Member_Name": ColumnConfig("member_name", mandatory=True),
                "Member_Id": ColumnConfig("member_id", mandatory=True),
                "Enrollment_Date": ColumnConfig(
                    "enrollment_date", mandatory=True, date_format=DateFormat.YYYYMMDD
                ),
                "Last_Flight_Date": ColumnConfig(
                    "last_flight_date", date_format=DateFormat.YYYYMMDD
                ),
                "Tier_Code": ColumnConfig("tier_code"),
                "Agent_Name": ColumnConfig("agent_name"),
                "State": ColumnConfig("state"),
                "Country": ColumnConfig("country"),
                "Post_Code": ColumnConfig("post_code"),
                "DOB": ColumnConfig("dob", date_format=DateFormat.MMDDYYYY),
                "Is_Active": ColumnConfig("active_member"),
            },
        ),
        "AUS": SourceConfig(
            source_id="AUS",
            format=FileFormat.XLSX,
            key_scope=KeyScope.SOURCE,
            country="AUS",
            columns={
                "Unique ID": ColumnConfig("member_id", mandatory=True),
                "Member Name": ColumnConfig("member_name", mandatory=True),
                "Tier Type": ColumnConfig("tier_code"),
                "Date of Birth": ColumnConfig("dob", date_format=DateFormat.EXCEL_OR_ISO),
                "Date of Enrollment": ColumnConfig(
                    "enrollment_date", mandatory=True, date_format=DateFormat.EXCEL_OR_ISO
                ),
                "Date of Flight": ColumnConfig(
                    "last_flight_date", date_format=DateFormat.EXCEL_OR_ISO
                ),
            },
        ),
        "USA": SourceConfig(
            source_id="USA",
            format=FileFormat.CSV,
            key_scope=KeyScope.SOURCE,
            country="USA",
            columns={
                "ID": ColumnConfig("member_id", mandatory=True),
                "Name": ColumnConfig("member_name", mandatory=True),
                "TierCode": ColumnConfig("tier_code"),
                "EnrollmentDate": ColumnConfig(
                    "enrollment_date", mandatory=True, date_format=DateFormat.MMDDYYYY
                ),
                "FlightDate": ColumnConfig("last_flight_date", date_format=DateFormat.MMDDYYYY),
            },
        ),
        "IND": SourceConfig(
            source_id="IND",
            format=FileFormat.CSV,
            key_scope=KeyScope.SOURCE,
            country="IND",
            columns={
                "ID": ColumnConfig("member_id", mandatory=True),
                "Name": ColumnConfig("member_name", mandatory=True),
                "DOB": ColumnConfig("dob", date_format=DateFormat.M_D_YYYY),
                "TierCode": ColumnConfig("tier_code"),
                "EnrollmentDate": ColumnConfig(
                    "enrollment_date", mandatory=True, date_format=DateFormat.M_D_YYYY
                ),
                "Individual or Corporate": ColumnConfig("member_type"),
                "Flight Date": ColumnConfig("last_flight_date", date_format=DateFormat.M_D_YYYY),
            },
        ),
        "REDEMPTIONS": SourceConfig(
            source_id="REDEMPTIONS",
            format=FileFormat.JSON,
            key_scope=KeyScope.GLOBAL,
            country=None,
            columns={
                "member_id": ColumnConfig("member_id", mandatory=True),
                "feed_date": ColumnConfig(
                    "feed_date", mandatory=True, date_format=DateFormat.YYYYMMDD
                ),
                "txn_id": ColumnConfig("txn_id", mandatory=True),
                "txn_date": ColumnConfig(
                    "txn_date", mandatory=True, date_format=DateFormat.YYYYMMDD
                ),
                "partner": ColumnConfig("partner"),
                "miles_redeemed": ColumnConfig("miles_redeemed", mandatory=True),
                "status": ColumnConfig("status"),
            },
        ),
    }


@pytest.mark.parametrize(
    ("column", "problem"),
    [
        pytest.param(
            '{ field = "enrollment_date", date_format = "DDMMYYYY" }',
            "unknown date format 'DDMMYYYY'",
            id="unknown-date-format",
        ),
        pytest.param(
            '{ field = "enrollment_date" }',
            "no date format",
            id="date-field-without-a-format",
        ),
        pytest.param(
            '{ field = "joined_on" }',
            "unknown field 'joined_on'",
            id="unknown-field",
        ),
        pytest.param(
            '{ field = "txn_id" }',
            "unknown field 'txn_id'",
            id="redemption-field-in-a-member-source",
        ),
    ],
)
def test_t003_given_a_bad_column_when_loaded_then_config_error_names_the_source_and_column(
    column: str, problem: str, tmp_path: Path
) -> None:
    with pytest.raises(ConfigError) as error:
        load_nzl(tmp_path, columns=f'"Date Joined" = {column}')

    assert str(error.value).startswith(f"NZL, column 'Date Joined': {problem}")


@pytest.mark.parametrize(
    ("settings", "columns", "message"),
    [
        pytest.param(
            NZL_SETTINGS,
            'Region = { field = "state" }\nProvince = { field = "state" }',
            "NZL, column 'Province': field 'state' is already mapped from column 'Region'",
            id="two-columns-for-one-field",
        ),
        pytest.param(
            NZL_SETTINGS,
            'ID = { field = "member_id", date_format = "MMDDYYYY" }',
            "NZL, column 'ID': a date format on 'member_id', which is not a date field",
            id="date-format-on-a-text-field",
        ),
        pytest.param(
            NZL_SETTINGS.replace("csv", "parquet"),
            'Region = { field = "state" }',
            "NZL: unknown format 'parquet'",
            id="unknown-format",
        ),
        pytest.param(
            NZL_SETTINGS.replace('"source"', '"local"'),
            'Region = { field = "state" }',
            "NZL: unknown key_scope 'local'",
            id="unknown-key-scope",
        ),
        pytest.param(
            NZL_SETTINGS.replace("country", "contry"),
            'Region = { field = "state" }',
            "NZL: unknown key 'contry'",
            id="misspelt-source-key",
        ),
        pytest.param(
            'format = "csv"',
            'Region = { field = "state" }',
            "NZL: missing key 'key_scope'",
            id="missing-source-key",
        ),
        pytest.param(
            NZL_SETTINGS,
            'Region = { field = "state", mandatroy = true }',
            "NZL, column 'Region': unknown key 'mandatroy'",
            id="misspelt-column-key",
        ),
        pytest.param(
            NZL_SETTINGS,
            "Region = { mandatory = true }",
            "NZL, column 'Region': missing key 'field'",
            id="missing-column-key",
        ),
        pytest.param(
            NZL_SETTINGS,
            'Region = { field = "state", mandatory = "false" }',
            "NZL, column 'Region': mandatory must be true or false, without quotes",
            id="mandatory-in-quotes",
        ),
    ],
)
def test_t082_given_an_unusable_config_when_loaded_then_config_error_says_where(
    settings: str, columns: str, message: str, tmp_path: Path
) -> None:
    with pytest.raises(ConfigError) as error:
        load_nzl(tmp_path, columns, settings)

    assert str(error.value) == message


@pytest.mark.parametrize(
    ("settings", "columns", "missing"),
    [
        pytest.param(
            NZL_SETTINGS,
            'Name = { field = "member_name", mandatory = true }\n'
            'ID = { field = "member_id", mandatory = true }',
            "enrollment_date",
            id="member-source",
        ),
        pytest.param(
            'format = "json"\nkey_scope = "global"',
            'member = { field = "member_id", mandatory = true }\n'
            'txn = { field = "txn_id", mandatory = true }',
            "feed_date, miles_redeemed, txn_date",
            id="redemption-source",
        ),
    ],
)
def test_t088_given_no_column_for_a_mandatory_field_when_loaded_then_config_error_names_it(
    settings: str, columns: str, missing: str, tmp_path: Path
) -> None:
    with pytest.raises(ConfigError) as error:
        load_nzl(tmp_path, columns, settings)

    assert str(error.value) == f"NZL: no column maps to a mandatory field: {missing}"


MEMBER_COLUMNS = (
    'Name = { field = "member_name", mandatory = true }\n'
    'ID = { field = "member_id", mandatory = true }\n'
    'Joined = { field = "enrollment_date", mandatory = true, date_format = "MMDDYYYY" }'
)


@pytest.mark.parametrize(
    ("settings", "columns", "message"),
    [
        pytest.param(
            NZL_SETTINGS,
            'ID = { field = "member_id" }',
            "NZL, column 'ID': 'member_id' needs mandatory = true",
            id="a-mandatory-field-not-marked-so",
        ),
        pytest.param(
            NZL_SETTINGS,
            'ID = "member_id"',
            "NZL, column 'ID': not a table",
            id="a-column-without-settings",
        ),
        pytest.param(
            NZL_SETTINGS.replace('"NZL"', "554"),
            MEMBER_COLUMNS,
            "NZL: country must be text",
            id="a-numeric-country",
        ),
        pytest.param(
            NZL_SETTINGS.replace('country = "NZL"', ""),
            MEMBER_COLUMNS,
            "NZL: no country, and no column maps to it",
            id="no-country-at-all",
        ),
        pytest.param(
            NZL_SETTINGS,
            MEMBER_COLUMNS + '\nCountry = { field = "country" }',
            "NZL: a country, and a column that maps to it: which one routes a record?",
            id="two-countries",
        ),
    ],
)
def test_t092_given_a_config_that_would_misroute_when_loaded_then_config_error_says_why(
    settings: str, columns: str, message: str, tmp_path: Path
) -> None:
    with pytest.raises(ConfigError) as error:
        load_nzl(tmp_path, columns, settings)

    assert str(error.value) == message


def test_t092_given_a_file_that_is_not_toml_when_loaded_then_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not valid TOML"):
        load_nzl(tmp_path, MEMBER_COLUMNS + "\nID = 1")


def test_t035_given_an_ambiguous_source_id_when_loaded_then_config_error(tmp_path: Path) -> None:
    sources_toml = tmp_path / "sources.toml"
    sources_toml.write_text(
        f'["N:Z"]\n{NZL_SETTINGS}\n["N:Z".columns]\n{MEMBER_COLUMNS}\n', encoding="utf-8"
    )

    with pytest.raises(ConfigError, match="^N:Z: ':' separates"):
        load_sources(sources_toml)
