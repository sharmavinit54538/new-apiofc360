# Troubleshooting — OFC360 Phase 2

[← Back to README](../README.md)

- **`ModuleNotFoundError: No module named 'pycountry'`:** Activate `.venv` and run `python -m pip install -e ".[test]"`.
- **`RuntimeError: Only dedicated Phase 2 PostgreSQL database names are allowed`:** Ensure `P2_DATABASE_URL` uses `postgresql+asyncpg://...` and database `ofc360_payroll_p2` or `ofc360_payroll_p2_test`.
- **`503 dedicated identity provider not configured`:** Set `P2_JWT_PUBLIC_KEY`, `P2_JWT_ISSUER`, and `P2_JWT_AUDIENCE` in `.env`.
- **`422 use a decimal string or integer, not a float`:** Pass monetary values as strings (`"30000.00"`), not JSON floats.
- **`409 live approval blocked: no validated country packs`:** Expected; live approval is intentionally blocked in `v0.2.0`.
