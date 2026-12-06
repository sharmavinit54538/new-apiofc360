# Deployment Guide — OFC360 Phase 2

[← Back to README](../README.md)

## Docker Compose Topology (`compose.yaml`)

```mermaid
flowchart TB
    API["api (uvicorn payroll.api:app :8102)"] --> PG[("postgres:16-alpine (p2_db)")]
    Worker["worker (celery -A payroll.worker:app -Q p2.preview)"] --> PG
    Worker --> Redis[("redis:7-alpine (p2_redis)")]
```

- **Ports:** `127.0.0.1:8102:8102` (bound to localhost).
- **Migrations:** `docker compose run --rm api alembic upgrade head`.
- **Health Checks:** `GET /health/live` and `GET /health/ready`.
- **Backup:** `docker compose exec postgres pg_dump -U p2_payroll ofc360_payroll_p2 > backup.sql`.
