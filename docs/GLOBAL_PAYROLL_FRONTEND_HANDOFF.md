# Future integration handoff (backend only)

No frontend created or modified. The future HRMS should supply authorized employment references and immutable payroll inputs through `PayrollInputs` integration contract. Legal entities require a dedicated identity issuer to assign authorized entity/employment claims. Use the OpenAPI snapshot to integrate previews only; UI must display NON_STATUTORY_PREVIEW_NOT_PAYABLE / live_enabled=false and never represent amounts as approved salary, bank payment, or statutory result. No Phase 1 integration is required or supplied. Production API/employee self-service contracts remain pending.

## v0.2.0 update

New simulation routes are for rehearsal only. No frontend was created or modified. Do not present SIM_APPROVED or SIM_CLOSED as real salary approval or payment.
