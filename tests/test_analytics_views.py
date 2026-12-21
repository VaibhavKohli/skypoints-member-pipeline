"""The join of redemptions to members (D4)."""

import json
from pathlib import Path

from skypoints.pipeline import run_delivery
from support import DEMO_DELIVERIES, RUN_TS, connect, write_delivery


def test_t073_given_the_demo_deliveries_when_queried_then_elenas_miles_are_in_india() -> None:
    con = connect()
    for control in DEMO_DELIVERIES:
        run_delivery(con, control, RUN_TS)

    # Elena redeemed after she moved from the USA to India.
    assert con.execute(
        "SELECT txn_id, status, miles_redeemed, member_key, member_name, tier_code, country_code,"
        " country_name, table_name, stale_member, is_orphan FROM core.v_redemption_member"
        " ORDER BY txn_id"
    ).fetchall() == [
        ("RX10091", "COMPLETED", 12000, "GLOBAL:223457", "Elena", "PLT", "IND", "India")
        + ("table_india", True, False),
        ("RX10092", "COMPLETED", 5000, "GLOBAL:223457", "Elena", "PLT", "IND", "India")
        + ("table_india", True, False),
    ]


def test_t073_given_a_redemption_without_a_member_when_queried_then_it_is_an_orphan(
    tmp_path: Path,
) -> None:
    con = connect()
    run_delivery(con, DEMO_DELIVERIES[0], RUN_TS)  # AUS, USA and IND each have a member 1
    redemption = {"txn_id": "RX1", "txn_date": "20240110", "miles_redeemed": 100}
    document = {"member_id": "1", "feed_date": "20240115", "redemptions": [redemption]}
    files = {"r.jsonl": ("REDEMPTIONS", json.dumps(document))}
    control = write_delivery(tmp_path, "r1", files, feed="redemptions", business_date="2024-01-15")

    run_delivery(con, control, RUN_TS, root=tmp_path)

    assert con.execute(
        "SELECT txn_id, member_id, member_key, country_code, table_name, is_orphan"
        " FROM core.v_redemption_member"
    ).fetchall() == [("RX1", "1", None, None, None, True)]


def test_t099_given_a_member_who_moves_after_redeeming_when_queried_then_all_miles_move() -> None:
    con = connect()
    members_1, members_2, feed_1, _ = DEMO_DELIVERIES
    query = "SELECT DISTINCT country_code, tier_code, is_orphan FROM core.v_redemption_member"

    run_delivery(con, feed_1, RUN_TS)
    before_she_is_known = con.execute(query).fetchall()
    run_delivery(con, members_1, RUN_TS)
    in_the_united_states = con.execute(query).fetchall()
    run_delivery(con, members_2, RUN_TS)

    assert before_she_is_known == [(None, None, True)]
    assert in_the_united_states == [("USA", "GLD", False)]
    assert con.execute(query).fetchall() == [("IND", "PLT", False)]
