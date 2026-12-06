# OFC360 Phase 2 — Enterprise IAM & Authentication Architecture

## 1. Overview
OFC360 Phase 2 implements a centralized, multi-tenant Enterprise Identity and Access Management (IAM) system in `iam/` integrated with the FastAPI application (`payroll/api.py`).

## 2. Identity & Role Architecture
```mermaid
flowchart TD
    ORG[Organization / Tenant] --> OWNER[ORG_OWNER - Primary Public Registration Role]
    OWNER -->|Manages 27 Categories| ADMIN[Category A: 10 Admin Roles]
    OWNER --> WF[Category B: 5 Workforce Roles]
    OWNER --> EXT[Category C: 4 External Portal Roles]
    OWNER --> AI[Category D: 8 Autonomous AI Agent Templates]
```

## 3. Organization Registration & Login / MFA Sequence
```mermaid
sequenceDiagram
    participant C as Client
    participant API as FastAPI /api/p2/auth
    participant DB as PostgreSQL
    participant E as Email Provider

    C->>API: POST /auth/register (ORG_OWNER only)
    API->>DB: Store EmailVerification (OTP HMAC)
    API->>E: Send 6-digit OTP
    C->>API: POST /auth/verify-email
    API->>DB: Create Organization + User + Membership + 28 Roles + SecurityPolicy
    C->>API: POST /auth/login
    API->>DB: Verify Argon2id + Lockout + MFA TOTP
    API-->>C: Access Token (15m RS256) + HttpOnly Refresh Cookie (30d)
```

## 4. Refresh Token Rotation & Reuse Detection
```mermaid
flowchart LR
    RT1[Refresh Token v1] -->|POST /auth/refresh| ROT[Mark v1 used, issue v2]
    RT1 -->|Reused after rotation| REV[Revoke Token Family & UserSession + Critical SecurityEvent]
```
