"""Fill a separate demo database with made-up runs, so the dashboard can be shown before
there are enough real runs.

    python -m monitoring.seed_demo                 # writes monitoring/demo_data/{case,rules}.db
    python -m monitoring.app --demo                # shows it

It never touches database/data: it points DATABASE_URL at its own folder and starts from empty
files every time. Every row goes in through database/db.py (db.insert, db.new_run, ...), so the
demo data obeys the same schema and checks as real runs. All template ids start with "DEMO-";
the dashboard shows a "Demo data" badge when every run in view is one of these.
"""

import argparse
import datetime
import os
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_FOLDER = HERE / "demo_data"

# Two example domains next to HR, only for the demo (the case model knows HR; these two are
# stored in the demo rules.db so 'variety covered' can count their possible pairs).
DEMO_DOMAINS = {
    "insurance": {
        "name": "insurance", "description": "Demo only: insurance claims.",
        "roles": ["policyholder", "claims_handler", "assessor", "broker", "underwriter"],
        "event_types": {"claim": {}, "assessment": {}, "settlement": {}},
        "document_types": {"policy": {}, "claim_form": {}, "damage_report": {},
                           "assessment_report": {}, "settlement_letter": {}},
    },
    "criminal_law": {
        "name": "criminal_law", "description": "Demo only: criminal cases.",
        "roles": ["suspect", "victim", "investigator", "prosecutor", "lawyer"],
        "event_types": {"report": {}, "hearing": {}, "verdict": {}},
        "document_types": {"police_report": {}, "witness_statement": {}, "summons": {},
                           "forensic_report": {}, "verdict": {}},
    },
}
TEMPLATE = {"hr": "DEMO-HR-1", "insurance": "DEMO-INSURANCE-1", "criminal_law": "DEMO-CRIMINAL-1"}

# Sample prices in EUR per million tokens (in, out). Made up for the demo, not real price lists.
PRICE = {"Claude Haiku": (0.92, 4.6), "Claude Sonnet": (2.76, 13.8), "Claude Opus": (4.6, 23.0)}
SPEED = {"Claude Haiku": 1400, "Claude Sonnet": 950, "Claude Opus": 560}   # documents per hour
H, S, O = "Claude Haiku", "Claude Sonnet", "Claude Opus"

# date, domain, model, template version, dossiers, pass rate, AI fixes per dossier,
# tokens per document, step failure rate, retry rate, re-run rate, import errors (None = no test)
RUNS = [
    ("2026-10-26", "hr", H, 1, 20, .55, 2.6, 3400, .08, .20, .12, None),
    ("2026-10-27", "hr", S, 1, 20, .68, 2.0, 3300, .06, .14, .10, None),
    ("2026-10-28", "hr", O, 1, 20, .75, 1.6, 3200, .05, .10, .09, None),
    ("2026-10-29", "hr", H, 2, 25, .62, 2.1, 3100, .07, .18, .10, None),
    ("2026-10-30", "hr", S, 2, 30, .78, 1.4, 2950, .05, .12, .08, None),
    ("2026-11-02", "hr", O, 2, 25, .85, 1.0, 2800, .04, .08, .06, None),
    ("2026-11-02", "insurance", S, 3, 30, .76, 1.4, 2900, .05, .12, .08, None),
    ("2026-11-03", "hr", H, 3, 40, .74, 1.5, 2750, .05, .15, .08, None),
    ("2026-11-04", "insurance", O, 3, 40, .86, 0.9, 2600, .03, .07, .05, None),
    ("2026-11-05", "hr", S, 4, 60, .88, 0.8, 2400, .03, .08, .05, None),
    ("2026-11-05", "criminal_law", S, 4, 30, .80, 1.2, 2600, .04, .09, .07, 3),
    ("2026-11-06", "hr", H, 4, 60, .84, 0.9, 2450, .03, .11, .05, None),
    ("2026-11-07", "insurance", S, 4, 60, .90, 0.6, 2300, .02, .06, .04, 1),
    ("2026-11-08", "criminal_law", O, 4, 40, .92, 0.5, 2250, .02, .05, .03, 0),
    ("2026-11-09", "hr", S, 5, 120, .93, 0.45, 2050, .015, .05, .03, 0),
    ("2026-11-10", "hr", S, 5, 200, .95, 0.3, 1900, .01, .04, .02, 0),
]
LLM_STAGES = ("personas", "event_content", "document_text")


def _seed_domains(rules_conn):
    from database import db
    from case_model import HR
    from database.case_store import save_domain
    save_domain(rules_conn, HR.model_dump(), oc_category="Content Server Categories:HR Document")
    for config in DEMO_DOMAINS.values():
        save_domain(rules_conn, config, oc_category="Demo")
    for domain, template_id in TEMPLATE.items():
        db.insert(rules_conn, "template", {"template_id": template_id, "domain_id": domain,
                                           "version": 1, "written_by": "human",
                                           "created_at": "2026-10-20T09:00:00+00:00"})
    rules_conn.commit()


def _pairs(domain):
    from case_model import get_domain
    if domain in DEMO_DOMAINS:
        cfg = DEMO_DOMAINS[domain]
        return [(r, d) for r in cfg["roles"] for d in cfg["document_types"]]
    cfg = get_domain(domain)
    return [(r, d) for r in cfg.roles for d in cfg.document_types]


def seed(folder=DEFAULT_FOLDER, rng_seed=42):
    """Create folder/case.db and folder/rules.db from scratch with the demo runs."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("case.db", "rules.db"):
        (folder / name).unlink(missing_ok=True)
    os.environ["DATABASE_URL"] = "sqlite:///" + str(folder)

    from database import db
    from monitoring import queries

    rng = random.Random(rng_seed)
    rules_conn = db.init("rules")
    _seed_domains(rules_conn)
    queries.init_targets(rules_conn)
    rules_conn.close()

    conn = db.init("case")
    case_number = 100100
    for (day, domain, model, version, n, pass_p, fixes, tok_per_doc, fail_p, retry_p, rerun_p,
         import_errors) in RUNS:
        pin, pout = PRICE[model]
        pairs = _pairs(domain)
        covered = rng.sample(pairs, max(1, int(len(pairs) * min(.9, .2 + n / 220))))
        sizes = [rng.randint(6, 12) for _ in range(n)]
        run_id = db.new_run(conn, TEMPLATE[domain], version, dossier_count=n,
                            docs_requested=sum(sizes), year=2026)
        db.approve_run(conn, run_id, "demo")

        made_total, log_n, passed_ids, case_ids = 0, 0, [], []
        for size in sizes:
            case_number += 1
            cid = f"{run_id}/{case_number}"
            failed_stage = rng.choice(LLM_STAGES) if rng.random() < fail_p else None
            made = size if failed_stage != "document_text" else rng.randint(1, size - 1)
            ok = failed_stage is None and rng.random() < pass_p / (1 - fail_p)
            cm_ok, errors = 1, 0
            if not ok:
                if rng.random() < .3:
                    cm_ok = 0
                else:
                    errors = rng.randint(1, 4)
            db.insert(conn, "dossier", {
                "case_id": cid, "run_id": run_id, "case_number": str(case_number),
                "domain_id": domain, "employee_number": str(case_number),
                "folder_title": f"Demo dossier {case_number}",
                "status": "generated" if ok else "flagged",
                "validator_errors": errors, "case_model_ok": cm_ok,
                "attempt": 2 if rng.random() < rerun_p else 1,
                "ai_fixes": max(0, round(rng.gauss(fixes, fixes * .6)))})

            # personas: one per role this dossier's documents need
            doc_pairs = [rng.choice(covered) for _ in range(made)]
            personas = {}
            for role, _ in doc_pairs:
                if role not in personas:
                    pid = f"P{len(personas) + 1:03d}"
                    personas[role] = pid
                    db.insert(conn, "persona", {"case_id": cid, "persona_id": pid,
                                                "name": f"Demo person {pid}", "role": role})
            for i, (role, doc_type) in enumerate(doc_pairs):
                doc_id = f"DOC-{i + 1:03d}"
                db.insert(conn, "document", {
                    "case_id": cid, "document_id": doc_id, "employee_id": str(case_number),
                    "type": doc_type, "metadata_type": doc_type,
                    "document_date": (datetime.date(2024, 1, 1)
                                      + datetime.timedelta(days=rng.randint(0, 700))).isoformat(),
                    "confidential": 0})
                db.insert(conn, "document_participant", {"case_id": cid, "document_id": doc_id,
                                                         "persona_id": personas[role], "position": 0})

            # the trace: one line per step for this dossier (contract §8)
            tokens = int(made * tok_per_doc * rng.uniform(.85, 1.15))
            for stage in db.STAGES:
                if stage == "export":
                    continue
                stage_ok = stage != failed_stage
                log_n += 1
                row = {"log_id": f"{run_id}-L{log_n:05d}", "run_id": run_id, "case_id": cid,
                       "stage": stage, "kind": "llm" if stage in LLM_STAGES else "code",
                       "ok": int(stage_ok), "error": None if stage_ok else "Demo: model timed out",
                       "ms": rng.randint(200, 4000), "started_at": f"{day}T09:00:00+00:00"}
                if stage in LLM_STAGES:
                    t_in = int(tokens / 3 * .68)
                    t_out = int(tokens / 3) - t_in
                    row.update({"model": model, "input_tokens": t_in, "output_tokens": t_out,
                                "retries": int(rng.random() < retry_p),
                                "cost_eur": round((t_in * pin + t_out * pout) / 1e6, 5)})
                db.insert(conn, "step_log", row)
            made_total += made
            case_ids.append(cid)
            if ok:
                passed_ids.append(cid)

        hours = made_total / (SPEED[model] * rng.uniform(.9, 1.1) * (1 + .25 * (version - 1)))
        start = datetime.datetime.fromisoformat(f"{day}T09:00:00+00:00")
        end = start + datetime.timedelta(hours=hours)
        log_n += 1
        db.insert(conn, "step_log", {"log_id": f"{run_id}-L{log_n:05d}", "run_id": run_id,
                                     "stage": "export", "kind": "code", "ok": 1, "ms": 1500,
                                     "started_at": end.isoformat()})
        conn.execute("UPDATE run SET status = 'done', docs_made = ?, started_at = ?, ended_at = ? "
                     "WHERE run_id = ?", (made_total, start.isoformat(), end.isoformat(), run_id))
        conn.commit()

        # human check 2 on a few dossiers, and the export package
        for cid in rng.sample(case_ids, min(3, len(case_ids))):
            db.save_review(conn, cid, "approve" if cid in passed_ids else "fix",
                           picked_as="random_sample" if cid in passed_ids else "flagged",
                           reviewer="demo")
        export_id = db.save_export(conn, run_id, f"exports/{run_id}", True, passed_ids)
        if import_errors is not None:
            conn.execute("UPDATE export_package SET import_errors = ? WHERE export_id = ?",
                         (import_errors, export_id))
            conn.commit()
    conn.close()
    return folder


def main():
    parser = argparse.ArgumentParser(description="Make the monitoring demo database")
    parser.add_argument("--folder", default=str(DEFAULT_FOLDER))
    args = parser.parse_args()
    folder = seed(args.folder)
    print(f"Demo database written to {folder}. Start the dashboard with: python -m monitoring.app --demo")


if __name__ == "__main__":
    main()
