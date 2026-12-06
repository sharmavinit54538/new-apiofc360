"""Add non-payable simulation batches."""
from alembic import op
import sqlalchemy as sa
revision='p2_0002'
down_revision='p2_0001'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('p2_simulations',sa.Column('id',sa.String(36),primary_key=True),sa.Column('tenant_id',sa.String(80),nullable=False),sa.Column('entity_id',sa.String(36),nullable=False),sa.Column('created_by',sa.String(100),nullable=False),sa.Column('reviewed_by',sa.String(100)),sa.Column('request_key',sa.String(100),nullable=False),sa.Column('input_hash',sa.String(64),nullable=False),sa.Column('result_hash',sa.String(64)),sa.Column('snapshot',sa.JSON,nullable=False),sa.Column('result',sa.JSON),sa.Column('payment',sa.JSON),sa.Column('reconciliation',sa.JSON),sa.Column('events',sa.JSON,nullable=False),sa.Column('status',sa.String(30),nullable=False),sa.Column('version',sa.Integer,nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),sa.ForeignKeyConstraint(['tenant_id','entity_id'],['p2_legal_entities.tenant_id','p2_legal_entities.id']),sa.UniqueConstraint('tenant_id','request_key',name='uq_p2_sim_request'),sa.CheckConstraint('version >= 1',name='ck_p2_sim_version'),sa.CheckConstraint("status IN ('DRAFT','VALIDATED','CALCULATED','REVIEW_PENDING','SIM_APPROVED','SIM_LOCKED','SIM_PAYMENT_PENDING','SIM_RECONCILED','SIM_CLOSED','REJECTED','CANCELLED')",name='ck_p2_sim_status'))
    op.create_index('ix_p2_sim_entity','p2_simulations',['tenant_id','entity_id'])

def downgrade():
    op.drop_table('p2_simulations')
