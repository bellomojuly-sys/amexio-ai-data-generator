-- case.db : runs, dossiers and everything the pipeline, review and monitoring read.
-- Portable SQL (see schema_rules.sql). The dossier tables store case model v2.1
-- exactly: load_case_db(save_case_db(case)) == case. Lists that depend on the domain (roles,
-- event types, document types) are checked by the case model before saving, not here: a CHECK
-- listing HR's values would refuse every other domain.
-- IDs such as P001, EVT-001, DOC-001 repeat in every dossier, so their keys include case_id.
-- The table is called 'dossier', not 'case': CASE is a reserved word in SQL.

CREATE TABLE run (
    run_id            TEXT PRIMARY KEY,                 -- GEN-YYYY-NNNN, made by code
    template_id       TEXT NOT NULL,                    -- in rules.db, checked by code
    template_version  INTEGER NOT NULL,
    source            TEXT NOT NULL CHECK (source IN ('mock','none')),
    dossier_count     INTEGER NOT NULL CHECK (dossier_count >= 1),
    docs_requested    INTEGER NOT NULL CHECK (docs_requested >= 0),
    docs_made         INTEGER NOT NULL DEFAULT 0 CHECK (docs_made >= 0),
    upload_cap        INTEGER,
    status            TEXT NOT NULL CHECK (status IN ('draft','approved','generating','done','failed')),
    approved_by       TEXT,                             -- human check 1
    approved_at       TEXT,
    started_at        TEXT,
    ended_at          TEXT,
    seed              INTEGER,
    CHECK (status IN ('draft') OR approved_by IS NOT NULL)   -- nothing runs before check 1
);

CREATE TABLE upload (
    upload_id   TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES run(run_id),
    file_name   TEXT NOT NULL,
    format      TEXT NOT NULL CHECK (format IN ('pdf')),
    status      TEXT NOT NULL CHECK (status IN ('selected','uploaded','removed')),
    cleaned     INTEGER NOT NULL DEFAULT 0 CHECK (cleaned IN (0,1))
);

CREATE TABLE export_package (
    export_id       TEXT PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES run(run_id),
    package_path    TEXT NOT NULL,
    checks_passed   INTEGER NOT NULL CHECK (checks_passed IN (0,1)),
    import_errors   INTEGER,                            -- only after an import test at AMEXIO
    created_at      TEXT NOT NULL
);

CREATE TABLE dossier (
    case_id           TEXT PRIMARY KEY,
    run_id            TEXT NOT NULL REFERENCES run(run_id),
    export_id         TEXT REFERENCES export_package(export_id),
    case_number       TEXT NOT NULL,
    domain_id         TEXT NOT NULL DEFAULT 'hr',          -- case model v2.0; in rules.db, checked by code
    employee_number   TEXT NOT NULL,                      -- pattern per domain (HR: six digits), checked by the case model
    folder_title      TEXT,
    description       TEXT,
    facts             TEXT,                               -- JSON: the domain's case facts (v2.1); NULL for HR
    -- pipeline state, storage-only (not case facts)
    status            TEXT NOT NULL DEFAULT 'generated'
                      CHECK (status IN ('generated','flagged','approved','rejected','exported')),
    validator_errors  INTEGER NOT NULL DEFAULT 0,
    case_model_ok     INTEGER NOT NULL DEFAULT 1 CHECK (case_model_ok IN (0,1)),
    attempt           INTEGER NOT NULL DEFAULT 1 CHECK (attempt >= 1),
    ai_fixes          INTEGER NOT NULL DEFAULT 0,          -- corrections the case model made on the way in (CM ID)
    UNIQUE (run_id, case_number)
);

CREATE TABLE review (                                   -- human check 2
    review_id     TEXT PRIMARY KEY,
    case_id       TEXT NOT NULL REFERENCES dossier(case_id),
    decision      TEXT NOT NULL CHECK (decision IN ('approve','fix','reject')),
    picked_as     TEXT NOT NULL CHECK (picked_as IN ('flagged','random_sample')),  -- check 2, client 30 Nov
    reason        TEXT,
    reviewer      TEXT NOT NULL,
    reviewed_at   TEXT NOT NULL
);

CREATE TABLE step_log (                                 -- one line per stage or LLM call (TraceLine, contract §8); feeds the KPIs
    log_id          TEXT PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES run(run_id),
    case_id         TEXT REFERENCES dossier(case_id),   -- NULL for run-level steps
    stage           TEXT NOT NULL,                      -- checked in code against db.STAGES (the list will grow)
    kind            TEXT NOT NULL CHECK (kind IN ('llm','code')),
    ok              INTEGER NOT NULL CHECK (ok IN (0,1)),
    error           TEXT,
    ms              INTEGER,
    model           TEXT,
    input_tokens    INTEGER,
    output_tokens   INTEGER,
    retries         INTEGER,
    cost_eur        NUMERIC,
    started_at      TEXT,
    CHECK (kind = 'llm' OR (model IS NULL AND input_tokens IS NULL AND output_tokens IS NULL
                            AND retries IS NULL AND cost_eur IS NULL))   -- a code stage has no tokens
);
CREATE INDEX step_log_run ON step_log (run_id);

-- ---------- inside one dossier (case model v2.1) ----------

CREATE TABLE organisation (
    case_id          TEXT NOT NULL REFERENCES dossier(case_id),
    organisation_id  TEXT NOT NULL,                     -- ORG-01
    name             TEXT NOT NULL,
    kind             TEXT,
    address          TEXT,
    PRIMARY KEY (case_id, organisation_id)
);

CREATE TABLE persona (
    case_id          TEXT NOT NULL REFERENCES dossier(case_id),
    persona_id       TEXT NOT NULL,                     -- P001
    organisation_id  TEXT,
    salutation       TEXT,
    name             TEXT NOT NULL,
    role             TEXT NOT NULL,                     -- one of the domain's roles (case model)
    date_of_birth    TEXT,                              -- ISO 8601, checked in code
    address          TEXT,
    PRIMARY KEY (case_id, persona_id),
    FOREIGN KEY (case_id, organisation_id) REFERENCES organisation(case_id, organisation_id)
);

CREATE TABLE employment (
    employment_id    TEXT PRIMARY KEY,
    position_in_list INTEGER NOT NULL,                  -- Case.employments is a list: keep its order
    case_id          TEXT NOT NULL,
    persona_id       TEXT NOT NULL,
    organisation_id  TEXT NOT NULL,
    position         TEXT NOT NULL,
    department       TEXT NOT NULL,
    start_date       TEXT NOT NULL,
    contract_type    TEXT NOT NULL,                     -- the domain's contract types (case model)
    hours            REAL NOT NULL CHECK (hours > 0),
    salary_amount    TEXT NOT NULL,                     -- exact decimal as text; SQLite NUMERIC would make 4350.10 a float
    salary_currency  TEXT NOT NULL CHECK (length(salary_currency) = 3),
    UNIQUE (case_id, persona_id),                       -- one employment per person
    FOREIGN KEY (case_id, persona_id) REFERENCES persona(case_id, persona_id),
    FOREIGN KEY (case_id, organisation_id) REFERENCES organisation(case_id, organisation_id)
);

CREATE TABLE event (
    case_id    TEXT NOT NULL REFERENCES dossier(case_id),
    event_id   TEXT NOT NULL,                           -- EVT-001
    type       TEXT NOT NULL,                           -- one of the domain's event types (case model)
    label      TEXT,
    date       TEXT NOT NULL,
    summary    TEXT,
    signed_by  TEXT,                                    -- v1.2: the persona who signs the event's documents
    details    TEXT NOT NULL DEFAULT '{}',              -- JSON: the type's own facts (course, rating, end_date, ...)
    PRIMARY KEY (case_id, event_id),
    FOREIGN KEY (case_id, signed_by) REFERENCES persona(case_id, persona_id)
);

CREATE TABLE event_participant (
    case_id        TEXT NOT NULL,
    event_id       TEXT NOT NULL,
    persona_id     TEXT NOT NULL,
    position       INTEGER NOT NULL,                    -- participant_ids is a list: keep its order
    PRIMARY KEY (case_id, event_id, persona_id),
    FOREIGN KEY (case_id, event_id)   REFERENCES event(case_id, event_id),
    FOREIGN KEY (case_id, persona_id) REFERENCES persona(case_id, persona_id)
);

CREATE TABLE document (
    case_id        TEXT NOT NULL,
    document_id    TEXT NOT NULL,                       -- DOC-001
    event_id       TEXT,                                -- NULL for recurring documents such as payslips (D3a)
    employee_id    TEXT NOT NULL,
    type           TEXT NOT NULL,                       -- one of the domain's document types (case model)
    metadata_type  TEXT NOT NULL,                       -- metadata.document_type (AMEXIO attribute)
    text           TEXT,                                -- optional: derived from the facts (D3b)
    document_date  TEXT NOT NULL,
    confidential   INTEGER NOT NULL CHECK (confidential IN (0,1)),
    tags           TEXT NOT NULL DEFAULT '[]',          -- JSON array, order kept
    metadata_extra TEXT,                                -- JSON: the domain's own metadata fields (v2.1)
    -- storage-only, written by export (not case facts; decision 30 Nov). The title is not stored:
    -- the export derives it from the type and the facts, like every other derived value.
    restricted     INTEGER NOT NULL DEFAULT 0 CHECK (restricted IN (0,1)),   -- OpenText permission
    access_group   TEXT,                                                     -- OpenText permission
    data_type      TEXT NOT NULL DEFAULT 'SYNTHETIC' CHECK (data_type = 'SYNTHETIC'),
    pdf_path       TEXT,
    PRIMARY KEY (case_id, document_id),
    FOREIGN KEY (case_id, event_id) REFERENCES event(case_id, event_id),
    CHECK (restricted = 0 OR access_group IS NOT NULL)
);

CREATE TABLE document_participant (                     -- every document has at least one (checked in code)
    case_id      TEXT NOT NULL,
    document_id  TEXT NOT NULL,
    persona_id   TEXT NOT NULL,
    position     INTEGER NOT NULL,                      -- keep the order of participant_ids
    PRIMARY KEY (case_id, document_id, persona_id),
    FOREIGN KEY (case_id, document_id) REFERENCES document(case_id, document_id),
    FOREIGN KEY (case_id, persona_id)  REFERENCES persona(case_id, persona_id)
);

CREATE TABLE case_field_value (                         -- values of custom template fields
    case_id      TEXT NOT NULL,
    document_id  TEXT NOT NULL,
    placeholder  TEXT NOT NULL,
    value        TEXT NOT NULL,                         -- JSON, checked against the field type in code
    PRIMARY KEY (case_id, document_id, placeholder),
    FOREIGN KEY (case_id, document_id) REFERENCES document(case_id, document_id)
);
