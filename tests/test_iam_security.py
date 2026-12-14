from __future__ import annotations

import os
import re
from uuid import uuid4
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


@pytest.mark.parametrize("origin", ["http://localhost:8080", "http://127.0.0.1:8080"])
@pytest.mark.parametrize("endpoint", ["register", "refresh", "logout"])
def test_browser_preflight_without_session(origin, endpoint):
    with TestClient(app) as client:
        r = client.options(f"/api/p2/auth/{endpoint}", headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,x-csrf-token",
        })
        assert r.status_code == 200
        assert r.headers["access-control-allow-origin"] == origin
        assert r.headers["access-control-allow-credentials"] == "true"
        assert "Origin" in r.headers["vary"]
        assert "set-cookie" not in r.headers


def test_cors_unhandled_database_error(monkeypatch):
    # Exercise a real failed database dependency without connecting to any database.
    from payroll.db import engine
    monkeypatch.delenv("P2_DATABASE_URL", raising=False)
    engine.cache_clear()
    origin = "http://localhost:8080"
    with TestClient(app, raise_server_exceptions=False) as client:
        r = client.post("/api/p2/auth/refresh", headers={"Origin": origin})
        assert r.status_code == 500
        assert r.json() == {"detail": "internal server error"}
        assert r.headers["access-control-allow-origin"] == origin
        assert r.headers["access-control-allow-credentials"] == "true"
        assert r.headers["cache-control"] == "no-store"


@pytest.fixture(params=["sqlite", "postgres"])
def browser_client(request, monkeypatch):
    if request.param == "sqlite":
        yield request.getfixturevalue("iam_client")
        return

    from sqlalchemy.engine import make_url
    from payroll.db import engine
    url = os.getenv("P2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("disposable PostgreSQL not configured")
    assert make_url(url).database == "ofc360_payroll_p2_test"
    monkeypatch.setenv("P2_DATABASE_URL", url)
    monkeypatch.setenv("P2_EMAIL_PROVIDER", "memory")
    engine.cache_clear()
    rate_limiter.reset_local()
    with TestClient(app) as client:
        try:
            yield client
        finally:
            client.portal.call(engine().dispose)
            engine.cache_clear()


def test_cookie_lifecycle_and_error_cors(browser_client):
    iam_client = browser_client
    origin = "http://localhost:8080"
    iam_client.headers.update({"Origin": origin})

    def check(response, status):
        assert response.status_code == status
        assert response.headers["access-control-allow-origin"] == origin
        assert response.headers["access-control-allow-credentials"] == "true"
        assert "X-MFA-Required" in response.headers["access-control-expose-headers"]

    auth = "/api/p2/auth/"
    credentials = {"email": f"verify-{uuid4().hex}@example.com", "password": "Correct-Horse-Battery-Staple-2026!"}
    check(iam_client.post(auth + "refresh"), 401)
    check(iam_client.post(auth + "register", json={}), 422)
    check(iam_client.post(auth + "register", json={
        **credentials, "organization_name": "Verification", "full_name": "Owner",
    }), 202)
    check(iam_client.post(auth + "login", json=credentials), 401)
    otp = _extract_otp(get_memory_email_transport().outbox[-1].body)
    verified = iam_client.post(auth + "verify-email", json={"email": credentials["email"], "otp": otp})
    check(verified, 201)
    assert verified.json()["role"] == "ORG_OWNER"
    check(iam_client.post(auth + "login", json={**credentials, "password": "wrong"}), 401)
    login = iam_client.post(auth + "login", json=credentials)
    check(login, 200)
    cookie = login.headers["set-cookie"].lower()
    assert "httponly" in cookie and "path=/api/p2/auth" in cookie and "samesite=lax" in cookie
    assert "domain=" not in cookie and "secure" not in cookie.split(";", 1)[1]
    for untrusted in ("null", "https://evil.example.com", "http://localhost:8080.evil.test"):
        denied = iam_client.post(auth + "refresh", headers={"Origin": untrusted})
        assert denied.status_code == 403 and "access-control-allow-origin" not in denied.headers
        assert "set-cookie" not in denied.headers
    rotated = iam_client.post(auth + "refresh")
    check(rotated, 200)
    assert rotated.cookies["p2_refresh_token"] != login.cookies["p2_refresh_token"]
    bearer = {"Authorization": "Bearer " + rotated.json()["access_token"]}
    check(iam_client.post("/api/p2/invitations", headers=bearer,
                          json={"email": "another@example.com", "role_code": "ORG_OWNER"}), 403)
    logout = iam_client.post(auth + "logout", headers=bearer)
    check(logout, 200)
    assert "Max-Age=0" in logout.headers["set-cookie"]
    assert "p2_refresh_token" not in iam_client.cookies
    check(iam_client.get(auth + "me", headers=bearer), 401)
    check(iam_client.post(auth + "refresh"), 401)


def test_expired_session_rejects_bearer_and_refresh(iam_client, monkeypatch):
    monkeypatch.setenv("P2_ABSOLUTE_SESSION_TTL", "0")
    _, _, token, _ = _register_and_login_owner(iam_client)
    assert iam_client.get("/api/p2/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert iam_client.post("/api/p2/auth/refresh").status_code == 401


def test_all_existing_non_owner_roles(browser_client):
    iam_client = browser_client
    suffix = uuid4().hex[:16]
    _, _, owner, password = _register_and_login_owner(iam_client, f"owner-{suffix}@example.com", f"Org {suffix}")
    headers = {"Authorization": f"Bearer {owner}"}
    roles = iam_client.get("/api/p2/roles", headers=headers).json()
    checked = set()
    for role in roles:
        code = role["code"]
        if code == "ORG_OWNER":
            continue
        if role["is_ai_agent"]:
            account = iam_client.post("/api/p2/service-accounts", headers=headers,
                                      json={"name": code, "role_code": code})
            assert account.status_code == 201, code
            login = iam_client.post("/api/p2/service-accounts/token", json={
                k: account.json()[k] for k in ("client_id", "client_secret")
            })
        else:
            credentials = {"email": f"{code.lower()}-{suffix}@example.com", "password": password}
            account = iam_client.post("/api/p2/users", headers=headers, json={
                **credentials, "full_name": code, "role_codes": [code],
            })
            assert account.status_code == 201, code
            login = iam_client.post("/api/p2/auth/login", json=credentials)
        assert login.status_code == 200, code
        me = iam_client.get("/api/p2/auth/me", headers={"Authorization": "Bearer " + login.json()["access_token"]})
        assert me.status_code == 200 and me.json()["roles"] == [code], code
        assert not me.json()["is_owner"]
        checked.add(code)
    assert len(checked) == 27


def test_cookie_and_origin_config(monkeypatch):
    from iam.config import get_iam_settings
    from iam.router import _set_refresh_cookie, _clear_refresh_cookie
    from fastapi import Response
    import secrets

    monkeypatch.setenv("P2_CORS_ORIGINS", "*")
    with pytest.raises(RuntimeError, match="CORS"):
        get_iam_settings()
    monkeypatch.setenv("P2_CORS_ORIGINS", "https://app.example.com/")
    monkeypatch.setenv("P2_COOKIE_SECURE", "false")
    monkeypatch.setenv("P2_COOKIE_SAMESITE", "none")
    with pytest.raises(RuntimeError, match="secure"):
        get_iam_settings()
    monkeypatch.setenv("P2_COOKIE_SECURE", "true")
    assert get_iam_settings().cors_allowed_origins == ("https://app.example.com",)
    response = Response()
    _set_refresh_cookie(response, secrets.token_urlsafe())
    _clear_refresh_cookie(response)
    for cookie in response.headers.getlist("set-cookie"):
        assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=none" in cookie


def test_development_mail_delivery_and_otp_attempt_limit(iam_client, monkeypatch, tmp_path):
    from email import policy
    from email.parser import BytesParser
    monkeypatch.setenv("P2_EMAIL_PROVIDER", "local")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    email = "attempts@example.com"
    registration = iam_client.post("/api/p2/auth/register", json={
        "email": email, "organization_name": "Verification", "full_name": "Owner",
        "password": "Correct-Horse-Battery-Staple-2026!",
    })
    assert registration.status_code == 202
    message, = (tmp_path / "OFC360" / "outbox").glob("*.eml")
    mail = BytesParser(policy=policy.default).parsebytes(message.read_bytes())
    assert mail["To"] == email
    body_part = mail.get_body(preferencelist=("plain",))
    otp = _extract_otp((body_part or mail).get_content())
    assert otp not in registration.text
    wrong = str((int(otp[0]) + 1) % 10) + otp[1:]
    for _ in range(5):
        assert iam_client.post("/api/p2/auth/verify-email", json={"email": email, "otp": wrong}).status_code == 400
    assert iam_client.post("/api/p2/auth/verify-email", json={"email": email, "otp": otp}).status_code == 429
