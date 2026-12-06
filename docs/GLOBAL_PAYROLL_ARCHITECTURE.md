# Architecture

Independent Python package `payroll`, PostgreSQL database name `ofc360_payroll_p2`, dedicated `/api/p2/payroll` namespace, P2-prefixed configuration, queue `p2.preview`, Redis key prefix and independent Alembic revision `p2_0001`. Docker Compose declares its own named volumes and private default network. The API listens only on localhost in the provided local configuration.

Request → RS256 JWT validation and role/scope/entity/employment authorization → schemas → tenant-scoped repository/service → pure Decimal domain calculations → immutable preview input and result → audit events. The stored path is one employment per preview, not a bulk finalized pay run. Pure preview APIs never write payroll data. Future adapters are Python Protocols for input snapshots, country providers, accounting, payment and statutory filing; payment and filing defaults explicitly reject submissions. No Phase 1 dependencies.

Implemented: period/unit wages, paid-unit proration, component earnings/deductions/employer costs, progressive draft rules, dependency ordering, FX quote arithmetic, monthly date helper, settlement arithmetic, offline payment batch/reconciliation checks, balanced journal proposal and PDF preview. No authoritative net pay is produced. No live transitions beyond CALCULATED. Country packs are not published. Multi-entity preview records supported; cross-border determination, complex taxation, annual/YTD, full lifecycle and batch execution pending. The full master prompt is an engineering backlog, not completed functionality.

## v0.2.0 update

v0.2.0 adds simulation.py, calendar_engine.py, loans.py and statutory_us.py, plus migration p2_0002. Batch rehearsal is synchronous, bounded to 1,000 inputs and not connected to live payment or statutory packs.
