"""SQL generated from the seeds."""

import csv
import shutil
from pathlib import Path

import pytest

from skypoints.config import ConfigError
from skypoints.render import REFERENCE_TABLES, SEEDS_DIR, render_reference_data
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
