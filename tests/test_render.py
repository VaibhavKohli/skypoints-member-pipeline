"""SQL generated from the seeds."""

import csv
import shutil
from pathlib import Path

import pytest

from skypoints.cli import main
from skypoints.config import ConfigError
from skypoints.db import SQL_DIR
from skypoints.render import (
    REFERENCE_TABLES,
    SEEDS_DIR,
    render_reference_data,
    render_snowflake_files,
)
from support import new_database


def test_t045_given_the_seeds_when_loaded_twice_then_the_ref_tables_equal_them() -> None:
    con = new_database()

    con.execute(render_reference_data())

    for table in REFERENCE_TABLES:
        with (SEEDS_DIR / f"{table}.csv").open(encoding="utf-8", newline="") as file:
            _, *rows = csv.reader(file)
        loaded = con.execute(f"SELECT * FROM ref.{table}").fetchall()
        assert sorted(loaded) == sorted(tuple(row) for row in rows)


def test_t045_given_a_seed_row_with_a_gap_when_rendered_then_an_error_names_the_file(
    tmp_path: Path,
) -> None:
    shutil.copytree(SEEDS_DIR, tmp_path, dirs_exist_ok=True)
    (tmp_path / "country_alias.csv").write_text("alias,iso3\nAU,\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="country_alias"):
        render_reference_data(tmp_path)


@pytest.mark.parametrize(
    ("row", "problem"),
    [
        pytest.param("GBR,United Kingdom,table_uk; DROP", "table_uk; DROP", id="not-a-table-name"),
        pytest.param("gb,United Kingdom,table_uk", "gb", id="not-an-iso3-code"),
        pytest.param("IND,Bharat,table_bharat", "IND", id="a-country-twice"),
        pytest.param("GBR,United Kingdom,table_india", "table_india", id="a-table-twice"),
    ],
)
def test_t063_given_an_unusable_country_seed_when_rendered_then_an_error_names_it(
    row: str, problem: str, tmp_path: Path
) -> None:
    shutil.copytree(SEEDS_DIR, tmp_path, dirs_exist_ok=True)
    with (tmp_path / "country.csv").open("a", encoding="utf-8") as file:
        file.write(f"{row}\n")

    with pytest.raises(ConfigError, match=problem):
        render_snowflake_files(SQL_DIR, tmp_path)


def test_t063_given_an_alias_for_no_country_when_rendered_then_an_error_names_it(
    tmp_path: Path,
) -> None:
    shutil.copytree(SEEDS_DIR, tmp_path, dirs_exist_ok=True)
    (tmp_path / "country_alias.csv").write_text("alias,iso3\nUK,GBR\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="GBR"):
        render_snowflake_files(SQL_DIR, tmp_path)


def test_t063_given_the_committed_files_when_rendered_again_then_they_are_the_same() -> None:
    rendered = render_snowflake_files(SQL_DIR, SEEDS_DIR)

    assert list(rendered) == [
        "03_reference_data.sql",
        "51_country_tables_ddl.sql",
        "56_country_tables_refresh.sql",
    ]
    for name, sql in rendered.items():
        committed = SQL_DIR / name
        assert committed.exists(), f"{name}: run `python -m skypoints render-snowflake`"
        assert committed.read_text(encoding="utf-8") == sql, f"{name} is stale: render it again"
        assert "{{" not in sql


def test_t063_given_the_seeds_and_templates_when_the_command_runs_then_it_writes_the_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for template in SQL_DIR.glob("*.template.sql"):
        shutil.copy(template, tmp_path)

    exit_code = main(["render-snowflake", "--sql-dir", str(tmp_path)])

    assert exit_code == 0
    assert "56_country_tables_refresh.sql" in capsys.readouterr().out
    for name, sql in render_snowflake_files(SQL_DIR, SEEDS_DIR).items():
        assert (tmp_path / name).read_text(encoding="utf-8") == sql
