"""
Database access for the AMEXIO data generator.

One place opens the databases, so the engine can change without touching the rest
of the code. Today: SQLite, two files (rules.db, case.db), Python standard library
only. A later move to Postgres changes this module and the DATABASE_URL setting.

    DATABASE_URL=sqlite:///./data      (default: a 'data' folder next to this file)
"""
import datetime
import os
import re
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMAS = {"rules": HERE / "schema_rules.sql", "case": HERE / "schema_case.sql"}

# SQL that only works in SQLite. The schema and the queries must not use any of it,
# so a switch to Postgres stays a change in this module only (criterion C4).
SQLITE_ONLY = [r"\bAUTOINCREMENT\b", r"\bdate\s*\(", r"\bdatetime\s*\(", r"\bjson_extract\b",
               r"\bjson_each\b", r"\bGLOB\b", r"\bPRAGMA\b", r"\bINSERT\s+OR\b",
               r"\bWITHOUT\s+ROWID\b", r"\bstrftime\b", r"\bIFNULL\b"]


def _sqlite_folder():
    url = os.environ.get("DATABASE_URL", "sqlite:///" + str(HERE / "data"))
    if not url.startswith("sqlite:///"):
        raise NotImplementedError(
            "Only SQLite is wired up. To use Postgres, add a Postgres branch here "
            "(the schema is already portable). DATABASE_URL was: " + url)
    folder = Path(url[len("sqlite:///"):])
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def connect(which):
    """Open 'rules' or 'case'. Foreign keys are switched on for every connection."""
    if which not in SCHEMAS:
        raise ValueError("which must be 'rules' or 'case'")
    conn = sqlite3.connect(_sqlite_folder() / f"{which}.db")
    conn.execute("PRAGMA foreign_keys = ON")   # SQLite ignores foreign keys without this
    conn.row_factory = sqlite3.Row
    return conn


def init(which):
    """Create the tables if they don't exist yet."""
    conn = connect(which)
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        ("domain" if which == "rules" else "run",)).fetchone()
    if not exists:
        conn.executescript(SCHEMAS[which].read_text(encoding="utf-8"))
        conn.commit()
    return conn


def sqlite_only_constructs(sql_text):
    """Return the SQLite-only constructs found in a piece of SQL (should be none)."""
    code = re.sub(r"--[^\n]*", "", sql_text)        # comments don't count
    return [p for p in SQLITE_ONLY if re.search(p, code, re.IGNORECASE)]


# ---------- checks done in code instead of in the database ----------

DATE_COLUMNS = {"date", "end_date", "start_date", "document_date", "date_of_birth"}


def iso_date(value):
    """True if value is a real calendar date written as YYYY-MM-DD."""
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        datetime.date.fromisoformat(value)
        return True
    except ValueError:
        return False


def insert(conn, table, row):
    """Insert one row after the checks the database itself can't do portably."""
    for col, val in row.items():
        if col in DATE_COLUMNS and val is not None and not iso_date(val):
            raise ValueError(f"{table}.{col} must be an ISO date (YYYY-MM-DD), got {val!r}")
    if not re.fullmatch(r"[a-z_]+", table) or not all(re.fullmatch(r"[a-z_]+", c) for c in row):
        raise ValueError("bad table or column name")
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(row.values()))


# ---------- pipeline helpers (the only way the app writes run state) ----------

# Steps 1-9 of the pipeline contract §3, by the names the trace writes (pipeline/chain.py). Checked here, not with a CHECK, because the
# list will grow and changing a CHECK in SQLite means rebuilding the table.
STAGES = ("personas", "cm_id", "plot", "event_content", "dates_participants",
          "document_plan", "document_text", "fill", "export")


def _now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def new_run(conn, template_id, template_version, dossier_count, docs_requested,
            source="mock", upload_cap=None, seed=None, year=None):
    """Create a draft run and return its ID, GEN-YYYY-NNNN (next number in that year)."""
    year = year or datetime.date.today().year
    prefix = f"GEN-{year}-"
    taken = [r[0] for r in conn.execute("SELECT run_id FROM run WHERE run_id LIKE ?", (prefix + "%",))]
    number = max((int(r[len(prefix):]) for r in taken), default=0) + 1
    run_id = f"{prefix}{number:04d}"
    insert(conn, "run", {"run_id": run_id, "template_id": template_id,
                         "template_version": template_version, "source": source,
                         "dossier_count": dossier_count, "docs_requested": docs_requested,
                         "upload_cap": upload_cap, "seed": seed, "status": "draft"})
    conn.commit()
    return run_id


def approve_run(conn, run_id, approved_by):
    """Human check 1: nothing generates before this."""
    cur = conn.execute("UPDATE run SET status = 'approved', approved_by = ?, approved_at = ? "
                       "WHERE run_id = ? AND status = 'draft'", (approved_by, _now(), run_id))
    if cur.rowcount != 1:
        raise ValueError(f"Run {run_id} is not a draft")
    conn.commit()


def set_run_status(conn, run_id, status, docs_made=None):
    sets, args = ["status = ?"], [status]
    if status == "generating":
        sets.append("started_at = ?"); args.append(_now())
    if status in ("done", "failed"):
        sets.append("ended_at = ?"); args.append(_now())
    if docs_made is not None:
        sets.append("docs_made = ?"); args.append(docs_made)
    conn.execute(f"UPDATE run SET {', '.join(sets)} WHERE run_id = ?", args + [run_id])
    conn.commit()


def log_step(conn, trace, case_id=None):
    """Store one TraceLine (pipeline contract §8) as a step_log row. ``trace`` is a dict."""
    if trace["stage"] not in STAGES:
        raise ValueError(f"Unknown stage {trace['stage']!r}; known: {', '.join(STAGES)}")
    n = conn.execute("SELECT COUNT(*) FROM step_log WHERE run_id = ?", (trace["run_id"],)).fetchone()[0]
    insert(conn, "step_log", {
        "log_id": f"{trace['run_id']}-L{n + 1:05d}", "run_id": trace["run_id"], "case_id": case_id,
        "stage": trace["stage"], "kind": trace["kind"], "ok": int(bool(trace["ok"])),
        "error": trace.get("error"), "ms": trace.get("ms"), "model": trace.get("model"),
        "input_tokens": trace.get("input_tokens"), "output_tokens": trace.get("output_tokens"),
        "retries": trace.get("retries"), "cost_eur": trace.get("cost_eur"),
        "started_at": trace.get("started_at") or _now()})
    conn.commit()


def record_corrections(conn, run_id, corrections):
    """AI fixes per dossier = the corrections CM ID returns (RunResult.corrections). Each one names
    its employee, so it is counted on that dossier. ``corrections`` are dicts or Correction objects."""
    counts = {}
    for c in corrections:
        emp = c["employee_id"] if isinstance(c, dict) else c.employee_id
        counts[emp] = counts.get(emp, 0) + 1
    for emp, n in counts.items():
        conn.execute("UPDATE dossier SET ai_fixes = ? WHERE run_id = ? AND employee_number = ?",
                     (n, run_id, emp))
    conn.commit()
    return counts


DOSSIER_STATUSES = ("generated", "flagged", "approved", "rejected", "exported")


def set_dossier_status(conn, case_id, status, validator_errors=None, case_model_ok=None):
    if status not in DOSSIER_STATUSES:
        raise ValueError(f"Unknown dossier status {status!r}")
    sets, args = ["status = ?"], [status]
    if validator_errors is not None:
        sets.append("validator_errors = ?"); args.append(validator_errors)
    if case_model_ok is not None:
        sets.append("case_model_ok = ?"); args.append(int(bool(case_model_ok)))
    conn.execute(f"UPDATE dossier SET {', '.join(sets)} WHERE case_id = ?", args + [case_id])
    conn.commit()


def save_review(conn, case_id, decision, picked_as, reviewer, reason=None):
    """Human check 2: a flagged dossier or a random sample of passed ones (client, 30 Nov)."""
    n = conn.execute("SELECT COUNT(*) FROM review").fetchone()[0]
    review_id = f"R{n + 1:06d}"
    insert(conn, "review", {"review_id": review_id, "case_id": case_id, "decision": decision,
                            "picked_as": picked_as, "reason": reason, "reviewer": reviewer,
                            "reviewed_at": _now()})
    new_status = {"approve": "approved", "reject": "rejected", "fix": "flagged"}[decision]
    set_dossier_status(conn, case_id, new_status)
    return review_id


def save_export(conn, run_id, package_path, checks_passed, case_ids):
    """Record an export package and mark its dossiers exported."""
    n = conn.execute("SELECT COUNT(*) FROM export_package WHERE run_id = ?", (run_id,)).fetchone()[0]
    export_id = f"{run_id}-X{n + 1:02d}"
    insert(conn, "export_package", {"export_id": export_id, "run_id": run_id,
                                    "package_path": package_path,
                                    "checks_passed": int(bool(checks_passed)), "created_at": _now()})
    for cid in case_ids:
        conn.execute("UPDATE dossier SET export_id = ?, status = 'exported' WHERE case_id = ?",
                     (export_id, cid))
    conn.commit()
    return export_id


# ---------- Mike's KPIs (KPI Overview, 2 Nov): one function, numbers per run ----------

def _one(conn, sql, args):
    return conn.execute(sql, args).fetchone()[0]


def _ratio(part, whole):
    return {"value": part, "of": whole, "pct": round(100 * part / whole, 1) if whole else None}


def kpis(conn, run_id, possible_combinations=None):
    """The 12 KPIs for one run. Ratios come as {value, of, pct}; counts as numbers.
    ``possible_combinations``: how many (role, document type) pairs the domain allows,
    for 'variety covered' — it comes from the domain configuration, not the database."""
    a = (run_id,)
    dossiers = _one(conn, "SELECT COUNT(*) FROM dossier WHERE run_id = ?", a)
    run = conn.execute("SELECT docs_requested, docs_made, started_at, ended_at FROM run "
                       "WHERE run_id = ?", a).fetchone()
    docs = _one(conn, "SELECT COUNT(*) FROM document d JOIN dossier c ON c.case_id = d.case_id "
                      "WHERE c.run_id = ?", a)
    llm_calls = _one(conn, "SELECT COUNT(*) FROM step_log WHERE run_id = ? AND kind = 'llm'", a)
    tokens = _one(conn, "SELECT COALESCE(SUM(input_tokens), 0) + COALESCE(SUM(output_tokens), 0) "
                        "FROM step_log WHERE run_id = ?", a)
    cost = _one(conn, "SELECT COALESCE(SUM(cost_eur), 0) FROM step_log WHERE run_id = ?", a)
    hours = None
    if run["started_at"] and run["ended_at"]:
        span = (datetime.datetime.fromisoformat(run["ended_at"])
                - datetime.datetime.fromisoformat(run["started_at"]))
        hours = span.total_seconds() / 3600 or None
    combos = _one(conn, "SELECT COUNT(*) FROM (SELECT DISTINCT p.role, d.type "
                        "FROM document_participant dp "
                        "JOIN document d ON d.case_id = dp.case_id AND d.document_id = dp.document_id "
                        "JOIN persona p ON p.case_id = dp.case_id AND p.persona_id = dp.persona_id "
                        "JOIN dossier c ON c.case_id = d.case_id WHERE c.run_id = ?) x", a)
    per_stage = {r["stage"]: _ratio(r["ok"], r["n"]) for r in conn.execute(
        "SELECT stage, SUM(ok) AS ok, COUNT(*) AS n FROM step_log WHERE run_id = ? "
        "GROUP BY stage ORDER BY stage", a)}
    return {
        "pass_rate": _ratio(_one(conn, "SELECT COUNT(*) FROM dossier WHERE run_id = ? "
                                       "AND validator_errors = 0 AND case_model_ok = 1", a), dossiers),
        "ai_fixes_per_dossier": (_one(conn, "SELECT COALESCE(SUM(ai_fixes), 0) FROM dossier "
                                            "WHERE run_id = ?", a) / dossiers) if dossiers else None,
        "step_success_rate": per_stage,
        "variety_covered": _ratio(combos, possible_combinations) if possible_combinations else None,
        "documents_marked_synthetic": _ratio(_one(conn, "SELECT COUNT(*) FROM document d JOIN dossier c "
                                                        "ON c.case_id = d.case_id WHERE c.run_id = ? "
                                                        "AND d.data_type = 'SYNTHETIC'", a), docs),
        "retries_per_ai_call": (_one(conn, "SELECT COALESCE(SUM(retries), 0) FROM step_log "
                                           "WHERE run_id = ? AND kind = 'llm'", a) / llm_calls)
                               if llm_calls else None,
        "import_errors": _one(conn, "SELECT SUM(import_errors) FROM export_package WHERE run_id = ?", a),
        "documents_made_vs_asked": _ratio(run["docs_made"], run["docs_requested"]),
        "documents_per_hour": round(run["docs_made"] / hours, 1) if hours else None,
        "cost_per_1000_documents_eur": round(float(cost) / docs * 1000, 2) if docs else None,
        "tokens_per_document": round(tokens / docs, 1) if docs else None,
        "reruns_needed": _ratio(_one(conn, "SELECT COUNT(*) FROM dossier WHERE run_id = ? "
                                           "AND attempt > 1", a), dossiers),
    }
