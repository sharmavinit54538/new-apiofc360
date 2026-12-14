from __future__ import annotations

import re
import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from payroll.api import app
from payroll.db import session as db_session_dep
from payroll.models import Base
import iam.models  # noqa: F401
from iam.email import get_memory_email_transport
from iam.rate_limit import rate_limiter


@pytest.fixture()
def iam_client():
    import asyncio

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def _init_db():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init_db())

    async def _override_session():
        async with SessionLocal() as s:
            async with s.begin():
                yield s

    app.dependency_overrides[db_session_dep] = _override_session
    get_memory_email_transport().clear()
    rate_limiter.reset_local()

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    asyncio.run(engine.dispose())


def _extract_otp(body: str) -> str:
    m = re.search(r"(\d{6,8})", body)
    assert m, f"OTP not found in email body: {body}"
    return m.group(1)


def _register_and_login_owner(client: TestClient, email: str = "owner@acme.com", org_name: str = "Acme Corp"):
    pwd = "Correct-Horse-Battery-Staple-2026!"
    r = client.post(
        "/api/p2/auth/register",
        json={
            "email": email,
            "password": pwd,
            "full_name": "Acme Owner",
            "organization_name": org_name,
            "primary_country": "US",
            "default_currency": "USD",
        },
    )
    assert r.status_code == 202
    outbox = get_memory_email_transport().outbox
    otp = _extract_otp(outbox[-1].body)

    v = client.post("/api/p2/auth/verify-email", json={"email": email, "otp": otp})
    assert v.status_code == 201
    org_id = v.json()["organization_id"]
    user_id = v.json()["user_id"]
    assert v.json()["role"] == "ORG_OWNER"

    login = client.post("/api/p2/auth/login", json={"email": email, "password": pwd})
    assert login.status_code == 200
    token = login.json()["access_token"]
    return org_id, user_id, token, pwd


def test_registration_rejects_client_role_injection(iam_client: TestClient):
    r = iam_client.post(
        "/api/p2/auth/register",
        json={
            "email": "attacker@evil.com",
            "password": "Very-Strong-Password-12345!",
            "full_name": "Attacker",
            "organization_name": "Evil Org",
            "role": "PLATFORM_SUPER_ADMIN",
        },
    )
    assert r.status_code == 422


def test_owner_registration_28_roles_and_login(iam_client: TestClient):
    org_id, user_id, token, _ = _register_and_login_owner(iam_client)
    headers = {"Authorization": f"Bearer {token}"}

    me = iam_client.get("/api/p2/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["is_owner"] is True
    assert "ORG_OWNER" in me.json()["roles"]

    roles = iam_client.get("/api/p2/roles", headers=headers)
    assert roles.status_code == 200
    assert len(roles.json()) == 28


def test_refresh_token_rotation_and_reuse_detection(iam_client: TestClient):
    _, _, token, _ = _register_and_login_owner(iam_client, email="rot@acme.com", org_name="Rot Org")
    # First refresh using cookie set during login
    r1 = iam_client.post("/api/p2/auth/refresh")
    assert r1.status_code == 200
    old_cookie = r1.cookies.get("p2_refresh_token") or ""
    assert old_cookie

    # Second refresh rotates again
    r2 = iam_client.post("/api/p2/auth/refresh")
    assert r2.status_code == 200

    # Reuse of the already-rotated refresh token must trigger reuse detection & revoke session
    iam_client.cookies.clear()
    r3 = iam_client.post("/api/p2/auth/refresh", json={"refresh_token": old_cookie})
    assert r3.status_code == 401

    # Original access token's session is now revoked
    me = iam_client.get("/api/p2/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 401


def test_account_lockout_after_failed_logins(iam_client: TestClient):
    _register_and_login_owner(iam_client, email="lock@acme.com", org_name="Lock Org")
    for _ in range(5):
        r = iam_client.post("/api/p2/auth/login", json={"email": "lock@acme.com", "password": "Wrong-Password-12345!"})
        assert r.status_code == 401
    locked = iam_client.post("/api/p2/auth/login", json={"email": "lock@acme.com", "password": "Correct-Horse-Battery-Staple-2026!"})
    assert locked.status_code == 423


def test_mfa_enrollment_verify_and_recovery_codes(iam_client: TestClient):
    _, _, token, pwd = _register_and_login_owner(iam_client, email="mfa@acme.com", org_name="MFA Org")
    headers = {"Authorization": f"Bearer {token}"}

    setup = iam_client.post("/api/p2/auth/mfa/setup", headers=headers)
    assert setup.status_code == 200
    secret = setup.json()["secret"]

    code = pyotp.TOTP(secret).now()
    enable = iam_client.post("/api/p2/auth/mfa/enable", headers=headers, json={"code": code})
    assert enable.status_code == 200
    recovery_codes = enable.json()["recovery_codes"]
    assert len(recovery_codes) == 8

    # Login without TOTP must be rejected with 403
    no_mfa = iam_client.post("/api/p2/auth/login", json={"email": "mfa@acme.com", "password": pwd})
    assert no_mfa.status_code == 403


def test_cross_tenant_isolation_and_owner_crud(iam_client: TestClient):
    org1, owner1, tok1, _ = _register_and_login_owner(iam_client, email="o1@org1.com", org_name="Org One")
    org2, owner2, tok2, _ = _register_and_login_owner(iam_client, email="o2@org2.com", org_name="Org Two")

    # Org1 owner cannot read Org2 owner
    r = iam_client.get(f"/api/p2/users/{owner2}", headers={"Authorization": f"Bearer {tok1}"})
    assert r.status_code == 404

    # Last owner cannot be deactivated
    r_del = iam_client.delete(f"/api/p2/users/{owner1}", headers={"Authorization": f"Bearer {tok1}"})
    assert r_del.status_code == 400

    # Custom role cannot obtain protected permission
    r_role = iam_client.post(
        "/api/p2/roles",
        headers={"Authorization": f"Bearer {tok1}"},
        json={"code": "CUSTOM_BAD", "name": "Bad Role", "permission_codes": ["organization:transfer_ownership"]},
    )
    assert r_role.status_code == 403


def test_ai_agent_service_account_and_api_key(iam_client: TestClient):
    _, _, tok, _ = _register_and_login_owner(iam_client, email="ai@org.com", org_name="AI Org")
    headers = {"Authorization": f"Bearer {tok}"}

    sa = iam_client.post(
        "/api/p2/service-accounts",
        headers=headers,
        json={"name": "payroll-bot-1", "role_code": "AGENT_PAYROLL", "allowed_scopes": ["payroll:calculate"]},
    )
    assert sa.status_code == 201
    cid = sa.json()["client_id"]
    csec = sa.json()["client_secret"]

    sa_tok = iam_client.post("/api/p2/service-accounts/token", json={"client_id": cid, "client_secret": csec})
    assert sa_tok.status_code == 200
    assert sa_tok.json()["access_token"]

    ak = iam_client.post(
        "/api/p2/api-keys",
        headers=headers,
        json={"name": "erp-sync", "scopes": ["organization:read"]},
    )
    assert ak.status_code == 201
    raw_key = ak.json()["api_key"]

    org_res = iam_client.get("/api/p2/organization", headers={"X-API-Key": raw_key})
    assert org_res.status_code == 200


def test_registration_consent_and_idempotency(iam_client: TestClient):
    r_no_terms = iam_client.post(
        "/api/p2/auth/register",
        json={
            "email": "no_terms@acme.com",
            "password": "Correct-Horse-Battery-Staple-2026!",
            "first_name": "Jane",
            "last_name": "Doe",
            "organization_name": "NoTerms Org",
            "accepted_terms": False,
            "accepted_privacy": True,
        },
    )
    assert r_no_terms.status_code == 422

    # Idempotent retry before verification updates pending registration without error
    payload = {
        "email": "idem@acme.com",
        "password": "Correct-Horse-Battery-Staple-2026!",
        "first_name": "Jane",
        "last_name": "Doe",
        "organization_name": "Idem Org",
        "industry": "Technology",
        "organization_size": "51-200",
        "timezone": "America/New_York",
        "accepted_terms": True,
        "accepted_privacy": True,
    }
    assert iam_client.post("/api/p2/auth/register", json=payload).status_code == 202
    assert iam_client.post("/api/p2/auth/register", json=payload).status_code == 202

    otp = _extract_otp(get_memory_email_transport().outbox[-1].body)
    v1 = iam_client.post("/api/p2/auth/verify-email", json={"email": "idem@acme.com", "otp": otp})
    assert v1.status_code == 201
    # Replay of same OTP must fail
    v2 = iam_client.post("/api/p2/auth/verify-email", json={"email": "idem@acme.com", "otp": otp})
    assert v2.status_code == 400


def test_invitation_blocks_owner_and_agent_roles_and_supports_existing_user(iam_client: TestClient):
    org1, _, tok1, _ = _register_and_login_owner(iam_client, email="inv_o1@org1.com", org_name="Inv Org 1")
    org2, _, tok2, _ = _register_and_login_owner(iam_client, email="inv_o2@org2.com", org_name="Inv Org 2")
    h1 = {"Authorization": f"Bearer {tok1}"}
    h2 = {"Authorization": f"Bearer {tok2}"}

    # Cannot invite ORG_OWNER or AI Agent
    assert iam_client.post("/api/p2/invitations", headers=h1, json={"email": "bad1@org1.com", "role_code": "ORG_OWNER"}).status_code == 403
    assert iam_client.post("/api/p2/invitations", headers=h1, json={"email": "bad2@org1.com", "role_code": "AGENT_PAYROLL"}).status_code == 403

    # Invite EMPLOYEE to Org 1
    inv1 = iam_client.post(
        "/api/p2/invitations",
        headers=h1,
        json={"email": "emp@shared.com", "first_name": "Emp", "last_name": "One", "role_code": "EMPLOYEE", "department": "Engineering"},
    )
    assert inv1.status_code == 201
    # Duplicate pending invitation rejected with 409
    assert iam_client.post("/api/p2/invitations", headers=h1, json={"email": "emp@shared.com", "role_code": "EMPLOYEE"}).status_code == 409

    tok_inv1 = get_memory_email_transport().outbox[-1].body.split("token: ")[-1].strip()
    acc1 = iam_client.post("/api/p2/invitations/accept", json={"token": tok_inv1, "password": "Employee-Strong-Password-2026!"})
    assert acc1.status_code == 201

    # Invite same existing user to Org 2 as MANAGER
    inv2 = iam_client.post("/api/p2/invitations", headers=h2, json={"email": "emp@shared.com", "role_code": "MANAGER"})
    assert inv2.status_code == 201
    tok_inv2 = get_memory_email_transport().outbox[-1].body.split("token: ")[-1].strip()
    acc2 = iam_client.post("/api/p2/invitations/accept", json={"token": tok_inv2, "password": "Employee-Strong-Password-2026!"})
    assert acc2.status_code == 201

    # Multi-org login without tenant_id returns org selection
    login_multi = iam_client.post("/api/p2/auth/login", json={"email": "emp@shared.com", "password": "Employee-Strong-Password-2026!"})
    assert login_multi.status_code == 200
    assert login_multi.json()["requires_org_selection"] is True
    assert len(login_multi.json()["organizations"]) == 2

    # Login with explicit tenant_id succeeds
    login_org2 = iam_client.post("/api/p2/auth/login", json={"email": "emp@shared.com", "password": "Employee-Strong-Password-2026!", "tenant_id": org2})
    assert login_org2.status_code == 200
    assert "MANAGER" in login_org2.json()["roles"]


def test_organization_onboarding_and_last_owner_role_protection(iam_client: TestClient):
    _, owner_id, tok, _ = _register_and_login_owner(iam_client, email="onb@acme.com", org_name="Onboard Org")
    headers = {"Authorization": f"Bearer {tok}"}

    ob_get = iam_client.get("/api/p2/organization/onboarding", headers=headers)
    assert ob_get.status_code == 200
    assert ob_get.json()["onboarding_completed"] is False

    ob_put = iam_client.put(
        "/api/p2/organization/onboarding",
        headers=headers,
        json={"industry": "FinTech", "onboarding_data": {"workweek": "mon-fri", "financial_year_start": "04-01"}},
    )
    assert ob_put.status_code == 200

    ob_done = iam_client.post("/api/p2/organization/onboarding/complete", headers=headers)
    assert ob_done.status_code == 200
    assert ob_done.json()["onboarding_completed"] is True

    # Cannot remove ORG_OWNER role from last active owner
    roles = iam_client.get(f"/api/p2/users/{owner_id}/roles", headers=headers).json()
    owner_role_id = next(r["id"] for r in roles if r["code"] == "ORG_OWNER")
    rem = iam_client.delete(f"/api/p2/users/{owner_id}/roles/{owner_role_id}", headers=headers)
    assert rem.status_code == 400


def test_cors_preflight_and_unauthorized_origin_rejection(iam_client: TestClient):
    ok_preflight = iam_client.options(
        "/api/p2/auth/register",
        headers={
            "Origin": "http://localhost:8080",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert ok_preflight.status_code == 200
    assert ok_preflight.headers.get("access-control-allow-origin") == "http://localhost:8080"
    assert ok_preflight.headers.get("access-control-allow-credentials") == "true"

    bad_preflight = iam_client.options(
        "/api/p2/auth/register",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert "access-control-allow-origin" not in bad_preflight.headers
