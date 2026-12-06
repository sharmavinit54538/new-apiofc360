# Worker Architecture — OFC360 Phase 2

[← Back to README](../README.md)

Implemented in `payroll/worker.py` using **Celery 5.4+** and **Redis 7**.

```mermaid
flowchart LR
    Producer["Trusted Internal Producer"] -->|"p2.calculate_preview(tenant_id, run_id)"| Redis[("Redis Broker (ofc360:p2: / p2.preview)")]
    Redis --> Worker["Celery Worker (concurrency=2)"]
    Worker -->|"SELECT ... FOR UPDATE"| PG[("PostgreSQL 16")]
```

- **Queue:** `p2.preview` (`task_acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`, `task_soft_time_limit=60`, `task_time_limit=75`).
- **Limitation:** HTTP routes currently calculate synchronously; no transactional outbox exists.
