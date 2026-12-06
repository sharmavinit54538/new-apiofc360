# Frontend Integration Guide — OFC360 Phase 2

[← Back to README](../README.md)

- **Base URL:** `http://localhost:8102/api/p2/payroll`
- **Authentication:** RS256 Bearer JWT (`exp - iat <= 900s`), `role: "payroll_operator"`, plus `scopes`, `entities`, and `employments` claims.
- **Monetary Values:** Always send and parse currency amounts as **decimal strings** (e.g., `"30000.00"`), never JSON floats.
- **Idempotency:** `POST /runs` and `POST /simulations` require `Idempotency-Key` header.
- **Optimistic Concurrency:** `POST /simulations/{id}/actions` requires `expected_version` from the latest response.
- **Error Format:** `401` (invalid/missing token), `403` (missing scope/entity/employment), `409` (state/version/idempotency conflict or blocked approval), `422` (Pydantic/domain validation error).
