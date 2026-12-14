"""IAM auth hardening: org onboarding, user profile, membership & invitation metadata

Revision ID: p2_0006_iam_auth_hardening
Revises: p2_0005_hros_platform
Create Date: 2026-12-14
"""
from alembic import op
import sqlalchemy as sa

revision = "p2_0006_iam_auth_hardening"
down_revision = "p2_0005_hros_platform"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("industry", sa.String(100), nullable=False, server_default=""))
    op.add_column("organizations", sa.Column("organization_size", sa.String(50), nullable=False, server_default=""))
    op.add_column("organizations", sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"))
    op.add_column("organizations", sa.Column("website", sa.String(255), nullable=False, server_default=""))
    op.add_column("organizations", sa.Column("onboarding_completed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("organizations", sa.Column("onboarding_data", sa.JSON(), nullable=False, server_default="{}"))

    op.add_column("users", sa.Column("first_name", sa.String(100), nullable=False, server_default=""))
    op.add_column("users", sa.Column("last_name", sa.String(100), nullable=False, server_default=""))
    op.add_column("users", sa.Column("phone", sa.String(32), nullable=False, server_default=""))

    op.add_column("organization_memberships", sa.Column("department", sa.String(100), nullable=False, server_default=""))
    op.add_column("organization_memberships", sa.Column("reporting_manager_id", sa.String(36), nullable=True))

    op.add_column("user_invitations", sa.Column("first_name", sa.String(100), nullable=False, server_default=""))
    op.add_column("user_invitations", sa.Column("last_name", sa.String(100), nullable=False, server_default=""))
    op.add_column("user_invitations", sa.Column("department", sa.String(100), nullable=False, server_default=""))
    op.add_column("user_invitations", sa.Column("reporting_manager_id", sa.String(36), nullable=True))


def downgrade() -> None:
    op.drop_column("user_invitations", "reporting_manager_id")
    op.drop_column("user_invitations", "department")
    op.drop_column("user_invitations", "last_name")
    op.drop_column("user_invitations", "first_name")

    op.drop_column("organization_memberships", "reporting_manager_id")
    op.drop_column("organization_memberships", "department")

    op.drop_column("users", "phone")
    op.drop_column("users", "last_name")
    op.drop_column("users", "first_name")

    op.drop_column("organizations", "onboarding_data")
    op.drop_column("organizations", "onboarding_completed")
    op.drop_column("organizations", "website")
    op.drop_column("organizations", "timezone")
    op.drop_column("organizations", "organization_size")
    op.drop_column("organizations", "industry")
