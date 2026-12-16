# ShopEase — AI Autonomous Voice Calling & Customer Support SaaS

> **Live Demo:** https://shopease-voice-ai.vercel.app  
> **Backend API & Swagger Docs:** https://shopease-voice-api.vercel.app/docs *(Health: `/health`)*  
> **Demo Sign-In:** `admin@shopease.local` / `shopease-dev-admin` — or click **Get started** to create a fresh isolated store workspace. *(Public deployment runs on serverless ephemeral SQLite + deterministic tool fallback mode with no private telephony/LLM billing keys exposed.)*

A multi-tenant, production-oriented **AI Autonomous Voice Calling & Customer Support SaaS Platform** built with **FastAPI**, **Next.js (TypeScript + Tailwind + Recharts)**, **LangGraph (7 Agents / 15+ Tools)**, **Twilio**, **Deepgram**, **ElevenLabs**, **LiveKit**, **Qdrant**, **PostgreSQL**, **Redis**, and **Celery** — optimized to run smoothly even on an **8GB RAM laptop**.

---

## Platform Architecture

### 1. Multi-Tenant SaaS Backend (`app/`)
- **22-Table Multi-Tenant PostgreSQL / SQLite Schema (`app/db/models.py`)**:
  `tenants`, `users`, `tenant_members`, `customers`, `products`, `product_reviews`, `orders`, `order_items`, `shipments`, `calls`, `call_transcripts`, `call_summaries`, `support_tickets`, `ticket_messages`, `return_requests`, `refund_transactions`, `knowledge_documents`, `agent_configurations`, `notifications`, `audit_logs`, `subscriptions`, `usage_records`.
- **Strict Tenant Isolation & RBAC (`app/services/auth_service.py`)**: Tenant signup (`POST /auth/signup`), workspace login (`POST /auth/login`), bcrypt password hashing, JWT scoping, `owner` / `admin` / `agent` roles, and tenant-level isolation verified across all endpoints.
- **7-Agent LangGraph Orchestrator (`app/agents/graph.py` & `app/agents/tools.py`)**:
  1. `supervisor` — Bilingual intent classification & entity extraction (`ORDER`, `TRACKING`, `DATE`, `SLOT`)
  2. `order_management` — Real-time order status, rescheduling, and cancellations
  3. `delivery_agent` — Shipment tracking with scan timestamps, delay detection -> automatic `SupportTicket`, and **strict courier-confirmed expedited delivery checks** (never fabricates faster dates)
  4. `refund_agent` — Policy validation, return requests, refund status, and HITL approval (`> Rs. 2000`)
  5. `product_info` — Specifications, warranty, return window, and verified customer review summaries
  6. `customer_support` — Knowledge Base RAG answers with source citations (`pypdf` + Qdrant adapter / hybrid fallback)
  7. `human_handoff` — Operator escalation notifications & Twilio `<Dial>` human transfer
- **Voice & Real-Time Infra**:
  - Twilio webhooks + Media Streams WebSocket (`app/routes/voice.py`)
  - Deepgram / Whisper STT (`app/services/stt_service.py`) & ElevenLabs Multilingual TTS / `Polly.Aditi` fallback (`app/services/tts_service.py`)
  - Modular LiveKit WebRTC token generator (`app/services/livekit_service.py`)
- **Automated Follow-Ups (`app/workers/`)**: Celery + Redis tasks for `order_update`, `delivery_delay`, `refund_followup`, `csat_survey`, and `scheduled_callback` enforcing `marketing_opt_out` (DND) and tenant calling hours (`09:00-21:00 IST`).

### 2. Next.js Enterprise SaaS Frontend (`web/`)
Built with **Next.js 14 App Router, TypeScript, Tailwind CSS, Lucide Icons, Light/Dark Mode, and Recharts** covering all **24 routes**:
- `/` Landing Page, `/signup`, `/login`
- `/dashboard`, `/analytics` (AI Insights, sentiment, follow-up campaigns), `/live-calls`, `/calls`, `/calls/[callSid]`
- `/customers`, `/customers/[id]`, `/orders`, `/orders/[orderNumber]`, `/shipments`, `/products`, `/products/[id]`, `/returns`
- `/tickets`, `/tickets/[id]`, `/voice-agent` (Settings + Live 7-Agent Simulator), `/knowledge-base` (PDF/text upload + RAG search)
- `/team` (RBAC & availability), `/integrations`, `/billing` (Usage + Audit Logs), `/settings`

---

## Project Structure

```text
D:\calling-agent/
├── .venv/                         # Python 3.12 virtual environment
├── .env / .env.example            # Secrets & configuration template
├── requirements.txt               # Python dependencies
├── docker-compose.yml             # Postgres, Redis, Qdrant, FastAPI, Celery, Next.js Web
├── bin/cloudflared.exe            # Cloudflare HTTPS tunnel for Twilio webhooks
├── docs/DEPLOYMENT.md             # Docker & AWS-ready production architecture guide
├── app/
│   ├── config.py                  # Pydantic Settings (Twilio, Deepgram, Gemini, Qdrant, LiveKit, Celery)
│   ├── main.py                    # FastAPI app, lifespan, security & rate-limit middleware
│   ├── agents/                    # 7-agent LangGraph + 15+ tenant-scoped tools
│   ├── db/                        # 22-table SQLAlchemy schema, async engine & seeder
│   ├── routes/                    # auth, commerce_api, support_ai_api, ops_team_api, analytics_automation_api, admin_api, voice
│   ├── services/                  # auth, business, rag, ticket, livekit, llm, stt, tts, state_store
│   └── workers/                   # Celery app & compliant follow-up campaign workers
├── web/                           # Next.js 14 TypeScript Enterprise SaaS UI (24 routes)
├── frontend/                      # Original Vite dashboard (preserved)
└── tests/                         # Full Pytest suite across Phases 1-6 + Security Audit
```

---

## Quick Start (Local Windows PowerShell)

1. **Start FastAPI Backend**:
   ```powershell
   cd D:\calling-agent
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
2. **Start Next.js SaaS Web Portal**:
   ```powershell
   cd D:\calling-agent\web
   npm run build
   npm run start -- -H 127.0.0.1 -p 3000
   ```
3. **Run Pytest Verification Suite**:
   ```powershell
   cd D:\calling-agent
   .\.venv\Scripts\python.exe -m pytest -v
   ```
4. **Demo Credentials** (local seed): Open `http://127.0.0.1:3000/login` (or `/signup` to create a brand-new isolated tenant workspace!).


---

## Enterprise Security, Scalability & Observability Architecture (Phase E1-E6)

ShopEase includes production-grade enterprise upgrades documented across all 12 diagrams in [`docs/ENTERPRISE_ARCHITECTURE.md`](docs/ENTERPRISE_ARCHITECTURE.md) and [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md):

- **Enterprise Authentication & 7-Role RBAC (`HttpOnly` Cookies + CSRF):** Argon2id password hashing, 15m JWT access tokens + rotating 7d refresh tokens with family revocation on token theft/reuse, TOTP MFA, progressive account lockout, suspicious IP logging, Google OAuth & Passkey scaffolds, and strict server-side permission checks across `super_admin`, `business_owner`, `org_admin`, `manager`, `support_agent`, `analyst`, and `read_only`. Sensitive tokens are never stored in `localStorage`.
- **Versioned API Gateway & Security Controls (`/api/v1/*`):** Dual-mounted `/api/*` + `/api/v1/*` routes, `/health/live` & `/health/ready`, CSP/Permissions-Policy/HSTS headers, request payload size caps, SSRF validation (`POST /api/v1/integrations/validate-url`), PII/token redaction in logs, and `infra/nginx/gateway.conf`.
- **Database Scalability & DR:** Separate primary vs. read-replica engines (`DATABASE_READ_URL`), PgBouncer transaction-pool support (`infra/db/pgbouncer.ini`), query timeouts, slow-query logging, composite tenant indexes, PostgreSQL declarative range partitioning (`infra/db/postgres_partitioning.sql`), and verified backup/restore drills (`scripts/backup_and_verify.py`).
- **Resilient Cache, Queues, AI Quotas & Object Storage:** 30s half-open Redis circuit breaker, single-flight stampede locks, shared TTS audio storage, AWS SigV4 pre-signed S3 storage (or HMAC local signed storage), Celery dead-letter queues + exponential backoff + `X-Idempotency-Key` deduplication, per-tenant AI RPM / daily token budgets / concurrent voice call limits, and multi-provider LLM circuit failover (`gemini <-> openai`).
- **Monitoring, CI/CD & Load Testing:** Prometheus `/metrics`, Grafana dashboard (`infra/monitoring/grafana-dashboard.json`), alert rules (`infra/monitoring/alert_rules.yml`), Next.js `/monitoring` Infra Telemetry page, GitHub Actions CI/CD (`.github/workflows/ci.yml`), and k6 + Python load/failure benchmarks (`tests/load/`).
