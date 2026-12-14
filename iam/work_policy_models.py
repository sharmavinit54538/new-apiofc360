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
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from payroll.models import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid4())


class OrganizationWorkPolicy(Base):
    __tablename__ = "organization_work_policies"
    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_org_work_policy_tenant"),
        Index("ix_org_work_policies_tenant", "tenant_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    work_week_type: Mapped[str] = mapped_column(String(32), nullable=False, default="standard")
    working_days: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    weekly_off_days: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    alternate_saturday_rule: Mapped[str] = mapped_column(String(32), nullable=False, default="")

    default_shift_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("wf_shift_definitions.id", ondelete="SET NULL"), nullable=True
    )

    financial_year_start_month: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    financial_year_start_day: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    financial_year_timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")

    probation_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    probation_duration: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    probation_unit: Mapped[str] = mapped_column(String(16), nullable=False, default="months")

    effective_from: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    effective_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_by: Mapped[str] = mapped_column(String(36), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class OrganizationWorkPolicyVersion(Base):
    __tablename__ = "organization_work_policy_versions"
    __table_args__ = (
        Index("ix_org_wp_versions_tenant_ver", "tenant_id", "version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    policy_id: Mapped[str] = mapped_column(String(36), ForeignKey("organization_work_policies.id", ondelete="CASCADE"), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    changed_fields: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    actor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
