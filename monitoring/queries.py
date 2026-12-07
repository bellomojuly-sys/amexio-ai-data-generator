"""What the monitoring dashboard reads from the database, and the KPI targets it saves.

Every connection comes from ``database/db.py`` (team rule: one place opens a database).
Every KPI number comes from ``db.kpis()``, so the dashboard and the rest of the code share
one definition of each KPI. This module only reshapes those numbers for the page:

- ratios become percentages, as on the dashboard (``pass_rate`` = 94.5)
- AI fixes and retries are counted per 100 (feedback round 3: "0.11 per dossier" was hard to read)

Nothing here writes to case.db. The only write is ``set_target`` / ``reset_targets`` in rules.db.
"""

import datetime
from pathlib import Path

from database import db

HERE = Path(__file__).resolve().parent
SCHEMA = HERE / "schema_monitoring.sql"

# The KPI Overview (2 Nov 2026), with fixes and retries per 100. These are the starting targets;
# changes made on the dashboard are saved over them, and "Restore" puts these back.
DEFAULT_TARGETS = [
    # kpi, label, pillar, op, target, unit, where the target comes from
    ("pass_rate", "Pass rate", "Operational excellence", "ge", 90, "%",
     "Proposal (Mike, 21 Oct); rule from Giulia, 23 Oct"),
    ("fixes_per_dossier", "AI fixes per 100 dossiers", "Operational excellence", "down", None, None,
     "Proposed by Giulia, 23 Oct"),
    ("step_min", "Step success rate", "Operational excellence", "ge", 95, "%", "Proposal (Mike)"),
    ("variety", "Variety covered", "Operational excellence", "ge", 80, "%",
     "Proposal, based on AMEXIO's answer that variety matters most (27 Oct)"),
    ("synthetic", "All documents marked SYNTHETIC", "Security", "ge", 100, "%",
     "Promised in the first presentation to AMEXIO"),
    ("retries_per_call", "Retries per 100 AI calls", "Reliability", "lt", 100, None, "Proposal (Mike)"),
    ("import_errors", "Import errors", "Reliability", "le", 0, None,
     "Proposal; needs an import test with AMEXIO"),
    ("made_vs_asked", "Documents made vs. asked", "Performance efficiency", "ge", 100, "%",
     "Proposal, based on AMEXIO's answer that 10 to 1,000,000 documents must be possible (27 Oct)"),
    ("docs_per_hour", "Documents per hour", "Performance efficiency", "ge", None, None,
     "Open: waiting for AMEXIO on how long a run of 1,000,000 documents may take"),
    ("cost_per_1k", "Cost per 1,000 documents", "Cost optimization", "le", None, "EUR",
     "Open: waiting for AMEXIO on what cost is acceptable for real use"),
    ("tokens_per_doc", "Tokens per document", "Sustainability", "down", None, None, "Proposal (Mike)"),
    ("rerun_rate", "Re-runs needed", "Sustainability", "lt", 5, "%", "Proposal (Mike)"),
]
LOCKED = {"synthetic"}          # a safety check: always 100%, not a target to tune


def _now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


# ---------- KPI targets (rules.db) ----------

def init_targets(rules_conn):
    """Create the target table if needed and add any KPI that has no row yet."""
    rules_conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    have = {r["kpi"] for r in rules_conn.execute("SELECT kpi FROM kpi_target")}
    for i, (kpi, label, pillar, op, target, unit, source) in enumerate(DEFAULT_TARGETS):
        if kpi not in have:
            db.insert(rules_conn, "kpi_target", {
                "kpi": kpi, "position": i, "label": label, "pillar": pillar, "op": op,
                "target": target, "unit": unit, "target_source": source})
    rules_conn.commit()


def targets(rules_conn):
    rows = rules_conn.execute("SELECT kpi, label, pillar, op, target, unit, target_source, "
                              "updated_by, updated_at FROM kpi_target ORDER BY position").fetchall()
    out = []
    for r in rows:
        row = dict(r)
        row["unit"] = {"EUR": "€"}.get(row["unit"], row["unit"])
        row["locked"] = row["kpi"] in LOCKED
        out.append(row)
    return out


def set_target(rules_conn, kpi, target, updated_by=None):
    """Save one target. ``target`` None makes it open again. Returns the saved row."""
    row = rules_conn.execute("SELECT op, unit FROM kpi_target WHERE kpi = ?", (kpi,)).fetchone()
    if row is None:
        raise KeyError(f"Unknown KPI {kpi!r}")
    if kpi in LOCKED:
        raise ValueError(f"{kpi} is a safety check and always has to be 100%")
    if row["op"] == "down":
        raise ValueError(f"{kpi} has no number as target: it has to go down every run")
    if target is not None:
        if isinstance(target, bool) or not isinstance(target, (int, float)):
            raise ValueError("target must be a number or null")
        if target < 0 or (row["unit"] == "%" and target > 100):
            raise ValueError("target must be 0 or more (and at most 100 for a percentage)")
    rules_conn.execute("UPDATE kpi_target SET target = ?, updated_by = ?, updated_at = ? WHERE kpi = ?",
                       (target, updated_by or "dashboard", _now(), kpi))
    rules_conn.commit()
    return next(t for t in targets(rules_conn) if t["kpi"] == kpi)


def reset_targets(rules_conn, updated_by=None):
    """Put every target back to the KPI Overview value."""
    for kpi, _label, _pillar, _op, target, _unit, source in DEFAULT_TARGETS:
        rules_conn.execute("UPDATE kpi_target SET target = ?, target_source = ?, updated_by = ?, "
                           "updated_at = ? WHERE kpi = ?",
                           (target, source, updated_by or "dashboard", _now(), kpi))
    rules_conn.commit()
    return targets(rules_conn)


# ---------- domains: which (role, document type) pairs are possible ----------

def domain_config(rules_conn, domain_id):
    """The domain's configuration: from rules.db if it is stored there, else the case model's own."""
    from case_model import get_domain
    from database.case_store import load_domain
    try:
        return load_domain(rules_conn, domain_id)
    except KeyError:
        pass
    try:
        return get_domain(domain_id)
    except ValueError:
        return None


def possible_pairs(config):
    return [(role, doc_type) for role in config.roles for doc_type in config.document_types]


# ---------- runs, dossiers and variety (case.db) ----------

def _pct(ratio):
    return ratio["pct"] if isinstance(ratio, dict) else None


def _round(value, digits=0):
    if value is None:
        return None
    return round(value) if digits == 0 else round(value, digits)


def _most_common(counts):
    return max(counts, key=counts.get) if counts else None


def run_rows(case_conn, rules_conn):
    """One row per run that got past check 1, with the 12 KPIs in the dashboard's units."""
    runs = case_conn.execute(
        "SELECT run_id, template_id, template_version, status, dossier_count, docs_requested, "
        "docs_made, approved_at, started_at, ended_at FROM run WHERE status <> 'draft'").fetchall()

    domains, models, costs = {}, {}, {}
    for r in case_conn.execute("SELECT run_id, domain_id, COUNT(*) AS n FROM dossier "
                               "GROUP BY run_id, domain_id"):
        domains.setdefault(r["run_id"], {})[r["domain_id"]] = r["n"]
    for r in case_conn.execute("SELECT run_id, model, COUNT(*) AS n FROM step_log "
                               "WHERE kind = 'llm' AND model IS NOT NULL GROUP BY run_id, model"):
        models.setdefault(r["run_id"], {})[r["model"]] = r["n"]
    for r in case_conn.execute("SELECT run_id, COALESCE(SUM(cost_eur), 0) AS cost FROM step_log "
                               "GROUP BY run_id"):
        costs[r["run_id"]] = float(r["cost"])
    template_domain = {r["template_id"]: r["domain_id"] for r in
                       rules_conn.execute("SELECT template_id, domain_id FROM template")}

    pairs_cache = {}
    out = []
    for run in runs:
        rid = run["run_id"]
        domain = _most_common(domains.get(rid, {})) or template_domain.get(run["template_id"])
        if domain not in pairs_cache:
            config = domain_config(rules_conn, domain) if domain else None
            pairs_cache[domain] = len(possible_pairs(config)) if config else None
        k = db.kpis(case_conn, rid, possible_combinations=pairs_cache[domain])

        stages = {s: {"ok": v["value"], "n": v["of"], "rate": v["pct"]}
                  for s, v in k["step_success_rate"].items()}
        weakest = min(stages.items(), key=lambda kv: kv[1]["rate"]) if stages else None
        start = run["started_at"] or run["approved_at"] or ""
        hours = None
        if run["started_at"] and run["ended_at"]:
            hours = (datetime.datetime.fromisoformat(run["ended_at"])
                     - datetime.datetime.fromisoformat(run["started_at"])).total_seconds() / 3600
        fixes, retries = k["ai_fixes_per_dossier"], k["retries_per_ai_call"]
        out.append({
            "run_id": rid,
            "date": start[:10] or None,
            "status": run["status"],
            "domain": domain or "unknown",
            "model": _most_common(models.get(rid, {})) or "no AI calls",
            "template": f"{run['template_id']} v{run['template_version']}",
            "dossiers": k["pass_rate"]["of"],
            "passed": k["pass_rate"]["value"],
            "reruns": k["reruns_needed"]["value"],
            "docs_made": run["docs_made"],
            "docs_asked": run["docs_requested"],
            "cost_eur": round(costs.get(rid, 0.0), 2),
            "duration_h": _round(hours, 2),
            "stages": stages,
            "step_min": weakest[1]["rate"] if weakest else None,
            "step_min_name": weakest[0] if weakest else None,
            "pass_rate": _pct(k["pass_rate"]),
            "fixes_per_dossier": _round(fixes * 100) if fixes is not None else None,
            "variety_run": _pct(k["variety_covered"]),
            "synthetic": _pct(k["documents_marked_synthetic"]),
            "retries_per_call": _round(retries * 100, 1) if retries is not None else None,
            "import_errors": k["import_errors"],
            "made_vs_asked": _pct(k["documents_made_vs_asked"]),
            "docs_per_hour": _round(k["documents_per_hour"]),
            "cost_per_1k": k["cost_per_1000_documents_eur"],
            "tokens_per_doc": _round(k["tokens_per_document"]),
            "rerun_rate": _pct(k["reruns_needed"]),
        })
    out.sort(key=lambda r: ((r["date"] or ""), r["run_id"]))
    return out


def dossier_rows(case_conn):
    """Every dossier with what the dashboard's run detail shows."""
    rows = case_conn.execute(
        "SELECT c.case_id, c.run_id, c.case_number, c.domain_id, c.status, c.validator_errors, "
        "c.case_model_ok, c.attempt, c.ai_fixes, COUNT(d.document_id) AS documents "
        "FROM dossier c LEFT JOIN document d ON d.case_id = c.case_id "
        "GROUP BY c.case_id, c.run_id, c.case_number, c.domain_id, c.status, c.validator_errors, "
        "c.case_model_ok, c.attempt, c.ai_fixes ORDER BY c.run_id, c.case_number").fetchall()
    latest_review = {}
    for r in case_conn.execute("SELECT case_id, decision, picked_as, reviewed_at FROM review "
                               "ORDER BY reviewed_at"):
        latest_review[r["case_id"]] = {"decision": r["decision"], "picked_as": r["picked_as"]}
    out = []
    for r in rows:
        passed = r["validator_errors"] == 0 and r["case_model_ok"] == 1
        out.append({
            "case_id": r["case_id"], "run_id": r["run_id"], "case_number": r["case_number"],
            "domain": r["domain_id"], "result": "passed" if passed else "failed",
            "status": r["status"], "validator_errors": r["validator_errors"],
            "case_model_ok": bool(r["case_model_ok"]), "attempt": r["attempt"],
            "rerun": r["attempt"] > 1, "ai_fixes": r["ai_fixes"], "documents": r["documents"],
            "review": latest_review.get(r["case_id"]),
        })
    return out


def dossier_detail(case_conn, case_id):
    """One dossier's documents and reviews, for the dossier panel."""
    head = case_conn.execute("SELECT case_id, run_id, case_number, folder_title, description, status "
                             "FROM dossier WHERE case_id = ?", (case_id,)).fetchone()
    if head is None:
        return None
    docs = case_conn.execute(
        "SELECT d.document_id, d.type, d.document_date, d.data_type, d.confidential, d.event_id, "
        "COUNT(dp.persona_id) AS participants FROM document d "
        "LEFT JOIN document_participant dp ON dp.case_id = d.case_id AND dp.document_id = d.document_id "
        "WHERE d.case_id = ? GROUP BY d.document_id, d.type, d.document_date, d.data_type, "
        "d.confidential, d.event_id ORDER BY d.document_id", (case_id,)).fetchall()
    reviews = case_conn.execute("SELECT decision, picked_as, reason, reviewer, reviewed_at FROM review "
                                "WHERE case_id = ? ORDER BY reviewed_at", (case_id,)).fetchall()
    personas = case_conn.execute("SELECT COUNT(*) FROM persona WHERE case_id = ?", (case_id,)).fetchone()[0]
    return {**dict(head), "personas": personas,
            "documents": [{**dict(d), "confidential": bool(d["confidential"])} for d in docs],
            "reviews": [dict(r) for r in reviews]}


def variety_rows(case_conn, rules_conn, domain_ids):
    """Every possible (domain, role, document type) pair, with the runs that produced it."""
    covered = {}
    for r in case_conn.execute(
            "SELECT DISTINCT c.domain_id, p.role, d.type, c.run_id FROM document_participant dp "
            "JOIN document d ON d.case_id = dp.case_id AND d.document_id = dp.document_id "
            "JOIN persona p ON p.case_id = dp.case_id AND p.persona_id = dp.persona_id "
            "JOIN dossier c ON c.case_id = d.case_id"):
        covered.setdefault((r["domain_id"], r["role"], r["type"]), []).append(r["run_id"])
    out = []
    for domain in sorted(d for d in domain_ids if d):
        config = domain_config(rules_conn, domain)
        if config is None:
            continue
        for role, doc_type in possible_pairs(config):
            out.append({"domain": domain, "role": role, "doc_type": doc_type,
                        "covered_by_runs": ";".join(sorted(covered.get((domain, role, doc_type), [])))})
    return out


def dashboard(case_conn, rules_conn):
    """Everything the dashboard page needs in one answer."""
    runs = run_rows(case_conn, rules_conn)
    templates = {r["template"] for r in runs}
    return {
        "generated_at": _now(),
        "demo": bool(runs) and all(t.startswith("DEMO-") for t in templates),
        "stages": list(db.STAGES),
        "runs": runs,
        "dossiers": dossier_rows(case_conn),
        "variety": variety_rows(case_conn, rules_conn, {r["domain"] for r in runs}),
        "targets": targets(rules_conn),
    }
