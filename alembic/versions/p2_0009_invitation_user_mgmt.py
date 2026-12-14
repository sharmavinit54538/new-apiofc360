"""Add metadata_payload to user_invitations for 19-role invitation context

Revision ID: p2_0009_invitation_user_mgmt
Revises: p2_0008_work_policies
Create Date: 2026-12-14
"""
from alembic import op
import sqlalchemy as sa

revision = "p2_0009_invitation_user_mgmt"
down_revision = "p2_0008_work_policies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_invitations", sa.Column("metadata_payload", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("user_invitations", "metadata_payload")
