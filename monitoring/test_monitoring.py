"""pytest: the monitoring dashboard's queries and API, on the demo database and an empty one."""

import pytest

from database import db
from monitoring import queries
from monitoring.app import create_app
from monitoring.seed_demo import RUNS, seed

KPI_FIELDS = ["pass_rate", "fixes_per_dossier", "step_min", "variety_run", "synthetic",
              "retries_per_call", "import_errors", "made_vs_asked", "docs_per_hour",
              "cost_per_1k", "tokens_per_doc", "rerun_rate"]


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}")   # restored after the test
    seed(tmp_path)
    case_conn, rules_conn = db.init("case"), db.init("rules")
    yield case_conn, rules_conn
    case_conn.close()
    rules_conn.close()


@pytest.fixture
def empty(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}")
    case_conn, rules_conn = db.init("case"), db.init("rules")
    queries.init_targets(rules_conn)
    yield case_conn, rules_conn
    case_conn.close()
    rules_conn.close()


@pytest.fixture
def client(demo):
    return create_app().test_client()


def test_every_demo_run_has_the_12_kpis(demo):
    data = queries.dashboard(*demo)
    assert data["demo"] is True
    assert len(data["runs"]) == len(RUNS)
    for run in data["runs"]:
        assert all(field in run for field in KPI_FIELDS)


def test_the_numbers_are_db_kpis_in_dashboard_units(demo):
    case_conn, rules_conn = demo
    run = queries.dashboard(case_conn, rules_conn)["runs"][-1]
    k = db.kpis(case_conn, run["run_id"], possible_combinations=36)      # HR: 4 roles x 9 document types
    assert run["pass_rate"] == k["pass_rate"]["pct"]
    assert run["fixes_per_dossier"] == round(k["ai_fixes_per_dossier"] * 100)       # per 100 dossiers
    assert run["retries_per_call"] == round(k["retries_per_ai_call"] * 100, 1)      # per 100 AI calls
    assert run["variety_run"] == k["variety_covered"]["pct"]
    assert run["cost_per_1k"] == k["cost_per_1000_documents_eur"]
    assert run["rerun_rate"] == k["reruns_needed"]["pct"]


def test_variety_lists_every_possible_pair_per_domain(demo):
    variety = queries.dashboard(*demo)["variety"]
    assert sum(1 for v in variety if v["domain"] == "hr") == 36
    assert {v["domain"] for v in variety} == {"hr", "insurance", "criminal_law"}


def test_an_empty_database_gives_an_empty_dashboard(empty):
    data = queries.dashboard(*empty)
    assert data["runs"] == [] and data["dossiers"] == [] and data["demo"] is False
    assert len(data["targets"]) == 12


def test_the_api_serves_the_page_and_the_data(client):
    assert client.get("/").status_code == 200
    data = client.get("/api/dashboard").get_json()
    case_id = data["dossiers"][0]["case_id"]
    detail = client.get("/api/dossier", query_string={"case_id": case_id}).get_json()
    assert detail["case_id"] == case_id and detail["documents"]
    assert all(d["data_type"] == "SYNTHETIC" for d in detail["documents"])
    assert client.get("/api/dossier", query_string={"case_id": "nope"}).status_code == 404


def test_a_saved_target_is_stored_for_everyone(client):
    res = client.put("/api/targets/cost_per_1k", json={"target": 10})
    assert res.status_code == 200 and res.get_json()["target"] == 10
    targets = {t["kpi"]: t for t in client.get("/api/dashboard").get_json()["targets"]}
    assert targets["cost_per_1k"]["target"] == 10 and targets["cost_per_1k"]["updated_at"]

    client.post("/api/targets/reset")
    targets = {t["kpi"]: t for t in client.get("/api/dashboard").get_json()["targets"]}
    assert targets["cost_per_1k"]["target"] is None                      # open again, as in the KPI Overview


@pytest.mark.parametrize("kpi,body,status", [
    ("synthetic", {"target": 90}, 400),          # a safety check, not a target to tune
    ("tokens_per_doc", {"target": 1000}, 400),   # 'going down every run' has no number
    ("pass_rate", {"target": 120}, 400),         # more than 100%
    ("pass_rate", {"target": "high"}, 400),
    ("pass_rate", {}, 400),
    ("no_such_kpi", {"target": 1}, 404),
])
def test_a_wrong_target_is_refused(client, kpi, body, status):
    assert client.put(f"/api/targets/{kpi}", json=body).status_code == status


def test_the_monitoring_sql_is_portable():
    sql = queries.SCHEMA.read_text(encoding="utf-8") + (queries.HERE / "queries.py").read_text(encoding="utf-8")
    assert db.sqlite_only_constructs(sql) == []


def test_a_real_pipeline_run_shows_up_on_the_dashboard(empty):
    """The chain (with the fake LLM) writes a run to case.db; the dashboard reads it back."""
    import json
    from pathlib import Path

    from pipeline.chain import run_chain
    from pipeline.contracts import RunRequest

    request = RunRequest.model_validate(json.loads(
        (Path(__file__).resolve().parent.parent / "pipeline" / "fixtures" / "run_request.json")
        .read_text(encoding="utf-8")))
    case_conn, rules_conn = empty
    run_id = db.new_run(case_conn, "T-HR-1", 1, 10, 0, year=2026)
    db.approve_run(case_conn, run_id, "test")
    result = run_chain(request, conn=case_conn, run_id=run_id)

    data = queries.dashboard(case_conn, rules_conn)
    assert [r["run_id"] for r in data["runs"]] == [run_id]
    run = data["runs"][0]
    assert data["demo"] is False and run["domain"] == "hr"
    assert run["dossiers"] == len(result.cases)
    assert set(run["stages"]) == {line.stage for line in result.trace}
