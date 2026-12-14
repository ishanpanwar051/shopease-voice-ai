-- ShopEase Enterprise PostgreSQL Partitioning & Indexing DDL (High-Volume Tables)
-- Partition key: monthly RANGE (created_at / started_at) + tenant-aware composite indexes.
-- Future Sharding Strategy (when primary single-node writes exceed capacity):
--   Consistent hash / Citus distribution on tenant_id (UUID) for calls, transcripts, orders, audit_logs.

CREATE TABLE IF NOT EXISTS calls_partitioned (
    id BIGSERIAL,
    tenant_id VARCHAR(36) NOT NULL,
    call_sid VARCHAR(64) NOT NULL,
    direction VARCHAR(16) NOT NULL DEFAULT 'inbound',
    status VARCHAR(32) NOT NULL DEFAULT 'in_progress',
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    resolved_by_ai BOOLEAN NOT NULL DEFAULT TRUE,
    handoff_required BOOLEAN NOT NULL DEFAULT FALSE,
    language VARCHAR(16) NOT NULL DEFAULT 'en-IN',
    summary TEXT NOT NULL DEFAULT '',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ NULL,
    PRIMARY KEY (id, started_at)
) PARTITION BY RANGE (started_at);

CREATE INDEX IF NOT EXISTS ix_calls_part_tenant_started
    ON calls_partitioned (tenant_id, started_at DESC);

CREATE TABLE IF NOT EXISTS calls_p_2026_12 PARTITION OF calls_partitioned
    FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');
CREATE TABLE IF NOT EXISTS calls_p_2027_01 PARTITION OF calls_partitioned
    FOR VALUES FROM ('2027-01-01') TO ('2027-02-01');

CREATE TABLE IF NOT EXISTS call_transcripts_partitioned (
    id BIGSERIAL,
    tenant_id VARCHAR(36) NOT NULL,
    call_id BIGINT NOT NULL,
    speaker VARCHAR(16) NOT NULL,
    agent_name VARCHAR(64) NOT NULL DEFAULT 'supervisor',
    text TEXT NOT NULL,
    language VARCHAR(16) NOT NULL DEFAULT 'en-IN',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);

CREATE INDEX IF NOT EXISTS ix_transcripts_part_tenant_call
    ON call_transcripts_partitioned (tenant_id, call_id, created_at);

CREATE TABLE IF NOT EXISTS call_transcripts_p_2026_12 PARTITION OF call_transcripts_partitioned
    FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');

CREATE TABLE IF NOT EXISTS audit_logs_partitioned (
    id BIGSERIAL,
    tenant_id VARCHAR(36) NOT NULL,
    actor_user_id VARCHAR(36) NULL,
    actor_name VARCHAR(120) NOT NULL DEFAULT 'system',
    action VARCHAR(80) NOT NULL,
    resource_type VARCHAR(64) NOT NULL DEFAULT '',
    resource_id VARCHAR(64) NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);

CREATE INDEX IF NOT EXISTS ix_audit_part_tenant_created
    ON audit_logs_partitioned (tenant_id, created_at DESC);

CREATE TABLE IF NOT EXISTS audit_logs_p_2026_12 PARTITION OF audit_logs_partitioned
    FOR VALUES FROM ('2026-12-01') TO ('2027-01-01');
