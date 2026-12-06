# Deployment checklist — BLOCKED

Local preview only: separate repo/environment, fresh database/Redis volumes, dedicated JWT issuer, no legacy credentials; run offline review, then Docker build, migrations on disposable DB, integration tests, worker checks. No deployment performed. Before real payroll: implement and independently validate statutory packs; full lifecycle/maker-checker/immutability/YTD; secure data model and tenant isolation; validated live payment and reconciliation; legally complete payslips and filings; backups and recovery tests; secrets/TLS/KMS and threat model; transaction/outbox/concurrency tests; regional privacy requirements; performance and compliance signoff. Do not remove live guard until these gates are implemented and independently approved. No country eligible as of this deliverable.

## v0.2.0 update

Current development migration head p2_0002. Both PostgreSQL integration tests must pass before further release review. Live release remains blocked.
