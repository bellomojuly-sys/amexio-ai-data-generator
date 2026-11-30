"""
Tests for the database (decision log 20). Run:  python3 test_db.py
Every line should say PASS. Uses a temporary folder, never the real data.
"""
import ast
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mkdtemp()
import db  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("PASS  " if ok else "FAIL  ") + name + (f"  ({detail})" if detail else ""))


def refused(conn, table, row):
    try:
        db.insert(conn, table, row)
        conn.rollback()
        return False, "accepted"
    except (sqlite3.IntegrityError, ValueError) as e:
        conn.rollback()
        return True, str(e).splitlines()[0]


# ---------- C1: zero setup — only the standard library ----------
imports = set()
for f in ("db.py",):
    for node in ast.walk(ast.parse(Path(f).read_text())):
        if isinstance(node, ast.Import):
            imports |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imports.add(node.module.split(".")[0])
third_party = sorted(m for m in imports if m not in sys.stdlib_module_names)
check("C1 only the Python standard library", not third_party, ", ".join(third_party) or "no installs")

rules = db.init("rules")
case = db.init("case")
check("C1 both databases created with no configuration", True)

# ---------- a minimal valid dossier ----------
db.insert(rules, "domain", {"domain_id": "HR", "name": "HR", "oc_category": "Content Server Categories:HR Document", "config": "{}"})
db.insert(rules, "template", {"template_id": "T-HR-1", "domain_id": "HR", "version": 1, "written_by": "ai", "created_at": "2026-11-24"})
rules.commit()

db.insert(case, "run", {"run_id": "GEN-2026-0001", "template_id": "T-HR-1", "template_version": 1, "source": "mock",
                       "dossier_count": 2, "docs_requested": 10, "status": "approved", "approved_by": "stylianos"})
for cid, num in (("C1", "100101"), ("C2", "100102")):
    db.insert(case, "dossier", {"case_id": cid, "run_id": "GEN-2026-0001", "case_number": num, "employee_number": num, "folder_title": num + " Test"})
    db.insert(case, "organisation", {"case_id": cid, "organisation_id": "ORG-01", "name": "Fictional B.V."})
    db.insert(case, "persona", {"case_id": cid, "persona_id": "P001", "organisation_id": "ORG-01", "name": "Jan de Vries", "role": "employee", "date_of_birth": "1990-04-14"})
    db.insert(case, "event", {"case_id": cid, "event_id": "EVT-001", "type": "hire", "label": "Hired", "date": "2026-01-01"})
    db.insert(case, "document", {"case_id": cid, "document_id": "DOC-001", "event_id": "EVT-001", "employee_id": num, "type": "employment_contract", "metadata_type": "employment_contract",
                                 "text": "...", "document_date": "2026-01-01", "confidential": 1})
case.commit()
check("C3 the same IDs (P001, EVT-001, DOC-001) in two dossiers of one run are accepted", True, "composite keys")

# ---------- C3: refuses bad data ----------
bad = [
    ("duplicate person ID inside one dossier", "persona", {"case_id": "C1", "persona_id": "P001", "name": "X", "role": "employee"}),
    ("link to a person in another dossier", "event_participant", {"case_id": "C1", "event_id": "EVT-001", "persona_id": "P009", "position": 0}),
    ("date not in ISO format", "event", {"case_id": "C1", "event_id": "EVT-003", "type": "training", "label": "x", "date": "12/03/2026"}),
    ("impossible calendar date", "event", {"case_id": "C1", "event_id": "EVT-004", "type": "training", "label": "x", "date": "2026-13-40"}),
    ("currency not 3 letters", "employment", {"employment_id": "E1", "position_in_list": 0, "case_id": "C1", "persona_id": "P001", "organisation_id": "ORG-01", "position": "Dev",
                                              "department": "IT", "start_date": "2026-01-01", "contract_type": "Permanent", "hours": 40, "salary_amount": "3850.00", "salary_currency": "EURO"}),
    ("unknown contract type", "employment", {"employment_id": "E2", "position_in_list": 0, "case_id": "C1", "persona_id": "P001", "organisation_id": "ORG-01", "position": "Dev",
                                             "department": "IT", "start_date": "2026-01-01", "contract_type": "Freelance", "hours": 40, "salary_amount": "3850.00", "salary_currency": "EUR"}),
    ("restricted document without access group", "document", {"case_id": "C1", "document_id": "DOC-002", "event_id": "EVT-001", "employee_id": "100101",
                                                               "type": "payslip", "metadata_type": "payslip", "text": "...", "document_date": "2026-04-14", "confidential": 1, "restricted": 1}),
    ("document not marked SYNTHETIC", "document", {"case_id": "C1", "document_id": "DOC-003", "event_id": "EVT-001", "employee_id": "100101",
                                                   "type": "payslip", "metadata_type": "payslip", "text": "...", "document_date": "2026-04-14", "confidential": 1, "data_type": "REAL"}),
    ("document linked to an event that doesn't exist", "document", {"case_id": "C1", "document_id": "DOC-004", "event_id": "EVT-099", "employee_id": "100101",
                                                                    "type": "payslip", "metadata_type": "payslip", "text": "...", "document_date": "2026-04-14", "confidential": 1}),
    ("run started without human check 1", "run", {"run_id": "GEN-2026-0002", "template_id": "T-HR-1", "template_version": 1, "source": "mock",
                                                  "dossier_count": 1, "docs_requested": 5, "status": "generating"}),
    ("same case number twice in one run", "dossier", {"case_id": "C4", "run_id": "GEN-2026-0001", "case_number": "100101", "employee_number": "100104", "folder_title": "x"}),
    ("unknown review decision", "review", {"review_id": "R1", "case_id": "C1", "decision": "maybe", "picked_as": "flagged", "reviewer": "x", "reviewed_at": "2026-11-24"}),
    ("review not picked as flagged or random sample", "review", {"review_id": "R2", "case_id": "C1", "decision": "approve", "picked_as": "because", "reviewer": "x", "reviewed_at": "2026-11-30"}),
    ("a code stage with token counts", "step_log", {"log_id": "L1", "run_id": "GEN-2026-0001", "stage": "plot", "kind": "code", "ok": 1, "input_tokens": 10}),
    ("an event signed by a person not in the dossier", "event", {"case_id": "C1", "event_id": "EVT-009", "type": "hire", "date": "2026-01-01", "signed_by": "P009"}),
]
for name, table, row in bad:
    conn = rules if table in ("domain", "template", "template_field", "template_edit", "edit_target") else case
    ok, why = refused(conn, table, row)
    check("C3 refuses: " + name, ok, why)

bad_rules = [
    ("a second template with the same version", "template", {"template_id": "T-HR-1b", "domain_id": "HR", "version": 1, "written_by": "ai", "created_at": "2026-11-24"}),
    ("an edit with an unknown scope", "template_edit", {"edit_id": "ED1", "template_id": "T-HR-1", "scope": "some", "change": "{}", "edited_by": "x", "created_at": "2026-11-24"}),
]
for name, table, row in bad_rules:
    ok, why = refused(rules, table, row)
    check("C3 refuses: " + name, ok, why)

# ---------- C4: portable ----------
for f in ("schema_rules.sql", "schema_case.sql"):
    found = db.sqlite_only_constructs(Path(f).read_text())
    check(f"C4 {f} uses no SQLite-only SQL", not found, ", ".join(found) or "clean")
src = Path("db.py").read_text()
others = [f.name for f in Path(".").glob("*.py") if f.name not in ("db.py", "test_db.py") and "sqlite3" in f.read_text()]
check("C4 the engine is only touched inside db.py", not others, ", ".join(others) or "no other module imports sqlite3")

# ---------- helpers: run IDs, check 1, trace lines ----------
r1 = db.new_run(case, "T-HR-1", 1, 2, 10, year=2027)
r2 = db.new_run(case, "T-HR-1", 1, 2, 10, year=2027)
check("helpers: run IDs are GEN-YYYY-NNNN and count up", (r1, r2) == ("GEN-2027-0001", "GEN-2027-0002"), f"{r1}, {r2}")
db.approve_run(case, r1, "stylianos")
try:
    db.approve_run(case, r1, "stylianos"); twice = False
except ValueError:
    twice = True
check("helpers: a run is approved once (check 1)", twice)
try:
    db.log_step(case, {"run_id": r1, "stage": "party", "kind": "code", "ok": True, "ms": 1}); unknown = False
except ValueError:
    unknown = True
check("helpers: unknown pipeline stage refused", unknown)

# ---------- C5: the 12 KPIs from known numbers ----------
k_run = db.new_run(case, "T-HR-1", 1, 2, 4, year=2028)
db.approve_run(case, k_run, "stylianos")
case.execute("UPDATE run SET docs_made = 4, started_at = '2028-01-01T10:00:00+00:00', ended_at = '2028-01-01T12:00:00+00:00' WHERE run_id = ?", (k_run,))
for i, num in enumerate(("200001", "200002")):
    cid = f"K{i}"
    db.insert(case, "dossier", {"case_id": cid, "run_id": k_run, "case_number": num, "employee_number": num,
                                "validator_errors": i, "attempt": 1 + i})       # K0 passes, K1 has 1 error and was re-run
    db.insert(case, "organisation", {"case_id": cid, "organisation_id": "ORG-01", "name": "Fictional B.V."})
    db.insert(case, "persona", {"case_id": cid, "persona_id": "P001", "organisation_id": "ORG-01", "name": "A", "role": "employee"})
    for j, t in enumerate(("payslip", "payslip")):
        d = f"DOC-00{j + 1}"
        db.insert(case, "document", {"case_id": cid, "document_id": d, "employee_id": num, "type": t, "metadata_type": t,
                                     "document_date": "2028-01-25", "confidential": 1})
        db.insert(case, "document_participant", {"case_id": cid, "document_id": d, "persona_id": "P001", "position": 0})
case.commit()
db.log_step(case, {"run_id": k_run, "stage": "personas", "kind": "llm", "ok": True, "ms": 900, "model": "m",
                   "input_tokens": 300, "output_tokens": 100, "retries": 1, "cost_eur": 0.02})
db.record_corrections(case, k_run, [{"employee_id": "200001", "step": "employees", "message": "x"}] * 3)
db.log_step(case, {"run_id": k_run, "stage": "document_text", "kind": "llm", "ok": False, "ms": 900, "model": "m",
                   "input_tokens": 0, "output_tokens": 0, "retries": 1, "cost_eur": 0.0, "error": "timeout"})
db.log_step(case, {"run_id": k_run, "stage": "plot", "kind": "code", "ok": True, "ms": 5})
k = db.kpis(case, k_run, possible_combinations=4)
expect = {
    "pass_rate": 50.0, "ai_fixes_per_dossier": 1.5, "documents_marked_synthetic": 100.0,
    "retries_per_ai_call": 1.0, "documents_made_vs_asked": 100.0, "documents_per_hour": 2.0,
    "cost_per_1000_documents_eur": 5.0, "tokens_per_document": 100.0, "reruns_needed": 50.0,
    "variety_covered": 25.0, "import_errors": None,
}
got = {key: (v["pct"] if isinstance(v, dict) and "pct" in v else v) for key, v in k.items() if key in expect}
check("C5 all 12 KPIs computed", len(k) == 12, f"{len(k)} KPIs")
check("C5 KPI values match hand-calculated numbers", got == expect,
      "; ".join(f"{key}={got[key]}" for key in expect if got[key] != expect[key]) or "11 values + per-stage rate")
check("C5 step success rate is per stage", k["step_success_rate"]["document_text"]["pct"] == 0.0
      and k["step_success_rate"]["plot"]["pct"] == 100.0)

print("\nALL TESTS PASSED" if all(results) else f"\n{results.count(False)} TEST(S) FAILED")
sys.exit(0 if all(results) else 1)
