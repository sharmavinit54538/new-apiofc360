from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from hros.models import (
    HRApplication,
    HRDepartment,
    HREmployee,
    HRFinalSettlement,
    HROfferLetter,
    HROnboardingCase,
    HRRequisition,
    HRResignation,
)
from iam.models import (
    AuditLog,
    LoginAttempt,
    MFAConfiguration,
    Organization,
    OrganizationMembership,
    SecurityEvent,
    ServiceAccount,
    User,
    UserInvitation,
    UserSession,
)
from iam.work_policy_models import OrganizationWorkPolicy
from payroll.models import Run, Simulation
from workforce.models import WFLeaveRequest, WFTimesheet


def _sec(status: str, data: Any = None, reason: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"status": status, "data": data}
    if reason:
        out["reason"] = reason
    return out


async def _count(db: AsyncSession, stmt) -> int:
    return int((await db.execute(stmt)).scalar() or 0)


async def get_workforce_summary(db: AsyncSession, tenant_id: str) -> dict[str, Any]:
    total = await _count(db, select(func.count(HREmployee.id)).where(HREmployee.tenant_id == tenant_id))
    active = await _count(
        db,
        select(func.count(HREmployee.id)).where(HREmployee.tenant_id == tenant_id, HREmployee.status == "active"),
    )
    alumni = await _count(
        db,
        select(func.count(HREmployee.id)).where(HREmployee.tenant_id == tenant_id, HREmployee.status == "alumni"),
    )
    depts = await _count(db, select(func.count(HRDepartment.id)).where(HRDepartment.tenant_id == tenant_id))
    return _sec(
        "AVAILABLE" if total > 0 or depts > 0 else "NO_DATA",
        {
            "total_employees": total,
            "active_employees": active,
            "exited_employees": alumni,
            "departments": depts,
        },
    )


async def get_department_distribution(db: AsyncSession, tenant_id: str) -> dict[str, Any]:
    rows = (
        await db.execute(select(HRDepartment.id, HRDepartment.code, HRDepartment.name).where(HRDepartment.tenant_id == tenant_id))
    ).all()
    return _sec(
        "AVAILABLE" if rows else "NO_DATA",
        [{"id": r.id, "code": r.code, "name": r.name} for r in rows],
    )


async def get_attendance_leave_summary(db: AsyncSession, tenant_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    pending_leave = await _count(
        db,
        select(func.count(WFLeaveRequest.id)).where(
            WFLeaveRequest.tenant_id == tenant_id, WFLeaveRequest.status == "pending"
        ),
    )
    approved_leave = await _count(
        db,
        select(func.count(WFLeaveRequest.id)).where(
            WFLeaveRequest.tenant_id == tenant_id, WFLeaveRequest.status == "approved"
        ),
    )
    submitted_ts = await _count(
        db,
        select(func.count(WFTimesheet.id)).where(
            WFTimesheet.tenant_id == tenant_id, WFTimesheet.status == "submitted"
        ),
    )
    att = _sec("AVAILABLE" if submitted_ts > 0 else "NO_DATA", {"submitted_timesheets": submitted_ts})
    lv = _sec(
        "AVAILABLE" if (pending_leave + approved_leave) > 0 else "NO_DATA",
        {"pending_leave_requests": pending_leave, "approved_leave_requests": approved_leave},
    )
    return att, lv


async def get_payroll_summary(db: AsyncSession, tenant_id: str) -> dict[str, Any]:
    preview_runs = await _count(db, select(func.count(Run.id)).where(Run.tenant_id == tenant_id))
    simulations = await _count(db, select(func.count(Simulation.id)).where(Simulation.tenant_id == tenant_id))
    return _sec(
        "AVAILABLE" if (preview_runs + simulations) > 0 else "NO_DATA",
        {
            "preview_runs_count": preview_runs,
            "simulations_count": simulations,
            "live_payroll_enabled": False,
        },
    )


async def get_recruitment_summary(db: AsyncSession, tenant_id: str) -> dict[str, Any]:
    open_reqs = await _count(
        db,
        select(func.count(HRRequisition.id)).where(
            HRRequisition.tenant_id == tenant_id, HRRequisition.status.in_(["draft", "approved"])
        ),
    )
    apps = await _count(db, select(func.count(HRApplication.id)).where(HRApplication.tenant_id == tenant_id))
    offers = await _count(db, select(func.count(HROfferLetter.id)).where(HROfferLetter.tenant_id == tenant_id))
    accepted_offers = await _count(
        db,
        select(func.count(HROfferLetter.id)).where(
            HROfferLetter.tenant_id == tenant_id, HROfferLetter.status == "accepted"
        ),
    )
    return _sec(
        "AVAILABLE" if (open_reqs + apps + offers) > 0 else "NO_DATA",
        {
            "active_requisitions": open_reqs,
            "total_applications": apps,
            "offers_released": offers,
            "offers_accepted": accepted_offers,
        },
    )


async def get_lifecycle_summary(db: AsyncSession, tenant_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    onb = await _count(db, select(func.count(HROnboardingCase.id)).where(HROnboardingCase.tenant_id == tenant_id))
    resigs = await _count(db, select(func.count(HRResignation.id)).where(HRResignation.tenant_id == tenant_id))
    fnf = await _count(db, select(func.count(HRFinalSettlement.id)).where(HRFinalSettlement.tenant_id == tenant_id))
    return (
        _sec("AVAILABLE" if onb > 0 else "NO_DATA", {"onboarding_cases": onb}),
        _sec("AVAILABLE" if (resigs + fnf) > 0 else "NO_DATA", {"resignations": resigs, "final_settlements": fnf}),
    )


async def get_ai_summary(db: AsyncSession, tenant_id: str) -> dict[str, Any]:
    agents = (
        await db.execute(select(ServiceAccount).where(ServiceAccount.tenant_id == tenant_id))
    ).scalars().all()
    active_agents = sum(1 for a in agents if a.status == "active")
    return _sec(
        "AVAILABLE" if agents else "NO_DATA",
        {
            "provisioned_agents": len(agents),
            "active_agents": active_agents,
        },
    )


async def get_security_summary(db: AsyncSession, tenant_id: str) -> dict[str, Any]:
    active_users = await _count(
        db,
        select(func.count(OrganizationMembership.id)).where(
            OrganizationMembership.tenant_id == tenant_id, OrganizationMembership.status == "active"
        ),
    )
    suspended_users = await _count(
        db,
        select(func.count(OrganizationMembership.id)).where(
            OrganizationMembership.tenant_id == tenant_id, OrganizationMembership.status == "suspended"
        ),
    )
    pending_invites = await _count(
        db,
        select(func.count(UserInvitation.id)).where(
            UserInvitation.tenant_id == tenant_id, UserInvitation.status == "pending"
        ),
    )
    active_sessions = await _count(
        db,
        select(func.count(UserSession.id)).where(
            UserSession.tenant_id == tenant_id, UserSession.revoked_at.is_(None)
        ),
    )
    failed_logins = await _count(
        db,
        select(func.count(LoginAttempt.id)).where(
            LoginAttempt.tenant_id == tenant_id, LoginAttempt.success.is_(False)
        ),
    )
    sec_events = await _count(db, select(func.count(SecurityEvent.id)).where(SecurityEvent.tenant_id == tenant_id))
    mfa_enabled = await _count(
        db,
        select(func.count(MFAConfiguration.id))
        .join(OrganizationMembership, OrganizationMembership.user_id == MFAConfiguration.user_id)
        .where(OrganizationMembership.tenant_id == tenant_id, MFAConfiguration.is_enabled.is_(True)),
    )
    return _sec(
        "AVAILABLE",
        {
            "active_users": active_users,
            "suspended_users": suspended_users,
            "pending_invitations": pending_invites,
            "active_sessions": active_sessions,
            "failed_logins": failed_logins,
            "security_events": sec_events,
            "mfa_enabled_users": mfa_enabled,
        },
    )


async def get_approvals_list(db: AsyncSession, tenant_id: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    leaves = (
        await db.execute(
            select(WFLeaveRequest).where(WFLeaveRequest.tenant_id == tenant_id, WFLeaveRequest.status == "pending").limit(50)
        )
    ).scalars().all()
    for l in leaves:
        items.append(
            {
                "approval_id": f"leave:{l.id}",
                "source_module": "workforce.leave",
                "source_record_id": l.id,
                "request_type": "leave_request",
                "status": l.status,
                "created_at": l.created_at.isoformat(),
            }
        )
    reqs = (
        await db.execute(
            select(HRRequisition).where(HRRequisition.tenant_id == tenant_id, HRRequisition.status == "draft").limit(50)
        )
    ).scalars().all()
    for r in reqs:
        items.append(
            {
                "approval_id": f"requisition:{r.id}",
                "source_module": "hros.recruitment",
                "source_record_id": r.id,
                "request_type": "requisition_approval",
                "status": r.status,
                "created_at": r.created_at.isoformat(),
            }
        )
    return items


async def get_executive_summary(
    db: AsyncSession,
    *,
    tenant_id: str,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict[str, Any]:
    org = (await db.execute(select(Organization).where(Organization.id == tenant_id))).scalar_one()
    wp = (
        await db.execute(select(OrganizationWorkPolicy).where(OrganizationWorkPolicy.tenant_id == tenant_id))
    ).scalar_one_or_none()

    wf = await get_workforce_summary(db, tenant_id)
    att, lv = await get_attendance_leave_summary(db, tenant_id)
    pay = await get_payroll_summary(db, tenant_id)
    rec = await get_recruitment_summary(db, tenant_id)
    onb, off = await get_lifecycle_summary(db, tenant_id)
    ai = await get_ai_summary(db, tenant_id)
    sec = await get_security_summary(db, tenant_id)
    approvals = await get_approvals_list(db, tenant_id)

    return {
        "organization": {
            "id": org.id,
            "name": org.name,
            "primary_country": org.primary_country,
            "default_currency": org.default_currency,
            "timezone": org.timezone,
            "onboarding_completed": org.onboarding_completed,
            "work_policy_configured": wp is not None,
        },
        "reporting_period": {
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
        },
        "workforce": wf,
        "attendance": att,
        "leave": lv,
        "payroll": pay,
        "finance": _sec("NOT_CONFIGURED", None, "Live accounting ledger not enabled"),
        "recruitment": rec,
        "onboarding": onb,
        "offboarding": off,
        "approvals": _sec("AVAILABLE", {"pending_count": len(approvals)}),
        "ai_agents": ai,
        "security": sec,
        "compliance": _sec("AVAILABLE", {"statutory_country": org.primary_country, "entity_type": org.entity_type}),
        "assets": _sec("NOT_CONFIGURED", None, "Asset inventory module not configured"),
        "subscription": _sec("NOT_CONFIGURED", None, "Billing subscription provider not configured"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
