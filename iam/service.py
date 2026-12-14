from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from iam.audit import record_audit, record_security_event
from iam.catalog import (
    DEFAULT_ROLE_PERMISSIONS,
    MFA_REQUIRED_ROLES,
    PERMISSIONS_CATALOG,
    PREDEFINED_ROLES,
)
from iam.config import get_iam_settings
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
    EmailVerification,
    LoginAttempt,
    MFAConfiguration,
    MFARecoveryCode,
    Organization,
    OrganizationMembership,
    OrganizationSecurityPolicy,
    PasswordResetChallenge,
    Permission,
    RefreshToken,
    RefreshTokenFamily,
    Role,
    RolePermission,
    User,
    UserRole,
    UserSession,
)
from iam.passwords import hash_password, validate_password_policy, verify_password
from iam.rbac import resolve_user_permissions
from iam.tokens import (
    create_access_token,
    generate_opaque_token,
    generate_otp,
    hmac_digest,
)


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "org"
    return f"{base}-{generate_opaque_token(4).lower()}"


async def ensure_permissions_catalog(db: AsyncSession) -> dict[str, Permission]:
    existing = (await db.execute(select(Permission))).scalars().all()
    by_code = {p.code: p for p in existing}
    for code, module, desc, is_prot in PERMISSIONS_CATALOG:
        if code not in by_code:
            p = Permission(code=code, module=module, description=desc, is_protected=is_prot)
            db.add(p)
            by_code[code] = p
    await db.flush()
    return by_code


async def initialize_organization_roles(db: AsyncSession, tenant_id: str) -> dict[str, Role]:
    perms_by_code = await ensure_permissions_catalog(db)
    existing_roles = (
        await db.execute(select(Role).where(Role.tenant_id == tenant_id))
    ).scalars().all()
    roles_by_code = {r.code: r for r in existing_roles}

    for r_def in PREDEFINED_ROLES:
        code = r_def["code"]
        if code not in roles_by_code:
            role = Role(
                tenant_id=tenant_id,
                code=code,
                name=r_def["name"],
                category=r_def["category"],
                is_system=True,
                is_protected=r_def["is_protected"],
                is_ai_agent=r_def["is_ai_agent"],
            )
            db.add(role)
            await db.flush()
            roles_by_code[code] = role

            for p_code in DEFAULT_ROLE_PERMISSIONS.get(code, ()):
                perm = perms_by_code.get(p_code)
                if perm:
                    db.add(
                        RolePermission(
                            tenant_id=tenant_id,
                            role_id=role.id,
                            permission_id=perm.id,
                            effect="allow",
                        )
                    )
    await db.flush()
    return roles_by_code


async def register_owner(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    first_name: str = "",
    last_name: str = "",
    full_name: str = "",
    phone: str = "",
    organization_name: str,
    industry: str = "",
    organization_size: str = "",
    primary_country: str = "US",
    default_currency: str = "USD",
    timezone_str: str = "UTC",
    website: str = "",
    accepted_terms: bool = True,
    accepted_privacy: bool = True,
    ip_address: str,
    user_agent: str,
) -> dict:
    s = get_iam_settings()
    if not accepted_terms or not accepted_privacy:
        raise HTTPException(status_code=422, detail="Terms of Service and Privacy Policy must be accepted")

    norm_email = email.strip().lower()
    resolved_full = full_name.strip() or f"{first_name.strip()} {last_name.strip()}".strip()
    if not resolved_full:
        raise HTTPException(status_code=422, detail="Full name or first and last name is required")

    try:
        validate_password_policy(password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    existing_user = (
        await db.execute(select(User).where(User.email == norm_email))
    ).scalar_one_or_none()
    if existing_user:
        # Generic response to prevent account enumeration
        return {"message": "If eligible, a verification OTP has been sent to the email address."}

    otp = generate_otp(6)
    pwd_hash = hash_password(password)
    payload = {
        "email": norm_email,
        "password_hash": pwd_hash,
        "first_name": first_name.strip(),
        "last_name": last_name.strip(),
        "full_name": resolved_full,
        "phone": phone.strip(),
        "organization_name": organization_name.strip(),
        "industry": industry.strip(),
        "organization_size": organization_size.strip(),
        "primary_country": primary_country,
        "default_currency": default_currency,
        "timezone": timezone_str.strip() or "UTC",
        "website": website.strip(),
    }
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=s.otp_ttl_seconds)

    # Idempotent: update existing unverified pending registration rather than creating duplicates
    existing_ev = (
        await db.execute(
            select(EmailVerification)
            .where(EmailVerification.email == norm_email, EmailVerification.verified_at.is_(None))
            .order_by(EmailVerification.created_at.desc())
        )
    ).scalars().first()
    if existing_ev:
        existing_ev.otp_hash = hmac_digest(otp)
        existing_ev.pending_payload = payload
        existing_ev.attempts = 0
        existing_ev.expires_at = expires_at
    else:
        db.add(
            EmailVerification(
                email=norm_email,
                otp_hash=hmac_digest(otp),
                pending_payload=payload,
                expires_at=expires_at,
            )
        )
    await record_audit(
        db,
        tenant_id=None,
        actor_id=None,
        action="auth.register.initiated",
        target_resource=f"email:{norm_email}",
        result="success",
        ip_address=ip_address,
        user_agent=user_agent,
    )
    subj, text_body, html_body = render_otp_email(
        purpose="registration",
        otp=otp,
        expires_minutes=s.otp_ttl_seconds // 60,
        user_name=resolved_full,
    )
    send_email(to=norm_email, subject=subj, body=text_body, html_body=html_body)
    return {"message": "If eligible, a verification OTP has been sent to the email address."}


async def verify_email_and_provision_org(
    db: AsyncSession,
    *,
    email: str,
    otp: str,
    ip_address: str,
    user_agent: str,
) -> dict:
    norm_email = email.strip().lower()
    now = datetime.now(timezone.utc)
    stmt = (
        select(EmailVerification)
        .where(
            EmailVerification.email == norm_email,
            EmailVerification.verified_at.is_(None),
        )
        .order_by(EmailVerification.created_at.desc())
    )
    ev = (await db.execute(stmt)).scalars().first()
    if not ev:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code")
    if ev.expires_at.replace(tzinfo=timezone.utc) <= now:
        raise HTTPException(status_code=400, detail="Verification code expired")
    if ev.attempts >= 5:
        raise HTTPException(status_code=429, detail="Maximum verification attempts exceeded")

    if hmac_digest(otp.strip()) != ev.otp_hash:
        # An HTTPException rolls back the request transaction. Persist failed attempts.
        await db.execute(
            update(EmailVerification)
            .where(EmailVerification.id == ev.id, EmailVerification.verified_at.is_(None))
            .values(attempts=EmailVerification.attempts + 1)
        )
        await db.commit()
        raise HTTPException(status_code=400, detail="Invalid verification code")

    # Atomic single-use claim to prevent concurrent verification race conditions
    claim = await db.execute(
        update(EmailVerification)
        .where(EmailVerification.id == ev.id, EmailVerification.verified_at.is_(None))
        .values(verified_at=now)
    )
    if claim.rowcount == 0:
        raise HTTPException(status_code=409, detail="Verification token already used")
    payload = ev.pending_payload

    # Idempotency check
    existing_user = (
        await db.execute(select(User).where(User.email == norm_email))
    ).scalar_one_or_none()
    if existing_user:
        raise HTTPException(status_code=409, detail="Account already verified")

    org = Organization(
        name=payload["organization_name"],
        slug=_slugify(payload["organization_name"]),
        primary_country=payload.get("primary_country", "US"),
        default_currency=payload.get("default_currency", "USD"),
        industry=payload.get("industry", ""),
        organization_size=payload.get("organization_size", ""),
        timezone=payload.get("timezone", "UTC"),
        website=payload.get("website", ""),
    )
    db.add(org)
    await db.flush()

    user = User(
        email=norm_email,
        first_name=payload.get("first_name", ""),
        last_name=payload.get("last_name", ""),
        full_name=payload["full_name"],
        phone=payload.get("phone", ""),
        password_hash=payload["password_hash"],
        email_verified=True,
        status="active",
    )
    db.add(user)
    await db.flush()

    db.add(
        OrganizationMembership(
            tenant_id=org.id,
            user_id=user.id,
            status="active",
            is_owner=True,
        )
    )
    db.add(OrganizationSecurityPolicy(tenant_id=org.id))

    roles_by_code = await initialize_organization_roles(db, org.id)
    owner_role = roles_by_code["ORG_OWNER"]
    db.add(
        UserRole(
            tenant_id=org.id,
            user_id=user.id,
            role_id=owner_role.id,
            assigned_by=user.id,
        )
    )

    await record_audit(
        db,
        tenant_id=org.id,
        actor_id=user.id,
        action="organization.provisioned",
        target_resource=f"organization:{org.id}",
        result="success",
        ip_address=ip_address,
        user_agent=user_agent,
        changes={"owner_email": norm_email, "role": "ORG_OWNER"},
    )
    return {
        "organization_id": org.id,
        "user_id": user.id,
        "role": "ORG_OWNER",
        "message": "Organization and Organization Owner account provisioned.",
    }


async def resend_registration_otp(db: AsyncSession, *, email: str) -> dict:
    s = get_iam_settings()
    norm_email = email.strip().lower()
    stmt = (
        select(EmailVerification)
        .where(
            EmailVerification.email == norm_email,
            EmailVerification.verified_at.is_(None),
        )
        .order_by(EmailVerification.created_at.desc())
    )
    ev = (await db.execute(stmt)).scalars().first()
    if ev:
        otp = generate_otp(6)
        ev.otp_hash = hmac_digest(otp)
        ev.attempts = 0
        ev.expires_at = datetime.now(timezone.utc) + timedelta(seconds=s.otp_ttl_seconds)
        subj, text_body, html_body = render_otp_email(
            purpose="registration",
            otp=otp,
            expires_minutes=s.otp_ttl_seconds // 60,
            user_name=ev.pending_payload.get("full_name", "there"),
        )
        send_email(to=norm_email, subject=subj, body=text_body, html_body=html_body)
    return {"message": "If a pending registration exists, a new OTP has been sent."}


async def login_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    tenant_id: str | None,
    totp_code: str | None,
    recovery_code: str | None = None,
    remember_device: bool = False,
    ip_address: str,
    user_agent: str,
) -> tuple[dict, str]:
    """Authenticate user, create session + refresh token family. Returns (response_body, raw_refresh_token)."""
    s = get_iam_settings()
    norm_email = email.strip().lower()
    now = datetime.now(timezone.utc)

    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()
    if not user or user.deleted_at is not None:
        db.add(LoginAttempt(email=norm_email, ip_address=ip_address, user_agent=user_agent[:512], success=False, failure_reason="unknown_user"))
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if user.is_locked and user.locked_until and user.locked_until.replace(tzinfo=timezone.utc) > now:
        db.add(LoginAttempt(email=norm_email, ip_address=ip_address, user_agent=user_agent[:512], success=False, failure_reason="account_locked"))
        raise HTTPException(status_code=423, detail="Account temporarily locked due to failed login attempts")

    if user.status != "active" or not user.email_verified:
        db.add(LoginAttempt(email=norm_email, ip_address=ip_address, user_agent=user_agent[:512], success=False, failure_reason="inactive_or_unverified"))
        raise HTTPException(status_code=401, detail="Invalid email or password")

    valid_pwd, needs_rehash = verify_password(password, user.password_hash)
    if not valid_pwd:
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= s.max_login_attempts:
            user.is_locked = True
            user.locked_until = now + timedelta(seconds=s.lockout_duration_seconds)
            await record_security_event(
                db,
                tenant_id=tenant_id,
                actor_id=user.id,
                event_type="account.locked",
                severity="warning",
                ip_address=ip_address,
                user_agent=user_agent,
            )
        db.add(LoginAttempt(email=norm_email, ip_address=ip_address, user_agent=user_agent[:512], success=False, failure_reason="invalid_password"))
        await db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if needs_rehash:
        user.password_hash = hash_password(password)

    user.failed_login_attempts = 0
    user.is_locked = False
    user.locked_until = None
    user.last_login_at = now

    # Resolve tenant membership(s)
    mem_stmt = select(OrganizationMembership).where(
        OrganizationMembership.user_id == user.id,
        OrganizationMembership.status == "active",
    )
    if tenant_id:
        mem_stmt = mem_stmt.where(OrganizationMembership.tenant_id == tenant_id)
    memberships = (await db.execute(mem_stmt)).scalars().all()
    if not memberships:
        raise HTTPException(status_code=403, detail="No active organization membership found")

    # Check MFA requirement before org selection or session creation
    mfa_cfg = (
        await db.execute(select(MFAConfiguration).where(MFAConfiguration.user_id == user.id))
    ).scalar_one_or_none()
    mfa_verified = False
    if mfa_cfg and mfa_cfg.is_enabled:
        if recovery_code:
            rc_hash = hmac_digest(recovery_code.strip().upper())
            rc = (
                await db.execute(
                    select(MFARecoveryCode).where(
                        MFARecoveryCode.user_id == user.id,
                        MFARecoveryCode.code_hash == rc_hash,
                        MFARecoveryCode.used_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if not rc:
                raise HTTPException(status_code=401, detail="Invalid MFA recovery code")
            rc.used_at = now
            mfa_verified = True
        else:
            if not totp_code:
                raise HTTPException(status_code=403, detail="MFA verification required", headers={"X-MFA-Required": "true"})
            ok, step = verify_totp_code(mfa_cfg.encrypted_secret, totp_code, mfa_cfg.last_used_totp_step)
            if not ok:
                mfa_cfg.failed_attempts += 1
                raise HTTPException(status_code=401, detail="Invalid MFA code")
            mfa_cfg.last_used_totp_step = step
            mfa_cfg.failed_attempts = 0
            mfa_verified = True

    if not tenant_id and len(memberships) > 1:
        org_ids = [m.tenant_id for m in memberships]
        orgs = (
            await db.execute(
                select(Organization).where(Organization.id.in_(org_ids), Organization.status == "active")
            )
        ).scalars().all()
        return {
            "requires_org_selection": True,
            "organizations": [{"id": o.id, "name": o.name, "slug": o.slug} for o in orgs],
        }, ""

    membership = memberships[0]
    org = (await db.execute(select(Organization).where(Organization.id == membership.tenant_id))).scalar_one()
    if org.status != "active" or org.deleted_at is not None:
        raise HTTPException(status_code=403, detail="Organization is inactive")

    role_codes, permissions = await resolve_user_permissions(db, tenant_id=membership.tenant_id, user_id=user.id)

    sess = UserSession(
        tenant_id=membership.tenant_id,
        user_id=user.id,
        user_agent=user_agent[:512],
        ip_address=ip_address,
        mfa_verified=mfa_verified,
        expires_at=now + timedelta(seconds=s.absolute_session_ttl_seconds),
    )
    db.add(sess)
    await db.flush()

    family = RefreshTokenFamily(
        tenant_id=membership.tenant_id,
        user_id=user.id,
        session_id=sess.id,
    )
    db.add(family)
    await db.flush()

    refresh_ttl = s.refresh_token_ttl_seconds if remember_device else min(s.refresh_token_ttl_seconds, 86400)
    raw_refresh = generate_opaque_token(48)
    db.add(
        RefreshToken(
            family_id=family.id,
            tenant_id=membership.tenant_id,
            user_id=user.id,
            token_hash=hmac_digest(raw_refresh),
            expires_at=now + timedelta(seconds=refresh_ttl),
        )
    )

    access_token = create_access_token(
        subject=user.id,
        tenant_id=membership.tenant_id,
        session_id=sess.id,
        auth_version=user.auth_version + membership.auth_version,
    )

    db.add(
        LoginAttempt(
            email=norm_email,
            tenant_id=membership.tenant_id,
            ip_address=ip_address,
            user_agent=user_agent[:512],
            success=True,
        )
    )
    await record_audit(
        db,
        tenant_id=membership.tenant_id,
        actor_id=user.id,
        action="auth.login",
        target_resource=f"session:{sess.id}",
        result="success",
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": s.access_token_ttl_seconds,
        "session_id": sess.id,
        "tenant_id": membership.tenant_id,
        "roles": sorted(role_codes),
        "permissions": sorted(permissions),
        "is_owner": membership.is_owner,
        "onboarding_completed": org.onboarding_completed,
        "mfa_verified": mfa_verified,
        "mfa_required_for_role": bool(role_codes & MFA_REQUIRED_ROLES) and not mfa_verified,
    }, raw_refresh


async def refresh_session_tokens(
    db: AsyncSession,
    *,
    raw_refresh_token: str,
    ip_address: str,
    user_agent: str,
) -> tuple[dict, str]:
    s = get_iam_settings()
    now = datetime.now(timezone.utc)
    token_hash = hmac_digest(raw_refresh_token)
    rt = (
        await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    ).scalar_one_or_none()
    if not rt:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    family = (
        await db.execute(select(RefreshTokenFamily).where(RefreshTokenFamily.id == rt.family_id))
    ).scalar_one()

    # Reuse detection: if already used or revoked, revoke entire family & session
    if rt.used_at is not None or rt.revoked_at is not None or family.is_revoked:
        family.is_revoked = True
        family.revoked_reason = "refresh_token_reuse_detected"
        await db.execute(
            update(UserSession)
            .where(UserSession.id == family.session_id)
            .values(revoked_at=now, revocation_reason="refresh_token_reuse_detected")
        )
        await record_security_event(
            db,
            tenant_id=rt.tenant_id,
            actor_id=rt.user_id,
            event_type="token.reuse_detected",
            severity="critical",
            ip_address=ip_address,
            user_agent=user_agent,
            details={"family_id": family.id, "session_id": family.session_id},
        )
        await db.commit()
        raise HTTPException(status_code=401, detail="Refresh token reuse detected; session revoked")

    if rt.expires_at.replace(tzinfo=timezone.utc) <= now:
        raise HTTPException(status_code=401, detail="Refresh token expired")

    sess = (
        await db.execute(select(UserSession).where(UserSession.id == family.session_id))
    ).scalar_one_or_none()
    if (
        not sess
        or sess.revoked_at is not None
        or sess.expires_at.replace(tzinfo=timezone.utc) <= now
        or (sess.last_activity_at.replace(tzinfo=timezone.utc) + timedelta(seconds=s.idle_session_ttl_seconds)) <= now
    ):
        raise HTTPException(status_code=401, detail="Session expired or revoked")

    # Atomic single-use claim to prevent concurrent refresh race conditions
    claim = await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.id == rt.id,
            RefreshToken.used_at.is_(None),
            RefreshToken.revoked_at.is_(None),
        )
        .values(used_at=now)
    )
    if claim.rowcount == 0:
        family.is_revoked = True
        family.revoked_reason = "concurrent_refresh_reuse"
        await db.execute(
            update(UserSession)
            .where(UserSession.id == family.session_id)
            .values(revoked_at=now, revocation_reason="concurrent_refresh_reuse")
        )
        await db.commit()
        raise HTTPException(status_code=401, detail="Refresh token reuse detected; session revoked")

    user = (await db.execute(select(User).where(User.id == rt.user_id))).scalar_one()
    membership = (
        await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.tenant_id == rt.tenant_id,
                OrganizationMembership.user_id == rt.user_id,
            )
        )
    ).scalar_one()

    sess.last_activity_at = now
    new_raw_refresh = generate_opaque_token(48)
    db.add(
        RefreshToken(
            family_id=family.id,
            tenant_id=rt.tenant_id,
            user_id=rt.user_id,
            token_hash=hmac_digest(new_raw_refresh),
            expires_at=now + timedelta(seconds=s.refresh_token_ttl_seconds),
        )
    )
    access_token = create_access_token(
        subject=user.id,
        tenant_id=rt.tenant_id,
        session_id=sess.id,
        auth_version=user.auth_version + membership.auth_version,
    )
    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": s.access_token_ttl_seconds,
        "session_id": sess.id,
        "tenant_id": rt.tenant_id,
    }, new_raw_refresh


async def revoke_session(
    db: AsyncSession,
    *,
    tenant_id: str,
    session_id: str,
    reason: str,
) -> None:
    now = datetime.now(timezone.utc)
    await db.execute(
        update(UserSession)
        .where(UserSession.id == session_id, UserSession.tenant_id == tenant_id)
        .values(revoked_at=now, revocation_reason=reason)
    )
    await db.execute(
        update(RefreshTokenFamily)
        .where(RefreshTokenFamily.session_id == session_id, RefreshTokenFamily.tenant_id == tenant_id)
        .values(is_revoked=True, revoked_reason=reason)
    )


async def revoke_all_user_sessions(
    db: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    reason: str,
) -> None:
    now = datetime.now(timezone.utc)
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.tenant_id == tenant_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now, revocation_reason=reason)
    )
    await db.execute(
        update(RefreshTokenFamily)
        .where(RefreshTokenFamily.user_id == user_id, RefreshTokenFamily.tenant_id == tenant_id, RefreshTokenFamily.is_revoked.is_(False))
        .values(is_revoked=True, revoked_reason=reason)
    )
