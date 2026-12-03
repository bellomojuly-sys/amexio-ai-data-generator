"""C2: a Case goes into case.db and comes back equal, for every real case in the repo,
a second domain, and a whole run. Run: python -m pytest database"""

import json
from pathlib import Path

import pytest

from case_model import Case
from case_model.domain import get_domain
from case_model.storage import load_case
from case_model.test_domains import _claim
from database import db
from database.case_store import load_case_db, load_domain, load_run_db, save_case_db, save_domain

REPO = Path(__file__).resolve().parent.parent
DEMO = REPO / "case_model" / "fixtures" / "demo_cases"
FOLDERS = sorted(p.parent for p in DEMO.rglob("case.json"))
GOLDEN = REPO / "case_model" / "reference_dossier.golden.json"


@pytest.fixture
def case_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}")
    conn = db.init("case")
    yield conn
    conn.close()


def approved_run(conn):
    run_id = db.new_run(conn, "T-HR-1", 1, 1, 0, year=2026)
    db.approve_run(conn, run_id, "test")
    return run_id


def round_trip(conn, case):
    return load_case_db(conn, save_case_db(conn, case, approved_run(conn)))


def test_the_demo_cases_are_found():
    assert len(FOLDERS) >= 18


@pytest.mark.parametrize("folder", FOLDERS, ids=[str(f.relative_to(DEMO)) for f in FOLDERS])
def test_a_demo_case_round_trips(case_db, folder):
    case = load_case(folder)
    back = round_trip(case_db, case)
    assert back == case
    assert back.model_dump(mode="json") == case.model_dump(mode="json")


def test_the_reference_dossier_100101_round_trips(case_db):
    ref = Case.model_validate(json.loads(GOLDEN.read_text()))
    assert round_trip(case_db, ref) == ref


def test_a_second_domain_round_trips(case_db):
    """An insurance claim (case_model/test_domains.py): other roles, event types and document
    types, no employment. The database stays free of domain lists."""
    claim = _claim().build()
    back = round_trip(case_db, claim)
    assert back == claim
    assert back.domain == "insurance_claim"


def test_an_event_signer_round_trips(case_db):
    raw = load_case(FOLDERS[0]).model_dump(mode="json")
    event_id = next(i for i, e in raw["events"].items() if len(e["participant_ids"]) > 1)
    raw["events"][event_id]["signed_by"] = raw["events"][event_id]["participant_ids"][1]
    signed = Case.model_validate(raw)
    assert round_trip(case_db, signed) == signed


def test_a_failed_save_stores_nothing(case_db):
    case = load_case(FOLDERS[0])
    run_id = approved_run(case_db)
    save_case_db(case_db, case, run_id)
    before = case_db.execute("SELECT COUNT(*) FROM persona").fetchone()[0]
    with pytest.raises(Exception, match="UNIQUE"):
        save_case_db(case_db, case, run_id)               # the same case twice in one run
    assert case_db.execute("SELECT COUNT(*) FROM persona").fetchone()[0] == before


def test_only_a_validated_case_is_saved(case_db):
    with pytest.raises(TypeError, match="validated Case"):
        save_case_db(case_db, {"case_number": "100101"}, approved_run(case_db))


# ---------- a whole run (DB-03) ----------

def test_a_run_reloads_by_its_run_id(case_db):
    first, second = (load_case(f) for f in FOLDERS[:2])
    run_id = approved_run(case_db)
    for case in (second, first):                          # saved out of order
        save_case_db(case_db, case, run_id)
    expected = sorted([first, second], key=lambda c: c.case_number)
    assert load_run_db(case_db, run_id) == expected


def test_an_unknown_run_id_raises(case_db):
    with pytest.raises(KeyError, match="Unknown run: GEN-2099-0001"):
        load_run_db(case_db, "GEN-2099-0001")


def test_a_run_without_cases_yet_is_empty(case_db):
    assert load_run_db(case_db, approved_run(case_db)) == []


# ---------- the domain configuration in rules.db ----------

def test_the_hr_domain_config_round_trips(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}")
    rules = db.init("rules")
    save_domain(rules, get_domain("hr"), "Content Server Categories:HR Document")
    assert load_domain(rules, "hr") == get_domain("hr")
