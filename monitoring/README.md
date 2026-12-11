# AMEXIO generator — monitoring dashboard

**Owner:** Mike (A1 Architecture & Orchestration).
**Built from:** the KPI Overview (2 Nov 2026), the Monitoring Plan, and dashboard v4 after three feedback rounds (Stylianos, Giulia's team review, the stakeholder).

A small Flask server that shows the 12 KPIs of every generator run. It reads `case.db` through `database/db.py` and uses `db.kpis()` for every number, so the dashboard and the rest of the code share one definition of each KPI.

| File | What |
|---|---|
| `app.py` | Flask server: the page and a JSON API |
| `queries.py` | everything the dashboard reads (runs, dossiers, variety) and the KPI targets it saves |
| `schema_monitoring.sql` | the `kpi_target` table, added to `rules.db` when the server starts |
| `seed_demo.py` | fills a separate demo database with made-up runs |
| `static/` | the page: `index.html`, `dashboard.css`, `runtime.js` (loads the data, redraws), `dashboard.js` (cards, charts, tables), `vendor/d3.min.js` (d3 v7.9.0, ISC licence) |
| `test_monitoring.py` | pytest: KPI numbers, the API, targets, an empty database, a real `run_chain` run |

## Run it

From the repository root, after `pip install -r requirements.txt`:

```bash
python -m monitoring.app              # reads database/data/case.db (or DATABASE_URL)
```

Open <http://127.0.0.1:5000>. With no runs yet the page says so.

To show it with made-up runs (16 runs, 820 dossiers, three domains, Haiku / Sonnet / Opus):

```bash
python -m monitoring.seed_demo        # writes monitoring/demo_data/ (git-ignored)
python -m monitoring.app --demo
```

The demo never touches `database/data`. Its runs use template ids starting with `DEMO-`, and the page shows a "Demo data" badge when every run is one of them.

Other options: `--port 5001`. Another database folder: set `DATABASE_URL=sqlite:////path/to/folder` (PowerShell: `$env:DATABASE_URL="sqlite:///C:/path/to/folder"`).

## Where each number comes from

| On the dashboard | From |
|---|---|
| pass rate, re-runs, AI fixes | `dossier` (`validator_errors`, `case_model_ok`, `attempt`, `ai_fixes`) via `db.kpis` |
| step success, retries, tokens, cost | `step_log` (one row per TraceLine) via `db.kpis` |
| documents SYNTHETIC, documents per run | `document` (the schema only allows `data_type = 'SYNTHETIC'`) |
| documents made vs. asked, per hour | `run` (`docs_requested`, `docs_made`, `started_at`, `ended_at`) |
| import errors | `export_package.import_errors` (empty until AMEXIO runs an import test) |
| variety covered | (role, document type) pairs in `document_participant` × `persona`, divided by roles × document types of the domain (`rules.db`, else the case model's own domain) |
| AI model of a run | the model used most in that run's `step_log` |
| targets | `kpi_target` in `rules.db` |

The dashboard shows AI fixes and retries **per 100** (11 fixes per 100 dossiers instead of 0.11 per dossier): the same calculation as `db.kpis`, times 100 (stakeholder feedback, 2 Dec).

## API

| Call | Answer |
|---|---|
| `GET /api/dashboard` | runs (KPIs per run), dossiers, variety pairs, targets, pipeline stages |
| `GET /api/dossier?case_id=GEN-2026-0001/100101` | one dossier's documents and reviews |
| `PUT /api/targets/<kpi>` with `{"target": 92}` or `{"target": null}` | saves a target (null = open) |
| `POST /api/targets/reset` | puts every target back to the KPI Overview value |

Only the targets are written. `case.db` is read-only for the dashboard.

## Rules it follows (database/README.md)

- `database/db.py` opens every connection; the SQL is portable (the test checks it with `db.sqlite_only_constructs`).
- The targets table uses `CREATE TABLE IF NOT EXISTS`, so it can be added to an existing `rules.db` without touching the team's schema files. If the team prefers, it can move into `schema_rules.sql`.
- No login: anyone who can reach the server can change a target. Run it on your own computer (it listens on 127.0.0.1 only).

## Tests

```bash
python -m pytest monitoring
```

## Not done yet

- **Step success per dossier:** `run_chain` logs its steps per run (`step_log.case_id` is empty), so the dossier panel shows checks and documents, not a step trail. Passing `case_id` to `db.log_step` would add it.
- **Real numbers:** until real runs are logged, the only data is the demo. Targets for documents per hour and cost are open until AMEXIO answers.
