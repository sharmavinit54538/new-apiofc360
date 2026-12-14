"""Organization onboarding statutory identifiers and file metadata

Revision ID: p2_0007_onboarding_statutory
Revises: p2_0006_iam_auth_hardening
Create Date: 2026-12-14
"""
from alembic import op
import sqlalchemy as sa

revision = "p2_0007_onboarding_statutory"
down_revision = "p2_0006_iam_auth_hardening"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("entity_type", sa.String(64), nullable=False, server_default=""))
    op.add_column("organizations", sa.Column("onboarding_status", sa.String(32), nullable=False, server_default="NOT_STARTED"))

    op.create_table(
        "organization_statutory_identifiers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("jurisdiction_code", sa.String(32), nullable=False, server_default=""),
        sa.Column("identifier_type", sa.String(64), nullable=False),
        sa.Column("identifier_value", sa.String(255), nullable=False),
        sa.Column("verification_status", sa.String(32), nullable=False, server_default="FORMAT_VALIDATED"),
        sa.Column("schema_version", sa.String(16), nullable=False, server_default="1.0"),
        sa.Column("effective_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expiry_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("updated_by", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "country_code", "entity_type", "identifier_type", name="uq_org_stat_id"),
    )
    op.create_index("ix_org_stat_tenant", "organization_statutory_identifiers", ["tenant_id"])

    op.create_table(
        "organization_files",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_kind", sa.String(32), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False, unique=True),
        sa.Column("sha256_digest", sa.String(64), nullable=False),
        sa.Column("is_private", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("uploaded_by", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "file_kind", name="uq_org_file_tenant_kind"),
    )
    op.create_index("ix_org_files_tenant", "organization_files", ["tenant_id"])


def downgrade() -> None:
    op.drop_index("ix_org_files_tenant", table_name="organization_files")
    op.drop_table("organization_files")
    op.drop_index("ix_org_stat_tenant", table_name="organization_statutory_identifiers")
    op.drop_table("organization_statutory_identifiers")
    op.drop_column("organizations", "onboarding_status")
    op.drop_column("organizations", "entity_type")
