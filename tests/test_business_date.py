"""Age and Stale_Member move with the feed's business date, even without a new record."""

from datetime import date

import duckdb

from skypoints.pipeline import run_delivery
from support import DEMO_DELIVERIES, RUN_TS

DELIVERY_1, DELIVERY_2 = DEMO_DELIVERIES[:2]


def read_vikas(con: duckdb.DuckDBPyConnection) -> tuple[object, ...]:
    """Read Vikas (IND:1), whose last flight was 2022-06-15."""
    (row,) = con.execute(
        "SELECT stale_member, age, as_of_date, source_file, file_row_number"
        " FROM core.member_current WHERE member_key = 'IND:1'"
    ).fetchall()
    return tuple(row)


def test_t057_given_a_second_delivery_without_vikas_when_run_then_he_turns_stale() -> None:
    con = duckdb.connect()

    run_delivery(con, DELIVERY_1, RUN_TS)
    after_delivery_1 = read_vikas(con)
    run_delivery(con, DELIVERY_2, RUN_TS)

    record = ("data/samples/IND.csv", 2)
    assert after_delivery_1 == (False, 23, date(2022, 9, 13), *record)  # 90 days
    assert read_vikas(con) == (True, 23, date(2022, 9, 14), *record)  # 91 days
    assert con.execute(
        "SELECT as_of_date, COUNT(*) FROM core.member_current GROUP BY as_of_date"
    ).fetchall() == [(date(2022, 9, 14), 13)]
