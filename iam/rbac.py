from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from iam.models import Permission, Role, RolePermission, UserRole


async def resolve_user_permissions(
    db: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
) -> tuple[frozenset[str], frozenset[str]]:
    """
    Resolve effective (role_codes, allowed_permissions) for a user in a tenant.
    Enforces deny-by-default and explicit-deny precedence.
    """
    now = datetime.now(timezone.utc)
    stmt = (
        select(Role.id, Role.code)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(
            UserRole.tenant_id == tenant_id,
            UserRole.user_id == user_id,
            Role.tenant_id == tenant_id,
        )
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        return frozenset(), frozenset()

    # Filter out expired temporary role grants
    ur_stmt = select(UserRole.role_id, UserRole.expires_at).where(
        UserRole.tenant_id == tenant_id,
        UserRole.user_id == user_id,
    )
    ur_rows = (await db.execute(ur_stmt)).all()
    active_role_ids = {
        r_id for r_id, exp in ur_rows if exp is None or exp.replace(tzinfo=timezone.utc) > now
    }
    if not active_role_ids:
        return frozenset(), frozenset()

    role_codes = frozenset(code for r_id, code in rows if r_id in active_role_ids)

    rp_stmt = (
        select(Permission.code, RolePermission.effect)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(
            RolePermission.tenant_id == tenant_id,
            RolePermission.role_id.in_(active_role_ids),
        )
    )
    perm_rows = (await db.execute(rp_stmt)).all()
    allowed: set[str] = set()
    denied: set[str] = set()
    for perm_code, effect in perm_rows:
        if effect == "deny":
            denied.add(perm_code)
        elif effect == "allow":
            allowed.add(perm_code)

    return role_codes, frozenset(allowed - denied)
