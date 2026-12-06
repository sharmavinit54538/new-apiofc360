# Universal Payroll Calculation Engine — OFC360 Phase 2

[← Back to README](../README.md)

## Calculation Pipeline

```mermaid
flowchart LR
    Input["PayrollInput (Strict Pydantic)"] --> Val["Validate Dates, Units, Currency, Codes"]
    Val --> Basic["Compute Basic: salary * (paid/scheduled or units)"]
    Basic --> Quant["Quantize BASIC & Components (ROUND_HALF_UP)"]
    Quant --> Sum["Sum Earnings (gross), Deductions, Employer"]
    Sum --> Check{"deductions > gross?"}
    Check -- Yes --> Err["Raise ValueError (HTTP 422)"]
    Check -- No --> Net["net = gross - deductions; employer_cost = gross + employer"]
    Net --> Hash["SHA-256 input_hash"]
    Hash --> Res["Result (statutory_complete=False)"]
```

## Example Calculation (Synthetic)
- **Input:** `currency="INR"`, `salary="30000"`, `salary_basis="period"`, `scheduled_units="30"`, `paid_units="25"`, `BONUS="1000"` (earning), `RECOVERY="2000"` (deduction).
- **Basic:** $30000 \times (25 / 30) = 25000.00$
- **Gross:** $25000.00 + 1000.00 = 26000.00$
- **Deductions:** $2000.00$
- **Net:** $26000.00 - 2000.00 = 24000.00$
- **Employer Cost:** $26000.00 + 0.00 = 26000.00$
