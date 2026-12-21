"""Latest record wins: one current row per member, whatever the load order."""

from collections.abc import Sequence
from datetime import datetime

import duckdb
import pytest

from skypoints.db import LayerCounts, RowCounts, run_sql_file
from support import add_candidate, new_database, read_cases, start_run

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


@pytest.mark.parametrize("backwards", [False, True], ids=["in-order", "reversed"])
def test_t054_given_competing_records_when_conformed_then_the_winner_follows_the_adr(
    backwards: bool,
) -> None:
    cases = read_cases("latest_record.csv")
    records: list[dict[str, object]] = [
        {
            "member_id": case["member_id"],
            "extracted_at": datetime.fromisoformat(case["extracted_at"]),
            "last_flight_date": case["last_flight_date"] or None,
            "source_file": case["source_file"],
            "file_row_number": int(case["file_row_number"]),
        }
        for case in cases
    ]

    con = load(records[::-1] if backwards else records)

    winners = con.execute(
        "SELECT member_id, source_file, file_row_number FROM core.member_current ORDER BY member_id"
    ).fetchall()
    assert winners == [
        (case["member_id"], case["source_file"], int(case["file_row_number"]))
        for case in cases
        if case["wins"] == "yes"
    ]


def test_t054_given_the_same_run_twice_when_conformed_then_nothing_is_written_again() -> None:
    con = load([ELENA_USA])
    counts = LayerCounts(RowCounts)

    run_sql_file(con, "40_member_current.sql", counts=counts)

    assert counts["core.member_current"] == RowCounts()


def test_t054_given_a_newer_record_when_conformed_then_it_counts_as_one_update() -> None:
    con = load([ELENA_USA])
    start_run(con, run_id="R0002", as_of_date="2022-09-14")
    add_candidate(con, source_file="b.txt", **ELENA_IND)
    add_candidate(con, source_file="b.txt", member_id="2")
    run_sql_file(con, "31_member_staging.sql")
    counts = LayerCounts(RowCounts)

    run_sql_file(con, "40_member_current.sql", counts=counts)

    assert counts["core.member_current"] == RowCounts(inserted=1, updated=1)


def test_t097_given_two_records_of_a_member_in_one_run_when_conformed_then_one_wins() -> None:
    con = new_database()
    start_run(con)
    add_candidate(con, source_file="a.txt", **ELENA_USA)
    add_candidate(con, source_file="b.txt", **ELENA_IND)
    run_sql_file(con, "31_member_staging.sql")

    run_sql_file(con, "40_member_current.sql")

    assert con.execute("SELECT country_code, source_file FROM core.member_current").fetchall() == [
        ("IND", "b.txt")
    ]
