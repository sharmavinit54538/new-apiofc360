# Feature Reference — OFC360 Phase 2

[← Back to README](../README.md)

| Feature | Status | Source | Notes |
|---|---|---|---|
| Basic / Gross / Net / Employer Cost | `IMPLEMENTED_AND_TESTED` | `payroll/domain.py:calculate` | Deterministic `Decimal` |
| Period Proration (`paid_units / scheduled_units`) | `IMPLEMENTED_AND_TESTED` | `payroll/domain.py:calculate` | `salary_basis='period'` |
| Hourly / Daily / Piece Wages | `IMPLEMENTED_AND_TESTED` | `payroll/domain.py:calculate` | `salary_basis in ('hour','day','piece')` |
| Earnings / Deductions / Employer Components | `IMPLEMENTED_AND_TESTED` | `payroll/domain.py:Component` | Up to 200 components |
| Negative Net Salary Rejection | `IMPLEMENTED_AND_TESTED` | `payroll/domain.py:calculate` | Raises `ValueError` (`422`) |
| Progressive Statutory Rule Engine | `IMPLEMENTED_AND_TESTED` | `payroll/domain.py:evaluate_rules` | Topological dependency order |
| UK 2026–27 Cat A Weekly NI Preview | `VALIDATION_PENDING` | `payroll/countries.py:gb_ni_preview` | Standalone preview |
| US 2026 FICA Preview | `VALIDATION_PENDING` | `payroll/statutory_us.py:fica_preview` | Standalone preview |
| Multi-Currency FX Preview | `IMPLEMENTED_AND_TESTED` | `payroll/domain.py:convert` | 19 enabled currencies |
| Full & Final Settlement Preview | `IMPLEMENTED_AND_TESTED` | `payroll/domain.py:settlement_preview` | No statutory gratuity/tax |
| Reducing-Balance Loan Schedule | `IMPLEMENTED_AND_TESTED` | `payroll/loans.py:schedule` | Preview only |
| Pay Calendar Generation | `IMPLEMENTED_AND_TESTED` | `payroll/calendar_engine.py:periods` | Caller-supplied holidays |
| Double-Entry Journal Preview | `IMPLEMENTED_AND_TESTED` | `payroll/accounting.py:journal_preview` | 5-line balanced journal |
| Payslip PDF Preview | `IMPLEMENTED_AND_TESTED` | `payroll/documents.py:payslip_preview` | ReportLab PDF |
| Batch Simulation Lifecycle | `IMPLEMENTED_AND_TESTED` | `payroll/simulation.py` | 10-state maker-checker |
| Overtime / Shift / Holiday Pay Formulas | `NOT_IMPLEMENTED` | — | Caller must pass as `earning` component |
| Retroactive Adjustments / Arrears | `NOT_IMPLEMENTED` | — | — |
| Gross-Up Calculations | `NOT_IMPLEMENTED` | — | — |
| Minimum Wage Validation | `NOT_IMPLEMENTED` | — | — |
| India PF / EPS / ESI / PT / TDS / LWF | `NOT_IMPLEMENTED` | — | — |
| Live Bank Payments & e-Filing | `NOT_IMPLEMENTED` | `payroll/integrations.py` | Fail-closed stubs |
