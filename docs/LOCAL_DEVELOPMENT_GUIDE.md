# Local Development Guide — OFC360 Phase 2

[← Back to README](../README.md)

## Prerequisites
- Python `>=3.12`, Git, Docker & Docker Compose.

## Setup (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
python scripts/demo.py
pytest -q
```

## Setup (Linux / macOS)
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[test]"
python scripts/demo.py
pytest -q
```

## Environment Variables (`.env.example`)
| Variable | Required | Purpose | Default | Sensitive |
|---|---|---|---|---|
| `P2_POSTGRES_PASSWORD` | Yes (Docker) | PostgreSQL password | None | Yes |
| `P2_DATABASE_URL` | Yes (DB/Worker) | Asyncpg URL (`ofc360_payroll_p2` or `_test`) | None | Yes |
| `P2_CELERY_BROKER_URL` | Yes (Worker) | Redis broker URL | `redis://redis:6379/0` | No |
| `P2_JWT_ISSUER` | Yes (Auth) | Expected JWT `iss` | `https://phase2-dev-issuer.invalid` | No |
| `P2_JWT_AUDIENCE` | Yes (Auth) | Expected JWT `aud` | `ofc360-payroll-phase2` | No |
| `P2_JWT_PUBLIC_KEY` | Yes (Auth) | Single-line PEM RS256 public key | None | No |
