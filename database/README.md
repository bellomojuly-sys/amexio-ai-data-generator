# AMEXIO generator — database (SQLite, portable to Postgres)

**Owner:** Stylianos (build) · Giulia (case-model owner, reviews) · Decision log 20.
**Built from:** Giulia's `DB_SCHEMA_CHANGES (17 Nov)`, the data model in System Design v2 (tab 2), and the team repo at `929749b` (case model v2.1, pipeline contract, 25 Nov).

| File | What |
|---|---|
| `schema_rules.sql` | `rules.db`: domain, template, template_field, template_edit, edit_target |
| `schema_case.sql` | `case.db`: run, upload, step_log, dossier, review, export_package + the dossier tables (case model v2.1) |
| `db.py` | the only place that opens a database. Also: ISO-date check, `new_run`, `approve_run`, `set_run_status`, `log_step`, `set_dossier_status`, `save_review`, `save_export`, `kpis` |
| `case_store.py` | `save_case_db` / `load_case_db`: a `Case` in and out, one transaction. `load_run_db`: every case of a run. `save_domain` / `load_domain`: a `DomainConfig` in rules.db |
| `test_db.py` | pytest: C1, C3 (each refusal names its rule), C4, C5 (KPIs), the helpers |
| `test_case_store.py` | pytest: C2 for all demo cases, 100101, a second domain (insurance claim), a whole run, the domain config |

## Setup

```bash
pip install -r requirements.txt            # from the repo root; db.py itself needs nothing
python -m pytest database                  # or the whole repo: python -m pytest
python -c "from database import db; db.init('rules'); db.init('case')"   # creates database/data/*.db
```

Another place for the files: `DATABASE_URL=sqlite:////path/to/folder`. Postgres later: only `db.py` changes (`connect` raises `NotImplementedError` for anything but sqlite today).

## How the pipeline uses it

The run is created and approved before the chain starts (team rule, 24 Nov). `run_chain` gets the `run_id` of an approved run and only reports into it:

```python
from database import db
from database.case_store import save_case_db, load_run_db

conn = db.init("case")
run_id = db.new_run(conn, "T-HR-1", 1, dossier_count=20, docs_requested=100)   # GEN-2026-0001
db.approve_run(conn, run_id, "stylianos")                                       # human check 1

# inside run_chain(run_id, ...):
db.set_run_status(conn, run_id, "generating")
for line in result.trace:                                 # pipeline TraceLine
    db.log_step(conn, line.model_dump())
for case in result.cases:
    save_case_db(conn, case, run_id)
db.record_corrections(conn, run_id, result.corrections)   # AI fixes per dossier
db.set_run_status(conn, run_id, "done", docs_made=...)

cases = load_run_db(conn, run_id)                         # the whole run back, case-number order
db.save_review(conn, case_id, "approve", picked_as="random_sample", reviewer="olga")  # human check 2
db.kpis(conn, run_id, possible_combinations=36)           # Mike's 12 KPIs
```

## Rules

- **Portable (C4):** no SQLite-only SQL (the test scans for it), booleans as 0/1, JSON as TEXT read in Python, dates checked in Python, IDs made by code. Money is stored as text (`"4350.00"`), because SQLite's NUMERIC would turn some amounts into floats.
- **The case model is the source of truth.** The database checks structure: keys, links, the SYNTHETIC flag, and check 1 before a run. Lists that depend on the domain (roles, event types, document types, contract types) are checked by the case model before `save_case_db`; the SQL holds none of them (tested with an insurance-claim case). A CHECK with HR's values would refuse every other domain (case model v2.0).
- **Pipeline stages** (`db.STAGES`) are checked in `log_step`, not with a CHECK, because the list will grow. Today: steps 1–9 of the pipeline contract §3, by the names the trace writes (`personas` … `fill`, `export`).

## Changes against Giulia's 17 Nov list (found by the round-trip test on the real fixtures)

| Change | Why |
|---|---|
| `document.event_id` may be NULL | payslips have no event (D3a); every demo case has payslips |
| `document.text`, `event.label`, `dossier.folder_title` may be NULL | optional in the case model; the fixtures leave them empty |
| `event.signed_by` (FK to persona) | case model v1.2 |
| `event.details` JSON holds each type's own facts (incl. `end_date`) | works for every domain without new columns |
| `dossier.domain`, `dossier.facts`, `document.metadata_extra` | case model v2.0/v2.1 |
| `position` on participants and employments | `participant_ids` is an ordered list; a set would not round-trip |
| `review.picked_as` = flagged / random_sample | check 2, confirmed by AMEXIO on 30 Nov |
| `step_log` = the TraceLine (`stage`, `kind`) | pipeline contract §8; code stages may not carry tokens |
| `domain.config` replaces `attribute_list` | the whole DomainConfig as JSON (Giulia, 30 Nov) |
| `dossier.domain_id`, `dossier.ai_fixes` | ai_fixes = the corrections CM ID returns for that employee (`db.record_corrections`) |

## Export columns (decided 30 Nov, Stylianos)

- `document.title` is **not stored**: the export derives it from the document type and the facts (case model: titles are derived values).
- `restricted`, `access_group`, `data_type`, `pdf_path` are **storage-only**, written by the export. Who may see a document is an OpenText permission setting, not a fact of the dossier, so they stay out of the case model.
- `export_package.import_errors` can only come from a test import at AMEXIO; until they run one the KPI shows `None`.

## Not done yet

- **A real run:** C2 is tested on the 18 fixtures, not yet on a live 20-dossier run of the chain.
- **Variety covered** needs the number of possible (role, document type) pairs from the domain config, so `kpis()` takes it as an argument.
