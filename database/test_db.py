"""Database tests without the case model (decision log 20): C1 zero setup, C3 refuses bad
data, C4 portable, C5 the KPIs, and the pipeline helpers. Run: python -m pytest database"""

import ast
import sqlite3
import sys
from pathlib import Path

import pytest

from database import db

HERE = Path(db.__file__).resolve().parent
RULE_TABLES = {"domain", "template", "template_field", "template_edit", "edit_target"}


@pytest.fixture
def dbs(tmp_path, monkeypatch):
    """Both databases in a temporary folder, with one approved run of two small dossiers
    that use the same IDs (P001, EVT-001, DOC-001)."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}")
    rules, case = db.init("rules"), db.init("case")
    db.insert(rules, "domain", {"domain_id": "HR", "name": "HR",
                                "oc_category": "Content Server Categories:HR Document", "config": "{}"})
    db.insert(rules, "template", {"template_id": "T-HR-1", "domain_id": "HR", "version": 1,
                                  "written_by": "ai", "created_at": "2026-11-24"})
    rules.commit()
    db.insert(case, "run", {"run_id": "GEN-2026-0001", "template_id": "T-HR-1", "template_version": 1,
                            "source": "mock", "dossier_count": 2, "docs_requested": 10,
                            "status": "approved", "approved_by": "stylianos"})
    for cid, num in (("C1", "100101"), ("C2", "100102")):
        db.insert(case, "dossier", {"case_id": cid, "run_id": "GEN-2026-0001", "case_number": num,
                                    "employee_number": num, "folder_title": num + " Test"})
        db.insert(case, "organisation", {"case_id": cid, "organisation_id": "ORG-01", "name": "Fictional B.V."})
        db.insert(case, "persona", {"case_id": cid, "persona_id": "P001", "organisation_id": "ORG-01",
                                    "name": "Jan de Vries", "role": "employee", "date_of_birth": "1990-04-14"})
        db.insert(case, "event", {"case_id": cid, "event_id": "EVT-001", "type": "hire", "label": "Hired",
                                  "date": "2026-01-01"})
        db.insert(case, "document", {"case_id": cid, "document_id": "DOC-001", "event_id": "EVT-001",
                                     "employee_id": num, "type": "employment_contract",
                                     "metadata_type": "employment_contract", "text": "...",
                                     "document_date": "2026-01-01", "confidential": 1})
    case.commit()
    yield {"rules": rules, "case": case}
    rules.close()
    case.close()


# ---------- C1: zero setup ----------

def test_db_module_uses_only_the_standard_library():
    imports = set()
    for node in ast.walk(ast.parse((HERE / "db.py").read_text())):
        if isinstance(node, ast.Import):
            imports |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
    assert sorted(m for m in imports if m not in sys.stdlib_module_names) == []


def test_the_same_ids_in_two_dossiers_of_one_run_are_accepted(dbs):
    n = dbs["case"].execute("SELECT COUNT(*) FROM persona WHERE persona_id = 'P001'").fetchone()[0]
    assert n == 2


# ---------- C3: refuses bad data, naming the rule that broke ----------

EMPLOYMENT = {"employment_id": "E1", "position_in_list": 0, "case_id": "C1", "persona_id": "P001",
              "organisation_id": "ORG-01", "position": "Dev", "department": "IT",
              "start_date": "2026-01-01", "contract_type": "Permanent", "hours": 40,
              "salary_amount": "3850.00", "salary_currency": "EUR"}
DOCUMENT = {"case_id": "C1", "document_id": "DOC-002", "event_id": "EVT-001", "employee_id": "100101",
            "type": "payslip", "metadata_type": "payslip", "text": "...",
            "document_date": "2026-04-14", "confidential": 1}

BAD_ROWS = [
    ("duplicate person in one dossier", "persona",
     {"case_id": "C1", "persona_id": "P001", "name": "X", "role": "employee"},
     sqlite3.IntegrityError, r"UNIQUE.*persona\.persona_id"),
    ("person of another dossier", "event_participant",
     {"case_id": "C1", "event_id": "EVT-001", "persona_id": "P009", "position": 0},
     sqlite3.IntegrityError, "FOREIGN KEY"),
    ("date not ISO", "event",
     {"case_id": "C1", "event_id": "EVT-003", "type": "training", "date": "12/03/2026"},
     ValueError, r"event\.date must be an ISO date"),
    ("impossible date", "event",
     {"case_id": "C1", "event_id": "EVT-004", "type": "training", "date": "2026-13-40"},
     ValueError, r"event\.date must be an ISO date"),
    ("currency not 3 letters", "employment", {**EMPLOYMENT, "salary_currency": "EURO"},
     sqlite3.IntegrityError, "CHECK.*salary_currency"),
    ("restricted document without access group", "document", {**DOCUMENT, "restricted": 1},
     sqlite3.IntegrityError, "CHECK.*access_group"),
    ("document not SYNTHETIC", "document", {**DOCUMENT, "document_id": "DOC-003", "data_type": "REAL"},
     sqlite3.IntegrityError, "CHECK.*data_type"),
    ("document linked to an unknown event", "document", {**DOCUMENT, "document_id": "DOC-004", "event_id": "EVT-099"},
     sqlite3.IntegrityError, "FOREIGN KEY"),
    ("run generating before check 1", "run",
     {"run_id": "GEN-2026-0002", "template_id": "T-HR-1", "template_version": 1, "source": "mock",
      "dossier_count": 1, "docs_requested": 5, "status": "generating"},
     sqlite3.IntegrityError, "CHECK.*approved_by"),
    ("same case number twice in one run", "dossier",
     {"case_id": "C4", "run_id": "GEN-2026-0001", "case_number": "100101", "employee_number": "100104"},
     sqlite3.IntegrityError, r"UNIQUE.*dossier\.case_number"),
    ("unknown review decision", "review",
     {"review_id": "R1", "case_id": "C1", "decision": "maybe", "picked_as": "flagged", "reviewer": "x",
      "reviewed_at": "2026-11-24"},
     sqlite3.IntegrityError, "CHECK.*decision"),
    ("review not picked as flagged or random sample", "review",
     {"review_id": "R2", "case_id": "C1", "decision": "approve", "picked_as": "because", "reviewer": "x",
      "reviewed_at": "2026-11-30"},
     sqlite3.IntegrityError, "CHECK.*picked_as"),
    ("a code stage with token counts", "step_log",
     {"log_id": "L1", "run_id": "GEN-2026-0001", "stage": "plot", "kind": "code", "ok": 1, "input_tokens": 10},
     sqlite3.IntegrityError, "CHECK.*input_tokens"),
    ("event signed by a person of another dossier", "event",
     {"case_id": "C1", "event_id": "EVT-009", "type": "hire", "date": "2026-01-01", "signed_by": "P009"},
     sqlite3.IntegrityError, "FOREIGN KEY"),
    ("a second template with the same version", "template",
     {"template_id": "T-HR-1b", "domain_id": "HR", "version": 1, "written_by": "ai", "created_at": "2026-11-24"},
     sqlite3.IntegrityError, r"UNIQUE.*template\.version"),
    ("an edit with an unknown scope", "template_edit",
     {"edit_id": "ED1", "template_id": "T-HR-1", "scope": "some", "change": "{}", "edited_by": "x",
      "created_at": "2026-11-24"},
     sqlite3.IntegrityError, "CHECK.*scope"),
]


@pytest.mark.parametrize("name,table,row,error,match", BAD_ROWS, ids=[b[0] for b in BAD_ROWS])
def test_bad_data_is_refused(dbs, name, table, row, error, match):
    conn = dbs["rules"] if table in RULE_TABLES else dbs["case"]
    with pytest.raises(error, match=match):
        db.insert(conn, table, row)
    conn.rollback()


def test_no_domain_list_in_sql(dbs):
    """Roles, types and contract types of any domain are accepted: only the case model checks them."""
    case = dbs["case"]
    db.insert(case, "persona", {"case_id": "C1", "persona_id": "P002", "name": "A", "role": "policyholder"})
    db.insert(case, "event", {"case_id": "C1", "event_id": "EVT-002", "type": "claim_filed", "date": "2026-02-01"})
    db.insert(case, "employment", {**EMPLOYMENT, "contract_type": "Freelance"})
    case.commit()


# ---------- C4: portable ----------

@pytest.mark.parametrize("schema", ["schema_rules.sql", "schema_case.sql"])
def test_schema_uses_no_sqlite_only_sql(schema):
    assert db.sqlite_only_constructs((HERE / schema).read_text()) == []


def test_only_db_module_touches_the_engine():
    others = [f.name for f in HERE.glob("*.py")
              if f.name not in ("db.py", "test_db.py") and "sqlite3" in f.read_text()]
    assert others == []


# ---------- pipeline helpers ----------

def test_run_ids_count_up_per_year(dbs):
    case = dbs["case"]
    assert db.new_run(case, "T-HR-1", 1, 2, 10, year=2027) == "GEN-2027-0001"
    assert db.new_run(case, "T-HR-1", 1, 2, 10, year=2027) == "GEN-2027-0002"


def test_a_run_is_approved_once(dbs):
    run = db.new_run(dbs["case"], "T-HR-1", 1, 2, 10, year=2027)
    db.approve_run(dbs["case"], run, "stylianos")
    with pytest.raises(ValueError, match="is not a draft"):
        db.approve_run(dbs["case"], run, "stylianos")


def test_an_unknown_pipeline_stage_is_refused(dbs):
    with pytest.raises(ValueError, match="Unknown stage 'party'"):
        db.log_step(dbs["case"], {"run_id": "GEN-2026-0001", "stage": "party", "kind": "code", "ok": True, "ms": 1})


# ---------- C5: the 12 KPIs from known numbers ----------

@pytest.fixture
def kpi_run(dbs):
    case = dbs["case"]
    run = db.new_run(case, "T-HR-1", 1, 2, 4, year=2028)
    db.approve_run(case, run, "stylianos")
    case.execute("UPDATE run SET docs_made = 4, started_at = '2028-01-01T10:00:00+00:00', "
                 "ended_at = '2028-01-01T12:00:00+00:00' WHERE run_id = ?", (run,))
    for i, num in enumerate(("200001", "200002")):     # K0 passes; K1 has 1 error and was re-run
        cid = f"K{i}"
        db.insert(case, "dossier", {"case_id": cid, "run_id": run, "case_number": num,
                                    "employee_number": num, "validator_errors": i, "attempt": 1 + i})
        db.insert(case, "organisation", {"case_id": cid, "organisation_id": "ORG-01", "name": "Fictional B.V."})
        db.insert(case, "persona", {"case_id": cid, "persona_id": "P001", "organisation_id": "ORG-01",
                                    "name": "A", "role": "employee"})
        for j in (1, 2):
            db.insert(case, "document", {"case_id": cid, "document_id": f"DOC-00{j}", "employee_id": num,
                                         "type": "payslip", "metadata_type": "payslip",
                                         "document_date": "2028-01-25", "confidential": 1})
            db.insert(case, "document_participant", {"case_id": cid, "document_id": f"DOC-00{j}",
                                                     "persona_id": "P001", "position": 0})
    case.commit()
    db.log_step(case, {"run_id": run, "stage": "personas", "kind": "llm", "ok": True, "ms": 900, "model": "m",
                       "input_tokens": 300, "output_tokens": 100, "retries": 1, "cost_eur": 0.02})
    db.log_step(case, {"run_id": run, "stage": "document_text", "kind": "llm", "ok": False, "ms": 900,
                       "model": "m", "input_tokens": 0, "output_tokens": 0, "retries": 1, "cost_eur": 0.0,
                       "error": "timeout"})
    db.log_step(case, {"run_id": run, "stage": "plot", "kind": "code", "ok": True, "ms": 5})
    db.record_corrections(case, run, [{"employee_id": "200001", "step": "employees", "message": "x"}] * 3)
    return db.kpis(case, run, possible_combinations=4)


def test_all_12_kpis_are_computed(kpi_run):
    assert len(kpi_run) == 12


@pytest.mark.parametrize("kpi,expected", [
    ("pass_rate", 50.0), ("ai_fixes_per_dossier", 1.5), ("documents_marked_synthetic", 100.0),
    ("retries_per_ai_call", 1.0), ("documents_made_vs_asked", 100.0), ("documents_per_hour", 2.0),
    ("cost_per_1000_documents_eur", 5.0), ("tokens_per_document", 100.0), ("reruns_needed", 50.0),
    ("variety_covered", 25.0), ("import_errors", None),
])
def test_kpi_matches_the_hand_calculated_number(kpi_run, kpi, expected):
    value = kpi_run[kpi]
    assert (value["pct"] if isinstance(value, dict) else value) == expected


def test_step_success_rate_is_per_stage(kpi_run):
    rate = kpi_run["step_success_rate"]
    assert rate["document_text"]["pct"] == 0.0
    assert rate["plot"]["pct"] == 100.0
