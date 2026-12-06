"""Global Workforce Management tables (Shifts, Rosters, Leave, Attendance, Timesheets, Snapshots)

Revision ID: p2_0004_workforce_management
Revises: p2_0003_iam_enterprise
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa

revision = "p2_0004_workforce_management"
down_revision = "p2_0003_iam_enterprise"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wf_calendars",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("weekly_off_days", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_wf_cal_tenant_code"),
    )
    op.create_table(
        "wf_holidays",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("calendar_id", sa.String(36), sa.ForeignKey("wf_calendars.id", ondelete="CASCADE"), nullable=False),
        sa.Column("holiday_date", sa.Date, nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("is_paid", sa.Boolean, nullable=False),
        sa.UniqueConstraint("calendar_id", "holiday_date", name="uq_wf_holiday_cal_date"),
    )
    op.create_table(
        "wf_work_locations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("latitude", sa.Numeric(9, 6), nullable=True),
        sa.Column("longitude", sa.Numeric(9, 6), nullable=True),
        sa.Column("geofence_radius_meters", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_wf_loc_tenant_code"),
    )
    op.create_table(
        "wf_jurisdiction_packs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("sub_jurisdiction", sa.String(64), nullable=True),
        sa.Column("rule_family", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("regulatory_source", sa.String(255), nullable=False),
        sa.Column("rules_payload", sa.JSON, nullable=False),
        sa.Column("effective_from", sa.Date, nullable=False),
        sa.Column("effective_to", sa.Date, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("country_code", "rule_family", "version", name="uq_wf_jpack_ver"),
    )
    op.create_table(
        "wf_shift_definitions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("shift_type", sa.String(32), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("start_time_local", sa.String(8), nullable=False),
        sa.Column("end_time_local", sa.String(8), nullable=False),
        sa.Column("crosses_midnight", sa.Boolean, nullable=False),
        sa.Column("unpaid_break_minutes", sa.Integer, nullable=False),
        sa.Column("paid_break_minutes", sa.Integer, nullable=False),
        sa.Column("grace_late_minutes", sa.Integer, nullable=False),
        sa.Column("min_payable_minutes", sa.Integer, nullable=False),
        sa.Column("overtime_eligible", sa.Boolean, nullable=False),
        sa.Column("night_allowance_eligible", sa.Boolean, nullable=False),
        sa.Column("effective_from", sa.Date, nullable=False),
        sa.Column("effective_to", sa.Date, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", "version", name="uq_wf_shift_code_ver"),
    )
    op.create_table(
        "wf_shift_assignments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("employee_id", sa.String(64), nullable=False),
        sa.Column("shift_definition_id", sa.String(36), sa.ForeignKey("wf_shift_definitions.id"), nullable=False),
        sa.Column("work_date", sa.Date, nullable=False),
        sa.Column("start_instant", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_instant", sa.DateTime(timezone=True), nullable=False),
        sa.Column("elapsed_minutes", sa.Integer, nullable=False),
        sa.Column("net_scheduled_minutes", sa.Integer, nullable=False),
        sa.Column("dst_resolution", sa.String(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "wf_roster_periods",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("current_version", sa.Integer, nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "wf_roster_publications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("roster_id", sa.String(36), sa.ForeignKey("wf_roster_periods.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("predecessor_id", sa.String(36), nullable=True),
        sa.Column("published_by", sa.String(36), nullable=False),
        sa.Column("reason", sa.String(255), nullable=False),
        sa.Column("snapshot_assignments", sa.JSON, nullable=False),
        sa.Column("conflicts_overridden", sa.JSON, nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("roster_id", "version", name="uq_wf_roster_pub_ver"),
    )
    op.create_table(
        "wf_shift_swaps",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("requester_employee_id", sa.String(64), nullable=False),
        sa.Column("target_employee_id", sa.String(64), nullable=False),
        sa.Column("assignment_id", sa.String(36), sa.ForeignKey("wf_shift_assignments.id"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("reviewed_by", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "wf_leave_types",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("is_paid", sa.Boolean, nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("allow_negative", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_wf_leave_type_code"),
    )
    op.create_table(
        "wf_leave_balances",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("employee_id", sa.String(64), nullable=False),
        sa.Column("leave_type_id", sa.String(36), sa.ForeignKey("wf_leave_types.id"), nullable=False),
        sa.Column("posted_minutes", sa.Integer, nullable=False),
        sa.Column("reserved_minutes", sa.Integer, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "employee_id", "leave_type_id", name="uq_wf_leave_bal"),
    )
    op.create_table(
        "wf_leave_ledger",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("employee_id", sa.String(64), nullable=False),
        sa.Column("leave_type_id", sa.String(36), sa.ForeignKey("wf_leave_types.id"), nullable=False),
        sa.Column("entry_type", sa.String(24), nullable=False),
        sa.Column("minutes_delta", sa.Integer, nullable=False),
        sa.Column("reference_id", sa.String(36), nullable=True),
        sa.Column("idempotency_key", sa.String(100), nullable=True, unique=True),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "wf_leave_requests",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("employee_id", sa.String(64), nullable=False),
        sa.Column("leave_type_id", sa.String(36), sa.ForeignKey("wf_leave_types.id"), nullable=False),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column("requested_minutes", sa.Integer, nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("reviewed_by", sa.String(36), nullable=True),
        sa.Column("reason", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "wf_biometric_enrollments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("employee_id", sa.String(64), nullable=False),
        sa.Column("consent_granted", sa.Boolean, nullable=False),
        sa.Column("template_ref", sa.String(128), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("tenant_id", "employee_id", name="uq_wf_bio_emp"),
    )
    op.create_table(
        "wf_attendance_punches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("employee_id", sa.String(64), nullable=False),
        sa.Column("punch_type", sa.String(16), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("server_received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("location_id", sa.String(36), nullable=True),
        sa.Column("gps_accuracy_meters", sa.Integer, nullable=True),
        sa.Column("geofence_status", sa.String(24), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=True, unique=True),
    )
    op.create_table(
        "wf_attendance_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("employee_id", sa.String(64), nullable=False),
        sa.Column("work_date", sa.Date, nullable=False),
        sa.Column("check_in_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("check_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("net_worked_minutes", sa.Integer, nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
    )
    op.create_table(
        "wf_timesheets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("employee_id", sa.String(64), nullable=False),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("approved_by", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "employee_id", "period_start", "period_end", name="uq_wf_ts_emp_period"),
    )
    op.create_table(
        "wf_timesheet_entries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("timesheet_id", sa.String(36), sa.ForeignKey("wf_timesheets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("work_date", sa.Date, nullable=False),
        sa.Column("project_code", sa.String(64), nullable=False),
        sa.Column("task_code", sa.String(64), nullable=False),
        sa.Column("billable", sa.Boolean, nullable=False),
        sa.Column("allocated_minutes", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "wf_exceptions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("employee_id", sa.String(64), nullable=False),
        sa.Column("exception_type", sa.String(64), nullable=False),
        sa.Column("conflict_minutes", sa.Integer, nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("details", sa.JSON, nullable=False),
        sa.Column("resolved_by", sa.String(36), nullable=True),
        sa.Column("resolution_reason", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "wf_payroll_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("employee_id", sa.String(64), nullable=False),
        sa.Column("legal_entity_id", sa.String(36), nullable=False),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("schema_version", sa.String(16), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("calculation_trace", sa.JSON, nullable=False),
        sa.Column("finalized_by", sa.String(36), nullable=False),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "employee_id", "period_start", "period_end", "idempotency_key", name="uq_wf_snap_idem"),
    )
    op.create_table(
        "wf_payroll_adjustments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("original_snapshot_id", sa.String(36), sa.ForeignKey("wf_payroll_snapshots.id"), nullable=False),
        sa.Column("employee_id", sa.String(64), nullable=False),
        sa.Column("delta_payload", sa.JSON, nullable=False),
        sa.Column("reason", sa.String(255), nullable=False),
        sa.Column("approved_by", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for tbl in [
        "wf_payroll_adjustments",
        "wf_payroll_snapshots",
        "wf_exceptions",
        "wf_timesheet_entries",
        "wf_timesheets",
        "wf_attendance_sessions",
        "wf_attendance_punches",
        "wf_biometric_enrollments",
        "wf_leave_requests",
        "wf_leave_ledger",
        "wf_leave_balances",
        "wf_leave_types",
        "wf_shift_swaps",
        "wf_roster_publications",
        "wf_roster_periods",
        "wf_shift_assignments",
        "wf_shift_definitions",
        "wf_jurisdiction_packs",
        "wf_work_locations",
        "wf_holidays",
        "wf_calendars",
    ]:
        op.drop_table(tbl)
