# Production Readiness — OFC360 Phase 2

[← Back to README](../README.md)

> [!CAUTION]
> **Status: BLOCKED FOR LIVE PAYROLL.**

## Release Blockers
1. **No validated country statutory packs:** Only narrow UK NI and US FICA previews exist (`VALIDATION_PENDING`).
2. **No live payment or e-filing adapters:** `DisabledPaymentProvider` and `DisabledFilingProvider` fail closed.
3. **Live approval disabled:** `POST /api/p2/payroll/runs/{id}/approve` always returns HTTP `409`.
4. **PostgreSQL/Redis/Celery runtime:** Not executed in the authoring environment; requires isolated staging verification.
