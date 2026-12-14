from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from iam.audit import record_audit
from iam.dependencies import AuthenticatedPrincipal, get_current_principal, require_owner
from iam.models import Organization
from iam.work_policy_models import OrganizationWorkPolicy, OrganizationWorkPolicyVersion
from iam.work_policy_service import (
    FINANCIAL_YEAR_OPTIONS,
    PROBATION_OPTIONS,
    SHIFT_PRESETS,
    WEEKDAYS,
    WORK_WEEK_PRESETS,
    calculate_financial_year,
    compute_shift_minutes,
    get_recommended_work_policy_defaults,
    upsert_default_shift,
    validate_work_policy_payload,
)
from payroll.db import session as db_session
from workforce.models import WFShiftDefinition

router = APIRouter(prefix="/api/p2", tags=["Organization Work Policies"])
DB = Annotated[AsyncSession, Depends(db_session, scope="function")]
Actor = Annotated[AuthenticatedPrincipal, Depends(get_current_principal)]
Owner = Annotated[AuthenticatedPrincipal, Depends(require_owner())]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WorkWeekSchema(Strict):
    type: str = Field(default="standard", pattern=r"^(standard|alternate_saturdays|custom)$")
    working_days: list[str] = Field(min_length=1)
    weekly_off_days: list[str] = Field(default_factory=list)
    alternate_saturday_rule: str = Field(default="", max_length=32)


class DefaultShiftSchema(Strict):
    name: str = Field(default="General Shift", min_length=2, max_length=120)
    start_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    end_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    unpaid_break_minutes: int = Field(default=60, ge=0, le=360)
    cross_midnight: bool = False
    timezone: str = Field(default="UTC", max_length=64)


class FinancialYearSchema(Strict):
    start_month: int = Field(ge=1, le=12)
    start_day: int = Field(default=1, ge=1, le=28)
    timezone: str = Field(default="UTC", max_length=64)


class ProbationSchema(Strict):
    enabled: bool = True
    duration: int = Field(default=3, ge=0, le=3650)
    unit: str = Field(default="months", pattern=r"^(days|months)$")


class WorkPolicyPutRequest(Strict):
    work_week: WorkWeekSchema
    default_shift: DefaultShiftSchema
    financial_year: FinancialYearSchema
    probation: ProbationSchema
    effective_from: date = Field(default_factory=date.today)


class WorkPolicyPatchRequest(Strict):
    expected_version: int | None = None
    work_week: WorkWeekSchema | None = None
    default_shift: DefaultShiftSchema | None = None
    financial_year: FinancialYearSchema | None = None
    probation: ProbationSchema | None = None
    effective_from: date | None = None


def _serialize_policy(pol: OrganizationWorkPolicy, shift: WFShiftDefinition | None) -> dict[str, Any]:
    fy_info = calculate_financial_year(date.today(), pol.financial_year_start_month, pol.financial_year_start_day)
    shift_data = None
    if shift:
        net_min = compute_shift_minutes(
            shift.start_time_local, shift.end_time_local, shift.unpaid_break_minutes, shift.crosses_midnight
        )
        shift_data = {
            "id": shift.id,
            "code": shift.code,
            "name": shift.name,
            "start_time": shift.start_time_local,
            "end_time": shift.end_time_local,
            "unpaid_break_minutes": shift.unpaid_break_minutes,
            "net_working_minutes": net_min,
            "cross_midnight": shift.crosses_midnight,
            "timezone": shift.timezone,
        }
    return {
        "id": pol.id,
        "tenant_id": pol.tenant_id,
        "version": pol.version,
        "work_week": {
            "type": pol.work_week_type,
            "working_days": pol.working_days,
            "weekly_off_days": pol.weekly_off_days,
            "alternate_saturday_rule": pol.alternate_saturday_rule,
        },
        "default_shift": shift_data,
        "financial_year": {
            "start_month": pol.financial_year_start_month,
            "start_day": pol.financial_year_start_day,
            "timezone": pol.financial_year_timezone,
            "current_cycle": fy_info,
        },
        "probation": {
            "enabled": pol.probation_enabled,
            "duration": pol.probation_duration,
            "unit": pol.probation_unit,
        },
        "effective_from": pol.effective_from.isoformat(),
        "is_active": pol.is_active,
    }


@router.get("/onboarding/work-policy-options")
async def get_work_policy_options(p: Actor, db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    return {
        "weekdays": list(WEEKDAYS),
        "work_week_presets": list(WORK_WEEK_PRESETS),
        "shift_presets": list(SHIFT_PRESETS),
        "financial_year_options": list(FINANCIAL_YEAR_OPTIONS),
        "probation_options": list(PROBATION_OPTIONS),
        "recommended_defaults": get_recommended_work_policy_defaults(org.primary_country),
    }


@router.get("/organization/work-policies")
async def get_work_policies(p: Actor, db: DB):
    pol = (
        await db.execute(select(OrganizationWorkPolicy).where(OrganizationWorkPolicy.tenant_id == p.tenant_id))
    ).scalar_one_or_none()
    if not pol:
        return {"configured": False, "policy": None}
    shift = (
        (await db.execute(select(WFShiftDefinition).where(WFShiftDefinition.id == pol.default_shift_id))).scalar_one_or_none()
        if pol.default_shift_id
        else None
    )
    return {"configured": True, "policy": _serialize_policy(pol, shift)}


@router.post("/organization/work-policies/validate")
async def validate_work_policies(data: WorkPolicyPutRequest, p: Owner):
    errors = validate_work_policy_payload(data.model_dump())
    if errors:
        raise HTTPException(status_code=422, detail={"field_errors": errors})
    net_minutes = compute_shift_minutes(
        data.default_shift.start_time,
        data.default_shift.end_time,
        data.default_shift.unpaid_break_minutes,
        data.default_shift.cross_midnight,
    )
    fy_info = calculate_financial_year(date.today(), data.financial_year.start_month, data.financial_year.start_day)
    return {"valid": True, "net_working_minutes": net_minutes, "financial_year_preview": fy_info}


@router.put("/organization/work-policies")
async def put_work_policies(data: WorkPolicyPutRequest, p: Owner, db: DB):
    errors = validate_work_policy_payload(data.model_dump())
    if errors:
        raise HTTPException(status_code=422, detail={"field_errors": errors})

    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    shift = await upsert_default_shift(
        db,
        tenant_id=p.tenant_id,
        name=data.default_shift.name,
        start_time=data.default_shift.start_time,
        end_time=data.default_shift.end_time,
        unpaid_break_minutes=data.default_shift.unpaid_break_minutes,
        cross_midnight=data.default_shift.cross_midnight,
        timezone_str=data.default_shift.timezone,
        effective_from=data.effective_from,
    )

    pol = (
        await db.execute(select(OrganizationWorkPolicy).where(OrganizationWorkPolicy.tenant_id == p.tenant_id))
    ).scalar_one_or_none()

    if pol:
        pol.version += 1
        pol.work_week_type = data.work_week.type
        pol.working_days = [d.upper() for d in data.work_week.working_days]
        pol.weekly_off_days = [d.upper() for d in data.work_week.weekly_off_days]
        pol.alternate_saturday_rule = data.work_week.alternate_saturday_rule
        pol.default_shift_id = shift.id
        pol.financial_year_start_month = data.financial_year.start_month
        pol.financial_year_start_day = data.financial_year.start_day
        pol.financial_year_timezone = data.financial_year.timezone
        pol.probation_enabled = data.probation.enabled
        pol.probation_duration = data.probation.duration
        pol.probation_unit = data.probation.unit
        pol.effective_from = data.effective_from
        pol.updated_by = p.user_id
    else:
        pol = OrganizationWorkPolicy(
            organization_id=org.id,
            tenant_id=p.tenant_id,
            version=1,
            work_week_type=data.work_week.type,
            working_days=[d.upper() for d in data.work_week.working_days],
            weekly_off_days=[d.upper() for d in data.work_week.weekly_off_days],
            alternate_saturday_rule=data.work_week.alternate_saturday_rule,
            default_shift_id=shift.id,
            financial_year_start_month=data.financial_year.start_month,
            financial_year_start_day=data.financial_year.start_day,
            financial_year_timezone=data.financial_year.timezone,
            probation_enabled=data.probation.enabled,
            probation_duration=data.probation.duration,
            probation_unit=data.probation.unit,
            effective_from=data.effective_from,
            created_by=p.user_id,
            updated_by=p.user_id,
        )
        db.add(pol)
        await db.flush()

    snapshot = _serialize_policy(pol, shift)
    db.add(
        OrganizationWorkPolicyVersion(
            policy_id=pol.id,
            tenant_id=p.tenant_id,
            version=pol.version,
            snapshot=snapshot,
            changed_fields=["work_week", "default_shift", "financial_year", "probation"],
            actor_id=p.user_id,
            effective_from=pol.effective_from,
        )
    )
    if org.onboarding_status == "NOT_STARTED":
        org.onboarding_status = "IN_PROGRESS"

    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action="organization.work_policies.updated",
        target_resource=f"work_policy:{pol.id}",
        result="success",
        changes={"version": pol.version},
    )
    return {"configured": True, "policy": snapshot}


@router.patch("/organization/work-policies")
async def patch_work_policies(data: WorkPolicyPatchRequest, p: Owner, db: DB):
    pol = (
        await db.execute(select(OrganizationWorkPolicy).where(OrganizationWorkPolicy.tenant_id == p.tenant_id))
    ).scalar_one_or_none()
    if not pol:
        raise HTTPException(status_code=404, detail="Work policy not configured yet; use PUT first")
    if data.expected_version is not None and pol.version != data.expected_version:
        raise HTTPException(status_code=409, detail="Work policy version conflict; refresh and retry")

    changed: list[str] = []
    if data.work_week is not None:
        errs = validate_work_policy_payload({"work_week": data.work_week.model_dump()})
        if errs:
            raise HTTPException(status_code=422, detail={"field_errors": errs})
        pol.work_week_type = data.work_week.type
        pol.working_days = [d.upper() for d in data.work_week.working_days]
        pol.weekly_off_days = [d.upper() for d in data.work_week.weekly_off_days]
        pol.alternate_saturday_rule = data.work_week.alternate_saturday_rule
        changed.append("work_week")

    if data.financial_year is not None:
        errs = validate_work_policy_payload({"financial_year": data.financial_year.model_dump()})
        if errs:
            raise HTTPException(status_code=422, detail={"field_errors": errs})
        pol.financial_year_start_month = data.financial_year.start_month
        pol.financial_year_start_day = data.financial_year.start_day
        pol.financial_year_timezone = data.financial_year.timezone
        changed.append("financial_year")

    if data.probation is not None:
        errs = validate_work_policy_payload({"probation": data.probation.model_dump()})
        if errs:
            raise HTTPException(status_code=422, detail={"field_errors": errs})
        pol.probation_enabled = data.probation.enabled
        pol.probation_duration = data.probation.duration
        pol.probation_unit = data.probation.unit
        changed.append("probation")

    if data.effective_from is not None:
        pol.effective_from = data.effective_from
        changed.append("effective_from")

    shift = (
        (await db.execute(select(WFShiftDefinition).where(WFShiftDefinition.id == pol.default_shift_id))).scalar_one_or_none()
        if pol.default_shift_id
        else None
    )
    if data.default_shift is not None:
        errs = validate_work_policy_payload({"default_shift": data.default_shift.model_dump()})
        if errs:
            raise HTTPException(status_code=422, detail={"field_errors": errs})
        shift = await upsert_default_shift(
            db,
            tenant_id=p.tenant_id,
            name=data.default_shift.name,
            start_time=data.default_shift.start_time,
            end_time=data.default_shift.end_time,
            unpaid_break_minutes=data.default_shift.unpaid_break_minutes,
            cross_midnight=data.default_shift.cross_midnight,
            timezone_str=data.default_shift.timezone,
            effective_from=pol.effective_from,
        )
        pol.default_shift_id = shift.id
        changed.append("default_shift")

    pol.version += 1
    pol.updated_by = p.user_id
    snapshot = _serialize_policy(pol, shift)
    db.add(
        OrganizationWorkPolicyVersion(
            policy_id=pol.id,
            tenant_id=p.tenant_id,
            version=pol.version,
            snapshot=snapshot,
            changed_fields=changed,
            actor_id=p.user_id,
            effective_from=pol.effective_from,
        )
    )
    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action="organization.work_policies.patched",
        target_resource=f"work_policy:{pol.id}",
        result="success",
        changes={"version": pol.version, "changed_fields": changed},
    )
    return {"configured": True, "policy": snapshot}


@router.get("/organization/work-policies/history")
async def get_work_policy_history(
    p: Owner,
    db: DB,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    rows = (
        await db.execute(
            select(OrganizationWorkPolicyVersion)
            .where(OrganizationWorkPolicyVersion.tenant_id == p.tenant_id)
            .order_by(OrganizationWorkPolicyVersion.version.desc())
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": r.id,
                "version": r.version,
                "changed_fields": r.changed_fields,
                "actor_id": r.actor_id,
                "effective_from": r.effective_from.isoformat(),
                "created_at": r.created_at.isoformat(),
                "snapshot": r.snapshot,
            }
            for r in rows
        ],
        "limit": limit,
        "offset": offset,
    }
