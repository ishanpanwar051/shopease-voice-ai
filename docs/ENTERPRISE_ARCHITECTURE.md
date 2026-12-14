# ShopEase Enterprise-Grade Scalability, Security & High Availability Architecture

> **Capacity Engineering Note:** Supporting 10M+ registered accounts is a storage, indexing, and auth lifecycle problem; supporting thousands to hundreds of thousands of **concurrent** users and simultaneous voice calls requires horizontal stateless compute, PgBouncer connection pooling, PostgreSQL read replicas, Redis clustering, async AI/voice queues, and verified load/failure tests. ShopEase makes **zero unproven concurrency claims** — every tier scales based on measured k6/Locust benchmarks and provider quota limits.

---

## 0. Current Codebase Gap Analysis (`D:\calling-agent`)

An audit of the current Phase 1–6 codebase identified these concrete bottlenecks and security risks that must be remediated step by step:

| Area | Current Implementation (`D:\calling-agent`) | Enterprise Risk / Bottleneck | Remediation Target |
| :--- | :--- | :--- | :--- |
| **Token Storage** | `web/src/lib/api.ts` (`localStorage.getItem('shopease_saas_jwt')`) & `frontend/src/api.js` | XSS scripts can steal long-lived (8h) bearer JWTs from `localStorage`. | Move refresh/session tokens to `HttpOnly; Secure; SameSite=Lax` cookies + short-lived access tokens (`15m`) + CSRF protection. |
| **Auth Lifecycle** | `app/routes/auth.py` & `app/services/auth_service.py` (username/email + password only, 4 roles) | Missing email verification, forgot/reset password, refresh token rotation + reuse detection, server session revocation, lockout throttling, OAuth/MFA/passkeys, and 7-role RBAC permissions. | `UserSession`, `RefreshTokenFamily`, `EmailVerificationToken`, `PasswordResetToken`, `MFASecret`, `LoginAttempt` tables + Argon2id/bcrypt + permission matrix. |
| **Voice Audio Cache** | `app/services/tts_service.py` (`_AUDIO_CLIPS` in-memory dict) | **Breaks horizontal scaling**: Instance B returns `404` when Twilio requests audio synthesized on Instance A. | Store audio clips, recordings, and PDFs in S3/MinIO object storage (or Redis binary fallback locally) served via signed expiring URLs. |
| **Redis Resilience** | `app/services/state_store.py` (`self._redis_unavailable = True`) | Sticky boolean disables Redis permanently for process lifetime after one transient network blip. | Timed circuit breaker with half-open probe, cache stampede lock (`SET NX PX`), versioned cache keys, and memory monitoring. |
| **Rate Limiting & DDoS** | `app/middleware/security.py` (single global `60 RPM` per IP) | Legitimate users behind shared office/mobile NAT get throttled; brute-force attackers can rotate IPs against one account. | Dual IP + Account/Tenant rate limits, login backoff lockout, CSP/HSTS headers, request body size guard (`max_body_bytes`), PII log masking. |
| **Database Scaling** | `app/db/database.py` (single engine URL, basic indexes) | Analytics reads compete with OLTP writes; no read replicas, PgBouncer pool tuning, statement timeouts, composite indexes, or partitioning DDL. | Primary + Read Replica session routing (`get_read_db`), composite `(tenant_id, created_at)` indexes, declarative monthly partitioning scripts, PgBouncer config, Alembic migrations. |
| **AI & Worker Isolation** | Inline LangGraph calls; Celery without DLQ/idempotency | One tenant or stalled LLM request can hog FastAPI worker slots; missing LLM token budgets & provider circuit breakers. | Per-tenant concurrency/token quotas, Gemini -> OpenAI -> Human escalation circuit breaker, Celery exponential backoff + DLQ + idempotency keys, split queue workers. |
| **Observability** | Static JSON `/metrics` in `app/main.py` | No latency percentiles (`P95/P99`), DB slow-query visibility, token cost metrics, or automated alerts. | Prometheus `/metrics` (`prometheus-client`), OpenTelemetry trace IDs, Grafana dashboards, alert rules, k6/Locust load & chaos suites. |

---

## 1. System Architecture Diagram

Cloud-native, horizontally scalable **modular monolith + specialized async workers** (extracting voice/AI workers independently before introducing full microservices):

```mermaid
flowchart TB
    Users["Web Users / Tenant Admins (Next.js)"] --> CDN["1. CDN & WAF Layer (Cloudflare / CloudFront)"]
    Callers["PSTN / Mobile Callers"] --> Telephony["Twilio / LiveKit Telephony Edge"]

    CDN -->|Static JS/CSS/Images| ObjCDN["Object Storage CDN Origin (S3 / R2)"]
    CDN -->|Dynamic API & SSR| Gateway["2. API Gateway & Load Balancer (ALB / Nginx)"]
    Telephony -->|HTTPS Webhooks & WSS Streams| Gateway

    Gateway -->|Health / Rate Limit / TLS| WebApp["3. Next.js SSR Web Cluster (Auto-Scaled)"]
    Gateway -->|"/api/v1/* & /auth/*"| FastAPI["4. Stateless FastAPI App Cluster"]
    Gateway -->|"/voice/* & /ws/media"| VoiceSvc["5. Voice Processing Service Cluster"]

    FastAPI --> AuthSvc["Auth & RBAC Module (Cookies, MFA, OAuth)"]
    FastAPI --> CoreMod["CRM, Orders, Shipments, Tickets & Billing"]
    FastAPI --> AgentPool["6. AI Agent Orchestrator Pool (Quotas & Circuit Breakers)"]
    VoiceSvc --> AgentPool

    FastAPI --> Redis["7. Redis Cluster (Sessions, Locks, Rate Limits, Cache)"]
    VoiceSvc --> Redis
    FastAPI --> Broker["8. Celery Message Broker (Redis / RabbitMQ)"]
    Broker --> Workers["Async Workers: AI Summary / RAG Embed / Follow-up / Email"]

    FastAPI -->|Writes| PgBouncer["9. PgBouncer Pool -> PostgreSQL Primary"]
    FastAPI -->|Read-Heavy Analytics| PgRead["PostgreSQL Read Replicas"]
    Workers --> PgBouncer
    Workers --> Qdrant["Vector DB (Qdrant Cluster)"]
    VoiceSvc --> ObjStore["10. Encrypted Object Storage (S3 / Signed URLs)"]
    Workers --> ObjStore

    FastAPI --> Obs["11. Monitoring: Prometheus / Grafana / OpenTelemetry / Sentry"]
    VoiceSvc --> Obs
    Workers --> Obs
```

---

## 2. Database Architecture Diagram

PostgreSQL primary + read replicas, PgBouncer transaction pooling, composite tenant-aware indexing, and range partitioning for high-volume append tables:

```mermaid
erDiagram
    TENANTS ||--o{ TENANT_MEMBERS : "owns"
    USERS ||--o{ TENANT_MEMBERS : "belongs_to"
    USERS ||--o{ USER_SESSIONS : "has_active"
    USER_SESSIONS ||--o{ REFRESH_TOKENS : "rotates"
    TENANTS ||--o{ CUSTOMERS : "isolates"
    CUSTOMERS ||--o{ ORDERS : "places"
    ORDERS ||--|| SHIPMENTS : "tracked_by"
    ORDERS ||--o{ RETURN_REQUESTS : "initiates"
    RETURN_REQUESTS ||--o{ REFUND_TRANSACTIONS : "settles"
    TENANTS ||--o{ CALLS : "partitions_by_month"
    CALLS ||--o{ CALL_TRANSCRIPTS : "partitions_by_month"
    CALLS ||--|| CALL_SUMMARIES : "summarizes"
    TENANTS ||--o{ SUPPORT_TICKETS : "tracks"
    TENANTS ||--o{ KNOWLEDGE_DOCUMENTS : "indexes"
    TENANTS ||--o{ AUDIT_LOGS : "partitions_by_month"
    TENANTS ||--o{ USAGE_RECORDS : "partitions_by_month"
    TENANTS ||--|| SUBSCRIPTIONS : "billed_by"
```

### Partitioning, Replication & Indexing Design
- **OLTP vs Analytics Split:** Transactional routes (`/orders`, `/returns`, `/auth`) use `get_write_db()` routed to **PgBouncer -> PostgreSQL Primary** with a `5s` statement timeout. Heavy dashboard aggregations (`/api/v1/analytics/*`, `/audit-logs`) use `get_read_db()` routed to **PostgreSQL Read Replicas** (lag alert > 2s; falls back to primary if replica unavailable).
- **Composite Indexes:** `(tenant_id, created_at DESC)`, `(tenant_id, status, created_at DESC)`, `(tenant_id, phone)`, `(tenant_id, order_number)`.
- **High-Volume Partitioned Tables:** Declarative `PARTITION BY RANGE (created_at)` monthly partitions for `calls`, `call_transcripts`, `audit_logs`, `notifications`, `usage_records`, and `webhook_events`, archived to compressed Parquet/S3 cold storage after retention window.
- **Future Sharding Key:** `tenant_id` (UUID hash/range ring) deferred until single-primary write throughput/storage exceeds vertical/replica limits (e.g., > 5 TB active transactional table).

---

## 3. Authentication Flow Diagram

Zero `localStorage` sensitive tokens — `HttpOnly; Secure; SameSite` cookies, short-lived `15m` JWT access tokens, rotating refresh tokens with reuse theft detection, MFA/OAuth, and instant global revocation:

```mermaid
sequenceDiagram
    actor User
    participant NextJS as "Next.js Web App"
    participant API as "FastAPI Auth Service"
    participant Redis as "Redis Session & Lockout Store"
    participant DB as "PostgreSQL Primary"

    User->>NextJS: Submit Email/Password (or Google OAuth / Passkey)
    NextJS->>API: POST /api/v1/auth/login (Credentials + Device Metadata)
    API->>Redis: Check IP + Account Login Throttle & Lockout
    API->>DB: Verify Argon2id/bcrypt Hash + Record LoginAttempt
    alt MFA Enabled
        API-->>NextJS: 200 MFA_CHALLENGE (Short Challenge Token)
        User->>NextJS: Enter TOTP Code
        NextJS->>API: POST /api/v1/auth/mfa/verify
    end
    API->>DB: Create UserSession + Token Family (hash refresh_token)
    API->>Redis: Cache Active Session ID & Suspicious Device Fingerprint Alert
    API-->>NextJS: Set-Cookie (HttpOnly access_token 15m + HttpOnly refresh_token 7d + readable csrf_token)

    Note over NextJS,API: Refresh Token Rotation & Theft Detection
    NextJS->>API: POST /api/v1/auth/refresh (HttpOnly Cookie + X-CSRF-Token)
    API->>DB: Validate refresh_token_hash + Check "already_used" flag
    alt Refresh Token Reused (Stolen Token!)
        API->>DB: Revoke ENTIRE Token Family & UserSession
        API->>Redis: Blacklist Session & Trigger Security Alert
        API-->>NextJS: 401 Session Revoked (Force Re-Login)
    else Valid Unexpired Refresh Token
        API->>DB: Mark old token used, issue rotated Refresh Token + new 15m Access Token
        API-->>NextJS: Set-Cookie Updated Tokens
    end
```

---

## 4. API Gateway Architecture

```mermaid
flowchart LR
    Internet["Public Internet"] --> WAF["Edge CDN + WAF (DDoS / Bot Filter)"]
    WAF --> GW["API Gateway / ALB"]
    GW --> RL["IP + Account Rate Limit & Body Size Guard"]
    RL --> AuthZ["Cookie / Bearer Auth + CSRF + Role/Permission Check"]
    AuthZ --> Route{"API Version / Path Router"}
    Route -->|"/api/v1/*"| CoreAPI["Stateless App Nodes"]
    Route -->|"/voice/*"| VoiceAPI["Voice Stream Nodes"]
    CoreAPI --> CB["Timeouts + Exponential Retry + Circuit Breaker"]
```

- **Key Protections:** Strict API versioning (`/api/v1/...` with legacy aliases during migration), max request size (`1 MB` JSON, `10 MB` KB PDF uploads), per-route timeouts (`10s` API, `20s` LLM), WAF rule sets, and `/health/live` vs `/health/ready` readiness probes.

---

## 5. Multi-Tenant Isolation Design

Strict isolation enforced across **all 5 persistence and compute boundaries** — never trusting frontend tenant headers alone:

```mermaid
flowchart TD
    Req["Authenticated Request"] --> JWT["Server Verifies JWT Signature + Session Not Revoked"]
    JWT --> TenantCtx["Server Extracts tenant_id & role + Verifies TenantMember in DB"]
    TenantCtx --> API["1. API Layer: Rejects foreign tenant IDs (403/404)"]
    TenantCtx --> DB["2. PostgreSQL: Mandatory WHERE tenant_id = ctx.tenant_id + Optional RLS Policy"]
    TenantCtx --> Cache["3. Redis Cache Keys: tenant:{tenant_id}:resource:{id}"]
    TenantCtx --> Vector["4. Qdrant RAG: Mandatory Filter(tenant_id == ctx.tenant_id)"]
    TenantCtx --> Queue["5. Celery & S3: Job payload signed tenant_id + S3 prefix /{tenant_id}/"]
```

- **RBAC Matrix (7 Roles):**
  - `super_admin` (platform ops), `business_owner` (billing, team, destructive actions), `org_admin` (settings, integrations, team), `manager` (refund approvals > threshold, campaigns, escalations), `support_agent` (tickets, calls, customer updates), `analyst` (read-only analytics/transcripts), `read_only` (view-only CRM/orders).

---

## 6. AI Agent Architecture

Independent worker scaling, per-tenant token/concurrency quotas, conversation checkpointing in Redis + DB, and multi-provider circuit breaking:

```mermaid
flowchart TD
    Turn["Incoming Support / Voice Turn"] --> Quota["Per-Tenant Semaphore & Monthly Token Budget Check"]
    Quota -->|Quota Exceeded| QueueOrHandoff["Defer Async or Route to Human Queue"]
    Quota -->|Allowed| Sup["Supervisor Agent (Intent + Entity Extraction)"]
    Sup --> Router{"Conditional Specialist Dispatch"}
    Router --> OrderA["Order Agent"]
    Router --> DelivA["Delivery Agent"]
    Router --> ProdA["Product Agent"]
    Router --> RetA["Return & Refund Agent"]
    Router --> SuppA["Support + RAG Agent"]
    Router --> EscA["Escalation Agent"]

    OrderA & DelivA & ProdA & RetA & SuppA --> LLMChain["LLM Resilience Layer: Gemini -> OpenAI -> Safe Deterministic Fallback"]
    LLMChain --> Checkpoint["Persist Turn State to Redis (1h TTL) + PostgreSQL CallTranscript"]
    LLMChain -->|Repeated Failure| EscA
```

---

## 7. Voice Processing Architecture

Decoupled stateless telephony ingress with shared object storage for audio assets (eliminating local instance RAM dependency):

```mermaid
flowchart LR
    Caller["Customer Phone / Browser WebRTC"] --> Vendor["Twilio Telephony / LiveKit SFU"]
    Vendor --> Ingress["Voice Processing Service (Stateless)"]
    Ingress --> Valid["Verify X-Twilio-Signature / LiveKit JWT"]
    Valid --> Concurrency["Check Tenant Concurrent Call Limit (Redis Semaphore)"]
    Concurrency --> STT["STT Adapter (Deepgram -> Whisper -> Twilio Gather Fallback)"]
    STT --> Agents["AI Agent Orchestrator"]
    Agents --> TTS["TTS Adapter (ElevenLabs -> Polly.Aditi Fallback)"]
    TTS --> Store["S3 / Redis Shared Audio Store -> Signed Temporary URL"]
    Store --> Vendor
    Ingress --> Telemetry["Emit STT/TTS Latency, Drop Rate & Consent Audit"]
```

---

## 8. Scaling Strategy & Honest Capacity Planning

- **Stage 1 (0–10K users, ~50 concurrent):** Modular monolith (2 FastAPI tasks + 2 Next.js tasks behind ALB), Managed RDS PostgreSQL (Single Primary + Automated Backups), Redis Single Node, Qdrant Single Node, 1 Celery worker.
- **Stage 2 (10K–500K users, ~500–2,000 concurrent):** Auto-scaled stateless FastAPI/Voice pods (HPA/ECS on CPU > 65% or request latency P95 > 400ms), PgBouncer + 1–2 PostgreSQL Read Replicas, ElastiCache Redis cluster, dedicated Celery queues (`voice_high`, `ai_medium`, `bulk_low`), S3 + CloudFront CDN.
- **Stage 3 (500K–10M+ registered users, ~10K–100K+ concurrent):** Separate Voice Media-Stream WebSocket fleet, dedicated AI Worker fleet, PostgreSQL monthly range partitioning (`calls`, `transcripts`, `audit_logs`), multi-AZ failover, regional CDN edge caching, and k6/Locust-verified shard evaluation by `tenant_id`.

---

## 9. Security Threat Model (STRIDE + Regulatory)

| Threat | Attack Vector | Concrete Defense in ShopEase Enterprise |
| :--- | :--- | :--- |
| **Spoofing / Token Theft** | XSS reads `localStorage` JWT or steals refresh token | Zero `localStorage` auth tokens; `HttpOnly; Secure; SameSite` cookies; refresh token rotation + family revocation on reuse; MFA/TOTP & OAuth. |
| **Tampering / CSRF / SQLi / XSS** | Cross-origin state-changing requests or malformed input | Double-submit CSRF header/cookie validation, strict Pydantic schemas, parameterized SQLAlchemy queries, CSP/X-Frame-Options/nosniff headers. |
| **Repudiation / Compliance** | Unauthorized refund, exported data, or DND call | Immutable `audit_logs` on every sensitive mutation, DND `marketing_opt_out`, IST calling hours guard, Twilio signature check, PII redaction in logs. |
| **Information Disclosure** | Cross-tenant IDOR (`/orders/ORD-1001`, Qdrant, S3) | Mandatory server-side `tenant_id` scoping from verified JWT + DB `TenantMember`, Qdrant `tenant_id` filters, short-lived signed S3 URLs, secrets in vault/env only. |
| **Denial of Service / Abuse** | Auth brute force, LLM cost exhaustion, large uploads | WAF + IP + per-account + per-tenant rate limits, progressive login lockout, request body size caps, per-tenant LLM/concurrency quotas, circuit breakers. |
| **SSRF / Malicious Uploads** | Spoofed store webhooks or malicious PDF payloads | Private IP CIDR blocklist on outbound URL fetchers, strict MIME/extension/size checks on KB uploads, sandboxed text extraction. |

---

## 10. Disaster Recovery Plan

- **Targets (Tier-dependent & measured):**
  - **RPO (Recovery Point Objective):** `<= 5 minutes` (PostgreSQL continuous WAL archiving / RDS automated PITR snapshots every 5 min + S3 versioning).
  - **RTO (Recovery Time Objective):** `<= 30 minutes` for single-AZ failure (Multi-AZ automatic promotion); `<= 2 hours` for full regional restore via Terraform/Compose + PITR replay.
- **Backup & Encryption:** Daily encrypted base snapshots (30-day hot, 1-year cold S3 Vault with KMS encryption), Redis RDB/AOF snapshots (cache only — PostgreSQL remains source of truth).
- **Restore Testing Cadence:** Monthly automated restore drill restoring latest snapshot into an isolated staging DB and running smoke + checksum verification before signing off backup health.

---

## 11. Deployment Architecture & CI/CD Pipeline

```mermaid
flowchart LR
    PR["Git Push / Pull Request"] --> CI1["Lint (Ruff / ESLint + tsc)"]
    CI1 --> CI2["Security Scan (Bandit / pip-audit / npm audit)"]
    CI2 --> CI3["Unit + Integration + Tenant Isolation Pytest"]
    CI3 --> CI4["Build & Push Versioned Docker Images"]
    CI4 --> Stage["Deploy Staging + Alembic Migration + Smoke Test + Load Check"]
    Stage -->|Verified| Prod["Rolling / Blue-Green Production Deploy"]
    Prod -->|"/health/ready Fail"| Rollback["Automatic Instant Rollback"]
```

---

## 12. Load Testing Plan (k6 / Locust)

Before claiming any concurrency milestone, execute repeatable benchmarks against staging (with mocked paid LLM/Twilio downstream APIs for cost control + separate canary tests):

1. **Baseline & Scale Fixtures:** Seed **10,000 synthetic test accounts** across **100 test tenants** via reproducible generator script (`scripts/seed_scale_benchmark.py`).
2. **Scenario Suites:**
   - *Auth Spike:* Login, MFA verify, refresh rotation under burst (`1,000` -> `10,000` VUs).
   - *Read-Heavy CRM/Orders:* Concurrent `/api/v1/orders` & `/api/v1/customers` queries verifying read-replica offloading & Redis cache hit ratio.
   - *Large Transcript & Analytics:* Historical pagination on 1M+ synthetic call transcript rows verifying composite indexes & partition pruning.
   - *AI & Celery Queue Backlog:* Burst of follow-up jobs & simulated conversations validating per-tenant quotas, retry backoff, and DLQ safety.
   - *Simultaneous Voice Webhooks:* Concurrent `/voice/incoming` + `/voice/respond` TwiML load testing DB pool & Redis state throughput.
   - *Chaos / Failure Drills:* Kill Redis mid-call, simulate Gemini `503` timeout, detach read replica — verify zero process crash and clean graceful degradation.
3. **Pass Criteria:** Track **RPS**, **P50 / P95 (< 300ms API read)**, **P99 (< 800ms)**, **Error Rate (< 0.5%)**, PgBouncer active wait count, CPU/RAM saturation, and cost-per-active-session.
