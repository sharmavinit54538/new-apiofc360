# Implementation Status — OFC360 Phase 2

[← Back to README](../README.md)

| Module / Capability | Status | Source | Next Action |
|---|---|---|---|
| Core `Decimal` Calculation | `IMPLEMENTED_AND_TESTED` | `payroll/domain.py` | — |
| Country & Currency Registry | `IMPLEMENTED_AND_TESTED` | `payroll/countries.py` | Add validated country packs |
| UK NI & US FICA Previews | `VALIDATION_PENDING` | `countries.py`, `statutory_us.py` | Legal/compliance sign-off |
| Preview Runs & Audit | `IMPLEMENTED_NOT_FULLY_TESTED` | `service.py`, `repository.py` | Run opt-in PG integration tests |
| Batch Simulation Lifecycle | `IMPLEMENTED_AND_TESTED` | `payroll/simulation.py` | — |
| Celery Worker | `PARTIALLY_IMPLEMENTED` | `payroll/worker.py` | Wire outbox/HTTP dispatch |
| Live Payments & e-Filing | `NOT_IMPLEMENTED` | `payroll/integrations.py` | Implement provider adapters |
| Live Payroll Approval | `EXTERNAL_DEPENDENCY_BLOCKED` | `payroll/api.py` | Blocked pending statutory packs |
