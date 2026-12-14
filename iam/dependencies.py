from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import jwt

from payroll.db import session as db_session
from iam.config import get_iam_settings
from iam.models import (
    APIKey,
    Organization,
    OrganizationMembership,
    ServiceAccount,
    User,
    UserSession,
)
from iam.rbac import resolve_user_permissions
from iam.tokens import decode_access_token, hmac_digest

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user_id: str
    tenant_id: str
    session_id: str
    email: str
    role_codes: frozenset[str]
    permissions: frozenset[str]
    is_owner: bool
    mfa_verified: bool
    principal_type: str = "human"  # human | service_account | api_key

    def has_permission(self, permission: str) -> bool:
        return permission in self.permissions

    def require_permission(self, permission: str) -> None:
        if not self.has_permission(permission):
            raise HTTPException(status_code=403, detail=f"Missing required permission: {permission}")

    def require_owner(self) -> None:
        if not self.is_owner or "ORG_OWNER" not in self.role_codes:
            raise HTTPException(status_code=403, detail="Organization Owner authority required")


async def get_current_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    # Share the route transaction. A second transaction would block logout on last_activity_at.
    db: AsyncSession = Depends(db_session, scope="function"),
) -> AuthenticatedPrincipal:
    # 1. API Key authentication path (separate from human session auth)
    if x_api_key and not credentials:
        prefix = x_api_key[:16]
        key_hash = hmac_digest(x_api_key)
        stmt = select(APIKey).where(
            APIKey.key_prefix == prefix,
            APIKey.key_hash == key_hash,
            APIKey.revoked_at.is_(None),
        )
        api_key = (await db.execute(stmt)).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if not api_key or api_key.expires_at.replace(tzinfo=timezone.utc) <= now:
            raise HTTPException(status_code=401, detail="Invalid or expired API key")
        client_ip = request.client.host if request.client else ""
        if api_key.ip_allowlist and client_ip not in api_key.ip_allowlist:
            raise HTTPException(status_code=403, detail="IP address not allowed for this API key")
        api_key.last_used_at = now
        return AuthenticatedPrincipal(
            user_id=api_key.id,
            tenant_id=api_key.tenant_id,
            session_id="api_key",
            email="",
            role_codes=frozenset({"API_KEY"}),
            permissions=frozenset(api_key.scopes or []),
            is_owner=False,
            mfa_verified=False,
            principal_type="api_key",
        )

    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        claims = decode_access_token(credentials.credentials, expected_type="access")
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    sub = claims["sub"]
    tenant_id = claims["tenant_id"]
    sid = claims["sid"]
    token_auth_ver = claims.get("auth_version", 1)
    principal_type = claims.get("principal_type", "human")

    org = (
        await db.execute(select(Organization).where(Organization.id == tenant_id))
    ).scalar_one_or_none()
    if not org or org.status != "active" or org.deleted_at is not None:
        raise HTTPException(status_code=401, detail="Organization inactive")

    # Service account token path
    if principal_type == "service_account":
        sa = (
            await db.execute(
                select(ServiceAccount).where(
                    ServiceAccount.id == sub,
                    ServiceAccount.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not sa or sa.status != "active":
            raise HTTPException(status_code=401, detail="Service account inactive")
        role_perms = set(claims.get("scopes", [])) & set(sa.allowed_scopes or [])
        return AuthenticatedPrincipal(
            user_id=sa.id,
            tenant_id=tenant_id,
            session_id=sid,
            email="",
            role_codes=frozenset({claims.get("role_code", "SERVICE_ACCOUNT")}),
            permissions=frozenset(role_perms),
            is_owner=False,
            mfa_verified=False,
            principal_type="service_account",
        )

    # Human user path
    user = (await db.execute(select(User).where(User.id == sub))).scalar_one_or_none()
    if not user or user.status != "active" or user.deleted_at is not None:
        raise HTTPException(status_code=401, detail="User account inactive")

    membership = (
        await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.tenant_id == tenant_id,
                OrganizationMembership.user_id == sub,
                OrganizationMembership.status == "active",
            )
        )
    ).scalar_one_or_none()
    if not membership:
        raise HTTPException(status_code=403, detail="Tenant membership inactive")

    if user.auth_version != token_auth_ver and membership.auth_version != token_auth_ver:
        # Stale authorization version check
        if claims.get("auth_version") != (user.auth_version + membership.auth_version):
            raise HTTPException(status_code=401, detail="Authorization state changed; please refresh token")

    sess = (
        await db.execute(
            select(UserSession).where(
                UserSession.id == sid,
                UserSession.tenant_id == tenant_id,
                UserSession.user_id == sub,
            )
        )
    ).scalar_one_or_none()
    s = get_iam_settings()
    now = datetime.now(timezone.utc)
    if (
        not sess
        or sess.revoked_at is not None
        or sess.expires_at.replace(tzinfo=timezone.utc) <= now
        or (sess.last_activity_at.replace(tzinfo=timezone.utc) + timedelta(seconds=s.idle_session_ttl_seconds)) <= now
    ):
        raise HTTPException(status_code=401, detail="Session expired or revoked")

    sess.last_activity_at = now
    role_codes, permissions = await resolve_user_permissions(db, tenant_id=tenant_id, user_id=sub)

    return AuthenticatedPrincipal(
        user_id=sub,
        tenant_id=tenant_id,
        session_id=sid,
        email=user.email,
        role_codes=role_codes,
        permissions=permissions,
        is_owner=membership.is_owner,
        mfa_verified=sess.mfa_verified,
        principal_type="human",
    )


def require_permission(permission: str):
    async def _dep(p: AuthenticatedPrincipal = Depends(get_current_principal)) -> AuthenticatedPrincipal:
        p.require_permission(permission)
        return p
    return _dep


def require_owner():
    async def _dep(p: AuthenticatedPrincipal = Depends(get_current_principal)) -> AuthenticatedPrincipal:
        p.require_owner()
        return p
    return _dep
