# Full and Final Settlement — OFC360 Phase 2

[← Back to README](../README.md)

Implemented in `payroll/domain.py:settlement_preview` (`POST /api/p2/payroll/settlements/preview`).

```mermaid
flowchart LR
    In["SettlementInput (salary_due, leave_encashment, notice_pay, severance, reimbursements, recovery)"] --> Quant["Quantize each component to currency"]
    Quant --> Gross["gross = sum(earnings)"]
    Gross --> Ded["deductions = recovery"]
    Ded --> Check{"deductions > gross?"}
    Check -- Yes --> Err["Raise ValueError (422)"]
    Check -- No --> Out["net = gross - deductions; status = UNVALIDATED_PREVIEW"]
```

**Supported:** Pure arithmetic aggregation of caller-supplied `salary_due`, `leave_encashment`, `notice_pay`, `severance`, `reimbursements`, and `recovery`.
**Not Implemented:** Statutory gratuity formulas, notice-period day calculation, final tax adjustment, or automatic loan recovery integration.
