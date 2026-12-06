# Function & Class Reference — OFC360 Phase 2

[← Back to README](../README.md)

## `payroll/domain.py`
- `exact(v)`: Rejects `float` and `bool`; allows `str`, `int`, `Decimal`.
- `quant(amount: Decimal, currency: str) -> Decimal`: Quantizes `amount` using `ROUND_HALF_UP` to `PRECISION[currency]`. Raises `ValueError` if currency is not enabled.
- `canonical(model) -> str` / `digest(model) -> str`: Deterministic JSON serialization (`sort_keys=True`) and SHA-256 hex digest.
- `calculate(data: PayrollInput) -> Result`: Computes `basic`, quantizes components, sums `gross`, `deductions`, `employer_contributions`, `net = gross - deductions`, `employer_cost = gross + employer_contributions`. Rejects `deductions > gross`.
- `progressive(amount, bands) -> Decimal`: Evaluates marginal progressive tax/contribution bands.
- `evaluate_rules(rules: tuple[Rule,...], bases: dict[str,Decimal], currency: str) -> dict`: Topologically resolves rule dependencies and evaluates `progressive` bands.
- `convert(amount: Decimal, quote: FXQuote, on: date) -> dict`: Validates quote date, currency precision, and converts `amount * quote.rate`.
- `settlement_preview(s: SettlementInput) -> dict`: Computes `gross`, `deductions`, `net` for Full & Final settlement.
- `draft_tax_preview(data: DraftTaxRequest) -> dict`: Evaluates a `RulePackDraft` against `gross` and `basic`.

## `payroll/countries.py`
- `registry() -> tuple[dict,...]`: Returns all 249 `pycountry.countries` entries (`GB`, `US` marked `PARTIALLY_SUPPORTED`; all others `RULES_MISSING`; `live_enabled: False`).
- `country(code: str) -> dict | None`: Lookup single country by ISO alpha-2 code.
- `currencies() -> list[dict]`: Returns all `pycountry.currencies` with `preview_minor_units` and `preview_enabled`.
- `gb_ni_preview(niable_earnings: Decimal, pay_date: date, category: str, frequency: str, director: bool) -> dict`: Evaluates UK 2026–27 Category A weekly NI (`EE_NI`, `ER_NI`).

## `payroll/statutory_us.py`
- `fica_preview(data: FICARequest) -> dict`: Computes 2026 US `EE_SS`, `ER_SS` (6.2% up to $184,500), `EE_MEDICARE`, `ER_MEDICARE` (1.45%), and `EE_ADDITIONAL_MEDICARE` (0.9% over $200,000).

## `payroll/service.py`
- `create_run(repo, p, entity_id, inputs, key) -> Run`: Idempotent creation of `p2_preview_runs` in `DRAFT` status with `CREATED` audit event.
- `authorized_run(repo, p, id, scope, lock=False) -> Run`: Fetches run and enforces `scope`, `entity_id`, and `employment_ref`.
- `transition(run, action) -> bool`: Validates snapshot hash and advances `DRAFT -> VALIDATED -> CALCULATED`.
- `advance(repo, p, id, action) -> Run`: Locks run, calls `transition`, and records audit event.

## `payroll/simulation.py`
- `calculate_batch(data) -> dict`: Runs `calculate(i)` for up to 1,000 employments and aggregates totals.
- `transition(row, action, actor) -> Simulation`: Enforces `expected_version`, snapshot/result hashes, maker-checker (`actor != row.created_by`), and appends hash-chained `events`.
- `create(repo, p, data, key) -> Simulation` / `get(repo, p, id, scope, lock=False) -> Simulation` / `journal(row) -> dict`.

## `payroll/accounting.py`
- `journal_preview(result: Result) -> dict`: Generates balanced 5-line double-entry journal (`WAGE_EXPENSE`, `EMPLOYER_CONTRIBUTION_EXPENSE`, `DEDUCTION_PAYABLE_UNCLASSIFIED`, `EMPLOYER_CONTRIBUTION_PAYABLE`, `NET_WAGE_PAYABLE`).

## `payroll/documents.py`
- `payslip_preview(result: Result) -> bytes`: Generates ReportLab PDF bytes titled `PAYSLIP PREVIEW - NOT PAYABLE`.

## `payroll/payments.py`
- `batch_preview(batch: Batch) -> dict`: Validates unique `obligation_ref` and currency precision; returns `UNAUTHORIZED_PREVIEW`.
- `reconcile_preview(request: Reconciliation) -> dict`: Matches `Evidence` against `Batch` instructions; detects duplicates and amount mismatches.

## `payroll/loans.py`
- `schedule(data: LoanRequest) -> dict`: Generates reducing-balance amortization schedule.

## `payroll/calendar_engine.py`
- `periods(data: CalendarRequest) -> dict`: Generates pay periods and rolls weekend/holiday paydays forward.

## `payroll/security.py`
- `Principal`: Frozen dataclass with `require(scope, entity)` and `require_employment(ref)`.
- `principal(credentials)`: Decodes RS256 JWT, enforces `exp - iat <= 900`, and returns `Principal`.

## `payroll/repository.py`
- `Repository`: Tenant-scoped async data access (`entity`, `run`, `by_key`, `add`, `audit`).

## `payroll/worker.py`
- `calculate_preview(tenant_id, run_id)`: Celery task on `p2.preview` queue.
