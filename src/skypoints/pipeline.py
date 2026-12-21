"""One delivery, end to end (docs/design.md §4)."""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import duckdb

from skypoints.candidates import load_member_candidates, load_redemption_candidates
from skypoints.config import ROOT, ConfigError, load_sources
from skypoints.control import Feed
from skypoints.db import (
    SQL_DIR,
    LayerCounts,
    RowCounts,
    count_rows,
    create_tables,
    run_sql,
    run_sql_file,
    translate_ddl,
)
from skypoints.landing import InboxFile, land_delivery
from skypoints.render import (
    SEEDS_DIR,
    read_countries,
    render_country_ddl,
    render_country_refresh,
    render_reference_data,
)
from skypoints.runlog import (
    LocatedFinding,
    Run,
    RunStatus,
    finish_run,
    log_findings,
    log_layer_counts,
    rejects_run,
    roll_back_run,
)

logger = logging.getLogger(__name__)

# The shared SQL files, in run order. sql/40 also runs on a redemption delivery, because it moves
# the business date of the run's own feed. It then changes no member.
MEMBER_SQL = ("30_member_dq.sql", "31_member_staging.sql", "40_member_current.sql")
REDEMPTION_SQL = ("40_member_current.sql", "60_redemption.sql")
CLOSING_SQL = ("80_reconciliation.sql", "81_dq_summary.sql")


@dataclass(frozen=True)
class RunResult:
    run_id: str
    status: RunStatus


def run_delivery(
    con: duckdb.DuckDBPyConnection,
    control_path: Path,
    run_ts: datetime,
    *,
    root: Path = ROOT,
    config_path: Path = ROOT / "config" / "sources.toml",
    sql_dir: Path = SQL_DIR,
    seeds_dir: Path = SEEDS_DIR,
) -> RunResult:
    """Run one delivery: prepare, land it, then process it in one transaction.

    Raises ConfigError or DeliveryError, before anything lands, if it can't run. A run whose counts
    don't reconcile publishes nothing beyond landing, and ends as REJECTED.
    """
    sources = load_sources(config_path)
    prepare(con, sql_dir, seeds_dir)
    run, files = land_delivery(con, control_path, sources, run_ts, root)
    counts = LayerCounts(RowCounts)

    con.begin()
    try:
        _type_files(con, run, files, counts)
        is_member_feed = run.delivery.feed is Feed.MEMBERS
        for name in MEMBER_SQL if is_member_feed else REDEMPTION_SQL:
            run_sql_file(con, name, sql_dir, counts)
        if is_member_feed:
            run_sql(con, render_country_refresh(sql_dir, seeds_dir), counts)
        for name in CLOSING_SQL:
            run_sql_file(con, name, sql_dir, counts)
        status = RunStatus.SUCCEEDED
        if rejects_run(con, run):
            status = RunStatus.REJECTED
            roll_back_run(con, run)
            counts = LayerCounts(RowCounts, {table: RowCounts() for table in counts})
        log_layer_counts(con, run, counts)
        finish_run(con, run, status)
    except BaseException:
        con.rollback()
        raise
    con.commit()
    logger.info("%s: %s", run.run_id, status)
    return RunResult(run.run_id, status)


def prepare(con: duckdb.DuckDBPyConnection, sql_dir: Path, seeds_dir: Path) -> None:
    """Run every DDL statement and load the reference data, before the run's transactions.

    Snowflake would commit an open transaction at any DDL statement (docs/design.md §4). Raises
    ConfigError if a seed can't be used.
    """
    create_tables(con, sql_dir)
    _check_for_abandoned_tables(con, read_countries(seeds_dir))
    con.execute(translate_ddl(render_country_ddl(sql_dir, seeds_dir)))
    run_sql_file(con, "70_analytics_views.sql", sql_dir)
    con.execute(render_reference_data(seeds_dir))


def _check_for_abandoned_tables(
    con: duckdb.DuckDBPyConnection, countries: Sequence[Mapping[str, str]]
) -> None:
    """Refuse to run if a country table that the seeds no longer list still holds members.

    No run would refresh it again, so its members would stay in it, frozen, wherever they move.
    """
    listed = {country["table_name"] for country in countries}
    for (table,) in con.execute(
        "SELECT table_name FROM information_schema.tables"
        " WHERE table_schema = 'core' AND STARTS_WITH(table_name, 'table_')"
    ).fetchall():
        if table not in listed and (members := count_rows(con, f"core.{table}")):
            raise ConfigError(
                f"core.{table} still holds {members} members, but seeds/country.csv no longer"
                " lists it: restore its row, or drop the table"
            )


def _type_files(
    con: duckdb.DuckDBPyConnection, run: Run, files: Sequence[InboxFile], counts: LayerCounts
) -> None:
    """Record the file checks' results, and type the files that loaded."""
    is_member_feed = run.delivery.feed is Feed.MEMBERS
    load_candidates = load_member_candidates if is_member_feed else load_redemption_candidates
    feed = "member" if is_member_feed else "redemption"
    candidates = counts[f"staging.{feed}_candidate"]
    for file in files:
        log_findings(con, run, file.delivered, [LocatedFinding(f) for f in file.findings])
        candidates.inserted += load_candidates(con, run, file)
