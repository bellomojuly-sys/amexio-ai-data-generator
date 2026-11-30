"""C2 — a Case goes into case.db and comes back equal, for every real case in the team repo.

Run from the database folder with the repository root on the path:
    AMEXIO_REPO=/path/to/amexio-ai-data-generator python3 test_case_store.py
Needs the team's requirements (pydantic). db.py itself still needs nothing.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(os.environ.get("AMEXIO_REPO", Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from case_model import Case
    from case_model.storage import load_case
except ImportError as e:
    sys.exit(f"SKIP: case_model not found under {REPO} ({e}). Set AMEXIO_REPO to the repo root.")

import db  # noqa: E402
from case_store import load_case_db, load_domain, save_case_db, save_domain  # noqa: E402
from case_model.domain import get_domain  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("PASS  " if ok else "FAIL  ") + name + (f"  ({detail})" if detail else ""))


os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mkdtemp()
conn = db.init("case")


def new_approved_run():
    """One run per fixture set: the same case number (100101) appears in several sets."""
    rid = db.new_run(conn, "T-HR-1", 1, 1, 0, year=2026)
    db.approve_run(conn, rid, "test")
    return rid


# every case folder in the repo's demo fixtures (case.json + cast.json + storyline.json + documents.json)
folders = sorted(p.parent for p in (REPO / "case_model" / "fixtures" / "demo_cases").rglob("case.json"))
check("C2 found the team's demo cases", len(folders) > 0, f"{len(folders)} cases")

docs_total = 0
for folder in folders:
    original = load_case(folder)
    name = folder.relative_to(REPO / "case_model" / "fixtures" / "demo_cases")
    try:
        cid = save_case_db(conn, original, new_approved_run())
    except Exception as e:      # noqa: BLE001
        check(f"C2 {name} saved", False, f"{type(e).__name__}: {e}")
        continue
    back = load_case_db(conn, cid)
    same = back == original
    same_json = back.model_dump(mode="json") == original.model_dump(mode="json")
    docs_total += len(original.documents)
    check(f"C2 {name} round-trips", same and same_json,
          f"{len(original.personas)} personas, {len(original.events)} events, {len(original.documents)} docs")

# the reference dossier the export is checked against
golden = REPO / "case_model" / "reference_dossier.golden.json"
if golden.exists():
    ref = Case.model_validate(json.loads(golden.read_text()))
    ref_cid = save_case_db(conn, ref, new_approved_run())
    check("C2 reference dossier 100101 (golden) round-trips", load_case_db(conn, ref_cid) == ref)

# signed_by (v1.2) is in no fixture: add it to one event and round-trip
raw = load_case(folders[0]).model_dump(mode="json")
event_id = next(i for i, e in raw["events"].items() if len(e["participant_ids"]) > 1)
raw["events"][event_id]["signed_by"] = raw["events"][event_id]["participant_ids"][1]
signed = Case.model_validate(raw)
check("C2 an event's signer (signed_by) round-trips",
      load_case_db(conn, save_case_db(conn, signed, new_approved_run())) == signed)

# the domain configuration (event types, document types, roles, rules) round-trips through rules.db
rules = db.init("rules")
save_domain(rules, get_domain("hr"), "Content Server Categories:HR Document")
check("domain config (DomainConfig) of HR round-trips through rules.db",
      load_domain(rules, "hr") == get_domain("hr"))

# a failed save leaves nothing behind
first = load_case(folders[0])
same_run = conn.execute("SELECT run_id FROM dossier ORDER BY case_id LIMIT 1").fetchone()[0]
first = load_case_db(conn, conn.execute("SELECT case_id FROM dossier WHERE run_id = ?", (same_run,)).fetchone()[0])
before = conn.execute("SELECT COUNT(*) FROM persona").fetchone()[0]
try:
    save_case_db(conn, first, same_run)   # the same case twice in one run
    refused = False
except Exception:               # noqa: BLE001
    refused = True
after = conn.execute("SELECT COUNT(*) FROM persona").fetchone()[0]
check("C2 a failed save stores nothing (one transaction)", refused and before == after)

print(f"\n{docs_total} documents checked")
print("ALL TESTS PASSED" if all(results) else f"{results.count(False)} TEST(S) FAILED")
sys.exit(0 if all(results) else 1)
