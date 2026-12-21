"""The task runner. CI trusts `python tasks.py check` to fail when any tool fails."""

import runpy
import subprocess
import sys
from pathlib import Path

import pytest

TASKS_PY = Path(__file__).parents[1] / "tasks.py"
ALL_TOOLS = ["ruff check .", "ruff format --check .", "mypy", "pytest"]


def run_check(
    monkeypatch: pytest.MonkeyPatch, *, venv_exists: bool = True, failing_tool: str | None = None
) -> tuple[object, list[str]]:
    """Run `tasks.py check` with fake tools. Returns its exit code and the tools it ran."""
    tools_run: list[str] = []

    def fake_run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        tool = " ".join(command[2:])  # after `<python> -m`
        tools_run.append(tool)
        return subprocess.CompletedProcess(command, returncode=1 if tool == failing_tool else 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(Path, "exists", lambda _: venv_exists)
    monkeypatch.setattr(sys, "argv", ["tasks.py", "check"])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(TASKS_PY), run_name="__main__")
    return exit_info.value.code, tools_run


@pytest.mark.parametrize("failing_tool", ALL_TOOLS)
def test_t081_given_one_failing_tool_when_check_runs_then_the_rest_still_run_and_it_exits_1(
    failing_tool: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run_check(monkeypatch, failing_tool=failing_tool) == (1, ALL_TOOLS)


@pytest.mark.parametrize(
    ("venv_exists", "outcome"),
    [
        pytest.param(True, (0, ALL_TOOLS), id="every-tool-passes"),
        pytest.param(False, (1, []), id="no-venv"),
    ],
)
def test_t085_given_no_failing_tool_when_check_runs_then_it_exits_0_only_if_the_tools_ran(
    venv_exists: bool, outcome: tuple[int, list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run_check(monkeypatch, venv_exists=venv_exists) == outcome


def test_t080_given_the_demo_task_when_run_then_it_runs_the_demo_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands: list[list[str]] = []

    def fake_run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        commands.append(command[1:])
        return subprocess.CompletedProcess(command, returncode=3)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(Path, "exists", lambda _: True)
    monkeypatch.setattr(sys, "argv", ["tasks.py", "demo"])

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(TASKS_PY), run_name="__main__")

    assert commands == [["-m", "skypoints", "demo"]]
    assert exit_info.value.code == 3
