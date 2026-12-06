# Payment Engine — OFC360 Phase 2

[← Back to README](../README.md)

Implemented in `payroll/payments.py` (`batch_preview`, `reconcile_preview`). Live banking is **disabled** (`DisabledPaymentProvider` in `payroll/integrations.py`).

```mermaid
sequenceDiagram
    participant Client
    participant API as FastAPI (payroll/api.py)
    participant Pay as payments.py
    Client->>API: POST /payments/batch-preview (Batch)
    API->>Pay: batch_preview(batch)
    Pay-->>Client: UNAUTHORIZED_PREVIEW (live_enabled: false)
    Client->>API: POST /payments/reconciliation-preview (Reconciliation)
    API->>Pay: reconcile_preview(request)
    Pay-->>Client: UNVERIFIED_EVIDENCE_PREVIEW (matched, exceptions)
```

**Not Implemented:** IBAN/SWIFT/BIC validation, ACH/SEPA/WPS/ISO 20022 file exports, signed webhooks, live payment execution.
