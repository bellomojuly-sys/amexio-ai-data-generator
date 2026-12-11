"""DB-03: run_chain writes the run, its trace and its cases to case.db."""

import pytest

from database import db
from database.case_store import load_run_db
from pipeline.chain import STAGES, ChainError, Stage, run_chain
from pipeline.llm import FakeLLM


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}")   # a fresh case.db per test
    c = db.init("case")
    yield c
    c.close()


def approved_run(conn):
    run_id = db.new_run(conn, "T-HR-1", 1, 10, 0, year=2026)
    db.approve_run(conn, run_id, "giulia")
    return run_id


def test_a_run_reloads_from_the_database_by_its_run_id(run_request, conn):
    run_id = approved_run(conn)
    result = run_chain(run_request, conn=conn, run_id=run_id)

    assert load_run_db(conn, run_id) == result.cases                 # the same cases
    status = conn.execute("SELECT status FROM run WHERE run_id = ?", (run_id,)).fetchone()[0]
    assert status == "done"
    logged = conn.execute("SELECT COUNT(*) FROM step_log WHERE run_id = ?", (run_id,)).fetchone()[0]
    assert logged == len(result.trace)                               # one row per trace line


def run_row(conn, run_id):
    return conn.execute("SELECT * FROM run WHERE run_id = ?", (run_id,)).fetchone()


def step_rows(conn, run_id):
    return conn.execute("SELECT stage, kind, ok, error FROM step_log WHERE run_id = ? "
                        "ORDER BY log_id", (run_id,)).fetchall()


def test_a_finished_run_records_its_times_and_documents(run_request, conn):
    run_id = approved_run(conn)
    result = run_chain(run_request, conn=conn, run_id=run_id)
    row = run_row(conn, run_id)
    assert row["started_at"] is not None and row["ended_at"] is not None
    assert row["docs_made"] == sum(len(c.documents) for c in result.cases)
    assert [r["stage"] for r in step_rows(conn, run_id)] == [t.stage for t in result.trace]


def test_a_failed_step_leaves_its_trace_and_no_cases(run_request, conn):
    run_id = approved_run(conn)
    broken = [*STAGES[:2], Stage("plot", "code", lambda s: "not an outline", STAGES[2].output_type)]
    with pytest.raises(ChainError, match="expected PlotOutline, got str"):
        run_chain(run_request, conn=conn, run_id=run_id, stages=broken)

    assert run_row(conn, run_id)["status"] == "failed"
    rows = step_rows(conn, run_id)
    assert rows[-1]["stage"] == "plot" and rows[-1]["ok"] == 0     # the broken step, logged
    assert "expected PlotOutline" in rows[-1]["error"]
    assert all(r["ok"] == 1 for r in rows[:-1])                     # the steps before it
    assert load_run_db(conn, run_id) == []                          # nothing half-saved


def test_a_failed_llm_call_is_logged_with_its_retries(run_request, conn):
    run_id = approved_run(conn)
    bad = FakeLLM([{"employees": [{"firstName": "A"}]}] * 2)
    with pytest.raises(ChainError) as exc:
        run_chain(run_request, llm=bad, conn=conn, run_id=run_id)
    assert exc.value.stage == "personas"
    last = conn.execute("SELECT stage, kind, ok, retries FROM step_log WHERE run_id = ? "
                        "ORDER BY log_id DESC", (run_id,)).fetchone()
    assert (last["stage"], last["kind"], last["ok"], last["retries"]) == ("personas", "llm", 0, 1)
    assert run_row(conn, run_id)["status"] == "failed"


def test_a_draft_run_does_not_start(run_request, conn):
    run_id = db.new_run(conn, "T-HR-1", 1, 10, 0, year=2026)        # not approved
    with pytest.raises(ChainError, match="is draft, not approved") as exc:
        run_chain(run_request, conn=conn, run_id=run_id)
    assert exc.value.stage == "request"
    assert run_row(conn, run_id)["status"] == "draft"
    assert step_rows(conn, run_id) == []


def test_a_finished_run_does_not_run_again(run_request, conn):
    run_id = approved_run(conn)
    run_chain(run_request, conn=conn, run_id=run_id)
    with pytest.raises(ChainError, match="is done, not approved"):
        run_chain(run_request, conn=conn, run_id=run_id)


def test_an_unknown_run_does_not_start(run_request, conn):
    with pytest.raises(ChainError, match="GEN-2026-0099 is not in the database"):
        run_chain(run_request, conn=conn, run_id="GEN-2026-0099")


def test_without_conn_the_chain_touches_no_database(run_request, conn):
    run_id = approved_run(conn)
    run_chain(run_request, run_id=run_id)                            # no conn
    assert run_row(conn, run_id)["status"] == "approved"
    assert step_rows(conn, run_id) == []


def test_the_corrections_of_a_run_become_ai_fixes_per_dossier(run_request, conn, monkeypatch):
    """KPI "AI fixes per dossier": the corrections CM ID returns are counted on their dossier."""
    from case_model.ingest import Correction
    import pipeline.chain as chain

    original = chain._save_run
    monkeypatch.setattr(chain, "_save_run", lambda c, r, cases, corrections=(): original(
        c, r, cases, list(corrections) + [Correction(step="employees",
                                                     employee_id=cases[0].case_number,
                                                     message="fixed")] * 2))
    run_id = approved_run(conn)
    result = run_chain(run_request, conn=conn, run_id=run_id)

    fixes = dict(conn.execute("SELECT case_number, ai_fixes FROM dossier WHERE run_id = ?", (run_id,)))
    first = result.cases[0].case_number
    assert fixes[first] == 2 + sum(1 for c in result.corrections if c.employee_id == first)
    assert db.kpis(conn, run_id)["ai_fixes_per_dossier"] > 0
