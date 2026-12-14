"""Organization work policies and version history

Revision ID: p2_0008_work_policies
Revises: p2_0007_onboarding_statutory
Create Date: 2026-12-14
"""
from alembic import op
import sqlalchemy as sa

revision = "p2_0008_work_policies"
down_revision = "p2_0007_onboarding_statutory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organization_work_policies",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("work_week_type", sa.String(32), nullable=False, server_default="standard"),
        sa.Column("working_days", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("weekly_off_days", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("alternate_saturday_rule", sa.String(32), nullable=False, server_default=""),
        sa.Column("default_shift_id", sa.String(36), sa.ForeignKey("wf_shift_definitions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("financial_year_start_month", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("financial_year_start_day", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("financial_year_timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("probation_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("probation_duration", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("probation_unit", sa.String(16), nullable=False, server_default="months"),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_until", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("updated_by", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", name="uq_org_work_policy_tenant"),
    )
    op.create_index("ix_org_work_policies_tenant", "organization_work_policies", ["tenant_id"])

    op.create_table(
        "organization_work_policy_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("policy_id", sa.String(36), sa.ForeignKey("organization_work_policies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("changed_fields", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_org_wp_versions_tenant_ver", "organization_work_policy_versions", ["tenant_id", "version"])


def downgrade() -> None:
    op.drop_index("ix_org_wp_versions_tenant_ver", table_name="organization_work_policy_versions")
    op.drop_table("organization_work_policy_versions")
    op.drop_index("ix_org_work_policies_tenant", table_name="organization_work_policies")
    op.drop_table("organization_work_policies")
