"""Country tables: exactly the current members of each country, refreshed on every run."""

import shutil
from pathlib import Path

import duckdb
import pytest

from skypoints.config import ConfigError
from skypoints.db import SQL_DIR
from skypoints.pipeline import prepare, run_delivery
from skypoints.render import SEEDS_DIR
from skypoints.runlog import RunStatus
from support import DEMO_DELIVERIES, RUN_TS, connect, write_delivery

DELIVERY_1, DELIVERY_2 = DEMO_DELIVERIES[:2]
UNITED_KINGDOM = "GBR,United Kingdom,table_united_kingdom"
AFTER_DELIVERY_1 = {
    "table_australia": ["AUS:1", "AUS:3", "GLOBAL:2256"],
    "table_canada": ["GLOBAL:22345"],
    "table_india": ["GLOBAL:223458", "IND:1", "IND:2", "IND:3"],
    "table_philippines": ["GLOBAL:223459"],
    "table_united_states": ["GLOBAL:223457", "USA:1", "USA:2", "USA:3"],
}


def read_country_tables(con: duckdb.DuckDBPyConnection) -> dict[str, list[str]]:
    """Read the member keys of every country table."""
    tables = con.execute("SELECT table_name FROM ref.country ORDER BY table_name").fetchall()
    return {
        table: [
            key
            for (key,) in con.execute(
                f"SELECT member_key FROM core.{table} ORDER BY member_key"
            ).fetchall()
        ]
        for (table,) in tables
    }


def read_counts(con: duckdb.DuckDBPyConnection, run_id: str) -> dict[str, tuple[int, int, int]]:
    """Read the rows that a run inserted, updated and deleted in each country table."""
    rows = con.execute(
        "SELECT table_name, rows_inserted, rows_updated, rows_deleted FROM control.run_layer_count"
        " WHERE run_id = ? AND table_name LIKE 'core.table%'",
        [run_id],
    ).fetchall()
    return {table.removeprefix("core."): tuple(counts) for table, *counts in rows}


def copy_seeds(tmp_path: Path, *countries: str) -> Path:
    """Copy the seeds, with rows added to the countries."""
    seeds_dir = tmp_path / "seeds"
    shutil.copytree(SEEDS_DIR, seeds_dir)
    with (seeds_dir / "country.csv").open("a", encoding="utf-8") as file:
        file.writelines(f"{country}\n" for country in countries)
    return seeds_dir


def test_t060_given_delivery_1_when_run_then_each_table_holds_its_countrys_members() -> None:
    con = connect()

    run_delivery(con, DELIVERY_1, RUN_TS)

    assert read_country_tables(con) == AFTER_DELIVERY_1
    # Each table is an exact copy of the conformed rows, column by column.
    for iso3, table in con.execute("SELECT iso3, table_name FROM ref.country").fetchall():
        conformed = con.execute(
            "SELECT * FROM core.member_current WHERE country_code = ? ORDER BY member_key", [iso3]
        ).fetchall()
        assert con.execute(f"SELECT * FROM core.{table} ORDER BY 1").fetchall() == conformed


def test_t061_given_elena_moves_to_india_when_run_then_she_leaves_the_united_states() -> None:
    con = connect()
    run_delivery(con, DELIVERY_1, RUN_TS)

    run_delivery(con, DELIVERY_2, RUN_TS)

    elena = "GLOBAL:223457"
    assert read_country_tables(con) == AFTER_DELIVERY_1 | {
        "table_india": [elena, *AFTER_DELIVERY_1["table_india"]],
        "table_united_states": ["USA:1", "USA:2", "USA:3"],
    }
    # Every other row is updated, because its as_of_date moved.
    assert read_counts(con, "R0002") == {
        "table_australia": (0, 3, 0),
        "table_canada": (0, 1, 0),
        "table_india": (1, 4, 0),
        "table_philippines": (0, 1, 0),
        "table_united_states": (0, 3, 1),
    }


def test_t062_given_a_new_seed_row_when_the_next_run_prepares_then_its_table_is_created(
    tmp_path: Path,
) -> None:
    con = connect()
    run_delivery(con, DELIVERY_1, RUN_TS)
    seeds_dir = copy_seeds(tmp_path, UNITED_KINGDOM)

    prepare(con, SQL_DIR, seeds_dir)

    assert con.execute("SELECT COUNT(*) FROM core.table_united_kingdom").fetchone() == (0,)


def test_t062_given_a_new_country_when_its_member_arrives_then_they_are_routed_there(
    tmp_path: Path,
) -> None:
    con = connect()
    header = "|H|Member_Name|Member_Id|Enrollment_Date|Country"
    files = {"new.txt": ("FLAT", f"{header}\n|D|Zoe|9|20200101|GBR\n")}

    run_delivery(
        con,
        write_delivery(tmp_path, "d1", files),
        RUN_TS,
        root=tmp_path,
        seeds_dir=copy_seeds(tmp_path, UNITED_KINGDOM),
    )

    assert read_country_tables(con)["table_united_kingdom"] == ["GLOBAL:9"]


@pytest.mark.parametrize(
    ("statement", "field", "detail"),
    [
        pytest.param(
            "DELETE FROM core.{{table_name}} WHERE member_key = 'IND:1';",
            "table_india",
            "conformed 4, country table 3",
            id="a-member-missing-from-their-table",
        ),
        pytest.param(
            "UPDATE core.member_current SET country_code = 'XYZ' WHERE member_key = 'IND:1';",
            "country_code",
            "1 member in XYZ, which has no table",
            id="a-country-without-a-table",
        ),
    ],
)
def test_t052_given_a_member_not_in_a_country_table_when_the_run_ends_then_it_is_rejected(
    statement: str, field: str, detail: str, tmp_path: Path
) -> None:
    con = connect()
    sql_dir = tmp_path / "sql"
    shutil.copytree(SQL_DIR, sql_dir)
    template = sql_dir / "55_country_table_refresh.template.sql"
    text = template.read_text(encoding="utf-8")
    template.write_text(
        text.replace("-- DQ-22:", f"{statement}\n-- DQ-22:"), encoding="utf-8", newline="\n"
    )

    result = run_delivery(con, DELIVERY_1, RUN_TS, sql_dir=sql_dir)

    assert result.status is RunStatus.REJECTED
    found = con.execute(
        "SELECT rule_id, field, raw_value FROM dq.dq_result WHERE action = 'reject'"
    ).fetchall()
    assert ("DQ-22", field, detail) in found
    assert con.execute("SELECT COUNT(*) FROM core.table_india").fetchone() == (0,)


def test_t097_given_an_apostrophe_in_a_country_name_when_run_then_its_table_is_created(
    tmp_path: Path,
) -> None:
    con = connect()
    seeds_dir = copy_seeds(tmp_path, "CIV,Côte d'Ivoire,table_ivory_coast")

    result = run_delivery(con, DELIVERY_1, RUN_TS, seeds_dir=seeds_dir)

    assert result.status is RunStatus.SUCCEEDED
    assert read_country_tables(con)["table_ivory_coast"] == []


@pytest.mark.parametrize(
    "replacement", ["IND,India,table_bharat\n", ""], ids=["renamed", "removed"]
)
def test_t097_given_a_country_table_that_the_seeds_no_longer_list_when_run_then_an_error_names_it(
    replacement: str, tmp_path: Path
) -> None:
    con = connect()
    run_delivery(con, DELIVERY_1, RUN_TS)
    seeds_dir = copy_seeds(tmp_path)
    seed = seeds_dir / "country.csv"
    text = seed.read_text(encoding="utf-8").replace("IND,India,table_india\n", replacement)
    seed.write_text(text, encoding="utf-8")

    # Its members would stay there, frozen, while the new table gets them too.
    with pytest.raises(ConfigError, match=r"core\.table_india still holds 4 members"):
        run_delivery(con, DELIVERY_2, RUN_TS, seeds_dir=seeds_dir)

    assert con.execute("SELECT run_id FROM control.run_log").fetchall() == [("R0001",)]
    assert con.execute("SELECT COUNT(*) FROM ref.country WHERE iso3 = 'IND'").fetchone() == (1,)


def test_t098_given_an_empty_country_table_that_is_no_longer_listed_when_run_then_it_succeeds(
    tmp_path: Path,
) -> None:
    con = connect()
    prepare(con, SQL_DIR, copy_seeds(tmp_path, UNITED_KINGDOM))

    assert run_delivery(con, DELIVERY_1, RUN_TS).status is RunStatus.SUCCEEDED
