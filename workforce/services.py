from __future__ import annotations

from datetime import date, datetime, timezone
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from workforce.models import (
    WFAttendancePunch,
    WFAttendanceSession,
    WFBiometricEnrollment,
    WFException,
    WFLeaveBalance,
    WFLeaveLedger,
    WFLeaveRequest,
    WFRosterPeriod,
    WFRosterPublication,
    WFShiftAssignment,
    WFShiftDefinition,
    WFPayrollAdjustment,
    WFPayrollSnapshot,
    WFTimesheet,
    WFTimesheetEntry,
)
from workforce.time_calc import materialize_shift_interval


async def assign_shift(
    db: AsyncSession,
    *,
    tenant_id: str,
    employee_id: str,
    shift_definition_id: str,
    work_date: date,
) -> WFShiftAssignment:
    sdef = (
        await db.execute(
            select(WFShiftDefinition).where(
                WFShiftDefinition.id == shift_definition_id,
                WFShiftDefinition.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if not sdef:
        raise HTTPException(status_code=404, detail="Shift definition not found")

    mat = materialize_shift_interval(
        work_date=work_date,
        start_hhmm=sdef.start_time_local,
        end_hhmm=sdef.end_time_local,
        tz_name=sdef.timezone,
        crosses_midnight=sdef.crosses_midnight,
        unpaid_break_minutes=sdef.unpaid_break_minutes,
    )

    # Overlap check
    existing = (
        await db.execute(
            select(WFShiftAssignment).where(
                WFShiftAssignment.tenant_id == tenant_id,
                WFShiftAssignment.employee_id == employee_id,
                WFShiftAssignment.status == "active",
                WFShiftAssignment.start_instant < mat.end_instant,
                WFShiftAssignment.end_instant > mat.start_instant,
            )
        )
    ).scalars().first()
    if existing:
        raise HTTPException(status_code=409, detail="Overlapping shift assignment")

    sa = WFShiftAssignment(
        tenant_id=tenant_id,
        employee_id=employee_id,
        shift_definition_id=sdef.id,
        work_date=work_date,
        start_instant=mat.start_instant,
        end_instant=mat.end_instant,
        elapsed_minutes=mat.elapsed_minutes,
        net_scheduled_minutes=mat.net_minutes,
        dst_resolution=mat.dst_resolution,
    )
    db.add(sa)
    await db.flush()
    return sa


async def publish_roster(
    db: AsyncSession,
    *,
    tenant_id: str,
    roster_id: str,
    actor_id: str,
    reason: str = "initial_publish",
) -> WFRosterPublication:
    roster = (
        await db.execute(
            select(WFRosterPeriod).where(
                WFRosterPeriod.id == roster_id,
                WFRosterPeriod.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if not roster:
        raise HTTPException(status_code=404, detail="Roster period not found")
    if roster.status == "locked":
        raise HTTPException(status_code=409, detail="Roster period is locked")

    assigns = (
        await db.execute(
            select(WFShiftAssignment).where(
                WFShiftAssignment.tenant_id == tenant_id,
                WFShiftAssignment.work_date >= roster.start_date,
                WFShiftAssignment.work_date <= roster.end_date,
                WFShiftAssignment.status == "active",
            )
        )
    ).scalars().all()

    snapshot = [
        {
            "assignment_id": a.id,
            "employee_id": a.employee_id,
            "work_date": a.work_date.isoformat(),
            "net_scheduled_minutes": a.net_scheduled_minutes,
        }
        for a in assigns
    ]
    new_ver = roster.current_version + 1 if roster.status == "published" else roster.current_version
    pub = WFRosterPublication(
        tenant_id=tenant_id,
        roster_id=roster.id,
        version=new_ver,
        published_by=actor_id,
        reason=reason,
        snapshot_assignments=snapshot,
    )
    db.add(pub)
    roster.status = "published"
    roster.current_version = new_ver
    await db.flush()
    return pub


async def credit_leave_balance(
    db: AsyncSession,
    *,
    tenant_id: str,
    employee_id: str,
    leave_type_id: str,
    minutes: int,
    actor_id: str,
    idempotency_key: str | None = None,
) -> WFLeaveBalance:
    if idempotency_key:
        dup = (
            await db.execute(select(WFLeaveLedger).where(WFLeaveLedger.idempotency_key == idempotency_key))
        ).scalar_one_or_none()
        if dup:
            bal = (
                await db.execute(
                    select(WFLeaveBalance).where(
                        WFLeaveBalance.tenant_id == tenant_id,
                        WFLeaveBalance.employee_id == employee_id,
                        WFLeaveBalance.leave_type_id == leave_type_id,
                    )
                )
            ).scalar_one()
            return bal

    bal = (
        await db.execute(
            select(WFLeaveBalance).where(
                WFLeaveBalance.tenant_id == tenant_id,
                WFLeaveBalance.employee_id == employee_id,
                WFLeaveBalance.leave_type_id == leave_type_id,
            )
        )
    ).scalar_one_or_none()
    if not bal:
        bal = WFLeaveBalance(
            tenant_id=tenant_id,
            employee_id=employee_id,
            leave_type_id=leave_type_id,
            posted_minutes=0,
            reserved_minutes=0,
        )
        db.add(bal)
        await db.flush()

    bal.posted_minutes += minutes
    db.add(
        WFLeaveLedger(
            tenant_id=tenant_id,
            employee_id=employee_id,
            leave_type_id=leave_type_id,
            entry_type="credit",
            minutes_delta=minutes,
            idempotency_key=idempotency_key,
            actor_id=actor_id,
        )
    )
    await db.flush()
    return bal


async def submit_leave_request(
    db: AsyncSession,
    *,
    tenant_id: str,
    employee_id: str,
    leave_type_id: str,
    start_date: date,
    end_date: date,
    requested_minutes: int,
    reason: str = "",
) -> WFLeaveRequest:
    bal = (
        await db.execute(
            select(WFLeaveBalance).where(
                WFLeaveBalance.tenant_id == tenant_id,
                WFLeaveBalance.employee_id == employee_id,
                WFLeaveBalance.leave_type_id == leave_type_id,
            )
        )
    ).scalar_one_or_none()
    available = (bal.posted_minutes - bal.reserved_minutes) if bal else 0
    if available < requested_minutes:
        raise HTTPException(status_code=409, detail="Insufficient leave balance")

    bal.reserved_minutes += requested_minutes
    req = WFLeaveRequest(
        tenant_id=tenant_id,
        employee_id=employee_id,
        leave_type_id=leave_type_id,
        start_date=start_date,
        end_date=end_date,
        requested_minutes=requested_minutes,
        status="submitted",
        reason=reason,
    )
    db.add(req)
    await db.flush()
    return req


async def approve_leave_request(
    db: AsyncSession,
    *,
    tenant_id: str,
    request_id: str,
    actor_id: str,
) -> WFLeaveRequest:
    req = (
        await db.execute(
            select(WFLeaveRequest).where(
                WFLeaveRequest.id == request_id,
                WFLeaveRequest.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if not req or req.status != "submitted":
        raise HTTPException(status_code=400, detail="Leave request not in submitted state")

    bal = (
        await db.execute(
            select(WFLeaveBalance).where(
                WFLeaveBalance.tenant_id == tenant_id,
                WFLeaveBalance.employee_id == req.employee_id,
                WFLeaveBalance.leave_type_id == req.leave_type_id,
            )
        )
    ).scalar_one()

    bal.reserved_minutes = max(0, bal.reserved_minutes - req.requested_minutes)
    bal.posted_minutes -= req.requested_minutes
    req.status = "approved"
    req.reviewed_by = actor_id
    db.add(
        WFLeaveLedger(
            tenant_id=tenant_id,
            employee_id=req.employee_id,
            leave_type_id=req.leave_type_id,
            entry_type="debit",
            minutes_delta=-req.requested_minutes,
            reference_id=req.id,
            actor_id=actor_id,
        )
    )
    await db.flush()
    return req


async def record_punch(
    db: AsyncSession,
    *,
    tenant_id: str,
    employee_id: str,
    punch_type: str,
    observed_at: datetime,
    source: str = "web",
    idempotency_key: str | None = None,
) -> WFAttendancePunch:
    if idempotency_key:
        dup = (
            await db.execute(select(WFAttendancePunch).where(WFAttendancePunch.idempotency_key == idempotency_key))
        ).scalar_one_or_none()
        if dup:
            return dup

    punch = WFAttendancePunch(
        tenant_id=tenant_id,
        employee_id=employee_id,
        punch_type=punch_type,
        observed_at=observed_at,
        source=source,
        idempotency_key=idempotency_key,
    )
    db.add(punch)

    if punch_type == "check_in":
        db.add(
            WFAttendanceSession(
                tenant_id=tenant_id,
                employee_id=employee_id,
                work_date=observed_at.date(),
                check_in_at=observed_at,
                status="open",
            )
        )
    elif punch_type == "check_out":
        sess = (
            await db.execute(
                select(WFAttendanceSession)
                .where(
                    WFAttendanceSession.tenant_id == tenant_id,
                    WFAttendanceSession.employee_id == employee_id,
                    WFAttendanceSession.status == "open",
                )
                .order_by(WFAttendanceSession.check_in_at.desc())
            )
        ).scalars().first()
        if sess:
            sess.check_out_at = observed_at
            cin = sess.check_in_at if sess.check_in_at.tzinfo else sess.check_in_at.replace(tzinfo=timezone.utc)
            cout = observed_at if observed_at.tzinfo else observed_at.replace(tzinfo=timezone.utc)
            sess.net_worked_minutes = max(0, int((cout - cin).total_seconds() // 60))
            sess.status = "closed"

    await db.flush()
    return punch


async def finalize_payroll_snapshot(
    db: AsyncSession,
    *,
    tenant_id: str,
    employee_id: str,
    legal_entity_id: str,
    period_start: date,
    period_end: date,
    idempotency_key: str,
    actor_id: str,
) -> WFPayrollSnapshot:
    existing = (
        await db.execute(
            select(WFPayrollSnapshot).where(
                WFPayrollSnapshot.tenant_id == tenant_id,
                WFPayrollSnapshot.employee_id == employee_id,
                WFPayrollSnapshot.period_start == period_start,
                WFPayrollSnapshot.period_end == period_end,
                WFPayrollSnapshot.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()
    if existing:
        return existing

    # Block if unresolved workforce exceptions exist
    open_exc = (
        await db.execute(
            select(WFException).where(
                WFException.tenant_id == tenant_id,
                WFException.employee_id == employee_id,
                WFException.status.in_(["open", "assigned"]),
            )
        )
    ).scalars().first()
    if open_exc:
        raise HTTPException(status_code=409, detail="Unresolved workforce exception blocks payroll snapshot finalization")

    shifts = (
        await db.execute(
            select(WFShiftAssignment).where(
                WFShiftAssignment.tenant_id == tenant_id,
                WFShiftAssignment.employee_id == employee_id,
                WFShiftAssignment.work_date >= period_start,
                WFShiftAssignment.work_date <= period_end,
            )
        )
    ).scalars().all()
    scheduled_minutes = sum(s.net_scheduled_minutes for s in shifts)

    sessions = (
        await db.execute(
            select(WFAttendanceSession).where(
                WFAttendanceSession.tenant_id == tenant_id,
                WFAttendanceSession.employee_id == employee_id,
                WFAttendanceSession.work_date >= period_start,
                WFAttendanceSession.work_date <= period_end,
                WFAttendanceSession.status == "closed",
            )
        )
    ).scalars().all()
    actual_minutes = sum(s.net_worked_minutes for s in sessions)

    leaves = (
        await db.execute(
            select(WFLeaveRequest).where(
                WFLeaveRequest.tenant_id == tenant_id,
                WFLeaveRequest.employee_id == employee_id,
                WFLeaveRequest.start_date >= period_start,
                WFLeaveRequest.end_date <= period_end,
                WFLeaveRequest.status == "approved",
            )
        )
    ).scalars().all()
    paid_leave_minutes = sum(l.requested_minutes for l in leaves)

    ts = (
        await db.execute(
            select(WFTimesheet).where(
                WFTimesheet.tenant_id == tenant_id,
                WFTimesheet.employee_id == employee_id,
                WFTimesheet.period_start == period_start,
                WFTimesheet.period_end == period_end,
                WFTimesheet.status == "approved",
            )
        )
    ).scalar_one_or_none()
    allocated_minutes = 0
    if ts:
        entries = (
            await db.execute(select(WFTimesheetEntry).where(WFTimesheetEntry.timesheet_id == ts.id))
        ).scalars().all()
        allocated_minutes = sum(e.allocated_minutes for e in entries)

    payload = {
        "scheduled_minutes": scheduled_minutes,
        "actual_worked_minutes": actual_minutes,
        "paid_leave_minutes": paid_leave_minutes,
        "approved_timesheet_allocated_minutes": allocated_minutes,
        "payable_minutes": actual_minutes + paid_leave_minutes,
        "note": "timesheet_allocated_minutes is informational/cost-allocation only and not additive to payable_minutes",
    }
    snap = WFPayrollSnapshot(
        tenant_id=tenant_id,
        employee_id=employee_id,
        legal_entity_id=legal_entity_id,
        period_start=period_start,
        period_end=period_end,
        idempotency_key=idempotency_key,
        payload=payload,
        calculation_trace={"shift_count": len(shifts), "session_count": len(sessions), "leave_count": len(leaves)},
        finalized_by=actor_id,
    )
    db.add(snap)
    await db.flush()
    return snap
