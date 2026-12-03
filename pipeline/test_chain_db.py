"""DB-03: run_chain writes the run, its trace and its cases to case.db."""

import pytest

from database import db
from database.case_store import load_run_db
from pipeline.chain import run_chain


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
