from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from payroll.db import session as db_session
from iam.audit import record_audit, record_security_event
from iam.catalog import PROTECTED_PERMISSION_CODES
from iam.config import get_iam_settings
from iam.dependencies import AuthenticatedPrincipal, get_current_principal, require_owner, require_permission
from iam.email import send_email
from iam.email_templates import render_otp_email
from iam.mfa import (
    build_provisioning_uri,
    build_qr_data_uri,
    encrypt_totp_secret,
    generate_recovery_codes,
    generate_totp_secret,
    verify_totp_code,
)
from iam.models import (
    APIKey,
    AuditLog,
    LoginAttempt,
    MFAConfiguration,
    MFARecoveryCode,
    Organization,
    OrganizationMembership,
    OrganizationSecurityPolicy,
    PasswordResetChallenge,
    Permission,
    Role,
    RolePermission,
    SecurityEvent,
    ServiceAccount,
    ServiceCredential,
    User,
    UserAccessScope,
    UserInvitation,
    UserRole,
    UserSession,
)
from iam.passwords import hash_password, validate_password_policy, verify_password
from iam.rate_limit import rate_limiter
from iam.rbac import resolve_user_permissions
from iam.abac import SUPPORTED_SCOPE_TYPES
from iam.schemas import (
    APIKeyCreateRequest,
    AccessScopesUpdateRequest,
    AssignRoleRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    InvitationAcceptRequest,
    InvitationCreateRequest,
    LoginRequest,
    MFADisableRequest,
    MFAVerifyRequest,
    OnboardingUpdateRequest,
    OrganizationUpdateRequest,
    RefreshRequest,
    RegisterRequest,
    ResendOTPRequest,
    ResetPasswordRequest,
    RoleCreateRequest,
    RolePermissionsUpdateRequest,
    RoleUpdateRequest,
    SecurityPolicyUpdateRequest,
    ServiceAccountCreateRequest,
    ServiceAccountTokenRequest,
    ServiceAccountUpdateRequest,
    TransferOwnershipRequest,
    UserCreateRequest,
    UserUpdateRequest,
    VerifyEmailRequest,
    VerifyResetOTPRequest,
)
from iam.service import (
    login_user,
    refresh_session_tokens,
    register_owner,
    resend_registration_otp,
    revoke_all_user_sessions,
    revoke_session,
    verify_email_and_provision_org,
)
from iam.tokens import create_access_token, generate_opaque_token, generate_otp, hmac_digest

router = APIRouter(prefix="/api/p2", tags=["IAM & Enterprise Identity"])
DB = Annotated[AsyncSession, Depends(db_session, scope="function")]
Actor = Annotated[AuthenticatedPrincipal, Depends(get_current_principal)]

REFRESH_COOKIE_NAME = "p2_refresh_token"


def _client_meta(request: Request) -> tuple[str, str]:
    ip = request.client.host if request.client else ""
    ua = request.headers.get("user-agent", "")
    return ip, ua


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    s = get_iam_settings()
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        secure=s.cookie_secure,
        samesite=s.cookie_samesite,
        path="/api/p2/auth",
        domain=s.cookie_domain,
        max_age=s.refresh_token_ttl_seconds,
    )


def _clear_refresh_cookie(response: Response) -> None:
    s = get_iam_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/api/p2/auth",
        domain=s.cookie_domain,
        httponly=True,
        secure=s.cookie_secure,
        samesite=s.cookie_samesite,
    )


# ---------------------------------------------------------------------------
# 1. Authentication
# ---------------------------------------------------------------------------

@router.post("/auth/register", status_code=202)
async def auth_register(data: RegisterRequest, request: Request, db: DB):
    ip, ua = _client_meta(request)
    await rate_limiter.check(f"rl:register:{ip}", limit=10, window_seconds=300)
    return await register_owner(
        db,
        email=data.email,
        password=data.password,
        first_name=data.first_name,
        last_name=data.last_name,
        full_name=data.full_name,
        phone=data.phone,
        organization_name=data.organization_name,
        industry=data.industry,
        organization_size=data.organization_size,
        primary_country=data.primary_country,
        default_currency=data.default_currency,
        timezone_str=data.timezone,
        website=data.website,
        accepted_terms=data.accepted_terms,
        accepted_privacy=data.accepted_privacy,
        ip_address=ip,
        user_agent=ua,
    )


@router.post("/auth/verify-email", status_code=201)
async def auth_verify_email(data: VerifyEmailRequest, request: Request, db: DB):
    ip, ua = _client_meta(request)
    await rate_limiter.check(f"rl:verify_email:{ip}:{data.email.lower()}", limit=10, window_seconds=300)
    return await verify_email_and_provision_org(
        db, email=data.email, otp=data.otp, ip_address=ip, user_agent=ua
    )


@router.post("/auth/resend-otp")
async def auth_resend_otp(data: ResendOTPRequest, request: Request, db: DB):
    ip, _ = _client_meta(request)
    await rate_limiter.check(f"rl:resend_otp:{ip}:{data.email.lower()}", limit=3, window_seconds=120)
    return await resend_registration_otp(db, email=data.email)


@router.post("/auth/login")
async def auth_login(data: LoginRequest, request: Request, response: Response, db: DB):
    ip, ua = _client_meta(request)
    await rate_limiter.check(f"rl:login:{ip}:{data.email.lower()}", limit=15, window_seconds=300)
    body, raw_refresh = await login_user(
        db,
        email=data.email,
        password=data.password,
        tenant_id=data.tenant_id,
        totp_code=data.totp_code,
        recovery_code=data.recovery_code,
        remember_device=data.remember_device,
        ip_address=ip,
        user_agent=ua,
    )
    if raw_refresh:
        _set_refresh_cookie(response, raw_refresh)
    return body


@router.post("/auth/refresh")
async def auth_refresh(
    request: Request,
    response: Response,
    db: DB,
    data: RefreshRequest | None = None,
    p2_refresh_token: str | None = Cookie(default=None),
):
    ip, ua = _client_meta(request)
    await rate_limiter.check(f"rl:refresh:{ip}", limit=30, window_seconds=60)
    raw = p2_refresh_token or (data.refresh_token if data else None)
    if not raw:
        raise HTTPException(status_code=401, detail="Refresh token missing")
    body, new_raw = await refresh_session_tokens(
        db, raw_refresh_token=raw, ip_address=ip, user_agent=ua
    )
    _set_refresh_cookie(response, new_raw)
    return body


@router.post("/auth/logout")
async def auth_logout(
    response: Response,
    db: DB,
    p2_refresh_token: str | None = Cookie(default=None),
    request: Request = None,
):
    from iam.dependencies import bearer_scheme
    from iam.tokens import decode_access_token
    from iam.models import RefreshToken, RefreshTokenFamily

    revoked_session_id: str | None = None
    revoked_tenant_id: str | None = None
    revoked_user_id: str | None = None

    creds = await bearer_scheme(request) if request is not None else None
    if creds is not None:
        try:
            claims = decode_access_token(creds.credentials, expected_type="access")
            revoked_session_id = claims.get("sid")
            revoked_tenant_id = claims.get("tenant_id")
            revoked_user_id = claims.get("sub")
        except Exception:
            pass

    if not revoked_session_id and p2_refresh_token:
        rt = (
            await db.execute(select(RefreshToken).where(RefreshToken.token_hash == hmac_digest(p2_refresh_token)))
        ).scalar_one_or_none()
        if rt:
            fam = (
                await db.execute(select(RefreshTokenFamily).where(RefreshTokenFamily.id == rt.family_id))
            ).scalar_one_or_none()
            if fam:
                revoked_session_id = fam.session_id
                revoked_tenant_id = fam.tenant_id
                revoked_user_id = fam.user_id

    if revoked_session_id and revoked_tenant_id:
        await revoke_session(db, tenant_id=revoked_tenant_id, session_id=revoked_session_id, reason="user_logout")
        await record_audit(
            db,
            tenant_id=revoked_tenant_id,
            actor_id=revoked_user_id,
            action="auth.logout",
            target_resource=f"session:{revoked_session_id}",
            result="success",
        )
    _clear_refresh_cookie(response)
    return {"message": "Logged out"}


@router.post("/auth/logout-all")
async def auth_logout_all(p: Actor, response: Response, db: DB):
    await revoke_all_user_sessions(
        db, tenant_id=p.tenant_id, user_id=p.user_id, reason="user_logout_all"
    )
    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action="auth.logout_all",
        target_resource=f"user:{p.user_id}",
        result="success",
    )
    _clear_refresh_cookie(response)
    return {"message": "All sessions revoked"}


@router.post("/auth/forgot-password")
async def auth_forgot_password(data: ForgotPasswordRequest, request: Request, db: DB):
    ip, _ = _client_meta(request)
    await rate_limiter.check(f"rl:forgot:{ip}:{data.email.lower()}", limit=5, window_seconds=300)
    s = get_iam_settings()
    norm_email = data.email.strip().lower()
    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()
    if user and user.status == "active":
        now = datetime.now(timezone.utc)
        await db.execute(
            update(PasswordResetChallenge)
            .where(
                PasswordResetChallenge.user_id == user.id,
                PasswordResetChallenge.used_at.is_(None),
                PasswordResetChallenge.invalidated_at.is_(None),
            )
            .values(invalidated_at=now)
        )
        raw_token = generate_otp(8)
        db.add(
            PasswordResetChallenge(
                user_id=user.id,
                token_hash=hmac_digest(raw_token),
                expires_at=now + timedelta(seconds=s.reset_ttl_seconds),
            )
        )
        subj, text_body, html_body = render_otp_email(
            purpose="password_reset",
            otp=raw_token,
            expires_minutes=s.reset_ttl_seconds // 60,
            user_name=user.full_name,
        )
        send_email(to=norm_email, subject=subj, body=text_body, html_body=html_body)
    return {"message": "If an account exists, a password reset challenge has been sent."}


@router.post("/auth/verify-reset-otp")
async def auth_verify_reset_otp(data: VerifyResetOTPRequest, request: Request, db: DB):
    ip, _ = _client_meta(request)
    await rate_limiter.check(f"rl:verify_reset:{ip}", limit=10, window_seconds=300)
    norm_email = data.email.strip().lower()
    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")
    now = datetime.now(timezone.utc)
    ch = (
        await db.execute(
            select(PasswordResetChallenge).where(
                PasswordResetChallenge.user_id == user.id,
                PasswordResetChallenge.token_hash == hmac_digest(data.token.strip()),
                PasswordResetChallenge.used_at.is_(None),
                PasswordResetChallenge.invalidated_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not ch or ch.expires_at.replace(tzinfo=timezone.utc) <= now or ch.attempts >= 5:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")
    return {"valid": True}


@router.post("/auth/reset-password")
async def auth_reset_password(data: ResetPasswordRequest, request: Request, db: DB):
    ip, ua = _client_meta(request)
    await rate_limiter.check(f"rl:reset_pwd:{ip}", limit=10, window_seconds=300)
    try:
        validate_password_policy(data.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    norm_email = data.email.strip().lower()
    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")

    now = datetime.now(timezone.utc)
    ch = (
        await db.execute(
            select(PasswordResetChallenge).where(
                PasswordResetChallenge.user_id == user.id,
                PasswordResetChallenge.token_hash == hmac_digest(data.token.strip()),
                PasswordResetChallenge.used_at.is_(None),
                PasswordResetChallenge.invalidated_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not ch or ch.expires_at.replace(tzinfo=timezone.utc) <= now or ch.attempts >= 5:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")

    ch.used_at = now
    user.password_hash = hash_password(data.new_password)
    user.password_changed_at = now
    user.auth_version += 1

    # Revoke all active sessions on password reset
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now, revocation_reason="password_reset")
    )
    await record_audit(
        db,
        tenant_id=None,
        actor_id=user.id,
        action="auth.password_reset",
        target_resource=f"user:{user.id}",
        result="success",
        ip_address=ip,
        user_agent=ua,
    )
    return {"message": "Password reset successful. All sessions revoked."}


@router.post("/auth/change-password")
async def auth_change_password(data: ChangePasswordRequest, p: Actor, db: DB):
    user = (await db.execute(select(User).where(User.id == p.user_id))).scalar_one()
    ok, _ = verify_password(data.current_password, user.password_hash)
    if not ok:
        raise HTTPException(status_code=401, detail="Current password incorrect")
    try:
        validate_password_policy(data.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(data.new_password)
    user.password_changed_at = now
    user.auth_version += 1
    await revoke_all_user_sessions(
        db, tenant_id=p.tenant_id, user_id=p.user_id, reason="password_changed"
    )
    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action="auth.password_changed",
        target_resource=f"user:{p.user_id}",
        result="success",
    )
    return {"message": "Password changed. Please log in again."}


@router.get("/auth/me")
async def auth_me(p: Actor, db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one_or_none()
    user = (
        (await db.execute(select(User).where(User.id == p.user_id))).scalar_one_or_none()
        if p.principal_type == "human"
        else None
    )
    return {
        "user_id": p.user_id,
        "tenant_id": p.tenant_id,
        "session_id": p.session_id,
        "email": p.email,
        "full_name": user.full_name if user else "",
        "organization_name": org.name if org else "",
        "onboarding_completed": org.onboarding_completed if org else True,
        "roles": sorted(p.role_codes),
        "permissions": sorted(p.permissions),
        "is_owner": p.is_owner,
        "mfa_verified": p.mfa_verified,
        "principal_type": p.principal_type,
    }


# ---------------------------------------------------------------------------
# 2. Sessions
# ---------------------------------------------------------------------------

@router.get("/auth/sessions")
async def list_sessions(p: Actor, db: DB):
    stmt = select(UserSession).where(
        UserSession.tenant_id == p.tenant_id,
        UserSession.user_id == p.user_id,
        UserSession.revoked_at.is_(None),
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": s.id,
            "ip_address": s.ip_address,
            "user_agent": s.user_agent,
            "mfa_verified": s.mfa_verified,
            "created_at": s.created_at,
            "last_activity_at": s.last_activity_at,
            "expires_at": s.expires_at,
            "is_current": s.id == p.session_id,
        }
        for s in rows
    ]


@router.delete("/auth/sessions/{session_id}")
async def delete_session(session_id: str, p: Actor, db: DB):
    sess = (
        await db.execute(
            select(UserSession).where(
                UserSession.id == session_id,
                UserSession.tenant_id == p.tenant_id,
                UserSession.user_id == p.user_id,
            )
        )
    ).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    await revoke_session(db, tenant_id=p.tenant_id, session_id=session_id, reason="user_revoked_device")
    return {"message": "Session revoked"}


# ---------------------------------------------------------------------------
# 3. MFA (TOTP + Recovery Codes)
# ---------------------------------------------------------------------------

@router.post("/auth/mfa/setup")
async def mfa_setup(p: Actor, db: DB):
    secret = generate_totp_secret()
    enc = encrypt_totp_secret(secret)
    cfg = (
        await db.execute(select(MFAConfiguration).where(MFAConfiguration.user_id == p.user_id))
    ).scalar_one_or_none()
    if cfg:
        cfg.encrypted_secret = enc
        cfg.is_enabled = False
    else:
        db.add(MFAConfiguration(user_id=p.user_id, encrypted_secret=enc, is_enabled=False))
    uri = build_provisioning_uri(secret, p.email or p.user_id)
    return {
        "provisioning_uri": uri,
        "qr_code_data_uri": build_qr_data_uri(uri),
        "secret": secret,
    }


@router.post("/auth/mfa/enable")
async def mfa_enable(data: MFAVerifyRequest, p: Actor, db: DB):
    cfg = (
        await db.execute(select(MFAConfiguration).where(MFAConfiguration.user_id == p.user_id))
    ).scalar_one_or_none()
    if not cfg:
        raise HTTPException(status_code=400, detail="MFA not initialized")
    ok, step = verify_totp_code(cfg.encrypted_secret, data.code, cfg.last_used_totp_step)
    if not ok:
        raise HTTPException(status_code=400, detail="Invalid TOTP code")
    cfg.is_enabled = True
    cfg.last_used_totp_step = step
    cfg.enrolled_at = datetime.now(timezone.utc)

    await db.execute(delete(MFARecoveryCode).where(MFARecoveryCode.user_id == p.user_id))
    plain_codes, hashed_codes = generate_recovery_codes(8)
    for h in hashed_codes:
        db.add(MFARecoveryCode(user_id=p.user_id, code_hash=h))

    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action="mfa.enabled",
        target_resource=f"user:{p.user_id}",
        result="success",
    )
    return {"enabled": True, "recovery_codes": plain_codes}


@router.post("/auth/mfa/verify")
async def mfa_verify(data: MFAVerifyRequest, p: Actor, db: DB):
    cfg = (
        await db.execute(select(MFAConfiguration).where(MFAConfiguration.user_id == p.user_id))
    ).scalar_one_or_none()
    if not cfg or not cfg.is_enabled:
        raise HTTPException(status_code=400, detail="MFA not enabled")
    ok, step = verify_totp_code(cfg.encrypted_secret, data.code, cfg.last_used_totp_step)
    if not ok:
        raise HTTPException(status_code=401, detail="Invalid TOTP code")
    cfg.last_used_totp_step = step
    await db.execute(
        update(UserSession).where(UserSession.id == p.session_id).values(mfa_verified=True)
    )
    return {"mfa_verified": True}


@router.post("/auth/mfa/disable")
async def mfa_disable(data: MFADisableRequest, p: Actor, db: DB):
    user = (await db.execute(select(User).where(User.id == p.user_id))).scalar_one()
    ok_pwd, _ = verify_password(data.password, user.password_hash)
    if not ok_pwd:
        raise HTTPException(status_code=401, detail="Invalid password")
    cfg = (
        await db.execute(select(MFAConfiguration).where(MFAConfiguration.user_id == p.user_id))
    ).scalar_one_or_none()
    if not cfg or not cfg.is_enabled:
        raise HTTPException(status_code=400, detail="MFA not enabled")
    ok_totp, _ = verify_totp_code(cfg.encrypted_secret, data.code, cfg.last_used_totp_step)
    if not ok_totp:
        raise HTTPException(status_code=401, detail="Invalid TOTP code")
    cfg.is_enabled = False
    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action="mfa.disabled",
        target_resource=f"user:{p.user_id}",
        result="success",
    )
    return {"enabled": False}


@router.post("/auth/mfa/recovery/verify")
async def mfa_recovery_verify(data: MFAVerifyRequest, p: Actor, db: DB):
    code_hash = hmac_digest(data.code.strip().upper())
    rc = (
        await db.execute(
            select(MFARecoveryCode).where(
                MFARecoveryCode.user_id == p.user_id,
                MFARecoveryCode.code_hash == code_hash,
                MFARecoveryCode.used_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not rc:
        raise HTTPException(status_code=401, detail="Invalid recovery code")
    rc.used_at = datetime.now(timezone.utc)
    await db.execute(
        update(UserSession).where(UserSession.id == p.session_id).values(mfa_verified=True)
    )
    return {"mfa_verified": True}


@router.post("/auth/mfa/recovery/regenerate")
async def mfa_recovery_regenerate(p: Actor, db: DB):
    await db.execute(delete(MFARecoveryCode).where(MFARecoveryCode.user_id == p.user_id))
    plain_codes, hashed_codes = generate_recovery_codes(8)
    for h in hashed_codes:
        db.add(MFARecoveryCode(user_id=p.user_id, code_hash=h))
    return {"recovery_codes": plain_codes}


# ---------------------------------------------------------------------------
# 4. Organization Management
# ---------------------------------------------------------------------------

@router.get("/organization")
async def get_organization(p: Annotated[AuthenticatedPrincipal, Depends(require_permission("organization:read"))], db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    return {
        "id": org.id,
        "name": org.name,
        "slug": org.slug,
        "status": org.status,
        "primary_country": org.primary_country,
        "default_currency": org.default_currency,
    }


@router.patch("/organization")
async def update_organization(data: OrganizationUpdateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    if data.name is not None:
        org.name = data.name
    if data.primary_country is not None:
        org.primary_country = data.primary_country
    if data.default_currency is not None:
        org.default_currency = data.default_currency
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="organization.updated", target_resource=f"organization:{org.id}", result="success")
    return {"id": org.id, "name": org.name, "primary_country": org.primary_country, "default_currency": org.default_currency}


@router.get("/organization/onboarding")
async def get_onboarding(p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    return {
        "organization_id": org.id,
        "organization_name": org.name,
        "industry": org.industry,
        "organization_size": org.organization_size,
        "primary_country": org.primary_country,
        "default_currency": org.default_currency,
        "timezone": org.timezone,
        "website": org.website,
        "onboarding_completed": org.onboarding_completed,
        "onboarding_data": org.onboarding_data,
    }


@router.put("/organization/onboarding")
async def update_onboarding(data: OnboardingUpdateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    if data.organization_name is not None:
        org.name = data.organization_name.strip()
    if data.industry is not None:
        org.industry = data.industry.strip()
    if data.organization_size is not None:
        org.organization_size = data.organization_size.strip()
    if data.timezone is not None:
        org.timezone = data.timezone.strip()
    if data.website is not None:
        org.website = data.website.strip()
    merged = dict(org.onboarding_data or {})
    merged.update(data.onboarding_data)
    org.onboarding_data = merged
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="organization.onboarding.updated", target_resource=f"organization:{org.id}", result="success")
    return {"onboarding_completed": org.onboarding_completed, "onboarding_data": org.onboarding_data}


@router.post("/organization/onboarding/complete")
async def complete_onboarding(p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    org.onboarding_completed = True
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="organization.onboarding.completed", target_resource=f"organization:{org.id}", result="success")
    return {"onboarding_completed": True}


@router.get("/organization/security-policies")
async def get_org_security_policies(p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    pol = (await db.execute(select(OrganizationSecurityPolicy).where(OrganizationSecurityPolicy.tenant_id == p.tenant_id))).scalar_one()
    return {
        "min_password_length": pol.min_password_length,
        "require_mfa_for_all": pol.require_mfa_for_all,
        "max_concurrent_sessions": pol.max_concurrent_sessions,
        "session_idle_timeout_minutes": pol.session_idle_timeout_minutes,
        "session_absolute_timeout_minutes": pol.session_absolute_timeout_minutes,
        "invitation_expiry_hours": pol.invitation_expiry_hours,
        "max_failed_login_attempts": pol.max_failed_login_attempts,
        "lockout_duration_minutes": pol.lockout_duration_minutes,
        "ip_allowlist": pol.ip_allowlist,
        "audit_retention_days": pol.audit_retention_days,
        "api_key_max_expiry_days": pol.api_key_max_expiry_days,
    }


@router.patch("/organization/security-policies")
async def update_org_security_policies(data: SecurityPolicyUpdateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    pol = (await db.execute(select(OrganizationSecurityPolicy).where(OrganizationSecurityPolicy.tenant_id == p.tenant_id))).scalar_one()
    for field_name, val in data.model_dump(exclude_none=True).items():
        setattr(pol, field_name, val)
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="organization.security_policy.updated", target_resource=f"organization:{p.tenant_id}", result="success")
    return {"updated": True}


@router.post("/organization/transfer-ownership")
async def transfer_ownership(data: TransferOwnershipRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    user = (await db.execute(select(User).where(User.id == p.user_id))).scalar_one()
    ok_pwd, _ = verify_password(data.password, user.password_hash)
    if not ok_pwd:
        raise HTTPException(status_code=401, detail="Reauthentication failed")
    cfg = (await db.execute(select(MFAConfiguration).where(MFAConfiguration.user_id == p.user_id, MFAConfiguration.is_enabled.is_(True)))).scalar_one_or_none()
    if not cfg:
        raise HTTPException(status_code=403, detail="MFA must be enabled to transfer ownership")
    ok_totp, _ = verify_totp_code(cfg.encrypted_secret, data.totp_code, cfg.last_used_totp_step)
    if not ok_totp:
        raise HTTPException(status_code=401, detail="Invalid MFA code")

    target_mem = (
        await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.tenant_id == p.tenant_id,
                OrganizationMembership.user_id == data.new_owner_user_id,
                OrganizationMembership.status == "active",
            )
        )
    ).scalar_one_or_none()
    if not target_mem:
        raise HTTPException(status_code=404, detail="Target user not found in organization")

    cur_mem = (
        await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.tenant_id == p.tenant_id,
                OrganizationMembership.user_id == p.user_id,
            )
        )
    ).scalar_one()

    cur_mem.is_owner = False
    target_mem.is_owner = True
    owner_role = (await db.execute(select(Role).where(Role.tenant_id == p.tenant_id, Role.code == "ORG_OWNER"))).scalar_one()
    existing_ur = (await db.execute(select(UserRole).where(UserRole.tenant_id == p.tenant_id, UserRole.user_id == data.new_owner_user_id, UserRole.role_id == owner_role.id))).scalar_one_or_none()
    if not existing_ur:
        db.add(UserRole(tenant_id=p.tenant_id, user_id=data.new_owner_user_id, role_id=owner_role.id, assigned_by=p.user_id))

    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="organization.ownership_transferred", target_resource=f"user:{data.new_owner_user_id}", result="success")
    return {"transferred_to": data.new_owner_user_id}


# ---------------------------------------------------------------------------
# 5. User Management (Owner-only CRUD)
# ---------------------------------------------------------------------------

@router.post("/users", status_code=201)
async def create_user(data: UserCreateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    try:
        validate_password_policy(data.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    norm_email = data.email.strip().lower()
    if (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none():
        raise HTTPException(status_code=409, detail="User with this email already exists")

    roles = (await db.execute(select(Role).where(Role.tenant_id == p.tenant_id, Role.code.in_(data.role_codes)))).scalars().all()
    if len(roles) != len(set(data.role_codes)):
        raise HTTPException(status_code=400, detail="One or more role codes are invalid")
    if any(r.code == "ORG_OWNER" or r.is_ai_agent for r in roles):
        raise HTTPException(status_code=403, detail="Cannot assign ORG_OWNER or AI Agent roles via user creation")

    resolved_full = data.full_name.strip() or f"{data.first_name.strip()} {data.last_name.strip()}".strip()
    if not resolved_full:
        raise HTTPException(status_code=422, detail="Full name or first and last name is required")

    user = User(
        email=norm_email,
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        full_name=resolved_full,
        password_hash=hash_password(data.password),
        email_verified=True,
        status="active",
    )
    db.add(user)
    await db.flush()
    db.add(
        OrganizationMembership(
            tenant_id=p.tenant_id,
            user_id=user.id,
            status="active",
            is_owner=False,
            department=data.department.strip(),
            reporting_manager_id=data.reporting_manager_id,
        )
    )
    for r in roles:
        db.add(UserRole(tenant_id=p.tenant_id, user_id=user.id, role_id=r.id, assigned_by=p.user_id))
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="users.created", target_resource=f"user:{user.id}", result="success")
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "roles": [r.code for r in roles]}


@router.get("/users")
async def list_users(p: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:read"))], db: DB):
    stmt = (
        select(User, OrganizationMembership)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .where(OrganizationMembership.tenant_id == p.tenant_id, User.deleted_at.is_(None))
    )
    rows = (await db.execute(stmt)).all()
    return [
        {"id": u.id, "email": u.email, "full_name": u.full_name, "status": u.status, "is_owner": m.is_owner}
        for u, m in rows
    ]


@router.get("/users/{user_id}")
async def get_user(user_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:read"))], db: DB):
    stmt = (
        select(User, OrganizationMembership)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .where(OrganizationMembership.tenant_id == p.tenant_id, User.id == user_id, User.deleted_at.is_(None))
    )
    row = (await db.execute(stmt)).first()
    if not row:
        raise HTTPException(status_code=404, detail="User not found")
    u, m = row
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "status": u.status, "is_owner": m.is_owner}


@router.patch("/users/{user_id}")
async def update_user(user_id: str, data: UserUpdateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    mem = (await db.execute(select(OrganizationMembership).where(OrganizationMembership.tenant_id == p.tenant_id, OrganizationMembership.user_id == user_id))).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found")
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    if data.full_name is not None:
        user.full_name = data.full_name.strip()
    return {"id": user.id, "full_name": user.full_name}


@router.delete("/users/{user_id}")
async def deactivate_user(user_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    mem = (await db.execute(select(OrganizationMembership).where(OrganizationMembership.tenant_id == p.tenant_id, OrganizationMembership.user_id == user_id))).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found")
    if mem.is_owner:
        owner_count = len((await db.execute(select(OrganizationMembership).where(OrganizationMembership.tenant_id == p.tenant_id, OrganizationMembership.is_owner.is_(True), OrganizationMembership.status == "active"))).scalars().all())
        if owner_count <= 1:
            raise HTTPException(status_code=400, detail="Cannot deactivate the last active Organization Owner")
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    user.status = "deactivated"
    mem.status = "deactivated"
    await revoke_all_user_sessions(db, tenant_id=p.tenant_id, user_id=user_id, reason="user_deactivated")
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="users.deactivated", target_resource=f"user:{user_id}", result="success")
    return {"status": "deactivated"}


@router.post("/users/{user_id}/activate")
async def activate_user(user_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    mem = (await db.execute(select(OrganizationMembership).where(OrganizationMembership.tenant_id == p.tenant_id, OrganizationMembership.user_id == user_id))).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found")
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    user.status = "active"
    user.is_locked = False
    user.failed_login_attempts = 0
    user.locked_until = None
    mem.status = "active"
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="users.activated", target_resource=f"user:{user_id}", result="success")
    return {"status": "active"}


@router.post("/users/{user_id}/suspend")
async def suspend_user(user_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    mem = (await db.execute(select(OrganizationMembership).where(OrganizationMembership.tenant_id == p.tenant_id, OrganizationMembership.user_id == user_id))).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found")
    if mem.is_owner:
        raise HTTPException(status_code=400, detail="Cannot suspend Organization Owner")
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    user.status = "suspended"
    mem.status = "suspended"
    await revoke_all_user_sessions(db, tenant_id=p.tenant_id, user_id=user_id, reason="user_suspended")
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="users.suspended", target_resource=f"user:{user_id}", result="success")
    return {"status": "suspended"}


@router.post("/users/{user_id}/require-password-reset")
async def require_user_password_reset(user_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    mem = (await db.execute(select(OrganizationMembership).where(OrganizationMembership.tenant_id == p.tenant_id, OrganizationMembership.user_id == user_id))).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found")
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    user.auth_version += 1
    await revoke_all_user_sessions(db, tenant_id=p.tenant_id, user_id=user_id, reason="admin_require_password_reset")
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="users.require_password_reset", target_resource=f"user:{user_id}", result="success")
    return {"message": "User sessions revoked; password reset required"}


@router.post("/users/{user_id}/revoke-sessions")
async def admin_revoke_sessions(user_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("sessions:revoke"))], db: DB):
    mem = (await db.execute(select(OrganizationMembership).where(OrganizationMembership.tenant_id == p.tenant_id, OrganizationMembership.user_id == user_id))).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found")
    await revoke_all_user_sessions(db, tenant_id=p.tenant_id, user_id=user_id, reason="admin_revoked")
    return {"message": "All user sessions revoked"}


# ---------------------------------------------------------------------------
# 6. Invitations
# ---------------------------------------------------------------------------

@router.post("/invitations", status_code=201)
async def create_invitation(data: InvitationCreateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:invite"))], db: DB):
    s = get_iam_settings()
    norm_email = data.email.strip().lower()
    role = (await db.execute(select(Role).where(Role.tenant_id == p.tenant_id, Role.code == data.role_code))).scalar_one_or_none()
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    if role.code == "ORG_OWNER" or role.is_ai_agent:
        raise HTTPException(status_code=403, detail="Cannot invite ORG_OWNER or AI Agent roles")

    existing_inv = (
        await db.execute(
            select(UserInvitation).where(
                UserInvitation.tenant_id == p.tenant_id,
                UserInvitation.email == norm_email,
                UserInvitation.status == "pending",
            )
        )
    ).scalar_one_or_none()
    if existing_inv:
        raise HTTPException(status_code=409, detail="A pending invitation already exists for this email")

    ttl_seconds = (data.expires_in_hours * 3600) if data.expires_in_hours else s.invitation_ttl_seconds
    raw_token = generate_opaque_token(32)
    inv = UserInvitation(
        tenant_id=p.tenant_id,
        email=norm_email,
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        department=data.department.strip(),
        reporting_manager_id=data.reporting_manager_id,
        role_id=role.id,
        access_scopes=data.access_scopes,
        token_hash=hmac_digest(raw_token),
        invited_by=p.user_id,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds),
    )
    db.add(inv)
    await db.flush()
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="invitations.created", target_resource=f"invitation:{inv.id}", result="success")
    send_email(
        to=inv.email,
        subject="OFC360 Phase 2 — Organization Invitation",
        body=f"You have been invited to OFC360 Phase 2. Accept your invitation using token: {raw_token}",
    )
    return {"id": inv.id, "email": inv.email, "role_code": role.code, "status": inv.status}


@router.get("/invitations")
async def list_invitations(p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    rows = (await db.execute(select(UserInvitation).where(UserInvitation.tenant_id == p.tenant_id))).scalars().all()
    return [{"id": i.id, "email": i.email, "status": i.status, "expires_at": i.expires_at} for i in rows]


@router.post("/invitations/{invitation_id}/resend")
async def resend_invitation(invitation_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    inv = (await db.execute(select(UserInvitation).where(UserInvitation.id == invitation_id, UserInvitation.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not inv or inv.status != "pending":
        raise HTTPException(status_code=404, detail="Pending invitation not found")
    raw_token = generate_opaque_token(32)
    inv.token_hash = hmac_digest(raw_token)
    send_email(to=inv.email, subject="OFC360 Phase 2 — Invitation Reminder", body=f"Invitation token: {raw_token}")
    return {"message": "Invitation resent"}


@router.delete("/invitations/{invitation_id}")
async def revoke_invitation(invitation_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    inv = (await db.execute(select(UserInvitation).where(UserInvitation.id == invitation_id, UserInvitation.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found")
    inv.status = "revoked"
    return {"status": "revoked"}


@router.post("/invitations/accept", status_code=201)
async def accept_invitation(data: InvitationAcceptRequest, db: DB):
    try:
        validate_password_policy(data.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    now = datetime.now(timezone.utc)
    inv = (
        await db.execute(
            select(UserInvitation).where(
                UserInvitation.token_hash == hmac_digest(data.token.strip()),
                UserInvitation.status == "pending",
            )
        )
    ).scalar_one_or_none()
    if not inv or inv.expires_at.replace(tzinfo=timezone.utc) <= now:
        raise HTTPException(status_code=400, detail="Invalid or expired invitation token")

    # Atomic single-use claim to prevent concurrent acceptance race conditions
    claim = await db.execute(
        update(UserInvitation)
        .where(UserInvitation.id == inv.id, UserInvitation.status == "pending")
        .values(status="accepted", accepted_at=now)
    )
    if claim.rowcount == 0:
        raise HTTPException(status_code=409, detail="Invitation already accepted or revoked")

    resolved_full = data.full_name.strip() or f"{data.first_name.strip()} {data.last_name.strip()}".strip()
    if not resolved_full:
        resolved_full = f"{inv.first_name} {inv.last_name}".strip() or inv.email

    user = (await db.execute(select(User).where(User.email == inv.email))).scalar_one_or_none()
    if not user:
        user = User(
            email=inv.email,
            first_name=data.first_name.strip() or inv.first_name,
            last_name=data.last_name.strip() or inv.last_name,
            full_name=resolved_full,
            password_hash=hash_password(data.password),
            email_verified=True,
            status="active",
        )
        db.add(user)
        await db.flush()

    existing_mem = (
        await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.tenant_id == inv.tenant_id,
                OrganizationMembership.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not existing_mem:
        db.add(
            OrganizationMembership(
                tenant_id=inv.tenant_id,
                user_id=user.id,
                status="active",
                is_owner=False,
                department=inv.department,
                reporting_manager_id=inv.reporting_manager_id,
            )
        )
    db.add(UserRole(tenant_id=inv.tenant_id, user_id=user.id, role_id=inv.role_id, assigned_by=inv.invited_by))
    for sc in inv.access_scopes or []:
        if sc.get("scope_type") in SUPPORTED_SCOPE_TYPES and sc.get("scope_value"):
            db.add(UserAccessScope(tenant_id=inv.tenant_id, user_id=user.id, scope_type=sc["scope_type"], scope_value=sc["scope_value"]))
    await record_audit(db, tenant_id=inv.tenant_id, actor_id=user.id, action="invitations.accepted", target_resource=f"invitation:{inv.id}", result="success")
    return {"user_id": user.id, "tenant_id": inv.tenant_id, "message": "Invitation accepted"}


# ---------------------------------------------------------------------------
# 7. Role & Permission Management
# ---------------------------------------------------------------------------

@router.post("/roles", status_code=201)
async def create_custom_role(data: RoleCreateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    if any(c in PROTECTED_PERMISSION_CODES for c in data.permission_codes):
        raise HTTPException(status_code=403, detail="Custom roles cannot obtain protected platform permissions")
    if (await db.execute(select(Role).where(Role.tenant_id == p.tenant_id, Role.code == data.code))).scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Role code already exists")
    role = Role(tenant_id=p.tenant_id, code=data.code, name=data.name, description=data.description, category="custom", is_system=False)
    db.add(role)
    await db.flush()
    if data.permission_codes:
        perms = (await db.execute(select(Permission).where(Permission.code.in_(data.permission_codes)))).scalars().all()
        for perm in perms:
            db.add(RolePermission(tenant_id=p.tenant_id, role_id=role.id, permission_id=perm.id, effect="allow"))
    return {"id": role.id, "code": role.code, "name": role.name}


@router.get("/roles")
async def list_roles(p: Annotated[AuthenticatedPrincipal, Depends(require_permission("roles:read"))], db: DB):
    rows = (await db.execute(select(Role).where(Role.tenant_id == p.tenant_id))).scalars().all()
    return [{"id": r.id, "code": r.code, "name": r.name, "category": r.category, "is_system": r.is_system, "is_ai_agent": r.is_ai_agent} for r in rows]


@router.get("/roles/{role_id}")
async def get_role(role_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("roles:read"))], db: DB):
    r = (await db.execute(select(Role).where(Role.id == role_id, Role.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(status_code=404, detail="Role not found")
    return {"id": r.id, "code": r.code, "name": r.name, "description": r.description, "category": r.category, "is_system": r.is_system}


@router.patch("/roles/{role_id}")
async def update_role(role_id: str, data: RoleUpdateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    r = (await db.execute(select(Role).where(Role.id == role_id, Role.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(status_code=404, detail="Role not found")
    if r.is_protected:
        raise HTTPException(status_code=403, detail="Protected role cannot be modified")
    if data.name is not None:
        r.name = data.name
    if data.description is not None:
        r.description = data.description
    r.version += 1
    return {"id": r.id, "code": r.code, "name": r.name}


@router.delete("/roles/{role_id}")
async def delete_role(role_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    r = (await db.execute(select(Role).where(Role.id == role_id, Role.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(status_code=404, detail="Role not found")
    if r.is_system:
        raise HTTPException(status_code=403, detail="Predefined system roles cannot be permanently deleted")
    await db.delete(r)
    return {"deleted": True}


@router.get("/roles/{role_id}/permissions")
async def get_role_permissions(role_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("roles:read"))], db: DB):
    stmt = (
        select(Permission.code, RolePermission.effect)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.tenant_id == p.tenant_id, RolePermission.role_id == role_id)
    )
    rows = (await db.execute(stmt)).all()
    return [{"code": c, "effect": e} for c, e in rows]


@router.put("/roles/{role_id}/permissions")
async def update_role_permissions(role_id: str, data: RolePermissionsUpdateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    r = (await db.execute(select(Role).where(Role.id == role_id, Role.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(status_code=404, detail="Role not found")
    if not r.is_system and any(c in PROTECTED_PERMISSION_CODES for c in data.permission_codes):
        raise HTTPException(status_code=403, detail="Custom roles cannot obtain protected platform permissions")
    await db.execute(delete(RolePermission).where(RolePermission.tenant_id == p.tenant_id, RolePermission.role_id == role_id))
    perms = (await db.execute(select(Permission).where(Permission.code.in_(data.permission_codes)))).scalars().all()
    for perm in perms:
        db.add(RolePermission(tenant_id=p.tenant_id, role_id=role_id, permission_id=perm.id, effect="allow"))
    r.version += 1
    return {"updated": True}


@router.get("/permissions")
async def list_permissions(p: Annotated[AuthenticatedPrincipal, Depends(require_permission("roles:read"))], db: DB):
    rows = (await db.execute(select(Permission))).scalars().all()
    return [{"id": x.id, "code": x.code, "module": x.module, "is_protected": x.is_protected} for x in rows]


@router.get("/users/{user_id}/roles")
async def get_user_roles(user_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:read"))], db: DB):
    stmt = select(Role).join(UserRole, UserRole.role_id == Role.id).where(UserRole.tenant_id == p.tenant_id, UserRole.user_id == user_id)
    rows = (await db.execute(stmt)).scalars().all()
    return [{"id": r.id, "code": r.code, "name": r.name} for r in rows]


@router.post("/users/{user_id}/roles", status_code=201)
async def assign_user_role(user_id: str, data: AssignRoleRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    r = (await db.execute(select(Role).where(Role.id == data.role_id, Role.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(status_code=404, detail="Role not found")
    if r.code == "ORG_OWNER" or r.is_ai_agent:
        raise HTTPException(status_code=403, detail="Cannot assign ORG_OWNER or AI Agent role directly")
    mem = (await db.execute(select(OrganizationMembership).where(OrganizationMembership.tenant_id == p.tenant_id, OrganizationMembership.user_id == user_id))).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found")
    existing = (await db.execute(select(UserRole).where(UserRole.tenant_id == p.tenant_id, UserRole.user_id == user_id, UserRole.role_id == r.id))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Role already assigned to user")
    db.add(UserRole(tenant_id=p.tenant_id, user_id=user_id, role_id=r.id, assigned_by=p.user_id, expires_at=data.expires_at))
    mem.auth_version += 1
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="users.role_assigned", target_resource=f"user:{user_id}", result="success", changes={"role_code": r.code})
    return {"assigned": True}


@router.delete("/users/{user_id}/roles/{role_id}")
async def remove_user_role(user_id: str, role_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    mem = (await db.execute(select(OrganizationMembership).where(OrganizationMembership.tenant_id == p.tenant_id, OrganizationMembership.user_id == user_id))).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found")
    r = (await db.execute(select(Role).where(Role.id == role_id, Role.tenant_id == p.tenant_id))).scalar_one_or_none()
    if r and r.code == "ORG_OWNER":
        owner_count = len((await db.execute(select(OrganizationMembership).where(OrganizationMembership.tenant_id == p.tenant_id, OrganizationMembership.is_owner.is_(True), OrganizationMembership.status == "active"))).scalars().all())
        if owner_count <= 1:
            raise HTTPException(status_code=400, detail="Cannot remove ORG_OWNER role from the last active Organization Owner")
    await db.execute(delete(UserRole).where(UserRole.tenant_id == p.tenant_id, UserRole.user_id == user_id, UserRole.role_id == role_id))
    mem.auth_version += 1
    await record_audit(db, tenant_id=p.tenant_id, actor_id=p.user_id, action="users.role_removed", target_resource=f"user:{user_id}", result="success", changes={"role_id": role_id})
    return {"removed": True}


@router.get("/users/{user_id}/permissions")
async def get_user_permissions_api(user_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:read"))], db: DB):
    roles, perms = await resolve_user_permissions(db, tenant_id=p.tenant_id, user_id=user_id)
    return {"roles": sorted(roles), "permissions": sorted(perms)}


@router.get("/users/{user_id}/access-scopes")
async def get_user_access_scopes(user_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:read"))], db: DB):
    rows = (await db.execute(select(UserAccessScope).where(UserAccessScope.tenant_id == p.tenant_id, UserAccessScope.user_id == user_id))).scalars().all()
    return [{"scope_type": s.scope_type, "scope_value": s.scope_value} for s in rows]


@router.put("/users/{user_id}/access-scopes")
async def update_user_access_scopes(user_id: str, data: AccessScopesUpdateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    for item in data.scopes:
        if item.scope_type not in SUPPORTED_SCOPE_TYPES:
            raise HTTPException(status_code=422, detail=f"Unsupported scope_type: {item.scope_type}")
    await db.execute(delete(UserAccessScope).where(UserAccessScope.tenant_id == p.tenant_id, UserAccessScope.user_id == user_id))
    for item in data.scopes:
        db.add(UserAccessScope(tenant_id=p.tenant_id, user_id=user_id, scope_type=item.scope_type, scope_value=item.scope_value))
    return {"updated": True}


# ---------------------------------------------------------------------------
# 8. Service Accounts & AI Agents
# ---------------------------------------------------------------------------

@router.post("/service-accounts", status_code=201)
async def create_service_account(data: ServiceAccountCreateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    role = (await db.execute(select(Role).where(Role.tenant_id == p.tenant_id, Role.code == data.role_code))).scalar_one_or_none()
    if not role or not role.is_ai_agent:
        raise HTTPException(status_code=400, detail="Service account must use a valid AI Agent role template")
    sa = ServiceAccount(
        tenant_id=p.tenant_id,
        name=data.name,
        role_id=role.id,
        requires_human_approval=data.requires_human_approval,
        allowed_scopes=data.allowed_scopes,
        created_by=p.user_id,
    )
    db.add(sa)
    await db.flush()
    client_id = f"sa_{generate_opaque_token(12)}"
    client_secret = generate_opaque_token(32)
    db.add(
        ServiceCredential(
            tenant_id=p.tenant_id,
            service_account_id=sa.id,
            client_id=client_id,
            secret_hash=hmac_digest(client_secret),
            expires_at=datetime.now(timezone.utc) + timedelta(days=data.expiry_days),
        )
    )
    return {"id": sa.id, "name": sa.name, "client_id": client_id, "client_secret": client_secret}


@router.get("/service-accounts")
async def list_service_accounts(p: Annotated[AuthenticatedPrincipal, Depends(require_permission("agents:manage"))], db: DB):
    rows = (await db.execute(select(ServiceAccount).where(ServiceAccount.tenant_id == p.tenant_id))).scalars().all()
    return [{"id": s.id, "name": s.name, "status": s.status, "requires_human_approval": s.requires_human_approval} for s in rows]


@router.get("/service-accounts/{sa_id}")
async def get_service_account(sa_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("agents:manage"))], db: DB):
    sa = (await db.execute(select(ServiceAccount).where(ServiceAccount.id == sa_id, ServiceAccount.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not sa:
        raise HTTPException(status_code=404, detail="Service account not found")
    return {"id": sa.id, "name": sa.name, "status": sa.status, "allowed_scopes": sa.allowed_scopes}


@router.patch("/service-accounts/{sa_id}")
async def update_service_account(sa_id: str, data: ServiceAccountUpdateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    sa = (await db.execute(select(ServiceAccount).where(ServiceAccount.id == sa_id, ServiceAccount.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not sa:
        raise HTTPException(status_code=404, detail="Service account not found")
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(sa, k, v)
    return {"id": sa.id, "status": sa.status}


@router.delete("/service-accounts/{sa_id}")
async def delete_service_account(sa_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    sa = (await db.execute(select(ServiceAccount).where(ServiceAccount.id == sa_id, ServiceAccount.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not sa:
        raise HTTPException(status_code=404, detail="Service account not found")
    sa.status = "revoked"
    return {"status": "revoked"}


@router.post("/service-accounts/{sa_id}/rotate-credentials")
async def rotate_service_credentials(sa_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_owner())], db: DB):
    sa = (await db.execute(select(ServiceAccount).where(ServiceAccount.id == sa_id, ServiceAccount.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not sa:
        raise HTTPException(status_code=404, detail="Service account not found")
    now = datetime.now(timezone.utc)
    await db.execute(update(ServiceCredential).where(ServiceCredential.service_account_id == sa_id, ServiceCredential.revoked_at.is_(None)).values(revoked_at=now))
    client_id = f"sa_{generate_opaque_token(12)}"
    client_secret = generate_opaque_token(32)
    db.add(ServiceCredential(tenant_id=p.tenant_id, service_account_id=sa.id, client_id=client_id, secret_hash=hmac_digest(client_secret), expires_at=now + timedelta(days=90)))
    return {"client_id": client_id, "client_secret": client_secret}


@router.post("/service-accounts/token")
async def issue_service_account_token(data: ServiceAccountTokenRequest, db: DB):
    now = datetime.now(timezone.utc)
    cred = (await db.execute(select(ServiceCredential).where(ServiceCredential.client_id == data.client_id, ServiceCredential.revoked_at.is_(None)))).scalar_one_or_none()
    if not cred or cred.expires_at.replace(tzinfo=timezone.utc) <= now or cred.secret_hash != hmac_digest(data.client_secret):
        raise HTTPException(status_code=401, detail="Invalid service credentials")
    sa = (await db.execute(select(ServiceAccount).where(ServiceAccount.id == cred.service_account_id))).scalar_one()
    if sa.status != "active":
        raise HTTPException(status_code=403, detail="Service account inactive")
    role = (await db.execute(select(Role).where(Role.id == sa.role_id))).scalar_one()
    cred.last_used_at = now
    token = create_access_token(
        subject=sa.id,
        tenant_id=sa.tenant_id,
        session_id="service_account",
        auth_version=1,
        ttl_seconds=600,
        extra_claims={"principal_type": "service_account", "role_code": role.code, "scopes": sa.allowed_scopes},
    )
    return {"access_token": token, "token_type": "Bearer", "expires_in": 600}


# ---------------------------------------------------------------------------
# 9. API Keys
# ---------------------------------------------------------------------------

@router.post("/api-keys", status_code=201)
async def create_api_key(data: APIKeyCreateRequest, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("api_keys:manage"))], db: DB):
    raw_key = f"ofc2_{generate_opaque_token(32)}"
    prefix = raw_key[:16]
    ak = APIKey(
        tenant_id=p.tenant_id,
        name=data.name,
        key_prefix=prefix,
        key_hash=hmac_digest(raw_key),
        scopes=data.scopes,
        ip_allowlist=data.ip_allowlist,
        created_by=p.user_id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=data.expiry_days),
    )
    db.add(ak)
    await db.flush()
    return {"id": ak.id, "name": ak.name, "key_prefix": prefix, "api_key": raw_key, "expires_at": ak.expires_at}


@router.get("/api-keys")
async def list_api_keys(p: Annotated[AuthenticatedPrincipal, Depends(require_permission("api_keys:manage"))], db: DB):
    rows = (await db.execute(select(APIKey).where(APIKey.tenant_id == p.tenant_id))).scalars().all()
    return [{"id": k.id, "name": k.name, "key_prefix": k.key_prefix, "expires_at": k.expires_at, "revoked_at": k.revoked_at} for k in rows]


@router.post("/api-keys/{key_id}/rotate")
async def rotate_api_key(key_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("api_keys:manage"))], db: DB):
    ak = (await db.execute(select(APIKey).where(APIKey.id == key_id, APIKey.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not ak:
        raise HTTPException(status_code=404, detail="API key not found")
    ak.revoked_at = datetime.now(timezone.utc)
    raw_key = f"ofc2_{generate_opaque_token(32)}"
    new_ak = APIKey(
        tenant_id=p.tenant_id,
        name=ak.name,
        key_prefix=raw_key[:16],
        key_hash=hmac_digest(raw_key),
        scopes=ak.scopes,
        ip_allowlist=ak.ip_allowlist,
        created_by=p.user_id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=90),
    )
    db.add(new_ak)
    await db.flush()
    return {"id": new_ak.id, "api_key": raw_key}


@router.delete("/api-keys/{key_id}")
async def revoke_api_key(key_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("api_keys:manage"))], db: DB):
    ak = (await db.execute(select(APIKey).where(APIKey.id == key_id, APIKey.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not ak:
        raise HTTPException(status_code=404, detail="API key not found")
    ak.revoked_at = datetime.now(timezone.utc)
    return {"revoked": True}


# ---------------------------------------------------------------------------
# 10. Audit & Security Monitoring
# ---------------------------------------------------------------------------

@router.get("/audit-logs")
async def list_audit_logs(p: Annotated[AuthenticatedPrincipal, Depends(require_permission("audit:read"))], db: DB):
    rows = (await db.execute(select(AuditLog).where(AuditLog.tenant_id == p.tenant_id).order_by(AuditLog.created_at.desc()).limit(100))).scalars().all()
    return [{"id": a.id, "actor_id": a.actor_id, "action": a.action, "target_resource": a.target_resource, "result": a.result, "created_at": a.created_at} for a in rows]


@router.get("/audit-logs/{log_id}")
async def get_audit_log(log_id: str, p: Annotated[AuthenticatedPrincipal, Depends(require_permission("audit:read"))], db: DB):
    a = (await db.execute(select(AuditLog).where(AuditLog.id == log_id, AuditLog.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=404, detail="Audit log not found")
    return {"id": a.id, "actor_id": a.actor_id, "action": a.action, "target_resource": a.target_resource, "result": a.result, "changes": a.changes, "created_at": a.created_at}


@router.get("/security/events")
async def list_security_events(p: Annotated[AuthenticatedPrincipal, Depends(require_permission("audit:read"))], db: DB):
    rows = (await db.execute(select(SecurityEvent).where(SecurityEvent.tenant_id == p.tenant_id).order_by(SecurityEvent.created_at.desc()).limit(100))).scalars().all()
    return [{"id": e.id, "event_type": e.event_type, "severity": e.severity, "details": e.details, "created_at": e.created_at} for e in rows]


@router.get("/security/login-history")
async def list_login_history(p: Annotated[AuthenticatedPrincipal, Depends(require_permission("audit:read"))], db: DB):
    rows = (await db.execute(select(LoginAttempt).where(LoginAttempt.tenant_id == p.tenant_id).order_by(LoginAttempt.created_at.desc()).limit(100))).scalars().all()
    return [{"id": l.id, "email": l.email, "success": l.success, "failure_reason": l.failure_reason, "ip_address": l.ip_address, "created_at": l.created_at} for l in rows]
