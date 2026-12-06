from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from payroll.db import session as db_session
from iam.dependencies import AuthenticatedPrincipal, get_current_principal
from workforce.models import (
    WFCalendar,
    WFException,
    WFHoliday,
    WFJurisdictionPack,
    WFLeaveBalance,
    WFLeaveLedger,
    WFLeaveRequest,
    WFLeaveType,
    WFPayrollAdjustment,
    WFPayrollSnapshot,
    WFRosterPeriod,
    WFRosterPublication,
    WFShiftDefinition,
    WFTimesheet,
    WFTimesheetEntry,
    WFWorkLocation,
)
from workforce.services import (
    approve_leave_request,
    assign_shift,
    credit_leave_balance,
    finalize_payroll_snapshot,
    publish_roster,
    record_punch,
    submit_leave_request,
)

router = APIRouter(prefix="/api/p2/workforce", tags=["Global Workforce Management"])
DB = Annotated[AsyncSession, Depends(db_session, scope="function")]
Actor = Annotated[AuthenticatedPrincipal, Depends(get_current_principal)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CalendarCreate(Strict):
    code: str
    name: str
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    timezone: str = "UTC"
    weekly_off_days: list[int] = [5, 6]


class ShiftDefCreate(Strict):
    code: str
    name: str
    shift_type: str = "fixed"
    timezone: str = "UTC"
    start_time_local: str
    end_time_local: str
    crosses_midnight: bool = False
    unpaid_break_minutes: int = 0
    effective_from: date


class ShiftAssignCreate(Strict):
    employee_id: str
    shift_definition_id: str
    work_date: date


class RosterCreate(Strict):
    name: str
    start_date: date
    end_date: date


class LeaveTypeCreate(Strict):
    code: str
    name: str
    is_paid: bool = True


class LeaveCreditCreate(Strict):
    employee_id: str
    leave_type_id: str
    minutes: int = Field(gt=0)


class LeaveRequestCreate(Strict):
    employee_id: str
    leave_type_id: str
    start_date: date
    end_date: date
    requested_minutes: int = Field(gt=0)
    reason: str = ""


class PunchCreate(Strict):
    employee_id: str
    punch_type: str = Field(pattern=r"^(check_in|check_out|break_start|break_end)$")
    observed_at: datetime
    source: str = "web"


class TimesheetCreate(Strict):
    employee_id: str
    period_start: date
    period_end: date


class TimesheetEntryCreate(Strict):
    work_date: date
    project_code: str
    task_code: str = "GENERAL"
    billable: bool = True
    allocated_minutes: int = Field(gt=0)


class SnapshotFinalizeCreate(Strict):
    employee_id: str
    legal_entity_id: str
    period_start: date
    period_end: date


class AdjustmentCreate(Strict):
    original_snapshot_id: str
    employee_id: str
    delta_payload: dict
    reason: str


@router.post("/calendars", status_code=201)
async def create_calendar(data: CalendarCreate, p: Actor, db: DB):
    cal = WFCalendar(tenant_id=p.tenant_id, **data.model_dump())
    db.add(cal)
    await db.flush()
    return {"id": cal.id, "code": cal.code, "timezone": cal.timezone}


@router.post("/shifts", status_code=201)
async def create_shift(data: ShiftDefCreate, p: Actor, db: DB):
    s = WFShiftDefinition(tenant_id=p.tenant_id, **data.model_dump())
    db.add(s)
    await db.flush()
    return {"id": s.id, "code": s.code, "version": s.version}


@router.post("/shifts/assignments", status_code=201)
async def create_shift_assignment(data: ShiftAssignCreate, p: Actor, db: DB):
    sa = await assign_shift(
        db,
        tenant_id=p.tenant_id,
        employee_id=data.employee_id,
        shift_definition_id=data.shift_definition_id,
        work_date=data.work_date,
    )
    return {
        "id": sa.id,
        "elapsed_minutes": sa.elapsed_minutes,
        "net_scheduled_minutes": sa.net_scheduled_minutes,
        "dst_resolution": sa.dst_resolution,
    }


@router.post("/rosters", status_code=201)
async def create_roster(data: RosterCreate, p: Actor, db: DB):
    r = WFRosterPeriod(tenant_id=p.tenant_id, created_by=p.user_id, **data.model_dump())
    db.add(r)
    await db.flush()
    return {"id": r.id, "status": r.status}


@router.post("/rosters/{roster_id}/publish")
async def publish_roster_api(roster_id: str, p: Actor, db: DB):
    pub = await publish_roster(db, tenant_id=p.tenant_id, roster_id=roster_id, actor_id=p.user_id)
    return {"publication_id": pub.id, "version": pub.version, "assignments_count": len(pub.snapshot_assignments)}


@router.post("/leave/types", status_code=201)
async def create_leave_type(data: LeaveTypeCreate, p: Actor, db: DB):
    lt = WFLeaveType(tenant_id=p.tenant_id, **data.model_dump())
    db.add(lt)
    await db.flush()
    return {"id": lt.id, "code": lt.code}


@router.post("/leave/credits")
async def credit_leave_api(data: LeaveCreditCreate, p: Actor, db: DB, key: Annotated[str | None, Header(alias="Idempotency-Key")] = None):
    bal = await credit_leave_balance(
        db,
        tenant_id=p.tenant_id,
        employee_id=data.employee_id,
        leave_type_id=data.leave_type_id,
        minutes=data.minutes,
        actor_id=p.user_id,
        idempotency_key=key,
    )
    return {"posted_minutes": bal.posted_minutes, "reserved_minutes": bal.reserved_minutes}


@router.post("/leave/requests", status_code=201)
async def submit_leave_api(data: LeaveRequestCreate, p: Actor, db: DB):
    req = await submit_leave_request(db, tenant_id=p.tenant_id, **data.model_dump())
    return {"id": req.id, "status": req.status}


@router.post("/leave/requests/{request_id}/approve")
async def approve_leave_api(request_id: str, p: Actor, db: DB):
    req = await approve_leave_request(db, tenant_id=p.tenant_id, request_id=request_id, actor_id=p.user_id)
    return {"id": req.id, "status": req.status}


@router.post("/attendance/punches", status_code=201)
async def record_punch_api(data: PunchCreate, p: Actor, db: DB, key: Annotated[str | None, Header(alias="Idempotency-Key")] = None):
    punch = await record_punch(db, tenant_id=p.tenant_id, idempotency_key=key, **data.model_dump())
    return {"id": punch.id, "punch_type": punch.punch_type, "observed_at": punch.observed_at}


@router.post("/timesheets", status_code=201)
async def create_timesheet(data: TimesheetCreate, p: Actor, db: DB):
    ts = WFTimesheet(tenant_id=p.tenant_id, **data.model_dump())
    db.add(ts)
    await db.flush()
    return {"id": ts.id, "status": ts.status}


@router.post("/timesheets/{timesheet_id}/entries", status_code=201)
async def add_timesheet_entry(timesheet_id: str, data: TimesheetEntryCreate, p: Actor, db: DB):
    ts = (await db.execute(select(WFTimesheet).where(WFTimesheet.id == timesheet_id, WFTimesheet.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not ts or ts.status not in {"draft", "rejected"}:
        raise HTTPException(status_code=409, detail="Timesheet not editable")
    entry = WFTimesheetEntry(tenant_id=p.tenant_id, timesheet_id=ts.id, **data.model_dump())
    db.add(entry)
    await db.flush()
    return {"id": entry.id, "allocated_minutes": entry.allocated_minutes}


@router.post("/timesheets/{timesheet_id}/submit")
async def submit_timesheet(timesheet_id: str, p: Actor, db: DB):
    ts = (await db.execute(select(WFTimesheet).where(WFTimesheet.id == timesheet_id, WFTimesheet.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not ts:
        raise HTTPException(status_code=404, detail="Timesheet not found")
    ts.status = "submitted"
    return {"status": ts.status}


@router.post("/timesheets/{timesheet_id}/approve")
async def approve_timesheet(timesheet_id: str, p: Actor, db: DB):
    ts = (await db.execute(select(WFTimesheet).where(WFTimesheet.id == timesheet_id, WFTimesheet.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not ts or ts.status != "submitted":
        raise HTTPException(status_code=409, detail="Timesheet not submitted")
    ts.status = "approved"
    ts.approved_by = p.user_id
    return {"status": ts.status}


@router.post("/payroll-snapshots/finalize", status_code=201)
async def finalize_snapshot_api(
    data: SnapshotFinalizeCreate,
    p: Actor,
    db: DB,
    key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=100)],
):
    snap = await finalize_payroll_snapshot(
        db,
        tenant_id=p.tenant_id,
        employee_id=data.employee_id,
        legal_entity_id=data.legal_entity_id,
        period_start=data.period_start,
        period_end=data.period_end,
        idempotency_key=key,
        actor_id=p.user_id,
    )
    return {"id": snap.id, "status": snap.status, "payload": snap.payload}


@router.post("/payroll-adjustments", status_code=201)
async def create_payroll_adjustment(data: AdjustmentCreate, p: Actor, db: DB):
    adj = WFPayrollAdjustment(tenant_id=p.tenant_id, approved_by=p.user_id, **data.model_dump())
    db.add(adj)
    await db.flush()
    return {"id": adj.id, "original_snapshot_id": adj.original_snapshot_id}
