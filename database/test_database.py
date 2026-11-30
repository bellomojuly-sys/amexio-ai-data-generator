"""Runs the two database test scripts for CI (python -m pytest from the repo root)."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _run(script):
    env = {**os.environ, "DATABASE_URL": "sqlite:///" + tempfile.mkdtemp(),
           "AMEXIO_REPO": str(HERE.parent)}
    done = subprocess.run([sys.executable, script], cwd=HERE, env=env,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "ALL TESTS PASSED" in done.stdout


def test_db_c1_c3_c4_c5():
    _run("test_db.py")


def test_case_store_c2_round_trip():
    _run("test_case_store.py")
