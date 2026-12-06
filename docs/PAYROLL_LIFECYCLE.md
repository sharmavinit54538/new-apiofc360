# Payroll Lifecycle — OFC360 Phase 2

[← Back to README](../README.md)

## 1. Preview Run Lifecycle (`p2_preview_runs`)
`DRAFT` → `VALIDATED` → `CALCULATED`.
`POST /api/p2/payroll/runs/{id}/approve` **always fails closed** with HTTP `409`.

## 2. Batch Simulation Lifecycle (`p2_simulations`)

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> VALIDATED : validate
    VALIDATED --> CALCULATED : calculate
    CALCULATED --> REVIEW_PENDING : submit_review
    REVIEW_PENDING --> SIM_APPROVED : approve (actor != created_by)
    REVIEW_PENDING --> REJECTED : reject (actor != created_by)
    SIM_APPROVED --> SIM_LOCKED : lock
    SIM_LOCKED --> SIM_PAYMENT_PENDING : simulate_payment
    SIM_PAYMENT_PENDING --> SIM_RECONCILED : reconcile (matched)
    SIM_PAYMENT_PENDING --> SIM_PAYMENT_PENDING : reconcile (unmatched)
    SIM_RECONCILED --> SIM_CLOSED : close
    DRAFT --> CANCELLED : cancel
    VALIDATED --> CANCELLED : cancel
    CALCULATED --> CANCELLED : cancel
    REVIEW_PENDING --> CANCELLED : cancel
```
