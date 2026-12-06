# Testing Report — OFC360 Phase 2

[← Back to README](../README.md)

## Recorded Test Suite (`docs/test-output.txt`)
- **Result:** `74 passed, 2 skipped in 1.36s`
- **Skipped:** Opt-in PostgreSQL integration tests (`tests/test_postgres_integration.py`, require `P2_TEST_DATABASE_URL`).

## Local Verification Run (Windows, Python 3.14.3)
- Running `python -m pytest -q` without an installed `.venv` failed during test collection with `ModuleNotFoundError: No module named 'pycountry'`.
- **Action Required:** Install dependencies in a virtual environment (`python -m pip install -e ".[test]"`) before executing `pytest -q`.
