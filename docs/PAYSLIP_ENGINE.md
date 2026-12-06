# Payslip Engine — OFC360 Phase 2

[← Back to README](../README.md)

Implemented in `payroll/documents.py:payslip_preview` using **ReportLab** (`>=4,<5`).

```mermaid
flowchart LR
    Res["Result (validated)"] --> PDF["ReportLab Canvas"]
    PDF --> Header["PAYSLIP PREVIEW - NOT PAYABLE"]
    Header --> Lines["Render Component Lines (kind / code, amount)"]
    Lines --> Totals["Render gross, deductions, net, employer_cost"]
    Totals --> Bytes["Return application/pdf bytes"]
```

**Limitations:** No employee/employer address blocks, no YTD totals, no tax breakdown, no digital signatures.
