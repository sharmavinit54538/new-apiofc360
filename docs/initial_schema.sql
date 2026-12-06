BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> p2_0001

CREATE TABLE p2_legal_entities (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(80) NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    country VARCHAR(2) NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_p2_entity_tenant_id UNIQUE (tenant_id, id)
);

CREATE INDEX ix_p2_legal_entities_tenant_id ON p2_legal_entities (tenant_id);

CREATE TABLE p2_preview_runs (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(80) NOT NULL, 
    entity_id VARCHAR(36) NOT NULL, 
    created_by VARCHAR(100) NOT NULL, 
    request_key VARCHAR(100) NOT NULL, 
    input_hash VARCHAR(64) NOT NULL, 
    snapshot JSON NOT NULL, 
    result JSON, 
    status VARCHAR(20) NOT NULL, 
    version INTEGER NOT NULL, 
    gross NUMERIC(38, 6), 
    net NUMERIC(38, 6), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(tenant_id, entity_id) REFERENCES p2_legal_entities (tenant_id, id), 
    CONSTRAINT uq_p2_run_request UNIQUE (tenant_id, request_key), 
    CONSTRAINT uq_p2_run_tenant_id UNIQUE (tenant_id, id), 
    CONSTRAINT ck_p2_preview_status CHECK (status IN ('DRAFT','VALIDATED','CALCULATED')), 
    CONSTRAINT ck_p2_preview_amounts CHECK (net IS NULL OR (net >= 0 AND gross >= net))
);

CREATE INDEX ix_p2_run_entity ON p2_preview_runs (tenant_id, entity_id, created_at);

CREATE TABLE p2_audit_events (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(80) NOT NULL, 
    run_id VARCHAR(36) NOT NULL, 
    actor VARCHAR(100) NOT NULL, 
    action VARCHAR(40) NOT NULL, 
    state_hash VARCHAR(64) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(tenant_id, run_id) REFERENCES p2_preview_runs (tenant_id, id)
);

CREATE INDEX ix_p2_audit_events_tenant_id ON p2_audit_events (tenant_id);

CREATE FUNCTION p2_guard_preview_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.snapshot::text IS DISTINCT FROM OLD.snapshot::text OR NEW.input_hash IS DISTINCT FROM OLD.input_hash OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR NEW.entity_id IS DISTINCT FROM OLD.entity_id OR NEW.created_by IS DISTINCT FROM OLD.created_by OR NEW.request_key IS DISTINCT FROM OLD.request_key OR NEW.id IS DISTINCT FROM OLD.id THEN RAISE EXCEPTION 'immutable preview inputs'; END IF; IF OLD.status = 'CALCULATED' THEN RAISE EXCEPTION 'calculated preview immutable'; END IF; RETURN NEW; END $$;

CREATE TRIGGER p2_snapshot_guard BEFORE UPDATE ON p2_preview_runs FOR EACH ROW EXECUTE FUNCTION p2_guard_preview_snapshot();

INSERT INTO alembic_version (version_num) VALUES ('p2_0001') RETURNING alembic_version.version_num;

-- Running upgrade p2_0001 -> p2_0002

CREATE TABLE p2_simulations (
    id VARCHAR(36) NOT NULL, 
    tenant_id VARCHAR(80) NOT NULL, 
    entity_id VARCHAR(36) NOT NULL, 
    created_by VARCHAR(100) NOT NULL, 
    reviewed_by VARCHAR(100), 
    request_key VARCHAR(100) NOT NULL, 
    input_hash VARCHAR(64) NOT NULL, 
    result_hash VARCHAR(64), 
    snapshot JSON NOT NULL, 
    result JSON, 
    payment JSON, 
    reconciliation JSON, 
    events JSON NOT NULL, 
    status VARCHAR(30) NOT NULL, 
    version INTEGER NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(tenant_id, entity_id) REFERENCES p2_legal_entities (tenant_id, id), 
    CONSTRAINT uq_p2_sim_request UNIQUE (tenant_id, request_key), 
    CONSTRAINT ck_p2_sim_version CHECK (version >= 1), 
    CONSTRAINT ck_p2_sim_status CHECK (status IN ('DRAFT','VALIDATED','CALCULATED','REVIEW_PENDING','SIM_APPROVED','SIM_LOCKED','SIM_PAYMENT_PENDING','SIM_RECONCILED','SIM_CLOSED','REJECTED','CANCELLED'))
);

CREATE INDEX ix_p2_sim_entity ON p2_simulations (tenant_id, entity_id);

UPDATE alembic_version SET version_num='p2_0002' WHERE alembic_version.version_num = 'p2_0001';

COMMIT;

