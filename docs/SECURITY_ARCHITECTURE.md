# Security Architecture — OFC360 Phase 2

[← Back to README](../README.md)

## Authentication & Authorization Flow (`payroll/security.py`)

```mermaid
sequenceDiagram
    participant Client
    participant API as FastAPI
    participant Sec as security.py
    Client->>API: Request + Bearer JWT
    API->>Sec: principal(credentials)
    Sec->>Sec: Verify RS256 signature, iss, aud, exp-iat <= 900s
    Sec-->>API: Principal(sub, tenant, role, scopes, entities, employments)
    API->>Sec: p.require(scope, entity_id) & p.require_employment(ref)
    Sec-->>API: 200 OK or 403 Forbidden
```

## Implemented Controls
- **JWT RS256:** Asymmetric verification via `P2_JWT_PUBLIC_KEY` (max 15-minute token lifetime).
- **RBAC + ABAC:** Requires `role == 'payroll_operator'`, matching `scope`, `entity_id in entities`, and `employment_ref in employments`.
- **Tenant Isolation:** Composite FKs `(tenant_id, entity_id)` and `(tenant_id, run_id)` + `Repository` scoping.
- **Maker-Checker:** `simulation.py:transition` blocks `approve`/`reject` when `actor == row.created_by`.
- **No-Cache:** `Cache-Control: no-store` on all HTTP responses.

## Missing / Untested Controls
- Rate limiting (`NOT_IMPLEMENTED`)
- Field-level encryption / PII masking (`NOT_IMPLEMENTED`)
- Signed webhook verification (`NOT_IMPLEMENTED`)
