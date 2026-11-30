-- rules.db : domains, templates and the edits users make to them.
-- Portable SQL: runs on SQLite today and on Postgres without changes
-- (no SQLite-only functions, no AUTOINCREMENT, booleans as 0/1, JSON as TEXT).

CREATE TABLE domain (
    domain_id       TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    oc_category     TEXT NOT NULL,          -- e.g. 'Content Server Categories:HR Document' (export)
    config          TEXT NOT NULL           -- JSON of the case model's DomainConfig: event types and their
                                            -- fields, document types, roles, story rules, case-number pattern
                                            -- (validated by DomainConfig in case_store.save_domain)
);

CREATE TABLE template (
    template_id     TEXT PRIMARY KEY,
    domain_id       TEXT NOT NULL REFERENCES domain(domain_id),
    version         INTEGER NOT NULL CHECK (version >= 1),
    written_by      TEXT NOT NULL CHECK (written_by IN ('ai','human')),
    created_at      TEXT NOT NULL,          -- ISO 8601, checked in code
    UNIQUE (domain_id, version)             -- a version is never changed; an edit makes a new one
);

CREATE TABLE template_field (
    template_id     TEXT NOT NULL REFERENCES template(template_id),
    document_type   TEXT NOT NULL,
    placeholder     TEXT NOT NULL,
    kind            TEXT NOT NULL CHECK (kind IN ('catalogue','custom')),
    field           TEXT,                   -- catalogue key (kind = catalogue)
    label           TEXT,                   -- custom fields
    format          TEXT,
    origin          TEXT,
    params          TEXT,                   -- JSON
    optional        INTEGER NOT NULL DEFAULT 0 CHECK (optional IN (0,1)),
    PRIMARY KEY (template_id, document_type, placeholder),
    CHECK ((kind = 'catalogue' AND field IS NOT NULL) OR (kind = 'custom' AND label IS NOT NULL))
);

CREATE TABLE template_edit (
    edit_id         TEXT PRIMARY KEY,
    template_id     TEXT NOT NULL REFERENCES template(template_id),
    scope           TEXT NOT NULL CHECK (scope IN ('all','selected','one')),
    change          TEXT NOT NULL,          -- JSON
    edited_by       TEXT NOT NULL,
    created_at      TEXT NOT NULL
);

-- Which documents a 'selected' or 'one' edit applies to.
-- case_id + document_id live in case.db: this link is checked by code.
CREATE TABLE edit_target (
    edit_id         TEXT NOT NULL REFERENCES template_edit(edit_id),
    case_id         TEXT NOT NULL,
    document_id     TEXT NOT NULL,
    PRIMARY KEY (edit_id, case_id, document_id)
);
