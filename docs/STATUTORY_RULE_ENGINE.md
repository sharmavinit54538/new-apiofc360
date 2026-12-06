# Statutory Rule Engine — OFC360 Phase 2

[← Back to README](../README.md)

## Rule Selection & Execution

```mermaid
flowchart TD
    Pack["RulePackDraft / Country Rules"] --> Meta["Validate Effective Dates & Currency"]
    Meta --> Topo["Topological Sort (base in bases or resolved)"]
    Topo --> Prog["Evaluate Marginal Progressive Bands"]
    Prog --> Quant["Quantize to Currency Minor Units"]
```

## Implemented Previews
1. **UK 2026–27 Category A Weekly NI (`payroll/countries.py:gb_ni_preview`):**
   - `EE_NI`: 0% up to £242, 8% £242–£967, 2% above £967.
   - `ER_NI`: 0% up to £96, 15% above £96.
   - Source: `https://www.gov.uk/guidance/rates-and-thresholds-for-employers-2026-to-2027` (`VALIDATION_PENDING`).
2. **US 2026 FICA (`payroll/statutory_us.py:fica_preview`):**
   - `EE_SS` / `ER_SS`: 6.2% up to $184,500.
   - `EE_MEDICARE` / `ER_MEDICARE`: 1.45%.
   - `EE_ADDITIONAL_MEDICARE`: 0.9% over $200,000.
   - Source: `https://www.irs.gov/publications/p15` (`VALIDATION_PENDING`).
3. **India (PF, EPS, ESI, PT, TDS, LWF, Gratuity):** `NOT_IMPLEMENTED`.
