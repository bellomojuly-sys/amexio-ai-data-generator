-- rules.db : the KPI targets the monitoring dashboard reads and saves.
-- Portable SQL, like the team's schemas (database/README.md). CREATE TABLE IF NOT EXISTS works
-- on SQLite and Postgres, so the dashboard can add this table to an existing rules.db.
-- Targets are configuration, not run data, so they live in rules.db next to domains and templates.

CREATE TABLE IF NOT EXISTS kpi_target (
    kpi            TEXT PRIMARY KEY,                    -- the key db.kpis() uses, e.g. pass_rate
    position       INTEGER NOT NULL,                    -- order on the dashboard
    label          TEXT NOT NULL,
    pillar         TEXT NOT NULL,                       -- AWS Well-Architected pillar
    op             TEXT NOT NULL CHECK (op IN ('ge','le','lt','down')),   -- down = lower than the run before
    target         REAL,                                -- NULL = open (waiting for AMEXIO)
    unit           TEXT,                                -- '%', 'EUR' or NULL
    target_source  TEXT,                                -- who proposed or agreed it
    updated_by     TEXT,
    updated_at     TEXT                                 -- ISO 8601, written by code
);
