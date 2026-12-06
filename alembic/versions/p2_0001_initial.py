"""Independent Phase 2 preview schema; never target Phase 1."""
from alembic import op
import sqlalchemy as sa
revision='p2_0001'
down_revision=None
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('p2_legal_entities',sa.Column('id',sa.String(36),primary_key=True),sa.Column('tenant_id',sa.String(80),nullable=False),sa.Column('name',sa.String(200),nullable=False),sa.Column('country',sa.String(2),nullable=False),sa.Column('currency',sa.String(3),nullable=False),sa.UniqueConstraint('tenant_id','id',name='uq_p2_entity_tenant_id'))
    op.create_index('ix_p2_legal_entities_tenant_id','p2_legal_entities',['tenant_id'])
    op.create_table('p2_preview_runs',sa.Column('id',sa.String(36),primary_key=True),sa.Column('tenant_id',sa.String(80),nullable=False),sa.Column('entity_id',sa.String(36),nullable=False),sa.Column('created_by',sa.String(100),nullable=False),sa.Column('request_key',sa.String(100),nullable=False),sa.Column('input_hash',sa.String(64),nullable=False),sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('result',sa.JSON(),nullable=True),sa.Column('status',sa.String(20),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('gross',sa.Numeric(38,6)),sa.Column('net',sa.Numeric(38,6)),sa.Column('created_at',sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),sa.ForeignKeyConstraint(['tenant_id','entity_id'],['p2_legal_entities.tenant_id','p2_legal_entities.id']),sa.UniqueConstraint('tenant_id','request_key',name='uq_p2_run_request'),sa.UniqueConstraint('tenant_id','id',name='uq_p2_run_tenant_id'),sa.CheckConstraint("status IN ('DRAFT','VALIDATED','CALCULATED')",name='ck_p2_preview_status'),sa.CheckConstraint('net IS NULL OR (net >= 0 AND gross >= net)',name='ck_p2_preview_amounts'))
    op.create_index('ix_p2_run_entity','p2_preview_runs',['tenant_id','entity_id','created_at'])
    op.create_table('p2_audit_events',sa.Column('id',sa.String(36),primary_key=True),sa.Column('tenant_id',sa.String(80),nullable=False),sa.Column('run_id',sa.String(36),nullable=False),sa.Column('actor',sa.String(100),nullable=False),sa.Column('action',sa.String(40),nullable=False),sa.Column('state_hash',sa.String(64),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),sa.ForeignKeyConstraint(['tenant_id','run_id'],['p2_preview_runs.tenant_id','p2_preview_runs.id']))
    op.create_index('ix_p2_audit_events_tenant_id','p2_audit_events',['tenant_id'])
    op.execute("""CREATE FUNCTION p2_guard_preview_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.snapshot::text IS DISTINCT FROM OLD.snapshot::text OR NEW.input_hash IS DISTINCT FROM OLD.input_hash OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR NEW.entity_id IS DISTINCT FROM OLD.entity_id OR NEW.created_by IS DISTINCT FROM OLD.created_by OR NEW.request_key IS DISTINCT FROM OLD.request_key OR NEW.id IS DISTINCT FROM OLD.id THEN RAISE EXCEPTION 'immutable preview inputs'; END IF; IF OLD.status = 'CALCULATED' THEN RAISE EXCEPTION 'calculated preview immutable'; END IF; RETURN NEW; END $$""")
    op.execute("CREATE TRIGGER p2_snapshot_guard BEFORE UPDATE ON p2_preview_runs FOR EACH ROW EXECUTE FUNCTION p2_guard_preview_snapshot()")

def downgrade():
    op.drop_table('p2_audit_events'); op.drop_table('p2_preview_runs'); op.drop_table('p2_legal_entities'); op.execute('DROP FUNCTION p2_guard_preview_snapshot()')
