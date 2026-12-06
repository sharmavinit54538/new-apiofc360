# Multi-Currency Engine — OFC360 Phase 2

[← Back to README](../README.md)

## Enabled Preview Currencies (`PRECISION` in `payroll/domain.py`)
- **0 decimals:** `JPY`, `KRW`
- **2 decimals:** `INR`, `USD`, `GBP`, `EUR`, `AED`, `SAR`, `CAD`, `AUD`, `SGD`, `CHF`, `CNY`, `BRL`, `ZAR`
- **3 decimals:** `KWD`, `BHD`, `OMR`, `JOD`

All other ISO 4217 currencies in `pycountry.currencies` are returned by `GET /api/p2/payroll/currencies` with `preview_enabled: false`.

## FX Conversion Workflow (`convert`)
```mermaid
flowchart LR
    Req["FXRequest (amount, quote, on)"] --> Check["Verify on == quote.effective_date & currencies in PRECISION"]
    Check --> Same{"source == target?"}
    Same -- Yes --> One["Require rate == 1"]
    Same -- No --> Mult["quant(amount * quote.rate, target)"]
    One --> Mult
    Mult --> Out["Return amount, quote, quote_hash"]
```
