from __future__ import annotations

import csv
import io
from datetime import date, datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from iam.dashboard_service import (
    get_ai_summary,
    get_approvals_list,
    get_attendance_leave_summary,
    get_department_distribution,
    get_executive_summary,
    get_lifecycle_summary,
    get_payroll_summary,
    get_recruitment_summary,
    get_security_summary,
    get_workforce_summary,
)
from iam.dependencies import AuthenticatedPrincipal, require_owner
from iam.models import AuditLog, LoginAttempt, Organization, UserSession
from payroll.db import session as db_session

router = APIRouter(prefix="/api/v1/organization-owner/dashboard", tags=["Organization Owner Dashboard"])
DB = Annotated[AsyncSession, Depends(db_session, scope="function")]
Owner = Annotated[AuthenticatedPrincipal, Depends(require_owner())]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DashboardPreferencesRequest(Strict):
    visible_widgets: list[str] = Field(default_factory=list)
    default_date_range: str = Field(default="30d", max_length=32)
    layout: dict[str, Any] = Field(default_factory=dict)


def _validate_dates(start_date: date | None, end_date: date | None) -> None:
    if start_date and end_date and end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date must be on or after start_date")


def _csv_safe(val: Any) -> str:
    s = str(val if val is not None else "")
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


@router.get("/summary")
@router.get("/overview")
async def dashboard_summary(
    p: Owner,
    db: DB,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
):
    _validate_dates(start_date, end_date)
    return await get_executive_summary(db, tenant_id=p.tenant_id, start_date=start_date, end_date=end_date)


@router.get("/metadata")
async def dashboard_metadata(p: Owner, db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    return {
        "organization_id": org.id,
        "organization_name": org.name,
        "primary_country": org.primary_country,
        "default_currency": org.default_currency,
        "timezone": org.timezone,
        "api_version": "v1",
    }


@router.get("/filters")
async def dashboard_filters(p: Owner, db: DB):
    depts = await get_department_distribution(db, p.tenant_id)
    return {
        "departments": depts["data"] or [],
        "date_ranges": ["7d", "30d", "90d", "ytd", "custom"],
    }


@router.get("/data-freshness")
async def dashboard_freshness(p: Owner):
    return {"mode": "real_time_db", "checked_at": datetime.now(timezone.utc).isoformat()}


@router.get("/workforce/summary")
async def workforce_summary(p: Owner, db: DB):
    return await get_workforce_summary(db, p.tenant_id)


@router.get("/workforce/department-distribution")
async def workforce_departments(p: Owner, db: DB):
    return await get_department_distribution(db, p.tenant_id)


@router.get("/attendance/summary")
async def attendance_summary(p: Owner, db: DB):
    att, _ = await get_attendance_leave_summary(db, p.tenant_id)
    return att


@router.get("/leave/summary")
async def leave_summary(p: Owner, db: DB):
    _, lv = await get_attendance_leave_summary(db, p.tenant_id)
    return lv


@router.get("/payroll/summary")
async def payroll_summary(p: Owner, db: DB):
    return await get_payroll_summary(db, p.tenant_id)


@router.get("/recruitment/summary")
async def recruitment_summary(p: Owner, db: DB):
    return await get_recruitment_summary(db, p.tenant_id)


@router.get("/onboarding/summary")
async def onboarding_summary(p: Owner, db: DB):
    onb, _ = await get_lifecycle_summary(db, p.tenant_id)
    return onb


@router.get("/offboarding/summary")
async def offboarding_summary(p: Owner, db: DB):
    _, off = await get_lifecycle_summary(db, p.tenant_id)
    return off


@router.get("/approvals/summary")
async def approvals_summary(p: Owner, db: DB):
    items = await get_approvals_list(db, p.tenant_id)
    return {"status": "AVAILABLE", "data": {"pending_count": len(items)}}


@router.get("/approvals")
async def approvals_list(p: Owner, db: DB):
    items = await get_approvals_list(db, p.tenant_id)
    return {"status": "AVAILABLE" if items else "NO_DATA", "items": items}


@router.get("/ai/summary")
async def ai_summary(p: Owner, db: DB):
    return await get_ai_summary(db, p.tenant_id)


@router.get("/security/summary")
async def security_summary(p: Owner, db: DB):
    return await get_security_summary(db, p.tenant_id)


@router.get("/security/login-activity")
async def security_login_activity(p: Owner, db: DB, limit: int = Query(default=50, ge=1, le=200)):
    rows = (
        await db.execute(
            select(LoginAttempt)
            .where(LoginAttempt.tenant_id == p.tenant_id)
            .order_by(LoginAttempt.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": r.id,
                "email": r.email,
                "success": r.success,
                "failure_reason": r.failure_reason,
                "ip_address": r.ip_address,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.get("/security/active-sessions")
async def security_active_sessions(p: Owner, db: DB, limit: int = Query(default=50, ge=1, le=200)):
    rows = (
        await db.execute(
            select(UserSession)
            .where(UserSession.tenant_id == p.tenant_id, UserSession.revoked_at.is_(None))
            .order_by(UserSession.last_activity_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": r.id,
                "user_id": r.user_id,
                "mfa_verified": r.mfa_verified,
                "last_activity_at": r.last_activity_at.isoformat(),
                "expires_at": r.expires_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.get("/activities/recent")
async def recent_activities(p: Owner, db: DB, limit: int = Query(default=25, ge=1, le=100)):
    rows = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.tenant_id == p.tenant_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": r.id,
                "actor_id": r.actor_id,
                "action": r.action,
                "target_resource": r.target_resource,
                "result": r.result,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.get("/preferences")
async def get_preferences(p: Owner, db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    prefs_map = (org.onboarding_data or {}).get("dashboard_preferences", {})
    return prefs_map.get(p.user_id, {"visible_widgets": [], "default_date_range": "30d", "layout": {}})


@router.put("/preferences")
async def update_preferences(data: DashboardPreferencesRequest, p: Owner, db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    ob = dict(org.onboarding_data or {})
    prefs_map = dict(ob.get("dashboard_preferences", {}))
    prefs_map[p.user_id] = data.model_dump()
    ob["dashboard_preferences"] = prefs_map
    org.onboarding_data = ob
    return prefs_map[p.user_id]


@router.post("/preferences/reset")
async def reset_preferences(p: Owner, db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    ob = dict(org.onboarding_data or {})
    prefs_map = dict(ob.get("dashboard_preferences", {}))
    prefs_map.pop(p.user_id, None)
    ob["dashboard_preferences"] = prefs_map
    org.onboarding_data = ob
    return {"reset": True}


@router.post("/exports")
async def export_dashboard_csv(p: Owner, db: DB):
    summary = await get_executive_summary(db, tenant_id=p.tenant_id)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Section", "Status", "Metric", "Value"])
    for sec_name in ("workforce", "attendance", "leave", "payroll", "recruitment", "onboarding", "offboarding", "approvals", "ai_agents", "security"):
        sec = summary.get(sec_name, {})
        data = sec.get("data") or {}
        if isinstance(data, dict):
            for k, v in data.items():
                writer.writerow([_csv_safe(sec_name), _csv_safe(sec.get("status")), _csv_safe(k), _csv_safe(v)])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="ofc360-owner-dashboard.csv"'},
    )
