"""The command line interface."""

import functools
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from skypoints.cli import main
from skypoints.pipeline import run_delivery
from support import DEMO_DELIVERIES, LOSE_A_MEMBER, break_staging, write_delivery

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


def test_t001_given_installed_package_when_version_requested_then_prints_it_and_exits_0(
    tmp_path: Path,
) -> None:
    expected_version = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]

    # Run outside the repo, so only an installed package can be found.
    result = subprocess.run(
        [sys.executable, "-m", "skypoints", "--version"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert (result.returncode, result.stdout.strip()) == (0, f"skypoints {expected_version}"), (
        result.stderr
    )


def test_t080_given_a_used_database_when_the_demo_runs_then_it_starts_afresh_and_shows_each_step(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "out" / "demo.duckdb"
    assert main(["run", str(DEMO_DELIVERIES[1]), "--database", str(database)]) == 0
    capsys.readouterr()

    exit_code = main(["demo", "--database", str(database)])

    output = capsys.readouterr().out
    assert exit_code == 0
    steps = [line for line in output.splitlines() if line.startswith("=== ")]
    assert [step.split(":")[0] for step in steps] == [
        "=== 1. members-20220913",
        "=== 2. members-20220914",
        "=== 3. redemptions-20240115",
        "=== 4. redemptions-20240116",
        "=== 5. members-20220913 again",
    ]
    for run_id in ("R0001", "R0002", "R0003", "R0004", "R0005"):
        assert f"Run {run_id}: SUCCEEDED" in output
    for expected in (
        "core.table_philippines",
        "core.v_redemption_member",
        "2021-13-13",  # the quarantined record
        "4 files skipped, already loaded",
        "Nothing was written.",
    ):
        assert expected in output
    # Elena's row, before and after she moves.
    lines = [" ".join(line.split()) for line in output.splitlines()]
    elena = [line for line in lines if line.startswith("GLOBAL:223457 Elena")]
    assert elena[0].startswith("GLOBAL:223457 Elena GLD CA USA")
    assert elena[1].startswith("GLOBAL:223457 Elena PLT MH IND")
    assert output.isascii()


def test_t080_given_a_loaded_delivery_when_a_table_is_shown_then_its_rows_are_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = str(tmp_path / "db.duckdb")
    main(["run", str(DEMO_DELIVERIES[0]), "--database", database])
    capsys.readouterr()

    assert main(["show", "core.table_canada", "--database", database]) == 0

    output = capsys.readouterr().out
    assert "GLOBAL:22345  Nora" in output
    assert "1 row" in output


@pytest.mark.parametrize("name", ["core.no_such_table", "core.table_india; DROP TABLE x", "x"])
def test_t080_given_no_such_table_when_shown_then_an_error_and_exit_1(
    name: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = str(tmp_path / "db.duckdb")
    main(["run", str(DEMO_DELIVERIES[0]), "--database", database])

    assert main(["show", name, "--database", database]) == 1

    assert f"No table or view named {name}" in capsys.readouterr().err


def test_t080_given_a_delivery_that_cannot_run_when_run_then_the_reason_is_printed_and_exit_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    control = write_delivery(tmp_path, "d1", {"USA.csv": ("USA", "")}, feed="redemptions")

    exit_code = main(["run", str(control), "--database", str(tmp_path / "db.duckdb")])

    assert exit_code == 1
    assert "USA.csv" in capsys.readouterr().err


def test_t080_given_a_database_when_reset_then_its_file_is_removed(tmp_path: Path) -> None:
    database = tmp_path / "db.duckdb"
    main(["run", str(DEMO_DELIVERIES[0]), "--database", str(database)])

    assert main(["reset", "--database", str(database)]) == 0

    assert not database.exists()
    assert main(["reset", "--database", str(database)]) == 0


def test_t080_given_no_command_when_run_then_the_help_is_printed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main([]) == 0

    assert "demo" in capsys.readouterr().out


@pytest.fixture
def staging_loses_a_member(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every delivery run on SQL that loses a staged member, so reconciliation rejects it."""
    broken = functools.partial(run_delivery, sql_dir=break_staging(tmp_path, LOSE_A_MEMBER))
    monkeypatch.setattr("skypoints.cli.run_delivery", broken)


@pytest.mark.usefixtures("staging_loses_a_member")
def test_t100_given_a_rejected_run_when_printed_then_it_says_why_and_that_nothing_was_published(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main(["run", str(DEMO_DELIVERIES[0]), "--database", str(tmp_path / "db.duckdb")])

    output = capsys.readouterr().out
    assert exit_code == 1
    assert "Run R0001: REJECTED" in output
    assert "Nothing beyond landing was published" in output
    assert "DQ-22 FLAT: data records 5, candidates 5, staged 4, quarantined 0" in output
    assert "loaded" not in output
    assert "None" not in output


@pytest.mark.usefixtures("staging_loses_a_member")
def test_t100_given_a_step_that_is_rejected_when_the_demo_runs_then_it_stops_with_exit_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["demo", "--database", str(tmp_path / "db.duckdb")]) == 1

    assert "=== 2." not in capsys.readouterr().out


def test_t100_given_no_database_when_a_table_is_shown_then_it_says_to_run_the_demo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "db.duckdb"

    assert main(["show", "core.table_india", "--database", str(database)]) == 1

    assert "python tasks.py demo" in capsys.readouterr().err
    assert not database.exists()


def test_t100_given_all_columns_when_a_table_is_shown_then_the_audit_columns_are_there(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = str(tmp_path / "db.duckdb")
    main(["run", str(DEMO_DELIVERIES[0]), "--database", database])
    capsys.readouterr()

    main(["show", "core.table_canada", "--database", database])
    main(["show", "core.table_canada", "--database", database, "--all-columns"])

    without, with_all = capsys.readouterr().out.split("core.table_canada: 1 row")[1:]
    assert "record_hash" not in without
    assert "record_hash" in with_all


def test_t100_given_a_database_that_is_in_use_when_run_then_an_error_and_no_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise PermissionError("the file is being used by another process")

    monkeypatch.setattr(Path, "unlink", refuse)

    assert main(["demo", "--database", str(tmp_path / "db.duckdb")]) == 1

    assert "being used by another process" in capsys.readouterr().err


def test_t100_given_a_bad_config_when_run_then_the_reason_is_printed_and_exit_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "sources.toml"
    config.write_text("[NZL]\n", encoding="utf-8")
    monkeypatch.setattr(
        "skypoints.cli.run_delivery", functools.partial(run_delivery, config_path=config)
    )

    exit_code = main(["run", str(DEMO_DELIVERIES[0]), "--database", str(tmp_path / "db.duckdb")])

    assert exit_code == 1
    assert "NZL: missing key" in capsys.readouterr().err
