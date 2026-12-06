from uuid import uuid4
from datetime import datetime
from sqlalchemy import String, DateTime, Numeric, JSON, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Index, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase): pass
class Entity(Base):
    __tablename__='p2_legal_entities'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=lambda:str(uuid4()))
    tenant_id: Mapped[str]=mapped_column(String(80),nullable=False,index=True)
    name: Mapped[str]=mapped_column(String(200))
    country: Mapped[str]=mapped_column(String(2))
    currency: Mapped[str]=mapped_column(String(3))
    __table_args__=(UniqueConstraint('tenant_id','id',name='uq_p2_entity_tenant_id'),)

class Run(Base):
    __tablename__='p2_preview_runs'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=lambda:str(uuid4()))
    tenant_id: Mapped[str]=mapped_column(String(80),nullable=False)
    entity_id: Mapped[str]=mapped_column(String(36),nullable=False)
    created_by: Mapped[str]=mapped_column(String(100))
    request_key: Mapped[str]=mapped_column(String(100))
    input_hash: Mapped[str]=mapped_column(String(64))
    snapshot: Mapped[dict]=mapped_column(JSON,nullable=False)
    result: Mapped[dict|None]=mapped_column(JSON,nullable=True)
    status: Mapped[str]=mapped_column(String(20),default='DRAFT')
    version: Mapped[int]=mapped_column(default=1)
    gross: Mapped[object|None]=mapped_column(Numeric(38,6),nullable=True)
    net: Mapped[object|None]=mapped_column(Numeric(38,6),nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    __table_args__=(ForeignKeyConstraint(['tenant_id','entity_id'],['p2_legal_entities.tenant_id','p2_legal_entities.id']),UniqueConstraint('tenant_id','request_key',name='uq_p2_run_request'),UniqueConstraint('tenant_id','id',name='uq_p2_run_tenant_id'),CheckConstraint("status IN ('DRAFT','VALIDATED','CALCULATED')",name='ck_p2_preview_status'),CheckConstraint('net IS NULL OR (net >= 0 AND gross >= net)',name='ck_p2_preview_amounts'),Index('ix_p2_run_entity','tenant_id','entity_id','created_at'))

class Audit(Base):
    __tablename__='p2_audit_events'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=lambda:str(uuid4()))
    tenant_id: Mapped[str]=mapped_column(String(80),index=True)
    run_id: Mapped[str]=mapped_column(String(36))
    actor: Mapped[str]=mapped_column(String(100))
    action: Mapped[str]=mapped_column(String(40))
    state_hash: Mapped[str]=mapped_column(String(64))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    __table_args__=(ForeignKeyConstraint(['tenant_id','run_id'],['p2_preview_runs.tenant_id','p2_preview_runs.id']),)

class Simulation(Base):
    __tablename__='p2_simulations'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=lambda:str(uuid4()))
    tenant_id: Mapped[str]=mapped_column(String(80),nullable=False)
    entity_id: Mapped[str]=mapped_column(String(36),nullable=False)
    created_by: Mapped[str]=mapped_column(String(100))
    reviewed_by: Mapped[str|None]=mapped_column(String(100))
    request_key: Mapped[str]=mapped_column(String(100))
    input_hash: Mapped[str]=mapped_column(String(64))
    result_hash: Mapped[str|None]=mapped_column(String(64))
    snapshot: Mapped[dict]=mapped_column(JSON,nullable=False)
    result: Mapped[dict|None]=mapped_column(JSON)
    payment: Mapped[dict|None]=mapped_column(JSON)
    reconciliation: Mapped[dict|None]=mapped_column(JSON)
    events: Mapped[list]=mapped_column(JSON,nullable=False)
    status: Mapped[str]=mapped_column(String(30))
    version: Mapped[int]=mapped_column()
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    __table_args__=(ForeignKeyConstraint(['tenant_id','entity_id'],['p2_legal_entities.tenant_id','p2_legal_entities.id']),UniqueConstraint('tenant_id','request_key',name='uq_p2_sim_request'),CheckConstraint('version >= 1',name='ck_p2_sim_version'),CheckConstraint("status IN ('DRAFT','VALIDATED','CALCULATED','REVIEW_PENDING','SIM_APPROVED','SIM_LOCKED','SIM_PAYMENT_PENDING','SIM_RECONCILED','SIM_CLOSED','REJECTED','CANCELLED')",name='ck_p2_sim_status'),Index('ix_p2_sim_entity','tenant_id','entity_id'))
