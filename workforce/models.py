from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import uuid4
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from payroll.models import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid4())


# ---------------------------------------------------------------------------
# 1. Shared Workforce Foundation
# ---------------------------------------------------------------------------

class WFCalendar(Base):
    __tablename__ = "wf_calendars"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_wf_cal_tenant_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    weekly_off_days: Mapped[list] = mapped_column(JSON, nullable=False, default=lambda: [5, 6])
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WFHoliday(Base):
    __tablename__ = "wf_holidays"
    __table_args__ = (UniqueConstraint("calendar_id", "holiday_date", name="uq_wf_holiday_cal_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    calendar_id: Mapped[str] = mapped_column(String(36), ForeignKey("wf_calendars.id", ondelete="CASCADE"), nullable=False)
    holiday_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_paid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class WFWorkLocation(Base):
    __tablename__ = "wf_work_locations"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_wf_loc_tenant_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    latitude: Mapped[float | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[float | None] = mapped_column(Numeric(9, 6), nullable=True)
    geofence_radius_meters: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WFJurisdictionPack(Base):
    __tablename__ = "wf_jurisdiction_packs"
    __table_args__ = (UniqueConstraint("country_code", "rule_family", "version", name="uq_wf_jpack_ver"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False, index=True)
    sub_jurisdiction: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rule_family: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")  # draft|approved|effective|retired
    regulatory_source: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    rules_payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# 2. Shift Management
# ---------------------------------------------------------------------------

class WFShiftDefinition(Base):
    __tablename__ = "wf_shift_definitions"
    __table_args__ = (UniqueConstraint("tenant_id", "code", "version", name="uq_wf_shift_code_ver"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    shift_type: Mapped[str] = mapped_column(String(32), nullable=False, default="fixed")  # fixed|flexible|night|split|rotational
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    start_time_local: Mapped[str] = mapped_column(String(8), nullable=False)  # HH:MM
    end_time_local: Mapped[str] = mapped_column(String(8), nullable=False)    # HH:MM
    crosses_midnight: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    unpaid_break_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    paid_break_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    grace_late_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_payable_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    overtime_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    night_allowance_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WFShiftAssignment(Base):
    __tablename__ = "wf_shift_assignments"
    __table_args__ = (Index("ix_wf_shift_assign_emp", "tenant_id", "employee_id", "work_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    shift_definition_id: Mapped[str] = mapped_column(String(36), ForeignKey("wf_shift_definitions.id"), nullable=False)
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_instant: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_instant: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    elapsed_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    net_scheduled_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    dst_resolution: Mapped[str] = mapped_column(String(32), nullable=False, default="standard")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# 3. Roster Management
# ---------------------------------------------------------------------------

class WFRosterPeriod(Base):
    __tablename__ = "wf_roster_periods"
    __table_args__ = (Index("ix_wf_roster_tenant_dates", "tenant_id", "start_date", "end_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")  # draft|submitted|approved|published|locked
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WFRosterPublication(Base):
    __tablename__ = "wf_roster_publications"
    __table_args__ = (UniqueConstraint("roster_id", "version", name="uq_wf_roster_pub_ver"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    roster_id: Mapped[str] = mapped_column(String(36), ForeignKey("wf_roster_periods.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    predecessor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    published_by: Mapped[str] = mapped_column(String(36), nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False, default="initial_publish")
    snapshot_assignments: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    conflicts_overridden: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WFShiftSwap(Base):
    __tablename__ = "wf_shift_swaps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    requester_employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    target_employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    assignment_id: Mapped[str] = mapped_column(String(36), ForeignKey("wf_shift_assignments.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")  # pending|approved|rejected
    reviewed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# 4. Leave Management
# ---------------------------------------------------------------------------

class WFLeaveType(Base):
    __tablename__ = "wf_leave_types"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_wf_leave_type_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_paid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, default="minutes")
    allow_negative: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WFLeaveBalance(Base):
    __tablename__ = "wf_leave_balances"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", "leave_type_id", name="uq_wf_leave_bal"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    leave_type_id: Mapped[str] = mapped_column(String(36), ForeignKey("wf_leave_types.id"), nullable=False)
    posted_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reserved_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class WFLeaveLedger(Base):
    __tablename__ = "wf_leave_ledger"
    __table_args__ = (Index("ix_wf_leave_ledger_emp", "tenant_id", "employee_id", "leave_type_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    leave_type_id: Mapped[str] = mapped_column(String(36), ForeignKey("wf_leave_types.id"), nullable=False)
    entry_type: Mapped[str] = mapped_column(String(24), nullable=False)  # credit|debit|expiry|encashment|reversal|adjustment
    minutes_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
    actor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WFLeaveRequest(Base):
    __tablename__ = "wf_leave_requests"
    __table_args__ = (Index("ix_wf_leave_req_emp", "tenant_id", "employee_id", "start_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    leave_type_id: Mapped[str] = mapped_column(String(36), ForeignKey("wf_leave_types.id"), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    requested_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="submitted")  # submitted|approved|rejected|withdrawn|cancelled
    reviewed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reason: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# 5. Attendance Management
# ---------------------------------------------------------------------------

class WFBiometricEnrollment(Base):
    __tablename__ = "wf_biometric_enrollments"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", name="uq_wf_bio_emp"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    consent_granted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    template_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WFAttendancePunch(Base):
    __tablename__ = "wf_attendance_punches"
    __table_args__ = (Index("ix_wf_punch_emp_time", "tenant_id", "employee_id", "observed_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    punch_type: Mapped[str] = mapped_column(String(16), nullable=False)  # check_in|check_out|break_start|break_end
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    server_received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="web")  # web|mobile|qr|device
    location_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    gps_accuracy_meters: Mapped[int | None] = mapped_column(Integer, nullable=True)
    geofence_status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_applicable")
    idempotency_key: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)


class WFAttendanceSession(Base):
    __tablename__ = "wf_attendance_sessions"
    __table_args__ = (Index("ix_wf_att_sess_emp", "tenant_id", "employee_id", "work_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    check_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    check_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    net_worked_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")  # open|closed|exception|locked


# ---------------------------------------------------------------------------
# 6. Timesheet Management
# ---------------------------------------------------------------------------

class WFTimesheet(Base):
    __tablename__ = "wf_timesheets"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_id", "period_start", "period_end", name="uq_wf_ts_emp_period"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")  # draft|submitted|approved|rejected|locked|closed
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    approved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WFTimesheetEntry(Base):
    __tablename__ = "wf_timesheet_entries"
    __table_args__ = (Index("ix_wf_ts_entry_sheet", "timesheet_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    timesheet_id: Mapped[str] = mapped_column(String(36), ForeignKey("wf_timesheets.id", ondelete="CASCADE"), nullable=False)
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    project_code: Mapped[str] = mapped_column(String(64), nullable=False)
    task_code: Mapped[str] = mapped_column(String(64), nullable=False, default="GENERAL")
    billable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    allocated_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# 7. Reconciliation & Payroll Snapshots
# ---------------------------------------------------------------------------

class WFException(Base):
    __tablename__ = "wf_exceptions"
    __table_args__ = (Index("ix_wf_exc_tenant_emp", "tenant_id", "employee_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    exception_type: Mapped[str] = mapped_column(String(64), nullable=False)  # leave_punch_overlap|missing_punch|etc
    conflict_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")  # open|assigned|resolved|approved|closed
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    resolved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    resolution_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WFPayrollSnapshot(Base):
    __tablename__ = "wf_payroll_snapshots"
    __table_args__ = (
        UniqueConstraint("tenant_id", "employee_id", "period_start", "period_end", "idempotency_key", name="uq_wf_snap_idem"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    legal_entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False, default="1.0")
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="finalized")  # finalized|delivered|locked
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    calculation_trace: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    finalized_by: Mapped[str] = mapped_column(String(36), nullable=False)
    finalized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WFPayrollAdjustment(Base):
    __tablename__ = "wf_payroll_adjustments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    original_snapshot_id: Mapped[str] = mapped_column(String(36), ForeignKey("wf_payroll_snapshots.id"), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(64), nullable=False)
    delta_payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    approved_by: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
