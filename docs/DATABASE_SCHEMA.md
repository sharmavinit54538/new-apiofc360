# Database Schema — OFC360 Phase 2

[← Back to README](../README.md)

## 1. Overview & Migration Lifecycle

OFC360 Phase 2 uses **PostgreSQL 16** with **Async SQLAlchemy 2.0** (`asyncpg`) and **Alembic** migrations (`alembic/versions/`):
- `p2_0001_initial.py`: Creates `p2_legal_entities`, `p2_preview_runs`, and `p2_audit_events`.
- `p2_0002_simulation.py`: Creates `p2_simulations`.

`payroll/config.py` enforces that `P2_DATABASE_URL` uses `postgresql+asyncpg` and targets only `ofc360_payroll_p2` or `ofc360_payroll_p2_test`.

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    p2_legal_entities ||--o{ p2_preview_runs : "tenant_id, id -> tenant_id, entity_id"
    p2_legal_entities ||--o{ p2_simulations : "tenant_id, id -> tenant_id, entity_id"
    p2_preview_runs ||--o{ p2_audit_events : "tenant_id, id -> tenant_id, run_id"

    p2_legal_entities {
        string id PK
        string tenant_id UK
        string name
        string country
        string currency
    }

    p2_preview_runs {
        string id PK
        string tenant_id FK
        string entity_id FK
        string created_by
        string request_key UK
        string input_hash
        json snapshot
        json result
        string status
        int version
        numeric gross
        numeric net
        datetime created_at
    }

    p2_audit_events {
        string id PK
        string tenant_id FK
        string run_id FK
        string actor
        string action
        string state_hash
        datetime created_at
    }

    p2_simulations {
        string id PK
        string tenant_id FK
        string entity_id FK
        string created_by
        string reviewed_by
        string request_key UK
        string input_hash
        string result_hash
        json snapshot
        json result
        json payment
        json reconciliation
        json events
        string status
        int version
        datetime created_at
    }
```

---

## 3. Table Definitions

### `p2_legal_entities`
- **Purpose:** Tenant-scoped legal employer entities.
- **Columns:** `id` (`String(36)`, PK, UUID4), `tenant_id` (`String(80)`, NOT NULL, indexed), `name` (`String(200)`), `country` (`String(2)`), `currency` (`String(3)`).
- **Constraints:** `uq_p2_entity_tenant_id` (`UNIQUE (tenant_id, id)`).

### `p2_preview_runs`
- **Purpose:** Persistent single-employment payroll preview runs.
- **Columns:** `id` (`String(36)`, PK), `tenant_id` (`String(80)`, NOT NULL), `entity_id` (`String(36)`, NOT NULL), `created_by` (`String(100)`), `request_key` (`String(100)`), `input_hash` (`String(64)`), `snapshot` (`JSON`, NOT NULL), `result` (`JSON`, nullable), `status` (`String(20)`, default `'DRAFT'`), `version` (`Integer`, default `1`), `gross` (`Numeric(38,6)`, nullable), `net` (`Numeric(38,6)`, nullable), `created_at` (`DateTime(timezone=True)`).
- **Constraints:**
  - FK `(tenant_id, entity_id)` → `p2_legal_entities(tenant_id, id)`
  - `uq_p2_run_request` (`UNIQUE (tenant_id, request_key)`)
  - `uq_p2_run_tenant_id` (`UNIQUE (tenant_id, id)`)
  - `ck_p2_preview_status`: `status IN ('DRAFT','VALIDATED','CALCULATED')`
  - `ck_p2_preview_amounts`: `net IS NULL OR (net >= 0 AND gross >= net)`
- **Index:** `ix_p2_run_entity` (`tenant_id`, `entity_id`, `created_at`).

### `p2_audit_events`
- **Purpose:** Immutable audit trail for preview run state changes.
- **Columns:** `id` (`String(36)`, PK), `tenant_id` (`String(80)`, indexed), `run_id` (`String(36)`), `actor` (`String(100)`), `action` (`String(40)`), `state_hash` (`String(64)`), `created_at` (`DateTime(timezone=True)`).
- **Constraints:** FK `(tenant_id, run_id)` → `p2_preview_runs(tenant_id, id)`.

### `p2_simulations`
- **Purpose:** Persistent batch payroll rehearsal (up to 1,000 employments) with hash-chained `events`.
- **Columns:** `id` (`String(36)`, PK), `tenant_id` (`String(80)`, NOT NULL), `entity_id` (`String(36)`, NOT NULL), `created_by` (`String(100)`), `reviewed_by` (`String(100)`, nullable), `request_key` (`String(100)`), `input_hash` (`String(64)`), `result_hash` (`String(64)`, nullable), `snapshot` (`JSON`, NOT NULL), `result` (`JSON`, nullable), `payment` (`JSON`, nullable), `reconciliation` (`JSON`, nullable), `events` (`JSON`, NOT NULL), `status` (`String(30)`), `version` (`Integer`), `created_at` (`DateTime(timezone=True)`).
- **Constraints:**
  - FK `(tenant_id, entity_id)` → `p2_legal_entities(tenant_id, id)`
  - `uq_p2_sim_request` (`UNIQUE (tenant_id, request_key)`)
  - `ck_p2_sim_version`: `version >= 1`
  - `ck_p2_sim_status`: `status IN ('DRAFT','VALIDATED','CALCULATED','REVIEW_PENDING','SIM_APPROVED','SIM_LOCKED','SIM_PAYMENT_PENDING','SIM_RECONCILED','SIM_CLOSED','REJECTED','CANCELLED')`
- **Index:** `ix_p2_sim_entity` (`tenant_id`, `entity_id`).
