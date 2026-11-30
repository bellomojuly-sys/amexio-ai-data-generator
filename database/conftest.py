# test_db.py and test_case_store.py are scripts (they print PASS/FAIL and exit),
# so pytest must not import them. test_database.py runs both for CI.
collect_ignore = ["test_db.py", "test_case_store.py"]
