"""Exercise the unified app across the generator, database and dashboard."""

from contextlib import closing
import json

from app import create_app
from database import db
from database.case_store import load_run_db
from generator.Second_demo_generator.demo_bridge import defaults


def test_approved_generation_appears_in_monitoring(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}")
    client = create_app().test_client()
    assert b'monitorLink' in client.get("/").data
    assert b"Generator KPI monitor" in client.get("/monitor").data

    request = json.loads(defaults())["request"]
    body = {"request": request, "mode": "fake", "step": "personas"}
    preview = client.post("/api/generator/run", json=body)
    assert preview.get_json()["status"] == "ok"

    body["step"] = "documents"
    assert client.post("/api/generator/run", json=body).status_code == 400
    with closing(db.init("case")) as conn:
        assert conn.execute("SELECT COUNT(*) FROM run").fetchone()[0] == 0

    body["approved"] = True
    payload = client.post("/api/generator/run", json=body).get_json()
    assert payload["status"] == "ok"
    run_id = payload["result"]["run_id"]
    assert {line["run_id"] for line in json.loads(payload["files"]["trace.json"])} == {run_id}
    assert any(path.endswith("/case.json") for path in payload["files"])
    with closing(db.init("case")) as conn:
        assert len(load_run_db(conn, run_id)) == len(payload["result"]["cases"])

    dashboard = client.get("/api/dashboard")
    assert dashboard.status_code == 200
    assert run_id in dashboard.get_data(as_text=True)


def test_studio_accepts_a_custom_portkey_slug_and_validates_detected_fields(monkeypatch):
    def gateway(messages, key, model, provider, config_id):
        assert messages[-1]["content"] == "Employee: Alice Example"
        assert (key, model, provider, config_id) == ("test-key", "custom-slug", "Portkey", "route-id")
        return {"fields": [
            {"original": "Alice Example", "placeholder": "employee name"},
            {"original": "Never in the document", "placeholder": "invented"},
        ]}

    monkeypatch.setattr("app.chat_json", gateway)
    client = create_app().test_client()
    response = client.post("/api/studio/detect", json={
        "text": "Employee: Alice Example", "apiKey": "test-key",
        "model": "custom-slug", "configId": "route-id",
    })
    assert response.status_code == 200
    assert response.get_json() == {"fields": [
        {"original": "Alice Example", "placeholder": "EMPLOYEE_NAME", "replace": True},
    ]}


def test_wsgi_refuses_to_start_without_browser_assets(monkeypatch, tmp_path):
    import importlib
    import sys

    import app
    import pytest

    monkeypatch.setattr(app, "SITE", tmp_path)
    assert app.missing_assets() == list(app.ASSETS)
    sys.modules.pop("wsgi", None)
    with pytest.raises(RuntimeError, match="Browser assets not built"):
        importlib.import_module("wsgi")
