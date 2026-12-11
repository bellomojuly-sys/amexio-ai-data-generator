"""Run AMEXIO's generator and monitoring dashboard on one local server."""

import argparse
from contextlib import closing, nullcontext
import json
import os
from pathlib import Path

from flask import abort, jsonify, request, send_from_directory
from pydantic import ValidationError

from database import db
from generator.Second_demo_generator import demo_bridge, studio_bridge
from monitoring.app import create_app as create_monitor
from pdf_template_studio.ai_gateway import PORTKEY_MODELS, chat_json
from pipeline.contracts import RunRequest
from pipeline.llm import ProviderError, create_llm

SITE = Path(demo_bridge.__file__).parent / "site"


def create_app():
    app = create_monitor()

    def generator_page():
        return send_from_directory(SITE, "index.html")

    app.add_url_rule("/monitor", endpoint="monitor", view_func=app.view_functions["index"])
    app.view_functions["index"] = generator_page

    @app.get("/<path:name>")
    def generator_asset(name):
        if name not in {"python_bundle.json", "v1_export.js"} and not name.startswith("pyodide/"):
            abort(404)
        return send_from_directory(SITE, name)

    @app.get("/api/generator/settings")
    def settings():
        return jsonify(claude=bool(os.environ.get("LLM_API_KEY")), local=True,
                       portkeyModels=PORTKEY_MODELS)

    @app.post("/api/studio/detect")
    def detect_studio_fields():
        body = request.get_json()
        if not isinstance(body, dict):
            return jsonify(message="Send a field detection request."), 400
        text, key, model, config = (body.get(name, "") for name in
                                     ("text", "apiKey", "model", "configId"))
        if not all(isinstance(value, str) for value in (text, key, model, config)):
            return jsonify(message="Invalid field detection settings."), 400
        if not (text.strip() and key.strip() and model.strip()) or len(text) > 100_000:
            return jsonify(message="Provide PDF text, a Portkey API key and a model slug."), 400
        try:
            result = chat_json([
                {"role": "system", "content": (
                    'Find replaceable examples in the PDF text. Return JSON only as '
                    '{"fields":[{"original":"exact document text","placeholder":"UPPERCASE_SNAKE_CASE"}]}. '
                    'Use whole words and exact values. Exclude headings, labels and boilerplate. '
                    'Prefer names, dates, roles, amounts and other document-specific facts.'
                )},
                {"role": "user", "content": text},
            ], key, model, provider="Portkey", config_id=config)
        except ValueError as error:
            return jsonify(message=str(error).replace(key.strip(), "[redacted]")), 502
        studio = studio_bridge.studio()
        fields = {}
        for item in result["fields"]:
            original = str(item.get("original", "")).strip()
            placeholder = studio.normalize_name(str(item.get("placeholder", "")))
            if (original and placeholder and not studio.is_known_label_text(original)
                    and studio.has_word_boundaries(text, original)):
                fields.setdefault(original, {"original": original, "placeholder": placeholder,
                                             "replace": True})
        return jsonify(fields=list(fields.values()))

    @app.post("/api/generator/run")
    def generate():
        body = request.get_json()
        if not isinstance(body, dict):
            return jsonify(message="Send a generation request object."), 400
        step, mode, seed = body.get("step"), body.get("mode"), body.get("seed", 0)
        if (not isinstance(step, str) or step not in demo_bridge.STEPS
                or mode not in ("fake", "claude") or type(seed) is not int
                or not -(2**53 - 1) <= seed <= 2**53 - 1):
            return jsonify(message="Invalid step, model mode or seed."), 400
        full = step == "documents"
        if full and body.get("approved") is not True:
            return jsonify(message="Approve the configuration before generating dossiers."), 400

        try:
            run_request = RunRequest.model_validate(body.get("request"))
        except ValidationError as error:
            return jsonify(message=str(error)), 400
        if mode == "claude" and run_request.config.employee_count > 25:
            return jsonify(message="Claude runs support up to 25 employees."), 400
        try:
            llm = create_llm(provider="anthropic") if mode == "claude" else None
        except ProviderError as error:
            return jsonify(message=str(error)), 400

        request_json = json.dumps(body["request"])
        database = closing(db.init("case")) if full else nullcontext()
        with database as conn:
            run_id = demo_bridge.RUN_ID
            if full:
                # Reserve the next run number under SQLite's write lock.
                conn.execute("BEGIN IMMEDIATE")
                run_id = db.new_run(conn, "T-HR-1", 1, run_request.config.employee_count,
                                    0, source="mock" if body.get("templateApplied") is True
                                    else "none", seed=seed)
                db.approve_run(conn, run_id, "Local operator")
            try:
                execution = demo_bridge._execute(
                    request_json, mode, step, "{}", seed,
                    llm=llm, conn=conn, run_id=run_id,
                )
            except Exception:
                if conn is not None:
                    conn.rollback()
                    db.set_run_status(conn, run_id, "failed")
                raise
            response = demo_bridge.run_response(execution)
            if execution["status"] == "ok":
                response["files"] = demo_bridge.files_from_execution(
                    execution, request_json, mode, step, seed, execution["llm"].model,
                )
            return app.response_class(demo_bridge._dumps(response), mimetype="application/json")

    return app


ASSETS = ("python_bundle.json", "v1_export.js", "pyodide/pyodide.js")


def missing_assets():
    """The browser files the page needs that have not been built yet."""
    return [name for name in ASSETS if not (SITE / name).is_file()]


def init_databases():
    """Create both databases before serving concurrent dashboard requests."""
    with closing(db.init("case")), closing(db.init("rules")):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    if missing_assets():
        parser.exit(1, "Build the browser assets first. See README.md.\n")
    init_databases()
    create_app().run(host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
