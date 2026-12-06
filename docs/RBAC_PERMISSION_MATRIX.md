# RBAC & ABAC Permission Matrix — OFC360 Phase 2

[← Back to README](../README.md)

All authenticated endpoints require `role == "payroll_operator"` plus the following scopes and ABAC attributes:

| Scope | Endpoints / Actions | Entity ABAC | Employment ABAC | Maker-Checker |
|---|---|---|---|---|
| `preview:compute` | Stateless `/previews`, `/fx/preview`, `/settlements/preview`, `/statutory/*`, `/rules/draft-preview`, `/payments/*`, `/calendars/preview`, `/loans/schedule-preview` | No | `/previews` only | No |
| `entity:create` | `POST /legal-entities` | No | No | No |
| `entity:read` | `GET /legal-entities/{id}` | Yes | No | No |
| `preview:write` | `POST /runs`, `/validate`, `/calculate`, `/approve` | Yes | Yes | No |
| `preview:read` | `GET /runs/{id}`, `/journal-preview`, `/payslip-preview.pdf` | Yes | Yes | No |
| `simulation:write` | `POST /simulations`, `/actions` (except `approve`/`reject`) | Yes | Yes (all inputs) | No |
| `simulation:review` | `POST /simulations/{id}/actions` (`approve`, `reject`) | Yes | Yes (all inputs) | `actor != created_by` |
| `simulation:read` | `GET /simulations/{id}`, `/journal`, `/payslips/{index}.pdf` | Yes | Yes (all inputs) | No |
