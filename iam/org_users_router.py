from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from hros.models import HRDepartment
from iam.audit import record_audit
from iam.catalog import DEFAULT_ROLE_PERMISSIONS
from iam.dependencies import AuthenticatedPrincipal, require_owner, require_permission
from iam.email import send_email
from iam.email_templates import render_invitation_email
from iam.invitation_policy import (
    ALLOWED_BLOOD_GROUPS,
    ALLOWED_EXPIRY_HOURS,
    ALLOWED_MARITAL_STATUSES,
    ALLOWED_RESOURCE_SCOPES,
    ALLOWED_SALARY_FREQUENCIES,
    HUMAN_INVITABLE_ROLES,
    get_role_invitation_schema,
    validate_invitation_payload,
)
from iam.models import (
    Organization,
    OrganizationMembership,
    Role,
    User,
    UserInvitation,
    UserRole,
)
from iam.passwords import hash_password, validate_password_policy
from iam.service import revoke_all_user_sessions
from iam.tokens import generate_opaque_token, hmac_digest
from payroll.db import session as db_session

router = APIRouter(prefix="/api/p2", tags=["Organization Invitations & User Management"])
DB = Annotated[AsyncSession, Depends(db_session, scope="function")]
Owner = Annotated[AuthenticatedPrincipal, Depends(require_owner())]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrgInvitationCreateRequest(Strict):
    role_code: str = Field(min_length=2, max_length=64)
    identity_type: str = Field(default="HUMAN", pattern=r"^HUMAN$")
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(default="", max_length=100)
    work_email: EmailStr
    phone: str | None = Field(default=None, max_length=32)
    personal_email: EmailStr | None = None
    address: dict[str, Any] | None = None
    marital_status: str | None = None
    blood_group: str | None = None
    joining_date: str | None = None
    department_id: str | None = None
    designation: str | None = Field(default=None, max_length=120)
    designation_id: str | None = None
    salary: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    salary_frequency: str | None = None
    reporting_manager_id: str | None = None
    employment_type: str | None = None
    contract_start_date: str | None = None
    contract_end_date: str | None = None
    internal_sponsor: str | None = None
    vendor_organization: str | None = None
    former_employee_ref: str | None = None
    resource_scope: str = Field(default="DEFAULT_ROLE_SCOPE")
    access_end_at: str | None = None
    invitation_expiry_hours: int = Field(default=168)
    invitation_message: str | None = Field(default=None, max_length=500)


class TokenPreviewRequest(Strict):
    token: str = Field(min_length=10, max_length=256)


class AuthInvitationAcceptRequest(Strict):
    token: str = Field(min_length=10, max_length=256)
    first_name: str = Field(default="", max_length=100)
    last_name: str = Field(default="", max_length=100)
    password: str = Field(min_length=15, max_length=128)
    confirm_password: str | None = None
    accepted_terms: bool = True
    accepted_privacy: bool = True


_ROLE_WORKSPACE_PATHS: dict[str, str] = {
    "ORG_OWNER": "/dashboard/organization-owner",
    "AI_ADMIN": "/dashboard/ai-automation-admin",
    "COMPLIANCE_OFFICER": "/dashboard/security-compliance-officer",
    "HRBP": "/dashboard/hr-business-partner",
    "ETHICS_OFFICER": "/dashboard/ethics-posh-officer",
    "LEGAL_ADMIN": "/dashboard/legal-admin",
    "COMPENSATION_ADMIN": "/dashboard/compensation-benefits-admin",
    "FINANCE_CONTROLLER": "/dashboard/finance-controller",
    "TAX_AUDITOR": "/dashboard/tax-auditor",
    "IT_ADMIN": "/dashboard/it-admin",
    "WORKPLACE_ADMIN": "/dashboard/workplace-admin",
    "EXECUTIVE": "/dashboard/executive",
    "DEPARTMENT_HEAD": "/dashboard/department-head",
    "MANAGER": "/dashboard/manager",
    "INTERVIEWER": "/dashboard/interviewer",
    "EMPLOYEE": "/dashboard/employee",
    "CANDIDATE": "/dashboard/candidate",
    "CONTRACTOR": "/dashboard/contractor",
    "VENDOR": "/dashboard/recruitment-vendor",
    "ALUMNI": "/dashboard/alumni",
}


def _frontend_url() -> str:
    return os.environ.get("P2_FRONTEND_URL", "http://localhost:8080").rstrip("/")


class ReportingManagerPatchRequest(Strict):
    reporting_manager_id: str | None = None


class UserRolePatchRequest(Strict):
    role_code: str = Field(min_length=2, max_length=64)


# ---------------------------------------------------------------------------
# 1. Role Discovery & Dynamic Forms
# ---------------------------------------------------------------------------

@router.get("/organization/roles/human")
async def list_human_roles(p: Owner):
    return {"roles": list(HUMAN_INVITABLE_ROLES.values())}


@router.get("/organization/roles/{role_code}/invitation-schema")
async def role_invitation_schema(role_code: str, p: Owner):
    try:
        return get_role_invitation_schema(role_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.get("/organization/roles/{role_code}/permissions")
async def role_default_permissions(role_code: str, p: Owner):
    code = role_code.strip().upper()
    if code not in HUMAN_INVITABLE_ROLES:
        raise HTTPException(status_code=404, detail="Human role not found")
    return {"role_code": code, "permissions": list(DEFAULT_ROLE_PERMISSIONS.get(code, ()))}


@router.get("/organization/users/invitation-options")
async def invitation_options(p: Owner):
    return {
        "human_roles": list(HUMAN_INVITABLE_ROLES.values()),
        "resource_scopes": list(ALLOWED_RESOURCE_SCOPES),
        "expiry_hours": list(ALLOWED_EXPIRY_HOURS),
        "marital_statuses": list(ALLOWED_MARITAL_STATUSES),
        "blood_groups": list(ALLOWED_BLOOD_GROUPS),
        "salary_frequencies": list(ALLOWED_SALARY_FREQUENCIES),
    }


# ---------------------------------------------------------------------------
# 2. Organization Invitations
# ---------------------------------------------------------------------------

@router.post("/organization/invitations/validate")
async def validate_org_invitation(data: OrgInvitationCreateRequest, p: Owner):
    errors = validate_invitation_payload(data.role_code, data.model_dump())
    if errors:
        raise HTTPException(status_code=422, detail={"field_errors": errors})
    return {"valid": True, "role_code": data.role_code.strip().upper()}


@router.post("/organization/invitations", status_code=201)
async def create_org_invitation(data: OrgInvitationCreateRequest, p: Owner, db: DB):
    role_code = data.role_code.strip().upper()
    if role_code not in HUMAN_INVITABLE_ROLES:
        raise HTTPException(status_code=403, detail=f"Role '{role_code}' cannot be invited via human invitation")

    errors = validate_invitation_payload(role_code, data.model_dump())
    if errors:
        raise HTTPException(status_code=422, detail={"field_errors": errors})

    role = (
        await db.execute(select(Role).where(Role.tenant_id == p.tenant_id, Role.code == role_code))
    ).scalar_one_or_none()
    if not role:
        raise HTTPException(status_code=404, detail="Role not found in organization")

    # Validate same-tenant department_id if provided
    if data.department_id:
        dept = (
            await db.execute(
                select(HRDepartment).where(
                    HRDepartment.id == data.department_id,
                    HRDepartment.tenant_id == p.tenant_id,
                )
            )
        ).scalar_one_or_none()
        if not dept:
            raise HTTPException(status_code=404, detail="Department not found in organization")

    # Validate same-tenant reporting_manager_id if provided
    if data.reporting_manager_id:
        mgr_mem = (
            await db.execute(
                select(OrganizationMembership).where(
                    OrganizationMembership.tenant_id == p.tenant_id,
                    OrganizationMembership.user_id == data.reporting_manager_id,
                    OrganizationMembership.status == "active",
                )
            )
        ).scalar_one_or_none()
        if not mgr_mem:
            raise HTTPException(status_code=404, detail="Reporting manager not found in organization")

    norm_email = data.work_email.strip().lower()
    existing_pending = (
        await db.execute(
            select(UserInvitation).where(
                UserInvitation.tenant_id == p.tenant_id,
                UserInvitation.email == norm_email,
                UserInvitation.status == "pending",
            )
        )
    ).scalar_one_or_none()
    if existing_pending:
        raise HTTPException(status_code=409, detail="A pending invitation already exists for this email")

    raw_token = generate_opaque_token(32)
    meta = data.model_dump(exclude={"work_email", "first_name", "last_name", "department_id", "reporting_manager_id"})
    if meta.get("salary") is not None:
        meta["salary"] = str(meta["salary"])

    inv = UserInvitation(
        tenant_id=p.tenant_id,
        email=norm_email,
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        department=data.department_id or "",
        reporting_manager_id=data.reporting_manager_id,
        role_id=role.id,
        access_scopes=[{"scope_type": "resource_scope", "scope_value": data.resource_scope}],
        metadata_payload=meta,
        token_hash=hmac_digest(raw_token),
        invited_by=p.user_id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=data.invitation_expiry_hours),
    )
    db.add(inv)
    await db.flush()
    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action="organization.invitation.created",
        target_resource=f"invitation:{inv.id}",
        result="success",
        changes={"role_code": role_code},
    )
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    activation_url = f"{_frontend_url()}/auth/activate-account?token={raw_token}"
    subj, text_body, html_body = render_invitation_email(
        state="invited",
        organization_name=org.name,
        first_name=data.first_name,
        last_name=data.last_name,
        role_name=role.name,
        login_email=norm_email,
        invited_by_name=p.email or "Organization Administrator",
        designation=data.designation or "",
        created_at_str=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        expires_at_str=inv.expires_at.strftime("%Y-%m-%d %H:%M UTC"),
        activation_url=activation_url,
        app_url=_frontend_url(),
    )
    send_email(to=norm_email, subject=subj, body=text_body, html_body=html_body)
    return {"id": inv.id, "email": inv.email, "role_code": role_code, "status": inv.status, "expires_at": inv.expires_at.isoformat()}


@router.get("/organization/invitations")
async def list_org_invitations(
    p: Owner,
    db: DB,
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    stmt = (
        select(UserInvitation, Role.code)
        .outerjoin(Role, Role.id == UserInvitation.role_id)
        .where(UserInvitation.tenant_id == p.tenant_id)
    )
    if status:
        stmt = stmt.where(UserInvitation.status == status)
    rows = (await db.execute(stmt.order_by(UserInvitation.created_at.desc()).offset(offset).limit(limit))).all()
    return {
        "items": [
            {
                "id": i.id,
                "email": i.email,
                "first_name": i.first_name,
                "last_name": i.last_name,
                "role_code": role_code or "",
                "status": i.status,
                "expires_at": i.expires_at.isoformat(),
            }
            for i, role_code in rows
        ],
        "limit": limit,
        "offset": offset,
    }


@router.post("/organization/invitations/{invitation_id}/resend")
async def resend_org_invitation(invitation_id: str, p: Owner, db: DB):
    clean_id = invitation_id.removeprefix("inv:")
    inv = (
        await db.execute(
            select(UserInvitation).where(
                UserInvitation.id == clean_id,
                UserInvitation.tenant_id == p.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if not inv or inv.status != "pending":
        raise HTTPException(status_code=404, detail="Pending invitation not found")
    raw_token = generate_opaque_token(32)
    inv.token_hash = hmac_digest(raw_token)
    inv.expires_at = datetime.now(timezone.utc) + timedelta(hours=168)
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    role = (await db.execute(select(Role).where(Role.id == inv.role_id))).scalar_one()
    activation_url = f"{_frontend_url()}/auth/activate-account?token={raw_token}"
    subj, text_body, html_body = render_invitation_email(
        state="resent",
        organization_name=org.name,
        first_name=inv.first_name,
        last_name=inv.last_name,
        role_name=role.name,
        login_email=inv.email,
        invited_by_name=p.email or "Organization Administrator",
        expires_at_str=inv.expires_at.strftime("%Y-%m-%d %H:%M UTC"),
        activation_url=activation_url,
        app_url=_frontend_url(),
    )
    send_email(to=inv.email, subject=subj, body=text_body, html_body=html_body)
    await record_audit(
        db, tenant_id=p.tenant_id, actor_id=p.user_id, action="organization.invitation.resent", target_resource=f"invitation:{inv.id}", result="success"
    )
    return {"message": "Invitation resent"}


@router.post("/organization/invitations/{invitation_id}/revoke")
async def revoke_org_invitation(invitation_id: str, p: Owner, db: DB):
    clean_id = invitation_id.removeprefix("inv:")
    inv = (
        await db.execute(
            select(UserInvitation).where(
                UserInvitation.id == clean_id,
                UserInvitation.tenant_id == p.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found")
    inv.status = "revoked"
    await record_audit(
        db, tenant_id=p.tenant_id, actor_id=p.user_id, action="organization.invitation.revoked", target_resource=f"invitation:{inv.id}", result="success"
    )
    return {"status": "revoked"}


# ---------------------------------------------------------------------------
# 3. Public Invitation Preview / Accept / Decline
# ---------------------------------------------------------------------------

@router.post("/auth/invitations/preview")
async def preview_invitation(data: TokenPreviewRequest, db: DB):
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
    org = (await db.execute(select(Organization).where(Organization.id == inv.tenant_id))).scalar_one()
    role = (await db.execute(select(Role).where(Role.id == inv.role_id))).scalar_one()
    existing_user = (await db.execute(select(User.id).where(User.email == inv.email))).scalar_one_or_none() is not None
    return {
        "valid": True,
        "existing_user": existing_user,
        "email": inv.email,
        "first_name": inv.first_name,
        "last_name": inv.last_name,
        "invited_user_name": f"{inv.first_name} {inv.last_name}".strip() or inv.email,
        "organization_name": org.name,
        "role_code": role.code,
        "role_name": role.name,
        "expires_at": inv.expires_at.isoformat(),
    }


@router.post("/auth/invitations/accept", status_code=201)
async def accept_org_invitation(data: AuthInvitationAcceptRequest, db: DB):
    if not data.accepted_terms or not data.accepted_privacy:
        raise HTTPException(status_code=422, detail="Terms and Privacy Policy must be accepted")
    if data.confirm_password is not None and data.password != data.confirm_password:
        raise HTTPException(status_code=422, detail="Passwords do not match")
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

    claim = await db.execute(
        update(UserInvitation)
        .where(UserInvitation.id == inv.id, UserInvitation.status == "pending")
        .values(status="accepted", accepted_at=now)
    )
    if claim.rowcount == 0:
        raise HTTPException(status_code=409, detail="Invitation already accepted or revoked")

    first = data.first_name.strip() or inv.first_name
    last = data.last_name.strip() or inv.last_name
    full_name = f"{first} {last}".strip() or inv.email

    user = (await db.execute(select(User).where(User.email == inv.email))).scalar_one_or_none()
    if not user:
        user = User(
            email=inv.email,
            first_name=first,
            last_name=last,
            full_name=full_name,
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
    role = (await db.execute(select(Role).where(Role.id == inv.role_id))).scalar_one()
    org = (await db.execute(select(Organization).where(Organization.id == inv.tenant_id))).scalar_one()
    await record_audit(
        db, tenant_id=inv.tenant_id, actor_id=user.id, action="organization.invitation.accepted", target_resource=f"invitation:{inv.id}", result="success"
    )
    subj, text_body, html_body = render_invitation_email(
        state="activated",
        organization_name=org.name,
        first_name=first,
        last_name=last,
        role_name=role.name,
        login_email=inv.email,
        activation_url=f"{_frontend_url()}/auth",
        app_url=_frontend_url(),
    )
    send_email(to=inv.email, subject=subj, body=text_body, html_body=html_body)
    return {
        "user_id": user.id,
        "tenant_id": inv.tenant_id,
        "role_code": role.code,
        "workspace_path": _ROLE_WORKSPACE_PATHS.get(role.code, "/dashboard/employee"),
        "message": "Invitation accepted",
    }


@router.post("/auth/invitations/decline")
async def decline_org_invitation(data: TokenPreviewRequest, db: DB):
    inv = (
        await db.execute(
            select(UserInvitation).where(
                UserInvitation.token_hash == hmac_digest(data.token.strip()),
                UserInvitation.status == "pending",
            )
        )
    ).scalar_one_or_none()
    if not inv:
        raise HTTPException(status_code=400, detail="Invalid or expired invitation token")
    inv.status = "declined"
    return {"status": "declined"}


# ---------------------------------------------------------------------------
# 4. Organization User Management, Hierarchy & Statistics
# ---------------------------------------------------------------------------

@router.get("/organization/users")
async def list_org_users(
    p: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:read"))],
    db: DB,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    rows = (
        await db.execute(
            select(User, OrganizationMembership, Role.code)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .outerjoin(UserRole, (UserRole.user_id == User.id) & (UserRole.tenant_id == p.tenant_id))
            .outerjoin(Role, Role.id == UserRole.role_id)
            .where(OrganizationMembership.tenant_id == p.tenant_id, User.deleted_at.is_(None))
            .offset(offset)
            .limit(limit)
        )
    ).all()
    by_user: dict[str, dict[str, Any]] = {}
    for u, m, role_code in rows:
        entry = by_user.get(u.id)
        if not entry:
            entry = {
                "id": u.id,
                "email": u.email,
                "full_name": u.full_name,
                "status": m.status,
                "is_owner": m.is_owner,
                "department": m.department,
                "reporting_manager_id": m.reporting_manager_id,
                "roles": [],
            }
            by_user[u.id] = entry
        if role_code and role_code not in entry["roles"]:
            entry["roles"].append(role_code)
    items = [
        {**v, "role_code": ", ".join(v["roles"]) if v["roles"] else ("ORG_OWNER" if v["is_owner"] else "")}
        for v in by_user.values()
    ]
    return {
        "items": items,
        "limit": limit,
        "offset": offset,
    }


@router.get("/organization/users/reporting-managers")
async def list_reporting_managers(p: Owner, db: DB):
    rows = (
        await db.execute(
            select(User.id, User.full_name, User.email)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .where(
                OrganizationMembership.tenant_id == p.tenant_id,
                OrganizationMembership.status == "active",
            )
        )
    ).all()
    return {"items": [{"id": r.id, "full_name": r.full_name, "email": r.email} for r in rows]}


@router.get("/organization/users/hierarchy")
async def get_org_hierarchy(p: Owner, db: DB):
    rows = (
        await db.execute(
            select(User.id, User.full_name, User.email, OrganizationMembership.is_owner, OrganizationMembership.reporting_manager_id, Role.code, Role.category)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .outerjoin(UserRole, (UserRole.user_id == User.id) & (UserRole.tenant_id == p.tenant_id))
            .outerjoin(Role, Role.id == UserRole.role_id)
            .where(OrganizationMembership.tenant_id == p.tenant_id, OrganizationMembership.status == "active")
        )
    ).all()
    internal = []
    external = []
    for r in rows:
        node = {
            "user_id": r.id,
            "full_name": r.full_name,
            "email": r.email,
            "is_owner": r.is_owner,
            "reporting_manager_id": r.reporting_manager_id,
            "role_code": r.code,
        }
        if r.category == "external":
            external.append(node)
        else:
            internal.append(node)
    return {"internal_workforce": internal, "external_portals": external}


@router.get("/organization/users/statistics")
async def get_org_user_statistics(p: Owner, db: DB):
    mems = (
        await db.execute(select(OrganizationMembership).where(OrganizationMembership.tenant_id == p.tenant_id))
    ).scalars().all()
    invs = (
        await db.execute(select(UserInvitation).where(UserInvitation.tenant_id == p.tenant_id))
    ).scalars().all()
    return {
        "total_users": len(mems),
        "active_users": sum(1 for m in mems if m.status == "active"),
        "suspended_users": sum(1 for m in mems if m.status == "suspended"),
        "deactivated_users": sum(1 for m in mems if m.status == "deactivated"),
        "pending_invitations": sum(1 for i in invs if i.status == "pending"),
    }


@router.patch("/organization/users/{user_id}/reporting-manager")
async def update_reporting_manager(user_id: str, data: ReportingManagerPatchRequest, p: Owner, db: DB):
    if data.reporting_manager_id == user_id:
        raise HTTPException(status_code=422, detail="User cannot report to themselves")

    mem = (
        await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.tenant_id == p.tenant_id,
                OrganizationMembership.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found in organization")

    if data.reporting_manager_id:
        mgr_mem = (
            await db.execute(
                select(OrganizationMembership).where(
                    OrganizationMembership.tenant_id == p.tenant_id,
                    OrganizationMembership.user_id == data.reporting_manager_id,
                    OrganizationMembership.status == "active",
                )
            )
        ).scalar_one_or_none()
        if not mgr_mem:
            raise HTTPException(status_code=404, detail="Reporting manager not found in organization")

        # Circular dependency check
        visited = {user_id}
        curr = data.reporting_manager_id
        while curr:
            if curr in visited:
                raise HTTPException(status_code=409, detail="Circular reporting hierarchy detected")
            visited.add(curr)
            parent = (
                await db.execute(
                    select(OrganizationMembership.reporting_manager_id).where(
                        OrganizationMembership.tenant_id == p.tenant_id,
                        OrganizationMembership.user_id == curr,
                    )
                )
            ).scalar_one_or_none()
            curr = parent

    mem.reporting_manager_id = data.reporting_manager_id
    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action="organization.user.reporting_manager_updated",
        target_resource=f"user:{user_id}",
        result="success",
    )
    return {"user_id": user_id, "reporting_manager_id": mem.reporting_manager_id}


@router.patch("/organization/users/{user_id}/role")
async def update_user_role(user_id: str, data: UserRolePatchRequest, p: Owner, db: DB):
    code = data.role_code.strip().upper()
    if code not in HUMAN_INVITABLE_ROLES:
        raise HTTPException(status_code=403, detail="Role cannot be assigned via user role update")

    mem = (
        await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.tenant_id == p.tenant_id,
                OrganizationMembership.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found")
    if mem.is_owner:
        raise HTTPException(status_code=400, detail="Cannot overwrite Organization Owner role; use ownership transfer")

    role = (
        await db.execute(select(Role).where(Role.tenant_id == p.tenant_id, Role.code == code))
    ).scalar_one()
    await db.execute(
        delete(UserRole).where(UserRole.tenant_id == p.tenant_id, UserRole.user_id == user_id)
    )
    db.add(UserRole(tenant_id=p.tenant_id, user_id=user_id, role_id=role.id, assigned_by=p.user_id))
    mem.auth_version += 1
    await record_audit(
        db, tenant_id=p.tenant_id, actor_id=p.user_id, action="organization.user.role_updated", target_resource=f"user:{user_id}", result="success", changes={"role_code": code}
    )
    return {"user_id": user_id, "role_code": code}


@router.post("/organization/users/{user_id}/suspend")
async def suspend_org_user(user_id: str, p: Owner, db: DB):
    mem = (
        await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.tenant_id == p.tenant_id,
                OrganizationMembership.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found")
    if mem.is_owner:
        raise HTTPException(status_code=400, detail="Cannot suspend Organization Owner")
    mem.status = "suspended"
    await revoke_all_user_sessions(db, tenant_id=p.tenant_id, user_id=user_id, reason="user_suspended")
    return {"status": "suspended"}


@router.post("/organization/users/{user_id}/activate")
async def activate_org_user(user_id: str, p: Owner, db: DB):
    mem = (
        await db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.tenant_id == p.tenant_id,
                OrganizationMembership.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="User not found")
    mem.status = "active"
    return {"status": "active"}
