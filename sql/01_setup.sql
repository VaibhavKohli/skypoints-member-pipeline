-- Purpose:     the database and its schemas
-- Deliverable: D1
-- Engines:     Snowflake
-- Runs in:     setup, once
-- Inputs:      a role that can create a database
-- Outputs:     the skypoints database, with one schema per layer
-- Ran on a Snowflake trial account, 2026-12-21: twice, and the second run duplicated nothing.
--
-- Locally, src/skypoints/db.py creates the same schemas in DuckDB.

CREATE DATABASE IF NOT EXISTS skypoints
    COMMENT = 'SkyPoints members and redemptions';

USE DATABASE skypoints;

CREATE SCHEMA IF NOT EXISTS control
    COMMENT = 'Run parameters and the run log: counts and file names, no member values';

CREATE SCHEMA IF NOT EXISTS landing
    COMMENT = 'Every record as received, never updated or deleted';

CREATE SCHEMA IF NOT EXISTS staging
    COMMENT = 'Typed candidates per run, and the history of accepted member records';

CREATE SCHEMA IF NOT EXISTS core
    COMMENT = 'Current members, the country tables, and redemptions';

-- Quarantined records and raw values can hold names and dates of birth. In production, grant this
-- schema only to the roles that fix data (docs/design.md section 21).
CREATE SCHEMA IF NOT EXISTS dq
    COMMENT = 'Rule results, quarantine and the DQ summary. Restricted: raw values';

CREATE SCHEMA IF NOT EXISTS ref
    COMMENT = 'Reference data from seeds/';
