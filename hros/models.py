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
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from payroll.models import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid4())


# ---------------------------------------------------------------------------
# A. Core HR
# ---------------------------------------------------------------------------

class HRDepartment(Base):
    __tablename__ = "hr_departments"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_hr_dept_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    parent_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    head_employee_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class HRDesignation(Base):
    __tablename__ = "hr_designations"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_hr_desig_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    grade: Mapped[str] = mapped_column(String(32), nullable=False, default="G1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class HREmployee(Base):
    __tablename__ = "hr_employees"
    __table_args__ = (UniqueConstraint("tenant_id", "employee_code", name="uq_hr_emp_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    employee_code: Mapped[str] = mapped_column(String(64), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    department_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    designation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    manager_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    employment_type: Mapped[str] = mapped_column(String(32), nullable=False, default="full_time")
    country_code: Mapped[str] = mapped_column(String(2), nullable=False, default="US")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")  # active|notice|alumni|terminated
    hire_date: Mapped[date] = mapped_column(Date, nullable=False)
    exit_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# B. Recruitment & Onboarding
# ---------------------------------------------------------------------------

class HRRequisition(Base):
    __tablename__ = "hr_requisitions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    department_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    headcount: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")  # draft|approved|open|closed
    approved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class HRApplication(Base):
    __tablename__ = "hr_applications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    requisition_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_requisitions.id"), nullable=False)
    candidate_email: Mapped[str] = mapped_column(String(255), nullable=False)
    candidate_name: Mapped[str] = mapped_column(String(200), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="applied")  # applied|interview|offered|hired|rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class HROfferLetter(Base):
    __tablename__ = "hr_offer_letters"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    application_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_applications.id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    salary_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")  # draft|approved|accepted|withdrawn|expired
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class HROnboardingCase(Base):
    __tablename__ = "hr_onboarding_cases"
    __table_args__ = (UniqueConstraint("tenant_id", "offer_id", name="uq_hr_onb_offer"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    offer_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_offer_letters.id"), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employees.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="in_progress")  # in_progress|completed
    tasks: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# C. Expenses, Assets, Ethics/POSH, Exit & Settlement
# ---------------------------------------------------------------------------

class HRExpenseClaim(Base):
    __tablename__ = "hr_expense_claims"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(36), nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="submitted")  # submitted|approved|paid|reconciling
    provider_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class HREthicsCase(Base):
    __tablename__ = "hr_ethics_cases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    reporter_employee_id: Mapped[str] = mapped_column(String(36), nullable=False)
    implicated_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="grievance")
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class HRResignation(Base):
    __tablename__ = "hr_resignations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employees.id"), nullable=False)
    last_working_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="submitted")  # submitted|accepted|completed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class HRFinalSettlement(Base):
    __tablename__ = "hr_final_settlements"
    __table_args__ = (UniqueConstraint("tenant_id", "resignation_id", name="uq_hr_fnf_resig"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    resignation_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_resignations.id"), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(36), nullable=False)
    net_payable: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="finalized")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# D. AI HR Orchestrator & Universal Workflow
# ---------------------------------------------------------------------------

class HRWorkflowInstance(Base):
    __tablename__ = "hr_workflow_instances"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    workflow_type: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_role: Mapped[str] = mapped_column(String(64), nullable=False)
    action_class: Mapped[str] = mapped_column(String(32), nullable=False)  # READ_ONLY|DRAFT_ONLY|APPROVAL_REQUIRED|RESTRICTED_HUMAN_ONLY
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending_approval")  # pending_approval|executed|denied
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
