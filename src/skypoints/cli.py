"""Command line interface: `python -m skypoints`."""

import argparse
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

from skypoints.db import SQL_DIR
from skypoints.render import SEEDS_DIR, render_snowflake_files


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m skypoints", description="SkyPoints member pipeline."
    )
    parser.add_argument("--version", action="version", version=f"skypoints {version('skypoints')}")
    commands = parser.add_subparsers(dest="command", metavar="command")
    render = commands.add_parser(
        "render-snowflake", help="write the SQL generated from seeds/ and the templates"
    )
    render.add_argument("--sql-dir", type=Path, default=SQL_DIR, help="default: sql/")
    arguments = parser.parse_args(argv)

    if arguments.command == "render-snowflake":
        return render_snowflake(arguments.sql_dir)
    parser.print_help()
    return 0


def render_snowflake(sql_dir: Path) -> int:
    """Write the generated SQL files."""
    for name, sql in render_snowflake_files(sql_dir, SEEDS_DIR).items():
        (sql_dir / name).write_text(sql, encoding="utf-8", newline="\n")
        print(f"Wrote {sql_dir / name}")
    return 0
