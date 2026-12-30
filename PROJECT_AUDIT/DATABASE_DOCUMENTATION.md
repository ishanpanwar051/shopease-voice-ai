# Database Architecture & Schema Documentation — ShopEase

> **Code vs. Docs Discrepancy:** The docstring at `app/db/models.py:1` states *"Full 22-table multi-tenant SQLAlchemy 2.0 ORM schema"*, whereas introspection of `Base.metadata.tables` verifies **27 relational ORM tables** (22 core SaaS/commerce/voice tables + 5 Phase E1 enterprise security tables: `user_sessions`, `refresh_tokens`, `auth_action_tokens`, `login_attempts`, `webauthn_passkeys`).

---

## 1. Engine & Connection Configuration (`app/db/database.py`)

- **Async Engines:** Primary write/OLTP engine (`get_engine()`) + optional Read Replica (`get_read_engine()` from `DATABASE_READ_URL`, auto-falling back to primary when unset).
- **SQLite vs PostgreSQL:**
  - SQLite (`sqlite+aiosqlite:///...`): `NullPool` (file DBs) / `StaticPool` (`:memory:`), `WAL` journal mode, `synchronous=NORMAL`, `busy_timeout=5000` for high-concurrency async safety without `QueuePool` starvation.
  - PostgreSQL (`postgresql+asyncpg://...`): `pool_size=20`, `max_overflow=30`, `pool_timeout=10`, `pool_recycle=1800`, `statement_timeout=5000ms`. When `USE_PGBOUNCER=true`, disables asyncpg prepared/statement caches (`statement_cache_size=0`, `prepared_statement_cache_size=0`) for transaction pooling compatibility (`infra/db/pgbouncer.ini`).
- **Slow Query Telemetry:** SQLAlchemy `before_cursor_execute` / `after_cursor_execute` event hooks increment `_slow_query_count` and warn when query duration exceeds `250.0ms`.
- **Schema Creation & Versioned Migrations:** `init_db()` runs `Base.metadata.create_all()` followed by `app/db/migrations.py` (`apply_versioned_migrations`), tracking applied revisions (`001_tenant_did_and_composite_indexes`, `002_phase4_ai_latency_cost_metering`) in `schema_migrations` alongside reference SQL DDL under `infra/db/migrations/`.

---

## 2. Entity Relationship Diagram (Core Relationships)

```mermaid
erDiagram
    tenants ||--o{ tenant_members : has
    users ||--o{ tenant_members : belongs_to
    users ||--o{ user_sessions : opens
    user_sessions ||--o{ refresh_tokens : rotates
    users ||--o{ auth_action_tokens : receives
    users ||--o{ webauthn_passkeys : registers
    tenants ||--|| agent_configurations : configures
    tenants ||--|| subscriptions : subscribes
    tenants ||--o{ usage_records : meters
    tenants ||--o{ knowledge_documents : indexes
    tenants ||--o{ customers : owns
    tenants ||--o{ products : stocks
    products ||--o{ product_reviews : receives
    customers ||--o{ orders : places
    orders ||--o{ order_items : contains
    orders ||--|| shipments : tracks
    customers ||--o{ calls : participates
    calls ||--o{ call_transcripts : logs
    calls ||--|| call_summaries : summarizes
    customers ||--o{ support_tickets : files
    support_tickets ||--o{ ticket_messages : threads
    orders ||--o{ return_requests : requests
    return_requests ||--o{ refund_transactions : triggers
    tenants ||--o{ notifications : alerts
    tenants ||--o{ audit_logs : audits
```

---

## 3. Complete 27-Table Inventory

### A. Multi-Tenancy, Enterprise Auth & RBAC (8 Tables)

| Table | PK | Foreign Keys | Key Unique Constraints & Indexes |
| :--- | :--- | :--- | :--- |
| `tenants` | `id` (`VARCHAR(36)`) | — | `ix_tenants_slug` (unique) |
| `users` | `id` (`VARCHAR(36)`) | — | `ix_users_username` (unique), `ix_users_email` (unique); columns include `hashed_password`, `mfa_enabled`, `mfa_secret`, `failed_login_attempts`, `locked_until`, `oauth_provider`, `oauth_subject` |
| `tenant_members` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `user_id -> users.id` | `uq_tenant_user(tenant_id, user_id)`, indexed on `tenant_id`, `user_id` |
| `user_sessions` | `id` (`VARCHAR(36)`) | `tenant_id -> tenants.id`, `user_id -> users.id` | Indexes on `tenant_id`, `user_id`, `is_revoked` |
| `refresh_tokens` | `id` (`VARCHAR(36)`) | `session_id -> user_sessions.id` | `ix_refresh_tokens_token_hash` (unique), indexes on `family_id`, `session_id` |
| `auth_action_tokens` | `id` (`INTEGER`) | `user_id -> users.id` | `ix_auth_action_tokens_token_hash` (unique), indexes on `user_id`, `purpose` |
| `login_attempts` | `id` (`INTEGER`) | None (`tenant_id`, `user_id` nullable strings) | Indexes on `tenant_id`, `user_id` |
| `webauthn_passkeys` | `id` (`INTEGER`) | `user_id -> users.id` | `ix_webauthn_passkeys_credential_id` (unique), `ix_webauthn_passkeys_user_id` *(Registered only — unused at login!)* |

### B. E-Commerce CRM, Catalog & Fulfillment (7 Tables)

| Table | PK | Foreign Keys | Unique & Composite Indexes |
| :--- | :--- | :--- | :--- |
| `customers` | `id` (`INTEGER`) | `tenant_id -> tenants.id` | `uq_tenant_customer_phone(tenant_id, phone)`, indexed on `tenant_id`, `phone` |
| `products` | `id` (`INTEGER`) | `tenant_id -> tenants.id` | `uq_tenant_product_sku(tenant_id, sku)`, indexed on `tenant_id`, `sku` |
| `product_reviews` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `product_id -> products.id` | Indexed on `tenant_id`, `product_id` |
| `orders` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `customer_id -> customers.id` | `uq_tenant_order_number(tenant_id, order_number)`, composite `ix_orders_tenant_status_created(tenant_id, status, created_at)` |
| `order_items` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `order_id -> orders.id`, `product_id -> products.id` | Indexed on `tenant_id`, `order_id` |
| `shipments` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `order_id -> orders.id` | `order_id` (unique), `tracking_number` (unique **globally** across tenants!), indexed on `tenant_id`, `status` |
| `return_requests` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `order_id -> orders.id`, `customer_id -> customers.id` | Indexed on `tenant_id`, `order_id`, `customer_id`, `status` |

### C. Voice Calls, Tickets, Refunds, Knowledge & SaaS Ops (12 Tables)

| Table | PK | Foreign Keys | Unique & Composite Indexes |
| :--- | :--- | :--- | :--- |
| `calls` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `customer_id -> customers.id`, `assigned_agent_user_id -> users.id` | `call_sid` (unique), composite `ix_calls_tenant_started(tenant_id, started_at)`, `ix_calls_tenant_status(tenant_id, status)` |
| `call_transcripts` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `call_id -> calls.id` | Composite `ix_transcripts_tenant_call_created(tenant_id, call_id, created_at)` |
| `call_summaries` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `call_id -> calls.id` | `call_id` (unique), indexed on `tenant_id`, `primary_intent` |
| `support_tickets` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `customer_id -> customers.id`, `order_id -> orders.id`, `call_id -> calls.id`, `assigned_to_user_id -> users.id` | `ticket_number` (unique), composite `ix_tickets_tenant_status_priority(tenant_id, status, priority)` |
| `ticket_messages` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `ticket_id -> support_tickets.id` | Indexed on `tenant_id`, `ticket_id` |
| `refund_transactions` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `return_request_id -> return_requests.id`, `order_id -> orders.id`, `customer_id -> customers.id` | Indexed on `tenant_id`, `order_id`, `customer_id`, `status` |
| `knowledge_documents` | `id` (`INTEGER`) | `tenant_id -> tenants.id` | Indexed on `tenant_id` |
| `agent_configurations` | `id` (`INTEGER`) | `tenant_id -> tenants.id` | `tenant_id` (unique) |
| `notifications` | `id` (`INTEGER`) | `tenant_id -> tenants.id`, `user_id -> users.id` | Composite `ix_notifications_tenant_created(tenant_id, created_at)` |
| `audit_logs` | `id` (`INTEGER`) | `tenant_id -> tenants.id` | Composite `ix_audit_logs_tenant_created(tenant_id, created_at)`, indexed on `action` |
| `subscriptions` | `id` (`INTEGER`) | `tenant_id -> tenants.id` | `tenant_id` (unique) |
| `usage_records` | `id` (`INTEGER`) | `tenant_id -> tenants.id` | Composite `ix_usage_tenant_period_metric(tenant_id, period_ym, metric_name)` |

---

## 4. Schema Audit Findings (Unused Columns / Cross-Tenant Constraints / Query Patterns)

1. **Partially Used Table:** `webauthn_passkeys` is written on `POST /auth/passkeys/register` (`2` code references outside `models.py`), never queried for login.
2. **Global Uniqueness Collisions Across Tenants (`app/db/models.py`):**
   - `Shipment.tracking_number` and `SupportTicket.ticket_number` and `CallRecord.call_sid` are globally unique (`unique=True`), unlike `Order.order_number` / `Customer.phone` / `Product.sku` which properly use composite tenant `UniqueConstraint(tenant_id, ...)`. If Tenant A and Tenant B create orders or tickets colliding on `tracking_number` or `ticket_number`, DB `IntegrityError` will reject Tenant B.
3. **Full Table Scans on Tenant Analytics & Local RAG (`analytics_automation_api.py` & `rag_service.py`):**
   - `get_ai_analytics_insights` loads **all** `CallRecord`, `CallSummary`, and `SupportTicket` rows for the tenant into Python RAM instead of SQL `GROUP BY` aggregations.
   - `search_knowledge` (local fallback) loads **every** `KnowledgeDocument` row (`content_text`) for the tenant into RAM and recomputes chunking + `_hashed_embedding` on every search request.
4. **Database Session Dependency Coupling (`app/routes/support_ai_api.py` / `commerce_api.py`):** Read-heavy list routes (`/api/orders`, `/api/customers`, `/api/tickets`, `/api/knowledge`) inject primary `get_db` instead of `get_read_db` (`get_read_db` is only used on `/analytics`, `/analytics/ai-insights`, `/billing`, `/audit-logs`).
5. **Partitioning Script Detached (`infra/db/postgres_partitioning.sql`):** Defines standalone `calls_partitioned`, `call_transcripts_partitioned`, `audit_logs_partitioned` tables rather than converting the active ORM tables `calls`, `call_transcripts`, `audit_logs`.
