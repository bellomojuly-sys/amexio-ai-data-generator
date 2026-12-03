"""Save a Case (case model v2.1) into case.db and load it back — C2.

    load_case_db(conn, save_case_db(conn, case, run_id)) == case

This is the database twin of ``case_model.storage`` (save_case / load_case, four JSON files).
It needs the team's ``case_model`` package (pydantic), so it lives apart from db.py, which stays
standard-library only. Import it as a package from the repository root:
``from database import db, case_store``.

What goes where:
- fixed fields of every part      -> their own columns (so SQL and the KPIs can read them)
- an event type's own facts        -> event.details (JSON); the case model checks them per type
- the domain's case facts (v2.1)   -> dossier.facts (JSON)
- extra metadata of a domain       -> document.metadata_extra (JSON)
- lists (participants, employments, tags) keep their order with a position column
"""

import json

from case_model import Case
from case_model.domain import DomainConfig, EventBase

from . import db

BASE_EVENT_FIELDS = set(EventBase.model_fields)          # id, type, date, participant_ids, label, summary, signed_by
AMEXIO_METADATA = {"employee_id", "document_type", "document_date", "confidential", "tags"}


def save_domain(rules_conn, config, oc_category):
    """Store a domain's configuration in rules.db, validated by the case model's DomainConfig."""
    config = DomainConfig.model_validate(config)
    db.insert(rules_conn, "domain", {"domain_id": config.name, "name": config.name,
                                     "oc_category": oc_category,
                                     "config": config.model_dump_json()})
    rules_conn.commit()
    return config.name


def load_domain(rules_conn, domain_id):
    row = rules_conn.execute("SELECT config FROM domain WHERE domain_id = ?", (domain_id,)).fetchone()
    if row is None:
        raise KeyError(f"Unknown domain: {domain_id}")
    return DomainConfig.model_validate_json(row["config"])


def case_id_of(run_id, case_number):
    return f"{run_id}/{case_number}"


def save_case_db(conn, case, run_id, attempt=1):
    """Write one validated Case into case.db inside one transaction. Returns its case_id.
    A Case is validated before it gets here (Case.build / model_validate): the database
    stores facts, it does not decide whether a story makes sense."""
    if not isinstance(case, Case):
        raise TypeError("save_case_db takes a validated Case")
    data = case.model_dump(mode="json")
    cid = case_id_of(run_id, data["case_number"])
    try:
        db.insert(conn, "dossier", {
            "case_id": cid, "run_id": run_id, "case_number": data["case_number"],
            "domain_id": case.domain, "employee_number": data["dossier"]["employee_number"],
            "folder_title": data["dossier"].get("folder_title"),
            "description": data["dossier"].get("description"),
            "facts": json.dumps(data["facts"]) if data.get("facts") is not None else None,
            "attempt": attempt})
        for org in data["organisations"].values():
            db.insert(conn, "organisation", {"case_id": cid, "organisation_id": org["id"],
                                             "name": org["name"], "kind": org.get("kind"),
                                             "address": org.get("address")})
        for p in data["personas"].values():
            db.insert(conn, "persona", {"case_id": cid, "persona_id": p["id"], "name": p["name"],
                                        "role": p["role"], "salutation": p.get("salutation"),
                                        "date_of_birth": p.get("date_of_birth"),
                                        "address": p.get("address"),
                                        "organisation_id": p.get("organisation_id")})
        for i, e in enumerate(data["employments"]):
            db.insert(conn, "employment", {
                "employment_id": f"{cid}/E{i + 1}", "position_in_list": i, "case_id": cid,
                "persona_id": e["persona_id"], "organisation_id": e["organisation_id"],
                "position": e["position"], "department": e["department"],
                "start_date": e["start_date"], "contract_type": e["contract_type"],
                "hours": e["hours"], "salary_amount": str(e["salary"]["amount"]),
                "salary_currency": e["salary"]["currency"]})
        for ev in data["events"].values():
            db.insert(conn, "event", {
                "case_id": cid, "event_id": ev["id"], "type": ev["type"], "date": ev["date"],
                "label": ev.get("label"), "summary": ev.get("summary"),
                "signed_by": ev.get("signed_by"),
                "details": json.dumps({k: v for k, v in ev.items() if k not in BASE_EVENT_FIELDS},
                                      sort_keys=True)})
            for pos, pid in enumerate(ev["participant_ids"]):
                db.insert(conn, "event_participant", {"case_id": cid, "event_id": ev["id"],
                                                      "persona_id": pid, "position": pos})
        for d in data["documents"].values():
            m = d["metadata"]
            extra = {k: v for k, v in m.items() if k not in AMEXIO_METADATA}
            db.insert(conn, "document", {
                "case_id": cid, "document_id": d["id"], "event_id": d.get("event_id"),
                "type": d["type"], "text": d.get("text"),
                "employee_id": m["employee_id"], "metadata_type": m["document_type"],
                "document_date": m["document_date"], "confidential": int(m["confidential"]),
                "tags": json.dumps(m.get("tags", [])),
                "metadata_extra": json.dumps(extra, sort_keys=True) if extra else None})
            for pos, pid in enumerate(d["participant_ids"]):
                db.insert(conn, "document_participant", {"case_id": cid, "document_id": d["id"],
                                                         "persona_id": pid, "position": pos})
        conn.commit()
    except Exception:
        conn.rollback()                 # all of the case or nothing
        raise
    return cid


def _rows(conn, sql, cid):
    return conn.execute(sql, (cid,)).fetchall()


def _drop_none(d):
    return {k: v for k, v in d.items() if v is not None}


def load_case_db(conn, case_id):
    """Read one case back from case.db into a validated Case."""
    head = conn.execute("SELECT * FROM dossier WHERE case_id = ?", (case_id,)).fetchone()
    if head is None:
        raise KeyError(f"Unknown case: {case_id}")

    def participants(table, key_col, key):
        return [r["persona_id"] for r in conn.execute(
            f"SELECT persona_id FROM {table} WHERE case_id = ? AND {key_col} = ? ORDER BY position",
            (case_id, key))]

    events = {}
    for r in _rows(conn, "SELECT * FROM event WHERE case_id = ? ORDER BY event_id", case_id):
        events[r["event_id"]] = {
            "id": r["event_id"], "type": r["type"], "date": r["date"], "label": r["label"],
            "summary": r["summary"], **({"signed_by": r["signed_by"]} if r["signed_by"] else {}),
            "participant_ids": participants("event_participant", "event_id", r["event_id"]),
            **json.loads(r["details"])}
    documents = {}
    for r in _rows(conn, "SELECT * FROM document WHERE case_id = ? ORDER BY document_id", case_id):
        documents[r["document_id"]] = {
            "id": r["document_id"], "type": r["type"], "event_id": r["event_id"], "text": r["text"],
            "participant_ids": participants("document_participant", "document_id", r["document_id"]),
            "metadata": {"employee_id": r["employee_id"], "document_type": r["metadata_type"],
                         "document_date": r["document_date"], "confidential": bool(r["confidential"]),
                         "tags": json.loads(r["tags"]),
                         **json.loads(r["metadata_extra"] or "{}")}}
    return Case.model_validate({
        "case_number": head["case_number"], "domain": head["domain_id"],
        "facts": json.loads(head["facts"]) if head["facts"] else None,
        "dossier": _drop_none({"employee_number": head["employee_number"],
                               "folder_title": head["folder_title"],
                               "description": head["description"]}),
        "organisations": {r["organisation_id"]: {"id": r["organisation_id"], "name": r["name"],
                                                 "kind": r["kind"], "address": r["address"]}
                          for r in _rows(conn, "SELECT * FROM organisation WHERE case_id = ? "
                                               "ORDER BY organisation_id", case_id)},
        "personas": {r["persona_id"]: {"id": r["persona_id"], "name": r["name"], "role": r["role"],
                                       "salutation": r["salutation"],
                                       "date_of_birth": r["date_of_birth"], "address": r["address"],
                                       "organisation_id": r["organisation_id"]}
                     for r in _rows(conn, "SELECT * FROM persona WHERE case_id = ? "
                                          "ORDER BY persona_id", case_id)},
        "employments": [{"persona_id": r["persona_id"], "organisation_id": r["organisation_id"],
                         "position": r["position"], "department": r["department"],
                         "start_date": r["start_date"], "contract_type": r["contract_type"],
                         "hours": r["hours"],
                         "salary": {"amount": r["salary_amount"], "currency": r["salary_currency"]}}
                        for r in _rows(conn, "SELECT * FROM employment WHERE case_id = ? "
                                             "ORDER BY position_in_list", case_id)],
        "events": events,
        "documents": documents,
    })


def load_run_db(conn, run_id):
    """Every case saved under ``run_id``, in case-number order, each through load_case_db.
    An unknown run_id raises KeyError; a known run with no cases yet gives an empty list."""
    if conn.execute("SELECT 1 FROM run WHERE run_id = ?", (run_id,)).fetchone() is None:
        raise KeyError(f"Unknown run: {run_id}")
    rows = conn.execute("SELECT case_id FROM dossier WHERE run_id = ? ORDER BY case_number",
                        (run_id,)).fetchall()
    return [load_case_db(conn, r["case_id"]) for r in rows]
