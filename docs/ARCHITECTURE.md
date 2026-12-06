# System Architecture — OFC360 Phase 2

[← Back to README](../README.md)

## 1. Architectural Principles

OFC360 Phase 2 is a **modular monolith** built on FastAPI, Pydantic v2, Async SQLAlchemy 2.0, PostgreSQL 16, and Celery/Redis:
- **Zero floating-point arithmetic:** All monetary inputs use `Decimal` strings/integers (`exact()` validator) with 50-digit `localcontext` precision and currency-specific `ROUND_HALF_UP` quantization.
- **Strict schema boundaries:** Every request/response model inherits from `Strict` (`extra="forbid"`, `frozen=True`).
- **Tenant & Entity Isolation:** Every database table (except `p2_legal_entities` which is the entity root) scopes queries and foreign keys by `(tenant_id, id)`.
- **Fail-closed live operations:** Live payroll approval returns HTTP `409`, and `DisabledPaymentProvider` / `DisabledFilingProvider` raise `PermissionError`.

---

## 2. Backend Layer Architecture

```mermaid
flowchart LR
    Client["HTTP Client / API Consumer"] --> MW["No-Cache Middleware (Cache-Control: no-store)"]
    MW --> Auth["Security Layer (payroll/security.py: RS256 JWT + RBAC/ABAC)"]
    Auth --> API["API Layer (payroll/api.py: 22 Routes)"]
    API --> Service["Service Layer (service.py / simulation.py)"]
    Service --> Domain["Domain Layer (domain.py, countries.py, statutory_us.py, loans.py, calendar_engine.py, payments.py, accounting.py, documents.py)"]
    Service --> Repo["Repository Layer (payroll/repository.py)"]
    Repo --> DB[("PostgreSQL 16 (payroll/models.py)")]
    Worker["Celery Worker (payroll/worker.py)"] --> Repo
```

---

## 3. External HRMS Integration Architecture

```mermaid
flowchart LR
    HRMS["External HRMS / Time & Attendance"] -->|"Protocol: PayrollInputs.snapshot()"| Contract["PayrollInput (Strict Pydantic Contract)"]
    Contract -->|"POST /api/p2/payroll/previews"| API["FastAPI"]
    Contract -->|"POST /api/p2/payroll/runs"| API
    Contract -->|"POST /api/p2/payroll/simulations"| API
```

`payroll/integrations.py` defines five `Protocol` interfaces:
- `PayrollInputs`: `snapshot(tenant_id, employment_ref, period_ref) -> PayrollInput`
- `CountryPayrollProvider`: `preview(inputs) -> dict`
- `PaymentProvider`: `submit_authorized(instruction) -> dict` (implemented only as `DisabledPaymentProvider`)
- `FilingProvider`: `submit_authorized(filing) -> dict` (implemented only as `DisabledFilingProvider`)
- `AccountingSink`: `export(journal) -> str`

---

## 4. Component Implementation Status

| Component | Module | Status |
|---|---|---|
| FastAPI Application & Middleware | `payroll/api.py` | `IMPLEMENTED_AND_TESTED` |
| RS256 JWT & RBAC/ABAC | `payroll/security.py` | `IMPLEMENTED_AND_TESTED` |
| Universal Calculation Engine | `payroll/domain.py` | `IMPLEMENTED_AND_TESTED` |
| Country & Currency Registry | `payroll/countries.py` | `IMPLEMENTED_AND_TESTED` |
| US FICA Preview | `payroll/statutory_us.py` | `VALIDATION_PENDING` |
| Preview Run Service | `payroll/service.py` | `IMPLEMENTED_NOT_FULLY_TESTED` |
| Batch Simulation Engine | `payroll/simulation.py` | `IMPLEMENTED_AND_TESTED` |
| Repository & Audit | `payroll/repository.py` | `IMPLEMENTED_NOT_FULLY_TESTED` |
| Celery Worker | `payroll/worker.py` | `PARTIALLY_IMPLEMENTED` (not wired to HTTP routes) |
| Live Payment / Filing Adapters | `payroll/integrations.py` | `NOT_IMPLEMENTED` (fail-closed stubs) |
