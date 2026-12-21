-- Purpose:     the DQ summary: how many results each rule had in this run, zeros included
-- Deliverable: D5
-- Engines:     Snowflake, DuckDB
-- Runs in:     transaction 2, last
-- Inputs:      control.run_context, dq.dq_result
-- Outputs:     dq.dq_summary
--
-- The list holds the rules that are built. DQ-17, DQ-24, DQ-25 and DQ-26 are designed, not built
-- (docs/dq_rules.md), so they are left out: a 0 would claim a check that never ran. The list covers
-- both feeds, so a rule for the other feed's records counts 0: this run had none.
-- Ran on a Snowflake trial account, 2026-12-21: inside one transaction, with no input data.
-- VERIFY: its results on real data, and EXECUTE IMMEDIATE FROM a stage (V-08).

DELETE FROM dq.dq_summary
WHERE run_id = (SELECT run_id FROM control.run_context);

INSERT INTO dq.dq_summary (run_id, feed, rule_id, rule_name, action, result_count)
SELECT
    ctx.run_id,
    ctx.feed,
    b.rule_id,
    b.rule_name,
    b.action,
    COUNT(r.rule_id) AS result_count
FROM control.run_context AS ctx
CROSS JOIN (
    VALUES
    ('DQ-01', 'Unknown source or unusable header', 'reject'),
    ('DQ-02', 'Optional column missing from the header', 'warn'),
    ('DQ-03', 'Unexpected column in the header', 'warn'),
    ('DQ-04', 'Record that does not fit the header', 'quarantine'),
    ('DQ-05', 'Mandatory field missing', 'quarantine'),
    ('DQ-06', 'Null token turned into NULL', 'standardise'),
    ('DQ-07', 'Date of birth missing', 'warn'),
    ('DQ-08', 'Last flight date missing', 'warn'),
    ('DQ-09', 'Invalid date', 'quarantine'),
    ('DQ-10', 'Date padded with a lost leading zero', 'standardise'),
    ('DQ-11', 'Date after the business date', 'quarantine'),
    ('DQ-12', 'Country alias standardised', 'standardise'),
    ('DQ-13', 'Country unknown or missing', 'quarantine'),
    ('DQ-14', 'Value outside its known set', 'warn'),
    ('DQ-15', 'Value longer than its column', 'quarantine'),
    ('DQ-16', 'Member ID repeated in a file', 'quarantine'),
    ('DQ-18', 'Invalid JSON document', 'quarantine'),
    ('DQ-19', 'Invalid redemption', 'quarantine'),
    ('DQ-20', 'Transaction ID repeated in a file', 'quarantine'),
    ('DQ-21', 'Redemption without a member', 'warn'),
    ('DQ-22', 'Row counts do not reconcile', 'reject'),
    ('DQ-23', 'Column values lost in staging', 'reject'),
    ('DQ-27', 'Member name repeated in a file', 'warn')
) AS b (rule_id, rule_name, action)
LEFT JOIN dq.dq_result AS r ON r.run_id = ctx.run_id AND r.rule_id = b.rule_id
GROUP BY ctx.run_id, ctx.feed, b.rule_id, b.rule_name, b.action;
