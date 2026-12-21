"""The command line interface, run as a user runs it: in a separate process."""

import subprocess
import sys
import tomllib
from pathlib import Path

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
