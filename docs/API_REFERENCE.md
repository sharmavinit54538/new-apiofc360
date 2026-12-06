# API Reference — OFC360 Phase 2

[← Back to README](../README.md)

- **Swagger UI:** `http://localhost:8102/docs`
- **OpenAPI JSON:** `http://localhost:8102/openapi.json` (also exported at `docs/openapi.json`)
- **Authentication:** RS256 Bearer JWT (`Authorization: Bearer <token>`) required on all `/api/p2/payroll/*` endpoints except `/countries`, `/countries/{code}/readiness`, and `/currencies`.
- **Response Headers:** All responses include `Cache-Control: no-store`.

---

## Master API Reference Table

| Method | Endpoint | Purpose | Permission / Scope | Status |
|---|---|---|---|---|
| `GET` | `/health/live` | Liveness probe | Public | `IMPLEMENTED_AND_TESTED` |
| `GET` | `/health/ready` | Database table readiness probe | Public | `IMPLEMENTED_NOT_FULLY_TESTED` |
| `GET` | `/api/p2/payroll/countries` | List 249 ISO countries & readiness | Public | `IMPLEMENTED_AND_TESTED` |
| `GET` | `/api/p2/payroll/countries/{code}/readiness` | Get single country readiness | Public | `IMPLEMENTED_AND_TESTED` |
| `GET` | `/api/p2/payroll/currencies` | List ISO currencies & preview status | Public | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/previews` | Stateless single-employment preview | `preview:compute` + employment | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/statutory/gb/ni-preview` | UK 2026–27 Cat A weekly NI preview | `preview:compute` | `VALIDATION_PENDING` |
| `POST` | `/api/p2/payroll/statutory/us/fica-preview` | US 2026 FICA preview | `preview:compute` | `VALIDATION_PENDING` |
| `POST` | `/api/p2/payroll/fx/preview` | Multi-currency FX conversion preview | `preview:compute` | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/settlements/preview` | Full & Final settlement preview | `preview:compute` | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/rules/draft-preview` | Evaluate draft progressive rule pack | `preview:compute` | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/payments/batch-preview` | Offline payment batch preview | `preview:compute` | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/payments/reconciliation-preview` | Offline payment evidence reconciliation | `preview:compute` | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/calendars/preview` | Pay period & payday calendar preview | `preview:compute` | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/loans/schedule-preview` | Reducing-balance loan EMI preview | `preview:compute` | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/legal-entities` | Create tenant-scoped legal entity | `entity:create` | `IMPLEMENTED_AND_TESTED` |
| `GET` | `/api/p2/payroll/legal-entities/{id}` | Get legal entity | `entity:read` + entity | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/runs` | Create persistent preview run (`Idempotency-Key`) | `preview:write` + entity + emp | `IMPLEMENTED_AND_TESTED` |
| `GET` | `/api/p2/payroll/runs/{id}` | Get preview run | `preview:read` + entity + emp | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/runs/{id}/validate` | Transition run `DRAFT -> VALIDATED` | `preview:write` + entity + emp | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/runs/{id}/calculate` | Transition run `VALIDATED -> CALCULATED` | `preview:write` + entity + emp | `IMPLEMENTED_AND_TESTED` |
| `GET` | `/api/p2/payroll/runs/{id}/journal-preview` | Get double-entry journal preview | `preview:read` + entity + emp | `IMPLEMENTED_AND_TESTED` |
| `GET` | `/api/p2/payroll/runs/{id}/payslip-preview.pdf` | Download PDF payslip preview | `preview:read` + entity + emp | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/runs/{id}/approve` | **Fail-closed** (always returns `409`) | `preview:write` + entity + emp | `BLOCKED` |
| `POST` | `/api/p2/payroll/simulations` | Create batch simulation (`Idempotency-Key`) | `simulation:write` + entity + emps | `IMPLEMENTED_AND_TESTED` |
| `GET` | `/api/p2/payroll/simulations/{id}` | Get batch simulation | `simulation:read` + entity + emps | `IMPLEMENTED_AND_TESTED` |
| `POST` | `/api/p2/payroll/simulations/{id}/actions` | Advance simulation state machine | `simulation:review` or `simulation:write` | `IMPLEMENTED_AND_TESTED` |
| `GET` | `/api/p2/payroll/simulations/{id}/journal` | Aggregated simulation journal preview | `simulation:read` + entity + emps | `IMPLEMENTED_AND_TESTED` |
| `GET` | `/api/p2/payroll/simulations/{id}/payslips/{index}.pdf` | Per-employee simulation PDF payslip | `simulation:read` + entity + emps | `IMPLEMENTED_AND_TESTED` |

---

## Example Requests

### PowerShell: Stateless Preview (`POST /api/p2/payroll/previews`)
```powershell
$body = @{
    employment_ref = "EMP-TEST"
    currency = "INR"
    period_start = "2026-11-01"
    period_end = "2026-11-30"
    pay_date = "2026-12-01"
    salary = "30000"
    salary_basis = "period"
    scheduled_units = "30"
    paid_units = "25"
    input_source_ref = "synthetic:1"
    components = @(
        @{ code = "BONUS"; amount = "1000"; kind = "earning" },
        @{ code = "RECOVERY"; amount = "2000"; kind = "deduction" }
    )
} | ConvertTo-Json -Depth 4

Invoke-RestMethod -Uri "http://localhost:8102/api/p2/payroll/previews" `
  -Method Post `
  -Headers @{ Authorization = "Bearer $TOKEN"; "Content-Type" = "application/json" } `
  -Body $body
```

### cURL: Create Batch Simulation (`POST /api/p2/payroll/simulations`)
```bash
curl -X POST "http://localhost:8102/api/p2/payroll/simulations" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Idempotency-Key: sim-2026-11-001" \
  -H "Content-Type: application/json" \
  -d '{"entity_id":"<UUID>","inputs":[...]}'
```
