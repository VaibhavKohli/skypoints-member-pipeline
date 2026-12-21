"""Task runner: `python tasks.py setup|check|demo|clean`, the same on Windows, Linux and macOS.

Standard library only. It calls the virtual environment's interpreter directly, so nothing needs
activating (docs/design.md §19).
"""

from __future__ import annotations  # so that an older Python reaches setup's version message

import argparse
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

MIN_PYTHON = (3, 11)  # the same floor as requires-python in pyproject.toml
ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")

CHECKS = (
    ("ruff check", ["ruff", "check", "."]),
    ("ruff format --check", ["ruff", "format", "--check", "."]),
    ("mypy", ["mypy"]),
    ("pytest", ["pytest"]),
)


def run_module(args: list[str]) -> int:
    """Run `python -m <args>` with the virtual environment's Python, from the repo root."""
    return subprocess.run([str(VENV_PYTHON), "-m", *args], cwd=ROOT, check=False).returncode


def venv_is_usable() -> bool:
    """Whether .venv has a supported Python and pip. An interrupted setup leaves it without pip."""
    if not VENV_PYTHON.exists():
        return False
    probe = f"import sys, pip; sys.exit(sys.version_info < {MIN_PYTHON})"
    command = [str(VENV_PYTHON), "-c", probe]
    return subprocess.run(command, capture_output=True, check=False).returncode == 0


def setup() -> int:
    """Create .venv, or rebuild an unusable one, and install the package and its pinned tools."""
    if sys.version_info < MIN_PYTHON:
        required = ".".join(map(str, MIN_PYTHON))
        print(f"Python {required} or later is needed; this is {sys.version}", file=sys.stderr)
        return 1
    if not venv_is_usable():
        print(f"Creating {VENV}", flush=True)
        create = [sys.executable, "-m", "venv", "--clear", str(VENV)]
        if subprocess.run(create, check=False).returncode != 0:
            print("Could not create .venv. Fix the error above and retry.", file=sys.stderr)
            return 1
    return run_module(["pip", "install", "--disable-pip-version-check", "--editable", ".[dev]"])


def check() -> int:
    """Run every lint, type and test check, even after a failure, and list the ones that failed."""
    if not VENV_PYTHON.exists():
        print("No .venv found. Run `python tasks.py setup` first.", file=sys.stderr)
        return 1
    failed = []
    for name, args in CHECKS:
        print(f"== {name}", flush=True)
        if run_module(args) != 0:
            failed.append(name)
    print(f"FAILED: {', '.join(failed)}" if failed else "All checks passed.", flush=True)
    return 1 if failed else 0


def demo() -> int:
    """Run the demo deliveries on a fresh local database and print the results (DEMO.md)."""
    if not VENV_PYTHON.exists():
        print("No .venv found. Run `python tasks.py setup` first.", file=sys.stderr)
        return 1
    return run_module(["skypoints", "demo"])


def clean() -> int:
    """Remove out/ and the tool caches. .venv stays."""
    caches = [ROOT / name for name in ("out", ".pytest_cache", ".mypy_cache", ".ruff_cache")]
    for source_dir in (ROOT / "src", ROOT / "tests"):
        caches.extend(source_dir.rglob("__pycache__"))
    for path in caches:
        if path.exists():
            print(f"Removing {path.relative_to(ROOT)}")
            shutil.rmtree(path)
    return 0


TASKS: dict[str, Callable[[], int]] = {
    "setup": setup,
    "check": check,
    "demo": demo,
    "clean": clean,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="SkyPoints task runner.")
    parser.add_argument("task", choices=TASKS)
    return TASKS[parser.parse_args().task]()


if __name__ == "__main__":
    raise SystemExit(main())
