"""One delivery, end to end (docs/design.md §4)."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import duckdb

from skypoints.candidates import load_member_candidates
from skypoints.config import ROOT, load_sources
from skypoints.db import (
    SQL_DIR,
    LayerCounts,
    RowCounts,
    create_tables,
    run_sql,
    run_sql_file,
    translate_ddl,
)
from skypoints.landing import InboxFile, land_delivery
from skypoints.render import (
    SEEDS_DIR,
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

# The shared SQL files, in run order. The country tables are refreshed between the two groups.
CONFORM_SQL = ("30_member_dq.sql", "31_member_staging.sql", "40_member_current.sql")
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
    counts = LayerCounts(RowCounts)
    run, files = land_delivery(con, control_path, sources, run_ts, root, counts)

    con.begin()
    try:
        _type_files(con, run, files, counts)
        for name in CONFORM_SQL:
            run_sql_file(con, name, sql_dir, counts)
        run_sql(con, render_country_refresh(sql_dir, seeds_dir), counts)
        for name in CLOSING_SQL:
            run_sql_file(con, name, sql_dir, counts)
        status = RunStatus.SUCCEEDED
        if rejects_run(con, run):
            status = RunStatus.REJECTED
            roll_back_run(con, run)
            only_landed = {t: count for t, count in counts.items() if t.startswith("landing.")}
            counts = LayerCounts(RowCounts, only_landed)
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

    Snowflake would commit an open transaction at any DDL statement (docs/design.md §4).
    """
    create_tables(con, sql_dir)
    con.execute(translate_ddl(render_country_ddl(sql_dir, seeds_dir)))
    con.execute(render_reference_data(seeds_dir))


def _type_files(
    con: duckdb.DuckDBPyConnection, run: Run, files: Sequence[InboxFile], counts: LayerCounts
) -> None:
    """Record the file checks' results, and type the files that loaded."""
    candidates = counts["staging.member_candidate"]
    for file in files:
        log_findings(con, run, file.delivered, [LocatedFinding(f) for f in file.findings])
        candidates.inserted += load_member_candidates(con, run, file)
