-- 001: Enterprise multi-tenant DID routing and high-volume query indexes (PostgreSQL / SQLite reference)
ALTER TABLE agent_configurations ADD COLUMN IF NOT EXISTS inbound_phone_number VARCHAR(32) DEFAULT '';
CREATE INDEX IF NOT EXISTS ix_calls_tenant_started ON calls (tenant_id, started_at);
CREATE INDEX IF NOT EXISTS ix_calls_tenant_status ON calls (tenant_id, status);
CREATE INDEX IF NOT EXISTS ix_orders_tenant_created ON orders (tenant_id, created_at);
CREATE INDEX IF NOT EXISTS ix_tickets_tenant_status_priority ON support_tickets (tenant_id, status, priority);
