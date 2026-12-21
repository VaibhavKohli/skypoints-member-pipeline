"""Command line interface: `python -m skypoints`.

The only module that prints, and that reads the clock. `show` and `demo` print table contents, so
use them on demo data only (docs/design.md §21).
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from io import TextIOWrapper
from pathlib import Path

import duckdb

from skypoints.config import ROOT, ConfigError
from skypoints.control import DeliveryError
from skypoints.db import SQL_DIR, connect
from skypoints.pipeline import run_delivery
from skypoints.render import SEEDS_DIR, render_snowflake_files
from skypoints.runlog import RunStatus

DATABASE = ROOT / "out" / "skypoints.duckdb"
DEMO_DIR = ROOT / "data" / "demo"

# What `show` and `demo` print of a member table. --all-columns prints the rest.
MEMBER_COLUMNS = (
    "member_key",
    "member_name",
    "tier_code",
    "state",
    "country_code",
    "dob",
    "age",
    "last_flight_date",
    "stale_member",
    "as_of_date",
)
VIEW_COLUMNS = (
    "txn_id",
    "miles_redeemed",
    "status",
    "member_key",
    "member_name",
    "tier_code",
    "country_name",
    "table_name",
    "is_orphan",
)
QUARANTINE_COLUMNS = (
    "record_key",
    "rule_id",
    "reason_code",
    "field",
    "raw_value",
    "source_file",
    "file_row_number",
)


@dataclass(frozen=True)
class DemoStep:
    """One delivery of the demo: what to look for, and the tables that show it."""

    delivery: str
    title: str
    look_for: str
    tables: tuple[str, ...]


DEMO_STEPS = (
    DemoStep(
        "members_20220913",
        "members-20220913: three sample files and the brief's flat file",
        "14 records become 13 members in five country tables. Jonnathan is quarantined.\n"
        "Vikas isn't stale: his last flight was exactly 90 days ago.",
        (
            "dq.quarantine",
            "core.table_australia",
            "core.table_canada",
            "core.table_india",
            "core.table_philippines",
            "core.table_united_states",
        ),
    ),
    DemoStep(
        "members_20220914",
        "members-20220914: one day later, one record",
        "Elena moves from the United States to India.\n"
        "Vikas turns stale, with no new record of his own.",
        ("core.table_india", "core.table_united_states"),
    ),
    DemoStep(
        "redemptions_20240115",
        "redemptions-20240115: the brief's JSON",
        "Elena's two redemptions join to her current country, India. RX10092 is PENDING.",
        ("core.v_redemption_member",),
    ),
    DemoStep(
        "redemptions_20240116",
        "redemptions-20240116: an update to one transaction",
        "RX10092 is now COMPLETED, and still one row.",
        ("core.v_redemption_member",),
    ),
    DemoStep(
        "members_20220913",
        "members-20220913 again: a re-run",
        "Every file is skipped, and no row changes.",
        (),
    ),
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m skypoints", description="SkyPoints member pipeline."
    )
    parser.add_argument("--version", action="version", version=f"skypoints {version('skypoints')}")
    commands = parser.add_subparsers(dest="command", metavar="command")

    with_database = argparse.ArgumentParser(add_help=False)
    with_database.add_argument(
        "--database", type=Path, default=DATABASE, help="default: out/skypoints.duckdb"
    )
    run = commands.add_parser("run", parents=[with_database], help="run one delivery")
    run.add_argument("control_file", type=Path, help="the delivery's control.json")
    show = commands.add_parser("show", parents=[with_database], help="print a table or view")
    show.add_argument("table", help="for example core.table_india")
    show.add_argument("--all-columns", action="store_true", help="also print the audit columns")
    commands.add_parser("demo", parents=[with_database], help="reset, then run the demo")
    commands.add_parser("reset", parents=[with_database], help="delete the local database")
    render = commands.add_parser(
        "render-snowflake", help="write the SQL generated from seeds/ and the templates"
    )
    render.add_argument("--sql-dir", type=Path, default=SQL_DIR, help="default: sql/")
    arguments = parser.parse_args(argv)

    if isinstance(sys.stdout, TextIOWrapper):  # a console that can't show a character escapes it
        sys.stdout.reconfigure(errors="backslashreplace")
    actions: dict[str, Callable[[], int]] = {
        "run": lambda: run_one(arguments.database, arguments.control_file.resolve()),
        "show": lambda: show_table(arguments.database, arguments.table, arguments.all_columns),
        "demo": lambda: run_demo(arguments.database),
        "reset": lambda: reset(arguments.database),
        "render-snowflake": lambda: render_snowflake(arguments.sql_dir),
    }
    if arguments.command is None:
        parser.print_help()
        return 0
    try:
        return actions[arguments.command]()
    except (ConfigError, DeliveryError) as error:
        print(f"Stopped, and nothing was loaded: {error}", file=sys.stderr)
        return 1
    except (PermissionError, duckdb.IOException) as error:  # another program has it open
        print(f"Can't open the database: {error}", file=sys.stderr)
        return 1


def run_one(database: Path, control_file: Path) -> int:
    """Run one delivery and print its summary. A rejected run exits with 1."""
    with closing(connect(database)) as con:
        result = run_delivery(con, control_file, datetime.now(UTC))
        print_run(con, result.run_id)
    return 0 if result.status is RunStatus.SUCCEEDED else 1


def show_table(database: Path, name: str, all_columns: bool) -> int:
    """Print one table or view."""
    if not database.exists():
        print(f"No database at {database}. Run `python tasks.py demo` first.", file=sys.stderr)
        return 1
    with closing(connect(database)) as con:
        known = con.execute(
            "SELECT table_schema || '.' || table_name FROM information_schema.tables"
        ).fetchall()
        if (name,) not in known:
            print(f"No table or view named {name} in {database}.", file=sys.stderr)
            return 1
        print_table(con, name, all_columns=all_columns)
    return 0


def run_demo(database: Path) -> int:
    """Run the demo deliveries in order on an empty database, and print what each one changed."""
    reset(database)
    with closing(connect(database)) as con:
        for number, step in enumerate(DEMO_STEPS, start=1):
            print(f"\n=== {number}. {step.title}\n\n{step.look_for}\n")
            result = run_delivery(con, DEMO_DIR / step.delivery / "control.json", datetime.now(UTC))
            print_run(con, result.run_id)
            if result.status is not RunStatus.SUCCEEDED:
                return 1
            for table in step.tables:
                print()
                print_table(con, table)
    print(f"\nThe database is {database}. To look at a table:")
    print(f"  {sys.executable} -m skypoints show core.member_current")
    return 0


def reset(database: Path) -> int:
    """Delete the local database, if there is one."""
    database.unlink(missing_ok=True)
    return 0


def render_snowflake(sql_dir: Path) -> int:
    """Write the generated SQL files."""
    for name, sql in render_snowflake_files(sql_dir, SEEDS_DIR).items():
        (sql_dir / name).write_text(sql, encoding="utf-8", newline="\n")
        print(f"Wrote {sql_dir / name}")
    return 0


def print_run(con: duckdb.DuckDBPyConnection, run_id: str) -> None:
    """Print a run's log: its status, its files, the rows it wrote and what the rules found."""
    log = con.execute(
        "SELECT status, feed, date_advanced, feed_business_date FROM control.run_log"
        " WHERE run_id = ?",
        [run_id],
    ).fetchall()
    ((status, feed, date_advanced, feed_date),) = log
    print(f"Run {run_id}: {status}.")
    if feed_date is not None:
        moved = "moved to" if date_advanced else "stays at"
        print(f"The {feed} business date {moved} {feed_date}.")

    files = con.execute(
        "SELECT source_id, status, reason_code, data_records FROM control.run_file"
        " WHERE run_id = ? ORDER BY source_id",
        [run_id],
    ).fetchall()
    loaded = [f"{source} {records}" for source, state, _, records in files if state == "LOADED"]
    rejected = [f"{source} ({why})" for source, state, why, _ in files if state == "REJECTED"]
    skipped = len(files) - len(loaded) - len(rejected)
    if status == RunStatus.REJECTED:
        print("Nothing beyond landing was published, because the counts don't reconcile:")
        for rule, source, table, detail in con.execute(
            "SELECT rule_id, source_id, field, raw_value FROM dq.dq_result WHERE run_id = ?"
            " AND rule_id IN ('DQ-22', 'DQ-23') ORDER BY ALL",
            [run_id],
        ).fetchall():
            print(f"  {rule} {source or table}: {detail}")
    elif loaded:
        print(f"Data records loaded: {', '.join(loaded)}.")
    if rejected:
        print(f"Files rejected: {', '.join(rejected)}.")
    if skipped:
        print(f"{skipped} files skipped, already loaded.")

    written = con.execute(
        "SELECT table_name, rows_inserted, rows_updated, rows_deleted"
        " FROM control.run_layer_count WHERE run_id = ?"
        " AND rows_inserted + rows_updated + rows_deleted > 0 ORDER BY table_name",
        [run_id],
    ).fetchall()
    if written:
        print("\nRows written")
        print_rows(["table", "inserted", "updated", "deleted"], written)
    else:
        print("\nNothing was written.")

    found = con.execute(
        "SELECT rule_id, rule_name, action, result_count FROM dq.dq_summary WHERE run_id = ?"
        " AND result_count > 0 ORDER BY rule_id",
        [run_id],
    ).fetchall()
    rules = con.execute("SELECT COUNT(*) FROM dq.dq_summary WHERE run_id = ?", [run_id]).fetchall()
    ((rule_count,),) = rules
    if found:
        print(f"\nData quality: {len(found)} of the {rule_count} rules found something")
        print_rows(["rule", "what it found", "action", "count"], found)
    else:
        print(f"\nData quality: none of the {rule_count} rules found anything.")


def print_table(con: duckdb.DuckDBPyConnection, name: str, *, all_columns: bool = False) -> None:
    """Print a table or view: the columns that matter most, unless all of them are asked for."""
    columns = "*"
    if not all_columns:
        if name == "core.v_redemption_member":
            columns = ", ".join(VIEW_COLUMNS)
        elif name == "dq.quarantine":
            columns = ", ".join(QUARANTINE_COLUMNS)
        elif name == "core.member_current" or name.startswith("core.table_"):
            columns = ", ".join(MEMBER_COLUMNS)
    result = con.execute(f"SELECT {columns} FROM {name} ORDER BY ALL")
    header = [column[0] for column in result.description or []]
    rows = result.fetchall()
    print(f"{name}: {len(rows)} {'row' if len(rows) == 1 else 'rows'}")
    if rows:
        print_rows(header, rows)


def print_rows(header: Sequence[str], rows: Sequence[tuple[object, ...]]) -> None:
    """Print rows in aligned columns. A missing value shows as a dash."""
    texts = [["-" if value is None else str(value) for value in row] for row in rows]
    widths = [max(map(len, column)) for column in zip(header, *texts, strict=True)]
    for row in ([*header], ["-" * width for width in widths], *texts):
        cells = (cell.ljust(width) for cell, width in zip(row, widths, strict=True))
        print("  " + "  ".join(cells).rstrip())
