-- Purpose:     join the redemptions to the members (docs/design.md section 12)
-- Deliverable: D4
-- Engines:     Snowflake, DuckDB
-- Runs in:     prepare (a view is DDL, so never inside a run's transactions)
-- Inputs:      core.redemption, core.member_current, ref.country
-- Outputs:     core.v_redemption_member
-- Ran on a Snowflake trial account, 2026-12-21: twice, and the second run duplicated nothing.
-- VERIFY: what the view returns for real data.
--
-- The feed's one key is member_id. It names no source, so it can only match a member whose ID is
-- global (ADR-0001). A redemption counts toward the member's current country: after a move, all of
-- them do. One without a known member stays in the view as an orphan (DQ-21).
--
-- On Snowflake, replacing a view drops the grants made on it, and every run replaces it. Grant with
-- GRANT SELECT ON FUTURE VIEWS IN SCHEMA core instead.

CREATE OR REPLACE VIEW core.v_redemption_member AS
SELECT
    r.txn_id,
    r.txn_date,
    r.feed_date,
    r.partner,
    r.miles_redeemed,
    r.status,
    r.member_id,
    m.member_key,
    m.member_name,
    m.tier_code,
    m.country_code,
    c.country_name,
    c.table_name,
    m.stale_member,
    m.member_key IS NULL AS is_orphan
FROM core.redemption AS r
LEFT JOIN core.member_current AS m ON m.key_scope = 'GLOBAL' AND m.member_id = r.member_id
LEFT JOIN ref.country AS c ON c.iso3 = m.country_code;
