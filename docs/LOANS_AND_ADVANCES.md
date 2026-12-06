# Loans and Advances — OFC360 Phase 2

[← Back to README](../README.md)

Implemented in `payroll/loans.py:schedule` (`POST /api/p2/payroll/loans/schedule-preview`).

- **Formula:** Monthly reducing-balance interest: `interest = quant(balance * annual_rate / 12, currency)`.
- **Validation:** Rejects `installment <= interest` (`installment does not reduce principal`).
- **Status:** Returns `PREVIEW_NOT_AUTHORIZED_FOR_DEDUCTION`. Does not automatically deduct from payroll runs or settlements.
