from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from iam.models import AccessPolicy, UserAccessScope

SUPPORTED_SCOPE_TYPES = frozenset({
    "organization",
    "legal_entity",
    "country",
    "tax_jurisdiction",
    "department",
    "branch",
    "work_location",
    "cost_center",
    "employee",
    "resource_owner",
    "reporting_relationship",
    "employment_classification",
})


async def get_user_scopes(
    db: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
) -> dict[str, frozenset[str]]:
    stmt = select(UserAccessScope.scope_type, UserAccessScope.scope_value).where(
        UserAccessScope.tenant_id == tenant_id,
        UserAccessScope.user_id == user_id,
    )
    rows = (await db.execute(stmt)).all()
    grouped: dict[str, set[str]] = {}
    for s_type, s_val in rows:
        grouped.setdefault(s_type, set()).add(s_val)
    return {k: frozenset(v) for k, v in grouped.items()}


async def evaluate_abac(
    db: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    role_codes: frozenset[str],
    resource_type: str,
    action: str,
    resource_attrs: dict[str, str] | None = None,
) -> bool:
    """
    Evaluate ABAC access scopes and explicit deny/allow policies without executing arbitrary code.
    ORG_OWNER has organization-wide scope unless an explicit deny policy applies.
    """
    attrs = resource_attrs or {}

    # 1. Check explicit tenant AccessPolicy rules
    pol_stmt = select(AccessPolicy).where(
        AccessPolicy.tenant_id == tenant_id,
        AccessPolicy.resource_type == resource_type,
        AccessPolicy.action == action,
        AccessPolicy.is_active.is_(True),
    )
    policies = (await db.execute(pol_stmt)).scalars().all()
    for pol in policies:
        cond = pol.conditions or {}
        matches = all(attrs.get(k) == v for k, v in cond.items())
        if matches and pol.effect == "deny":
            return False

    if "ORG_OWNER" in role_codes:
        return True

    # 2. Check user_access_scopes for constrained attributes (e.g., legal_entity, country)
    scopes = await get_user_scopes(db, tenant_id=tenant_id, user_id=user_id)
    for attr_key, attr_val in attrs.items():
        if attr_key in scopes:
            allowed_vals = scopes[attr_key]
            if "*" not in allowed_vals and attr_val not in allowed_vals:
                return False
    return True
