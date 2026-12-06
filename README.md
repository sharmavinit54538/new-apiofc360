# OFC360 Phase 2 — independent payroll backend 0.2.0

**Release status: BLOCKED for live payroll.** This is a working, non-statutory preview and batch rehearsal foundation, not the completed Global Payroll Master Prompt. No country is authorized for live payroll, payment or government filing. Nothing was deployed. Phase 1 was not accessed. The supplied master prompt's audit/reuse/migration/backward compatibility instructions are superseded by the explicit Phase 2 independent rewrite instruction.

## Run locally (Docker; not executed in the authoring environment)

1. Install Docker with Compose. Extract the archive to a new Phase 2 folder. Do not put it inside a Phase 1 runtime or share any resources.
2. Copy `.env.example` to `.env`. Set a unique `P2_POSTGRES_PASSWORD`, update the dedicated database URL with its URL-encoded password. Set a dedicated RSA public verification key, issuer and audience for your Phase 2 development identity provider. No private key belongs in this service. See `docs/GLOBAL_PAYROLL_SECURITY_REPORT.md`. No existing credentials may be reused.
3. Execute locally:

```sh
docker compose up -d postgres redis
docker compose build
docker compose run --rm api alembic upgrade head
docker compose up -d api worker
```

4. Open `http://localhost:8102/docs`, `http://localhost:8102/health/live`, and `/health/ready`. Readiness tests database tables only; it is not production readiness. Obtain a short-lived token from your dedicated development issuer. For testing, see `tests/test_api.py` (ephemeral RSA key fixture).
5. Use `GET /api/p2/payroll/countries` and `/currencies`; authenticated preview API: `POST /api/p2/payroll/previews`. The response is explicitly marked non-statutory. For stored previews, create a legal entity with the `entity:create` scope, obtain a fresh token with that entity's ID and the employment reference, create a run with `Idempotency-Key`, validate, calculate, then retrieve journal or preview PDF. Approval always fails closed.

Example synthetic request (currency amounts are decimal strings, not floats):

```json
{"employment_ref":"EMP-TEST","currency":"INR","period_start":"2026-11-01","period_end":"2026-11-30","pay_date":"2026-12-01","salary":"30000","salary_basis":"period","scheduled_units":"30","paid_units":"25","input_source_ref":"synthetic:1","components":[{"code":"BONUS","amount":"1000","kind":"earning"},{"code":"RECOVERY","amount":"2000","kind":"deduction"}]}
```

The net arithmetic result is INR 24,000.00, not a statutory take-home amount. No rates are silently supplied for India or any other country. The UK NI and US FICA previews are separately scoped calculations, not automatically deducted from the generic payroll preview.

## Tests

```sh
python -m venv .venv
# Activate the virtual environment for your shell.
python -m pip install -e '.[test]'
pytest -q
alembic upgrade head --sql
python scripts/benchmark.py --sizes 100 1000 10000
```

For the opt-in PostgreSQL integration test, independently provision a disposable database named `ofc360_payroll_p2_test` (never use real data), set `P2_DATABASE_URL` to its asyncpg URL, run `alembic upgrade head`, and set `P2_TEST_DATABASE_URL` to the same URL before pytest. The test leaves synthetic records; destroy only your disposable environment through your own explicit procedure. The code has not been verified against PostgreSQL, Docker, Redis or Celery in the authoring runtime.

See the `docs/` reports, OpenAPI snapshot, SQL migration, country/currency registry, actual test output and measured synthetic benchmark. The worker task can be invoked by a trusted internal producer; HTTP routes currently calculate synchronously and no transactional outbox exists. Do not expose its broker publicly. This service requires hardening and legal review before release.

## New in v0.2.0

- Batch simulation: POST `/api/p2/payroll/simulations` with `entity_id` and `inputs` (up to 1,000 distinct employments in one currency/period). Supply an `Idempotency-Key` header and `simulation:write` scope. Read with `simulation:read`. Each action takes `action` and `expected_version` from the last response. Sequence: validate, calculate, submit_review, approve (different subject and `simulation:review` scope), lock, simulate_payment, reconcile (supply complete synthetic evidence for each instruction), close. All records remain explicitly non-payable.
- Journal and per-employee PDF under `/simulations/{id}/journal` and `/simulations/{id}/payslips/{index}.pdf` (zero-based index).
- US 2026 FICA preview, calendar generation and loan schedule preview. All separate from authorized payroll.
- Run `python scripts/demo.py` from the project root after installing dependencies to exercise the calculation and rehearsal without Docker or credentials; synthetic data only.
- Migration head `p2_0002`. Full acceptance status: `docs/RELEASE_STATUS_V02.md`.
