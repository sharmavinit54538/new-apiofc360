# Database schema

`p2_legal_entities`: ID, tenant, country, currency, name; tenant-scoped composite uniqueness. `p2_preview_runs`: tenant/entity composite FK, request idempotency uniqueness, input hash, JSON input snapshot and output, NUMERIC(38,6) gross/net, version, status, timestamp. `p2_audit_events`: tenant/run composite FK, actor/action, state digest, timestamp. Explicit migration `p2_0001`; generated offline PostgreSQL SQL `initial_schema.sql`. Migration includes a trigger preventing updates to snapshot identity and calculated rows. Service row locks serialize preview transitions; stored preview status and monetary checks are enforced by constraints. Only preview lifecycle records exist, not the master prompt's full financial schema. Audit hashes are not independently tamper-evident and DB administrators can bypass application controls. PostgreSQL RLS, append-only audit enforcement, retention, partitions, accounting ledger and financial obligations/payment tables remain pending. Offline SQL generated, not applied to a running database.

## v0.2.0 update

New p2_0002 adds p2_simulations with composite tenant/entity FK, unique tenant request key, state/version checks, batch snapshot, result hash, payment/reconciliation rehearsal, and application-level chained event hashes. No real obligations; online migration untested.
