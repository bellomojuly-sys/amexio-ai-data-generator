"""The monitoring dashboard: a small Flask server over case.db and rules.db.

Run it from the repository root:

    python -m monitoring.app            # reads database/data (or DATABASE_URL)
    python -m monitoring.app --demo     # reads the demo database made by monitoring.seed_demo

Then open http://127.0.0.1:5000. See monitoring/README.md.
"""

import argparse
import os
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory

from database import db

from . import queries

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
DEMO_FOLDER = HERE / "demo_data"


def _rules():
    rules_conn = db.init("rules")
    queries.init_targets(rules_conn)
    return rules_conn


def _open():
    return db.init("case"), _rules()


def create_app():
    app = Flask(__name__, static_folder=None)

    @app.get("/")
    def index():
        return send_from_directory(STATIC, "index.html")

    @app.get("/static/<path:name>")
    def static_files(name):
        return send_from_directory(STATIC, name)

    @app.get("/api/dashboard")
    def dashboard():
        case_conn, rules_conn = _open()
        try:
            return jsonify(queries.dashboard(case_conn, rules_conn))
        finally:
            case_conn.close()
            rules_conn.close()

    @app.get("/api/dossier")
    def dossier():
        case_id = request.args.get("case_id", "")
        case_conn, rules_conn = _open()
        try:
            detail = queries.dossier_detail(case_conn, case_id)
        finally:
            case_conn.close()
            rules_conn.close()
        if detail is None:
            abort(404, description=f"No dossier {case_id!r}")
        return jsonify(detail)

    @app.put("/api/targets/<kpi>")
    def set_target(kpi):
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or "target" not in body:
            return jsonify(error='Send JSON like {"target": 92} or {"target": null}'), 400
        rules_conn = _rules()
        try:
            return jsonify(queries.set_target(rules_conn, kpi, body["target"], body.get("by")))
        except KeyError as e:
            return jsonify(error=str(e.args[0])), 404
        except ValueError as e:
            return jsonify(error=str(e)), 400
        finally:
            rules_conn.close()

    @app.post("/api/targets/reset")
    def reset_targets():
        rules_conn = _rules()
        try:
            return jsonify(queries.reset_targets(rules_conn))
        finally:
            rules_conn.close()

    return app


def main():
    parser = argparse.ArgumentParser(description="AMEXIO generator monitoring dashboard")
    parser.add_argument("--demo", action="store_true",
                        help="read the demo database in monitoring/demo_data (make it with "
                             "python -m monitoring.seed_demo)")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    if args.demo:
        if not (DEMO_FOLDER / "case.db").exists():
            raise SystemExit("No demo database yet. Make it first: python -m monitoring.seed_demo")
        os.environ["DATABASE_URL"] = "sqlite:///" + str(DEMO_FOLDER)
    print(f"Monitoring dashboard on http://127.0.0.1:{args.port}  (Ctrl+C to stop)")
    create_app().run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
