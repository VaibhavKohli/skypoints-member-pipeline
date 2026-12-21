"""Latest record wins: one current row per member, whatever the load order."""

from collections.abc import Sequence
from datetime import datetime

import duckdb
import pytest

from skypoints.db import run_sql_file
from support import add_candidate, new_database, start_run

ELENA_USA = {"country": "USA", "tier_code": "GLD", "extracted_at": datetime(2022, 9, 13, 18, 0)}
ELENA_IND = {"country": "IND", "tier_code": "PLT", "extracted_at": datetime(2022, 9, 14, 18, 0)}


def load(records: Sequence[dict[str, object]]) -> duckdb.DuckDBPyConnection:
    """Stage each record in a run of its own, in the given order, and conform it."""
    con = new_database()
    for number, record in enumerate(records, start=1):
        business_date = str(record["extracted_at"])[:10]
        start_run(con, run_id=f"R{number:04d}", as_of_date=business_date)
        add_candidate(con, **({"source_file": f"{business_date}.txt"} | record))
        run_sql_file(con, "31_member_staging.sql")
        run_sql_file(con, "40_member_current.sql")
    return con


@pytest.mark.parametrize(
    "records",
    [
        pytest.param([ELENA_USA, ELENA_IND], id="in-order"),
        pytest.param([ELENA_IND, ELENA_USA], id="reversed"),
    ],
)
def test_t053_given_elena_in_two_deliveries_when_loaded_in_either_order_then_india_wins(
    records: list[dict[str, object]],
) -> None:
    con = load(records)

    assert con.execute(
        "SELECT member_key, country_code, tier_code FROM core.member_current"
    ).fetchall() == [("GLOBAL:1", "IND", "PLT")]
