# Accounting Engine — OFC360 Phase 2

[← Back to README](../README.md)

Implemented in `payroll/accounting.py:journal_preview`.

```mermaid
flowchart LR
    Res["Result"] --> Rows["Build 5 Journal Lines"]
    Rows --> Check{"sum(debit) == sum(credit)?"}
    Check -- No --> Err["Raise ValueError('unbalanced journal')"]
    Check -- Yes --> Out["Return PREVIEW_NOT_POSTED"]
```

## Example Balanced Journal (INR 26,000.00 Gross, 2,000.00 Deductions, 24,000.00 Net)
| Account | Debit | Credit |
|---|---|---|
| `WAGE_EXPENSE` | `26000.00` | `0` |
| `EMPLOYER_CONTRIBUTION_EXPENSE` | `0.00` | `0` |
| `DEDUCTION_PAYABLE_UNCLASSIFIED` | `0` | `2000.00` |
| `EMPLOYER_CONTRIBUTION_PAYABLE` | `0` | `0.00` |
| `NET_WAGE_PAYABLE` | `0` | `24000.00` |
| **Total** | **`26000.00`** | **`26000.00`** |
