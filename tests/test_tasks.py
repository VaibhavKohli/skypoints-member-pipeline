"""The task runner. CI trusts `python tasks.py check` to fail when any tool fails."""

import runpy
import subprocess
import sys
from pathlib import Path

import pytest

TASKS_PY = Path(__file__).parents[1] / "tasks.py"
ALL_TOOLS = ["ruff check .", "ruff format --check .", "mypy", "pytest"]


@pytest.mark.parametrize("failing_tool", ALL_TOOLS)
def test_t081_given_one_failing_tool_when_check_runs_then_the_rest_still_run_and_it_exits_1(
    failing_tool: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools_run: list[str] = []

    def fake_run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        tool = " ".join(command[2:])  # after `<python> -m`
        tools_run.append(tool)
        return subprocess.CompletedProcess(command, returncode=1 if tool == failing_tool else 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(sys, "argv", ["tasks.py", "check"])

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(TASKS_PY), run_name="__main__")

    assert exit_info.value.code == 1
    assert tools_run == ALL_TOOLS
