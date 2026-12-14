# OFC360 Global Payroll Engine — Phase 2

**Independent Enterprise Global Payroll Backend (`v0.2.0`)**

![Python](https://img.shields.io/badge/Python-%3E%3D3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-%3E%3D0.121-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0%20Async-D71F00)
![Celery](https://img.shields.io/badge/Celery-5.4%20%2B%20Redis-37814A)
![Tests](https://img.shields.io/badge/Recorded%20Tests-74%20passed%2C%202%20skipped-brightgreen)
![Release Status](https://img.shields.io/badge/Live%20Payroll-BLOCKED%20(Preview%20%26%20Simulation%20Only)-red)

> [!CAUTION]
> **Release Status: BLOCKED for live payroll.**
> This repository is an independent, non-statutory preview and batch rehearsal foundation (`v0.2.0`). No country is authorized for live payroll execution, statutory government filing, or live bank payments. All calculation, payment, journal, and payslip endpoints operate in **preview** or **simulation-only** mode.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Complete Technology Stack](#2-complete-technology-stack)
3. [System Architecture](#3-system-architecture)
4. [Project Folder Structure](#4-project-folder-structure)
5. [Core Capabilities & Documentation Index](#5-core-capabilities--documentation-index)
6. [Quick Start (Local Development)](#6-quick-start-local-development)
7. [Implementation Status Summary](#7-implementation-status-summary)

---

## 1. Project Overview

**OFC360 Global Payroll Engine — Phase 2** is a standalone, multi-tenant, multi-country, multi-currency payroll calculation and rehearsal backend. It is a completely independent codebase (`D:\new-apiofc\new-apiofc360`) and is **not** an upgrade, migration, or extension of OFC360 Phase 1.

### Why This Backend Exists
Global payroll differs fundamentally from domestic payroll:
- **Multi-jurisdiction compliance:** Each country enforces distinct income tax slabs, social security ceilings, pension rules, employer contributions, and effective date windows.
- **Multi-currency precision:** Different currencies require different minor-unit precisions (e.g., `0` decimals for `JPY`/`KRW`, `2` for `USD`/`INR`/`GBP`/`EUR`, `3` for `KWD`/`BHD`/`OMR`/`JOD`). Floating-point arithmetic (`float`) is rejected at the schema boundary.
- **Multi-tenant & multi-entity isolation:** A single platform serves multiple organizations (`tenant_id`), each operating multiple legal entities (`p2_legal_entities`) across different countries and base currencies.
- **HRMS independence:** Payroll is decoupled from HRMS internals via explicit integration ports (`payroll/integrations.py`) and strict Pydantic input contracts (`PayrollInput`).

### Current Scope vs. Intended Future Capabilities
- **Currently Implemented:** Deterministic `Decimal` salary calculation (`calculate`), progressive statutory rule evaluation (`evaluate_rules`), UK 2026–27 Category A weekly NI preview (`gb_ni_preview`), US 2026 FICA preview (`fica_preview`), 19-currency FX conversion preview (`convert`), Full & Final settlement preview (`settlement_preview`), reducing-balance loan schedule preview (`schedule`), pay calendar generation (`periods`), double-entry journal preview (`journal_preview`), ReportLab PDF payslip preview (`payslip_preview`), persistent preview runs (`p2_preview_runs`), and a 10-state maker-checker batch simulation lifecycle (`p2_simulations`).
- **Planned / Blocked:** Live statutory tax packs for all jurisdictions, live payment rail adapters (ACH, SEPA, SWIFT, WPS, ISO 20022), government e-filing, and live payroll authorization (`POST /api/p2/payroll/runs/{id}/approve` intentionally fails closed with HTTP `409`).

---

## 2. Complete Technology Stack

Verified against [pyproject.toml](file:///D:/new-apiofc/new-apiofc360/pyproject.toml), [compose.yaml](file:///D:/new-apiofc/new-apiofc360/compose.yaml), and [Dockerfile](file:///D:/new-apiofc/new-apiofc360/Dockerfile).

| Technology | Actual Version / Constraint | Purpose | Implementation Location |
|---|---|---|---|
| **Python** | `>=3.12` (Docker: `python:3.12-slim`) | Core runtime | [Dockerfile](file:///D:/new-apiofc/new-apiofc360/Dockerfile), [pyproject.toml](file:///D:/new-apiofc/new-apiofc360/pyproject.toml) |
| **FastAPI** | `>=0.121,<1` | Async HTTP API & OpenAPI generation | [payroll/api.py](file:///D:/new-apiofc/new-apiofc360/payroll/api.py) |
| **Uvicorn** | `>=0.30,<1` | ASGI server | [Dockerfile](file:///D:/new-apiofc/new-apiofc360/Dockerfile) |
| **Pydantic** | `>=2.10,<3` | Strict schema validation (`extra="forbid"`, `frozen=True`), `Decimal` enforcement | [payroll/domain.py](file:///D:/new-apiofc/new-apiofc360/payroll/domain.py) |
| **SQLAlchemy (Async)** | `>=2.0,<2.1` | Async ORM, tenant-scoped queries, `FOR UPDATE` locking | [payroll/db.py](file:///D:/new-apiofc/new-apiofc360/payroll/db.py), [payroll/models.py](file:///D:/new-apiofc/new-apiofc360/payroll/models.py) |
| **asyncpg** | `>=0.30,<1` | High-performance async PostgreSQL driver | [payroll/config.py](file:///D:/new-apiofc/new-apiofc360/payroll/config.py) |
| **PostgreSQL** | `16-alpine` (Docker) | Primary relational store with `Numeric(38,6)` & `CheckConstraint`s | [compose.yaml](file:///D:/new-apiofc/new-apiofc360/compose.yaml), [alembic/](file:///D:/new-apiofc/new-apiofc360/alembic/) |
| **Alembic** | `>=1.14,<2` | Database schema migrations (`p2_0001_initial`, `p2_0002_simulation`) | [alembic/versions/](file:///D:/new-apiofc/new-apiofc360/alembic/versions/) |
| **PyJWT[crypto]** | `>=2.10,<3` | RS256 JWT verification with strict claim & 15-min TTL checks | [payroll/security.py](file:///D:/new-apiofc/new-apiofc360/payroll/security.py) |
| **Celery + Redis** | `celery[redis]>=5.4,<6`, `redis:7-alpine` | Background preview calculation worker (`p2.preview` queue) | [payroll/worker.py](file:///D:/new-apiofc/new-apiofc360/payroll/worker.py), [compose.yaml](file:///D:/new-apiofc/new-apiofc360/compose.yaml) |
| **pycountry** | `==24.6.1` | ISO 3166-1 alpha-2 country & ISO 4217 currency registries | [payroll/countries.py](file:///D:/new-apiofc/new-apiofc360/payroll/countries.py) |
| **Babel** | `>=2.17,<3` | Declared dependency for locale/formatting support | [pyproject.toml](file:///D:/new-apiofc/new-apiofc360/pyproject.toml) |
| **ReportLab** | `>=4,<5` | PDF generation for non-payable payslip previews | [payroll/documents.py](file:///D:/new-apiofc/new-apiofc360/payroll/documents.py) |
| **Pytest & HTTPX** | `pytest>=8,<10`, `httpx>=0.28,<1` | Automated unit, API, security, and opt-in DB tests | [tests/](file:///D:/new-apiofc/new-apiofc360/tests/) |

---

## 3. System Architecture

```mermaid
flowchart TB
    subgraph External["External Systems (Planned / Port Interfaces)"]
        HRMS["External HRMS / Time & Attendance"]
        Bank["Banking Rails (ACH/SEPA/SWIFT/WPS) — DISABLED"]
        TaxAuth["Tax Authorities (e-Filing) — DISABLED"]
    end

    subgraph API["FastAPI Application (payroll/api.py)"]
        Auth["JWT RS256 Auth & RBAC/ABAC (payroll/security.py)"]
        Routes["22 REST Endpoints (/api/p2/payroll/* + /health/*)"]
        Val["Pydantic Strict Validation (payroll/domain.py)"]
    end

    subgraph Services["Service & Orchestration Layer"]
        RunSvc["Preview Run Service (payroll/service.py)"]
        SimSvc["Batch Simulation Engine (payroll/simulation.py)"]
    end

    subgraph Engines["Pure Deterministic Engines"]
        Calc["Universal Calculation Engine (payroll/domain.py)"]
        CountryReg["Country & Currency Registry (payroll/countries.py)"]
        StatUS["US FICA Preview (payroll/statutory_us.py)"]
        FX["Multi-Currency FX Engine (payroll/domain.py)"]
        Settle["Settlement Preview (payroll/domain.py)"]
        Loan["Loan Schedule Preview (payroll/loans.py)"]
        Cal["Calendar Engine (payroll/calendar_engine.py)"]
        Pay["Payment & Recon Preview (payroll/payments.py)"]
        Acct["Journal Preview (payroll/accounting.py)"]
        PDF["Payslip PDF Preview (payroll/documents.py)"]
    end

    subgraph Data["Persistence & Async Workers"]
        Repo["Tenant-Scoped Repository (payroll/repository.py)"]
        PG[("PostgreSQL 16 (p2_legal_entities, p2_preview_runs, p2_audit_events, p2_simulations)")]
        Redis[("Redis 7 Broker")]
        Celery["Celery Worker (payroll/worker.py — p2.preview)"]
    end

    HRMS -.->|"Protocol: PayrollInputs"| API
    API --> Auth --> Routes --> Val
    Routes --> RunSvc & SimSvc & Calc & CountryReg & StatUS & FX & Settle & Loan & Cal & Pay & Acct & PDF
    RunSvc & SimSvc --> Calc
    RunSvc & SimSvc --> Repo --> PG
    Celery -->|"Async calculate_preview"| Repo
    Redis --> Celery
    Pay -.->|"DisabledPaymentProvider"| Bank
    CountryReg -.->|"DisabledFilingProvider"| TaxAuth
```

---

## 4. Project Folder Structure

| File / Directory | Responsibility | Main Classes / Functions | Used By |
|---|---|---|---|
| [payroll/api.py](file:///D:/new-apiofc/new-apiofc360/payroll/api.py) | FastAPI app, 22 HTTP routes, no-cache middleware | `app`, `financial_json`, route handlers | Uvicorn, `tests/test_api.py` |
| [payroll/domain.py](file:///D:/new-apiofc/new-apiofc360/payroll/domain.py) | Pure `Decimal` math, schemas, FX, settlement, rule evaluator | `PayrollInput`, `Result`, `calculate`, `evaluate_rules`, `convert`, `settlement_preview`, `draft_tax_preview` | `api.py`, `service.py`, `simulation.py`, `countries.py` |
| [payroll/security.py](file:///D:/new-apiofc/new-apiofc360/payroll/security.py) | RS256 JWT decode, RBAC/ABAC `Principal` | `Principal`, `principal` | `api.py` |
| [payroll/models.py](file:///D:/new-apiofc/new-apiofc360/payroll/models.py) | SQLAlchemy 2.0 ORM models & DB constraints | `Base`, `Entity`, `Run`, `Audit`, `Simulation` | `repository.py`, `service.py`, `simulation.py` |
| [payroll/repository.py](file:///D:/new-apiofc/new-apiofc360/payroll/repository.py) | Tenant-isolated async DB queries & audit logging | `Repository` (`entity`, `run`, `by_key`, `add`, `audit`) | `api.py`, `service.py`, `worker.py` |
| [payroll/service.py](file:///D:/new-apiofc/new-apiofc360/payroll/service.py) | Preview run creation, idempotency, state transitions | `create_run`, `authorized_run`, `transition`, `advance` | `api.py`, `worker.py` |
| [payroll/simulation.py](file:///D:/new-apiofc/new-apiofc360/payroll/simulation.py) | 10-state batch rehearsal, maker-checker, hash-chained events | `SimulationCreate`, `SimulationAction`, `calculate_batch`, `transition`, `journal` | `api.py` |
| [payroll/countries.py](file:///D:/new-apiofc/new-apiofc360/payroll/countries.py) | ISO country/currency registries & UK 2026–27 NI preview | `registry`, `country`, `currencies`, `gb_ni_preview` | `api.py` |
| [payroll/statutory_us.py](file:///D:/new-apiofc/new-apiofc360/payroll/statutory_us.py) | US 2026 FICA (SS + Medicare + Additional Medicare) preview | `FICARequest`, `fica_preview` | `api.py` |
| [payroll/accounting.py](file:///D:/new-apiofc/new-apiofc360/payroll/accounting.py) | Balanced double-entry journal preview | `journal_preview` | `api.py`, `simulation.py` |
| [payroll/documents.py](file:///D:/new-apiofc/new-apiofc360/payroll/documents.py) | ReportLab PDF payslip preview generator | `payslip_preview` | `api.py` |
| [payroll/payments.py](file:///D:/new-apiofc/new-apiofc360/payroll/payments.py) | Offline payment batch & evidence reconciliation preview | `Batch`, `Instruction`, `Reconciliation`, `batch_preview`, `reconcile_preview` | `api.py`, `simulation.py` |
| [payroll/loans.py](file:///D:/new-apiofc/new-apiofc360/payroll/loans.py) | Fixed-payment reducing-balance loan schedule preview | `LoanRequest`, `schedule` | `api.py` |
| [payroll/calendar_engine.py](file:///D:/new-apiofc/new-apiofc360/payroll/calendar_engine.py) | Deterministic pay period & payday roll-forward | `CalendarRequest`, `periods` | `api.py` |
| [payroll/integrations.py](file:///D:/new-apiofc/new-apiofc360/payroll/integrations.py) | Protocol ports & fail-closed disabled providers | `PayrollInputs`, `PaymentProvider`, `DisabledPaymentProvider`, `DisabledFilingProvider` | Integration boundary |
| [payroll/worker.py](file:///D:/new-apiofc/new-apiofc360/payroll/worker.py) | Celery app & `p2.calculate_preview` task | `app`, `calculate_preview` | Celery worker container |
| [payroll/db.py](file:///D:/new-apiofc/new-apiofc360/payroll/db.py) | Async engine & session factory | `engine`, `session` | `api.py` |
| [payroll/config.py](file:///D:/new-apiofc/new-apiofc360/payroll/config.py) | Dedicated Phase 2 DB URL guard | `database_url` | `db.py`, `worker.py` |
| [alembic/versions/](file:///D:/new-apiofc/new-apiofc360/alembic/versions/) | Schema migrations (`p2_0001_initial`, `p2_0002_simulation`) | `upgrade`, `downgrade` | Alembic CLI |
| [tests/](file:///D:/new-apiofc/new-apiofc360/tests/) | Automated unit, API, security, and DB tests | `test_api.py`, `test_domain.py`, `test_simulation.py`, `test_payments.py`, `test_calendar_loan.py`, `test_postgres_integration.py` | Pytest |
| [scripts/](file:///D:/new-apiofc/new-apiofc360/scripts/) | Synthetic demo & calculation-only benchmark | `demo.py`, `benchmark.py` | Developers / QA |

---

## 5. Core Capabilities & Documentation Index

### Architecture & Design
- [System Architecture](file:///D:/new-apiofc/new-apiofc360/docs/ARCHITECTURE.md) — Layers, component status, and integration ports.
- [Database Schema](file:///D:/new-apiofc/new-apiofc360/docs/DATABASE_SCHEMA.md) — ER diagram, table definitions, constraints, and migrations.
- [API Reference](file:///D:/new-apiofc/new-apiofc360/docs/API_REFERENCE.md) — All 22 FastAPI endpoints with schemas, permissions, and cURL/PowerShell examples.
- [Function & Class Reference](file:///D:/new-apiofc/new-apiofc360/docs/FUNCTION_REFERENCE.md) — Complete Python module, class, and function reference.
- [Frontend Integration Guide](file:///D:/new-apiofc/new-apiofc360/docs/FRONTEND_INTEGRATION_GUIDE.md) — Auth, decimal string handling, idempotency, and error patterns.

### Payroll & Financial Engines
- [Feature Reference](file:///D:/new-apiofc/new-apiofc360/docs/FEATURE_REFERENCE.md) — Detailed breakdown of all payroll features (implemented vs `NOT_IMPLEMENTED`).
- [Payroll Calculation Engine](file:///D:/new-apiofc/new-apiofc360/docs/PAYROLL_CALCULATION_ENGINE.md) — Deterministic `Decimal` pipeline, proration, and invariants.
- [Global Country Support Matrix](file:///D:/new-apiofc/new-apiofc360/docs/GLOBAL_COUNTRY_SUPPORT_MATRIX.md) — All 249 ISO countries/territories and readiness status.
- [Statutory Rule Engine](file:///D:/new-apiofc/new-apiofc360/docs/STATUTORY_RULE_ENGINE.md) — Progressive `Rule`/`Band` engine, UK NI, US FICA, and draft rule packs.
- [Multi-Currency Engine](file:///D:/new-apiofc/new-apiofc360/docs/MULTI_CURRENCY_ENGINE.md) — 19 enabled currencies, minor-unit precision, and FX conversion.
- [Payroll Lifecycle](file:///D:/new-apiofc/new-apiofc360/docs/PAYROLL_LIFECYCLE.md) — Preview run states vs. 10-state simulation lifecycle & maker-checker.
- [Full and Final Settlement](file:///D:/new-apiofc/new-apiofc360/docs/FULL_AND_FINAL_SETTLEMENT.md) — Settlement preview formula, inputs, and gaps.
- [Loans and Advances](file:///D:/new-apiofc/new-apiofc360/docs/LOANS_AND_ADVANCES.md) — Reducing-balance EMI schedule preview.
- [Payment Engine](file:///D:/new-apiofc/new-apiofc360/docs/PAYMENT_ENGINE.md) — Offline batching, reconciliation preview, and disabled live rails.
- [Payslip Engine](file:///D:/new-apiofc/new-apiofc360/docs/PAYSLIP_ENGINE.md) — ReportLab PDF preview structure and limitations.
- [Accounting Engine](file:///D:/new-apiofc/new-apiofc360/docs/ACCOUNTING_ENGINE.md) — Double-entry journal preview and balance verification.

### Security, Operations & Quality
- [Security Architecture](file:///D:/new-apiofc/new-apiofc360/docs/SECURITY_ARCHITECTURE.md) — RS256 JWT, RBAC/ABAC, tenant isolation, and missing controls.
- [RBAC Permission Matrix](file:///D:/new-apiofc/new-apiofc360/docs/RBAC_PERMISSION_MATRIX.md) — Scopes, roles, entity/employment ABAC, and maker-checker.
- [Worker Architecture](file:///D:/new-apiofc/new-apiofc360/docs/WORKER_ARCHITECTURE.md) — Celery, Redis, `p2.preview` queue, and limitations.
- [Local Development Guide](file:///D:/new-apiofc/new-apiofc360/docs/LOCAL_DEVELOPMENT_GUIDE.md) — Windows PowerShell, Linux, macOS setup, and `.env` reference.
- [Deployment Guide](file:///D:/new-apiofc/new-apiofc360/docs/DEPLOYMENT_GUIDE.md) — Docker Compose topology, health checks, and backup/restore.
- [Testing Report](file:///D:/new-apiofc/new-apiofc360/docs/TESTING_REPORT.md) — Recorded test results (`74 passed, 2 skipped`) and local environment notes.
- [Performance Report](file:///D:/new-apiofc/new-apiofc360/docs/PERFORMANCE_REPORT.md) — Calculation-only benchmarks (100 to 1,000,000 employees).
- [Implementation Status](file:///D:/new-apiofc/new-apiofc360/docs/IMPLEMENTATION_STATUS.md) — Complete feature status matrix.
- [Production Readiness](file:///D:/new-apiofc/new-apiofc360/docs/PRODUCTION_READINESS.md) — Release blockers and sign-off criteria.
- [Troubleshooting](file:///D:/new-apiofc/new-apiofc360/docs/TROUBLESHOOTING.md) — Common setup, DB, JWT, and validation errors.

---

## 6. Quick Start (Local Development)

### Native Windows IAM server

Run the following from the directory containing this README with a project virtual
environment and a migrated Phase 2 database.

```powershell
.\scripts\start-local.ps1
```

The launcher reads the private .env in this directory.
For direct Uvicorn startup, run the following from new-apiofc360 with the database
already running and port 8102 free. Use .env in this directory. The parent
directory's .env contains separate Compose settings. Uvicorn preserves environment
variables already set in the shell, so prefer the launcher if a previous shell
setting points to a different server.

```powershell
.\.venv\Scripts\python.exe -m uvicorn payroll.api:app --host 127.0.0.1 --port 8102 --env-file .env --reload
```

Set P2_ENV to development
and P2_DATABASE_URL to your dedicated postgresql+asyncpg URL. The hostname
postgres is for Compose. A native server needs a reachable host and port.
The launcher can restart an existing OFC360 PostgreSQL 17 cluster under
%LOCALAPPDATA%\OFC360\pg17 on 127.0.0.1 port 55432. It never initializes a database.
Check http://127.0.0.1:8102/health/ready before signing in.

Open http://localhost:8080 and use the Vite proxy at /api/p2. Keep the same
hostname throughout a session. P2_CORS_ORIGINS lists exact browser origins,
including the port. Set P2_EMAIL_PROVIDER to local for development messages in
%LOCALAPPDATA%\OFC360\outbox. These .eml files contain private codes and links.
Keep them private and remove expired mail. The memory provider is for tests.

In production, proxy /api/p2 to FastAPI or configure VITE_IAM_API_BASE at build
time. Set explicit HTTPS origins, trusted hosts, signing and encryption secrets,
and SMTP delivery. Use host-only Secure cookies with SameSite=Lax for a same-site
deployment. Only use SameSite=None with HTTPS if cross-site cookies are required.

### Run Without Docker (Synthetic Demo & Unit Tests)
```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
python scripts/demo.py
pytest -q
```

### Run Full Stack with Docker Compose
```powershell
Copy-Item .env.example .env
# Edit .env: set P2_POSTGRES_PASSWORD, P2_DATABASE_URL, P2_JWT_PUBLIC_KEY
docker compose up -d postgres redis
docker compose build
docker compose run --rm api alembic upgrade head
docker compose up -d api worker
```
Access Swagger UI at `http://localhost:8102/docs` and health checks at `http://localhost:8102/health/live` and `http://localhost:8102/health/ready`.

---

## 7. Implementation Status Summary

| Domain | Status | Notes |
|---|---|---|
| Core `Decimal` Calculation Engine | `IMPLEMENTED_AND_TESTED` | Period & unit-based wages, proration, earnings/deductions/employer |
| Country & Currency Registry | `IMPLEMENTED_AND_TESTED` | 249 ISO countries, 19 calculation-enabled currencies |
| Statutory Rules (UK NI / US FICA) | `VALIDATION_PENDING` | Narrow previews only; not full country payroll |
| Persistent Preview Runs | `IMPLEMENTED_NOT_FULLY_TESTED` | `DRAFT -> VALIDATED -> CALCULATED`; `approve` fails closed (`409`) |
| Batch Simulation Lifecycle | `IMPLEMENTED_AND_TESTED` | 10-state maker-checker rehearsal; explicitly non-payable |
| Live Payments & e-Filing | `NOT_IMPLEMENTED` | `DisabledPaymentProvider` / `DisabledFilingProvider` raise `PermissionError` |
| Production Readiness | `BLOCKED` | No validated country packs or live banking/filing integration |
