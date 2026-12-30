# ShopEase — Complete Project Guide (Features, Architecture, Working, Options & Flows)

> **Last Verified Against Codebase:** `D:\calling-agent` (2026-12-25)  
> **Language:** Hinglish + Technical English (interview-ready & beginner-friendly)  
> **Rule:** Is document mein sirf **wohi features, routes, tables, agents, options aur flows** likhe gaye hain jo actual codebase mein verified hain. Jahan external credentials ya services required hain (Twilio, Deepgram, ElevenLabs, Gemini/OpenAI, LiveKit, Qdrant, Redis, RabbitMQ, PostgreSQL, S3), wahan **Live vs Fallback/Demo Mode** clearly mention kiya gaya hai.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Complete Folder Structure](#2-complete-folder-structure)
3. [Technology Stack](#3-technology-stack)
4. [High-Level System Architecture](#4-high-level-system-architecture)
5. [All Implemented Features (Module-by-Module)](#5-all-implemented-features-module-by-module)
6. [Frontend Pages, Navigation & All UI Options](#6-frontend-pages-navigation--all-ui-options)
7. [Authentication, Session Security & 7-Role RBAC Matrix](#7-authentication-session-security--7-role-rbac-matrix)
8. [AI Multi-Agent System Architecture (LangGraph — 7 Agents + Verifier)](#8-ai-multi-agent-system-architecture-langgraph--7-agents--verifier)
9. [Hybrid Multilingual RAG Pipeline](#9-hybrid-multilingual-rag-pipeline)
10. [Voice Calling Pipeline & All Voice Options](#10-voice-calling-pipeline--all-voice-options)
11. [Complete End-to-End Flows (Diagrams)](#11-complete-end-to-end-flows-diagrams)
12. [Database Schema, Indexes, Migrations & Demo Data](#12-database-schema-indexes-migrations--demo-data)
13. [Complete Backend API & WebSocket Reference](#13-complete-backend-api--websocket-reference)
14. [Background Workers, Queues, Caching & Cost Metering](#14-background-workers-queues-caching--cost-metering)
15. [Security Architecture & Guardrails](#15-security-architecture--guardrails)
16. [All Configuration & Environment Options](#16-all-configuration--environment-options)
17. [Deployment, CI/CD, Monitoring & Testing Options](#17-deployment-cicd-monitoring--testing-options)
18. [UI/UX Design System & Visual Architecture](#18-uiux-design-system--visual-architecture)
19. [Latest Bug Fixes, Verified Test Results & Honest Limitations](#19-latest-bug-fixes-verified-test-results--honest-limitations)

---

## 1. Project Overview

**ShopEase** ek multi-tenant **AI Autonomous Voice Calling & Customer Support SaaS** platform hai jo e-commerce businesses ke liye banaya gaya hai.

- **Problem jo solve karta hai:** Online stores ko daily order tracking, delivery delay, return/refund eligibility, product quality/reviews aur store policy calls milte hain. ShopEase inbound/outbound customer calls **Hindi, Hinglish aur English** mein automatically handle karta hai, real store database/APIs se verified answers deta hai, high-value refunds ko manager approval queue mein bhejta hai, aur complex/low-confidence cases ko human team ko transfer karta hai.
- **Multi-Tenant Design:** Har business ka apna isolated workspace (`tenant_id`) hota hai — alag customers, orders, shipments, products, reviews, calls, transcripts, tickets, policies (KB), team members, AI config, usage, audit logs aur billing subscription.
- **Do alag Interfaces (Merchant vs Platform Admin):**
  - **Merchant Dashboard:** Store owners & support team ke liye simple business language (no developer jargon like Twilio/ElevenLabs/LangGraph/Redis/HITL/TOTP).
  - **Platform Admin Telemetry (`/monitoring` + Admin infra cards on `/integrations`):** Sirf `super_admin` (`platform:superadmin` permission) ke liye technical server health, DB pool, cache circuit breaker aur AI quotas.

---

## 2. Complete Folder Structure

```text
D:\calling-agent\
├── app\                              # FastAPI Backend (Modular Monolith + Agents + Workers)
│   ├── main.py                       # App entry point, lifespan DB init/seed, CORS, middleware, health/metrics
│   ├── config.py                     # All Pydantic Settings from .env + credential helper checks
│   ├── agents\
│   │   ├── state.py                  # Shared LangGraph AgentState TypedDict
│   │   ├── tools.py                  # 18 primary tenant-scoped backend tools (+ 4 wrappers/helpers)
│   │   └── graph.py                  # 7-agent LangGraph StateGraph + Response Verifier + Orchestrator
│   ├── db\
│   │   ├── database.py               # Async engines (Primary + Read Replica), SQLite WAL, PgBouncer, slow-query monitor
│   │   ├── models.py                 # Full multi-tenant SQLAlchemy 2.0 ORM schema (27 tables)
│   │   ├── migrations.py             # Idempotent schema migration runner (SQLite & PostgreSQL)
│   │   └── seed.py                   # Demo workspace ("ShopEase Demo Store"), products, customers, orders, KB, calls
│   ├── middleware\
│   │   └── security.py               # Body size cap (1MB/10MB), dual IP/auth rate limit, security headers, X-Request-ID
│   ├── routes\
│   │   ├── auth.py                   # Signup, login, refresh, logout, sessions, MFA, OAuth, passkeys, email/reset
│   │   ├── commerce_api.py           # Customers, Orders, Shipments, Products/Reviews, Returns
│   │   ├── support_ai_api.py         # Knowledge Base (RAG), Support Tickets, Agent Settings
│   │   ├── ops_team_api.py           # LiveKit token, Live calls, Team RBAC, Integrations, Storage, Infra Metrics, Workspace
│   │   ├── analytics_automation_api.py # AI Insights, Compliant Follow-Up Campaigns, Notifications, Billing, Audit Logs
│   │   ├── admin_api.py              # Dashboard Analytics, Calls/Transcripts, Order delivery/cancel, Refunds review, Simulator
│   │   └── voice.py                  # Twilio webhooks (/incoming, /respond, /menu, /status), /outgoing, /audio, /process-audio, WS /media-stream
│   ├── services\
│   │   ├── auth_service.py           # Argon2id/bcrypt, JWT, HttpOnly cookies, CSRF, refresh rotation, 7-role RBAC
│   │   ├── business_service.py       # Tenant-isolated CRM, Orders, Shipments, Returns/Refunds, Calls, Usage, Quotas, Cost
│   │   ├── llm_service.py            # Gemini & OpenAI async wrapper, circuit breaker failover, fallback intent/summary
│   │   ├── rag_service.py            # PDF/TXT extraction, chunking, bilingual concept map, embeddings, BM25+Vector+RRF+Rerank, Qdrant
│   │   ├── stt_service.py            # Deepgram/Whisper STT, G.711 mu-law decoder, RMS energy VAD, Hindi/English detection
│   │   ├── tts_service.py            # ElevenLabs Multilingual v2 TTS, shared Redis/memory clip cache, Polly.Aditi fallback
│   │   ├── livekit_service.py        # Tenant-scoped LiveKit WebRTC JWT token generator (or demo-unconfigured status)
│   │   ├── ticket_service.py         # Ticket CRUD, internal notes, status/priority/assignment
│   │   ├── state_store.py            # Redis state/cache store, timed half-open circuit breaker, SET NX PX stampede lock, memory fallback
│   │   ├── object_storage.py         # S3 / local signed URL asset storage
│   │   └── metrics_service.py        # Prometheus counters/histograms + runtime JSON snapshot
│   ├── utils\
│   │   ├── security_filters.py       # PII log masking filter + SSRF external URL validator
│   │   └── twilio_security.py        # Twilio HMAC signature verification + signed WS stream JWT token helpers
│   └── workers\
│       ├── celery_app.py             # Celery app (Redis/RabbitMQ broker, 4 dedicated queues + default, ACK late, time limits)
│       └── tasks.py                  # Follow-up dispatch, KB indexing, call summary, DLQ handler, DND/calling-hours compliance
├── web\                              # Active Next.js 14 SaaS Portal (TypeScript + Tailwind + Recharts)
│   ├── next.config.mjs               # Reverse proxy rewrites (/api, /auth, /voice, /health, /metrics -> backend)
│   ├── package.json                  # Next.js 14, React 18, Tailwind, Lucide, Recharts
│   └── src\
│       ├── app\                      # 25 App Router pages + icon.svg favicon (listed in Section 6)
│       ├── components\               # SaaSShell.tsx, ThemeProvider.tsx, ui.tsx
│       └── lib\                      # api.ts (cookie/CSRF fetch client + auto-refresh), format.ts (plain labels + formatDeviceLabel)
├── frontend\                         # Legacy Vite + React SPA (port 5173, developer-style UI — retained in repo)
├── infra\
│   ├── db\
│   │   ├── migrations\               # 001_enterprise_indexes.sql, 002_phase4_metering_columns.sql
│   │   ├── pgbouncer.ini             # Transaction-pooling config for PostgreSQL
│   │   └── postgres_partitioning.sql # Declarative monthly partitioning DDL for high-volume tables
│   ├── monitoring\
│   │   ├── prometheus.yml            # Scrape config
│   │   ├── alert_rules.yml           # Alerting rules
│   │   └── grafana-dashboard.json    # Grafana dashboard definition
│   └── nginx\
│       └── gateway.conf              # Reference API Gateway & Load Balancer (least_conn, rate limits, WS upgrade)
├── evals\
│   └── run_ai_eval.py                # Automated AI intent, tool-selection, grounding & RAG Recall/MRR eval suite
├── scripts\
│   └── backup_and_verify.py          # Backup & restore verification script
├── tests\                            # 45 pytest tests (Phases 1-7 + Enterprise E1-E6) + load testing suite
│   └── load\                         # k6_load_suite.js, run_local_load_and_failure_test.py, seed_scale_benchmark.py
├── .github\workflows\ci.yml          # GitHub Actions CI/CD (pytest, Next.js build, Docker smoke)
├── docker-compose.yml                # Multi-service orchestration with optional rabbitmq/enterprise/monitoring profiles
├── Dockerfile                        # Backend container image
├── requirements.txt                  # Python dependencies
├── docs\                             # DEPLOYMENT.md, ENTERPRISE_ARCHITECTURE.md
└── PROJECT_AUDIT\                    # 14 detailed technical audit & interview-prep Markdown files
```

---

## 3. Technology Stack

| Layer | Technologies Used | Actual File / Status |
| :--- | :--- | :--- |
| **Core Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic Settings, `httpx`, `python-multipart` | `app/main.py`, `app/config.py`, `requirements.txt` |
| **Active Frontend** | Next.js `^14.2.21` (14.2.35 installed), React 18, TypeScript, Tailwind CSS, `lucide-react`, Recharts, `clsx`, `tailwind-merge` | `web/package.json`, `web/src/` |
| **Legacy Frontend** | Vite + React JSX (retained on port 5173) | `frontend/` (developer copy still present) |
| **AI & Agents** | LangGraph (`StateGraph`), `langchain-core`, Gemini API (`gemini-3.1-flash-lite` default), OpenAI API (`gpt-4o-mini` fallback/override) | `app/agents/`, `app/services/llm_service.py` |
| **RAG & Vector DB** | `pypdf`, custom bilingual tokenizer/BM25 + RRF + reranker, Gemini/OpenAI/hashed embeddings, Qdrant (`qdrant-client`) | `app/services/rag_service.py` |
| **Voice Telephony** | Twilio Voice REST + TwiML (`<Gather>`, `<Connect><Stream>`) + Media Streams WebSocket | `app/routes/voice.py`, `app/utils/twilio_security.py` |
| **STT / TTS / WebRTC** | Deepgram / OpenAI Whisper STT, pure-Python G.711 mu-law VAD, ElevenLabs Multilingual v2 TTS (`Polly.Aditi` fallback), LiveKit JWT | `app/services/stt_service.py`, `tts_service.py`, `livekit_service.py` |
| **Database** | SQLAlchemy 2.0 Async, SQLite (`aiosqlite`, WAL mode for dev/tests), PostgreSQL (`asyncpg`), PgBouncer config | `app/db/database.py`, `app/db/models.py`, `infra/db/` |
| **Cache & State** | Redis (`redis.asyncio`) with circuit breaker, distributed lock (`SET NX PX`), local memory fallback | `app/services/state_store.py` |
| **Background Queues** | Celery (`celery_app.py`), Redis or RabbitMQ (AMQP) broker, Dead-Letter Queue | `app/workers/` |
| **Security & Auth** | `argon2-cffi` (Argon2id), `bcrypt` (legacy compat), `PyJWT`, `pyotp` (TOTP MFA), CSRF cookie/header, SSRF & PII filters | `app/services/auth_service.py`, `app/utils/security_filters.py` |
| **Observability** | `prometheus-client` (`/metrics`), structured logging with PII masking, Prometheus/Grafana configs | `app/services/metrics_service.py`, `infra/monitoring/` |
| **DevOps & Testing** | Docker Compose, Nginx gateway config, GitHub Actions CI, Pytest + `pytest-asyncio`, k6 load suite | `docker-compose.yml`, `.github/workflows/ci.yml`, `tests/` |

---

## 4. High-Level System Architecture

ShopEase abhi ek **Cloud-Native Modular Monolith + Async Workers** pattern follow karta hai (har service environment-based hai aur stateless scale hone ke liye designed hai).

```mermaid
flowchart TB
    subgraph Clients["Clients & Channels"]
        WebUser["Store Owner / Staff / Platform Admin (Browser)"]
        Caller["Customer Phone Call (PSTN / Mobile)"]
    end

    subgraph Edge["Gateway & Proxy Layer"]
        Nginx["Nginx Gateway (infra/nginx/gateway.conf)<br/>Rate Limit + WS Upgrade + Timeouts"]
        NextJS["Next.js 14 Web App (:3000)<br/>Rewrites /api, /auth, /voice, /health, /metrics"]
        Twilio["Twilio Edge (HTTPS Webhooks & WSS Media Stream)"]
    end

    subgraph Backend["FastAPI Application (app/main.py :8000)"]
        MW["SecurityAndRateLimitMiddleware<br/>1MB/10MB cap + Dual Rate Limit + CSP/HSTS + X-Request-ID"]
        Routers["API Routers (/api/* & /api/v1/*)<br/>auth | commerce | support_ai | ops_team | analytics | admin | voice"]
        AuthRBAC["Auth & 7-Role RBAC + Tenant Context"]
        BizSvc["Business / Ticket / LiveKit / Object Storage Services"]
        VoicePipe["Voice Pipeline: STT + VAD/Barge-in + TTS Cache"]
        LG["LangGraph 7-Agent Orchestrator + Response Verifier"]
    end

    subgraph AI["AI & Knowledge Layer"]
        LLM["LLMService (Gemini <-> OpenAI Circuit Breaker + Fallback)"]
        RAG["Hybrid RAG (BM25 + Vectors + RRF + Rerank)"]
        Qdrant["Qdrant Vector DB (Optional, Local Fallback)"]
    end

    subgraph Data["State, Queues & Storage"]
        Redis["Redis State & Cache (Circuit Breaker + Stampede Lock + Memory Fallback)"]
        Celery["Celery Workers (Redis / RabbitMQ Broker + DLQ)"]
        DBPrimary["PostgreSQL Primary / SQLite WAL (OLTP Writes)"]
        DBRead["PostgreSQL Read Replica (Optional, Fallback Primary)"]
        ObjStore["Object Storage (S3 / Local Signed URLs)"]
    end

    subgraph Obs["Observability"]
        Prom["Prometheus (/metrics) + Grafana + Alert Rules"]
        AdminUI["Platform Admin /monitoring (super_admin only)"]
    end

    WebUser --> Nginx --> NextJS --> MW
    WebUser --> NextJS
    Caller --> Twilio --> Nginx --> MW
    MW --> Routers
    Routers --> AuthRBAC
    Routers --> BizSvc
    Routers --> VoicePipe
    VoicePipe --> LG
    Routers --> LG
    LG --> LLM
    LG --> RAG
    RAG --> Qdrant
    LG --> BizSvc
    AuthRBAC --> Redis
    VoicePipe --> Redis
    LG --> Redis
    Routers --> Celery
    Celery --> DBPrimary
    Celery --> Qdrant
    BizSvc --> DBPrimary
    Routers --> DBRead
    BizSvc --> ObjStore
    MW --> Prom
    Prom --> AdminUI
```

---

## 5. All Implemented Features (Module-by-Module)

### A. Enterprise Multi-Tenant Auth & Security
- Business workspace signup (`POST /auth/signup`) — automatically creates isolated `Tenant`, `AgentConfiguration`, `Subscription` (`starter` plan), `User` (`business_owner`), and `TenantMember`.
- Login with username OR email (`POST /auth/login`).
- `HttpOnly` cookie sessions (`shopease_access` 15m, `shopease_refresh` 7d) + `shopease_csrf` double-submit CSRF cookie/header (`X-CSRF-Token`) + Bearer token fallback for API/CLI callers.
- Automatic refresh token rotation with **family-wide reuse theft detection** (`RefreshTokenRecord`).
- Password hashing with **Argon2id** + backward-compatible **legacy bcrypt** verification.
- Account lockout (`max_failed_logins=5`, `lockout_minutes=15`) and login history with suspicious IP/device tracking (`LoginAttempt`).
- Active device session listing, single-device revoke, and Sign Out All Devices (`UserSession`).
- Email verification (`POST /auth/verify-email`) & Forgot/Reset password (`AuthActionToken`).
- Two-Step Verification / TOTP MFA setup, verify challenge & disable (`pyotp`).
- Google OAuth URL + callback integration (`GOOGLE_CLIENT_ID` configured hone par active).
- WebAuthn / FIDO2 passkey challenge & registration (`WebAuthnPasskey`).
- Ephemeral serverless SQLite cross-container session hydration fallback (Vercel `/tmp` SQLite ke liye).

### B. CRM & E-Commerce Operations (Tenant-Isolated)
- **Customers:** Search, create, detail view (linked orders, calls, tickets, marketing opt-out flag, preferred language `en-IN`/`hi-IN`).
- **Orders:** Search/filter, create order (with `OrderItem` rows + auto-generated tracking/order support), detail view, reschedule delivery date & slot (`ALLOWED_SLOTS`), cancel order.
- **Shipments & Delivery Tracking:** Courier tracking lookup (`tracking_number` ya `order_number`), latest recorded courier scan location + timestamp (explicitly labeled as *not live GPS*), delay detection & alerts, expedited delivery eligibility check (`check_delivery_options`), expedited upgrade request (only when `expedited_available=True`).
- **Products & Verified Reviews:** Product catalog search/add, SKU/product code, pricing, stock, specs JSON, warranty info, return window days, verified customer reviews with auto-recalculated average rating & review count, reported issue tracking.
- **Returns & Refunds:** Eligibility check against return window & order status, return request creation (`ReturnRequest` + `RefundTransaction`), **High-Value Manager Approval Rule** (`HIGH_VALUE_REFUND_THRESHOLD = Rs. 2000.0` — Rs. 2000 se upar refunds automatically `pending_approval` aur manager review queue mein jaate hain; uske neeche auto-approved), approve/reject review workflow with audit trail & notifications.

### C. AI Voice Calling & Live Operations
- Inbound phone calls via Twilio (`POST /voice/incoming`) with **multi-tenant DID routing** (`To` number matched against `AgentConfiguration.inbound_phone_number`).
- Concurrent call cap enforcement per tenant (`tenant_max_concurrent_calls=25`).
- Two voice pipelines:
  - **Standard Conversational TwiML `<Gather>`** (silence retry up to `max_silence_retries=2`, unclear speech check via `speech_confidence_threshold=0.45`, keypad menu fallback `/voice/menu`).
  - **Real-Time Twilio Media Streams WebSocket** (`/voice/media-stream`) when `USE_MEDIA_STREAMS=true` & HTTPS `PUBLIC_BASE_URL` configured (signed `ws_stream` JWT auth, RMS energy VAD barge-in interruption clearing AI audio, ~320ms trailing silence turn detection).
- Authenticated Outbound calls (`POST /voice/outgoing`) with Twilio trial account fallback (retries without `status_callback` if trial restricts it).
- Call status callback (`POST /voice/status`) persisting final duration, freeing active call slot, and generating AI post-call summary.
- Live Call Monitor (`GET /api/calls/live`) showing active/transferred calls & support team availability.
- Browser Voice Session (`POST /api/voice/livekit-token`) returning tenant-scoped LiveKit WebRTC JWT token (or clearly labeled `demo-unconfigured` status).
- Live Simulator (`POST /api/simulator/turn`) testing the full 7-agent LangGraph graph directly against live store database records.

### D. Policies & FAQs (Knowledge Base / RAG)
- Save plain-text policies/FAQs (`POST /api/knowledge`) OR upload **PDF/TXT files** (`POST /api/knowledge/upload`, max 10 MB).
- Hybrid Multilingual retrieval (`POST /api/knowledge/search`) supporting English, Hinglish, aur Devanagari Hindi with source citations.
- Delete policy document (`DELETE /api/knowledge/{doc_id}` — removes SQL row + Qdrant vectors).

### E. Support Tickets
- Create tickets manually or automatically by AI agents (e.g., delivery delays / complaints).
- Filter by status/priority, assign to team members, update status (`open`, `in_progress`, `waiting_customer`, `resolved`, `closed`).
- Threaded messages (`customer`, `ai`, `agent`) + **Internal Notes** (`is_internal_note=True`).

### F. Analytics, Automated Follow-Ups, Billing & Audit
- Main Dashboard analytics (`GET /api/analytics`): total/inbound/outbound/answered/missed/successful calls, AI resolution rate, human handoff count, avg call duration, CSAT, pending refunds, total tickets, daily volume trend, recent calls, `voice_mode` (`live` | `demo`).
- AI Support Insights (`GET /api/analytics/ai-insights`): avg call length, delivery complaints, missed calls, CSAT, speech clarity (transcript confidence), monthly estimated spend, cost per call, AI vs human resolution breakdown, sentiment pie chart, LLM tokens & TTS character counts.
- Compliant Outbound Follow-Up Campaigns (`POST /api/campaigns/followup`) supporting 5 campaign types: `order_update`, `delivery_delay`, `refund_followup`, `csat_survey`, `scheduled_callback` — enforces subscription quota, customer marketing opt-out/DND, calling hours (`IST`), and idempotency key deduplication (`X-Idempotency-Key` or body `idempotency_key`).
- Notifications (`GET /api/notifications`, `POST /api/notifications/{id}/read`).
- Plan & Usage / Billing (`GET /api/billing`): Starter (`500` calls / `1000` tickets default) & Growth (`2500` calls / `5000` tickets for demo store), utilization percentages, estimated USD cost.
- Workspace Activity / Audit Logs (`GET /api/audit-logs`, requires `audit:read`).

### G. Team, Connected Services & Platform Admin Telemetry
- Team management (`GET/POST/PATCH /api/team`): invite staff across allowed roles, toggle escalation availability (`is_available`), server blocks non-`super_admin` from assigning `super_admin`.
- Connected Services (`GET /api/integrations`): returns 7 provider status cards tagged `audience: "merchant" | "admin"` — merchants see plain labels (`Setup Required`, `Demo Mode`, `Standard Mode`, `Standard Voice`, `Connected`) with zero env var names or secrets; `super_admin` also sees admin-only `qdrant` and `redis` backend cards.
- SSRF-safe Webhook URL Validator (`POST /api/integrations/validate-url`).
- Signed Asset Storage (`POST /api/storage/upload`, `GET /api/storage/signed/{object_key}`).
- Platform Admin System Telemetry (`GET /api/infra/metrics`, requires `platform:superadmin`): HTTP request total, 5xx rate, LLM tokens/failures, voice errors, slow queries, read replica status, PgBouncer pool, Redis backend/circuit breaker/hits/misses/stampede locks, tenant fair-share quotas.

### H. UI/UX Language Cleanup (Latest Completed Audit)
- Shared formatter [format.ts](file:///D:/calling-agent/web/src/lib/format.ts) converts raw snake_case statuses, roles, specialist IDs, intents, categories, login reasons, audit events, UUIDs, `livekit_room`, `tenant`, and HTTP errors into plain merchant-friendly business language.
- Details saved in [UI_UX_LANGUAGE_AUDIT.md](file:///D:/calling-agent/PROJECT_AUDIT/UI_UX_LANGUAGE_AUDIT.md).

---

## 6. Frontend Pages, Navigation & All UI Options

Active frontend: **Next.js 14 App Router** (`D:\calling-agent\web\src\app\`) — total **25 pages** (+ `/icon.svg` + `/_not-found` = 27 built routes).

### Global Shell (`SaaSShell.tsx`)
- **Sidebar Groups (Merchant):**
  - *Overview:* `Dashboard`, `Live Calls`, `Call History`, `Support Insights`
  - *Commerce & Support:* `Orders`, `Shipments`, `Customers`, `Products`, `Returns & Refunds` (pending badge), `Support Tickets` (count badge)
  - *Store & Assistant:* `Phone Assistant`, `Policies & FAQs`, `Connected Services`, `Team`, `Plan & Usage`, `Settings`
- **Sidebar Group (Admin-Only — Hidden unless `isPlatformAdminUser()`):**
  - *Platform Admin:* `System Telemetry` (`/monitoring`)
- **Top Header Bar:** Page title/subtitle, quick order search input (`Search order (ORD-1001)...`), truthful voice status pill (`Live Calling Active` / `Demo Mode` linking to `/integrations`), Dark/Light theme toggle (`ThemeProvider.tsx`), mobile drawer menu toggle.
- **Sidebar Footer:** Workspace name, User initials/name + formatted role (`formatRoleLabel`), `Sign out` button.

### All 25 Pages & Options

| # | Route | Access | Main Features & Interactive Options |
| :--- | :--- | :--- | :--- |
| 1 | `/` | Public | Landing page: interactive Live Call Experience tabs (`Order Tracking (Hindi)`, `Return & Refund`, `Product Quality`), capabilities, 3-step launch guide, theme toggle, Sign in / Start free CTAs |
| 2 | `/login` | Public | Username/email + password login, show/hide password toggle, Two-Step Verification (6-digit code challenge screen), link to `/signup` |
| 3 | `/signup` | Public | Business workspace registration (Business Name, Full Name, Work Email, Username, Password), auto-creates tenant & signs in to `/dashboard` |
| 4 | `/dashboard` | Merchant+ | KPI cards (Total Voice Calls, Auto-Resolved Calls, Average Call Length, Customer Satisfaction), Call Volume Trend area chart (Inbound vs Outbound), Needs Attention (Pending Refund Approvals, Support Tickets), Recent Conversations, Quick buttons (`Refresh`, `Test Phone Assistant`, `Outbound Call`) |
| 5 | `/live-calls` | Merchant+ | Auto-refresh every 8s + `Refresh Now`, Place Outbound Support Call form (`+91...`), Browser Voice Session (`Start Web Call`), Active & Transferred Calls list, Support Team Availability panel |
| 6 | `/calls` | Merchant+ | Full call history table linking to call detail replay |
| 7 | `/calls/[callSid]` | Merchant+ | Outcome, Call Length, Language, Handled By, Call Summary, full Conversation Transcript with friendly specialist labels (`Virtual Receptionist`, `Order Specialist`, etc.) |
| 8 | `/analytics` | Merchant+ | Call metrics, Speech Clarity, Estimated Monthly Spend, Average Cost per Call, Call Resolution Breakdown (BarChart), Customer Mood on Calls (PieChart), **Schedule Follow-Up Call** form (customer, 5 campaign types, order #, call time, note, respect IST calling hours checkbox), Alerts & Reported Complaints |
| 9 | `/orders` | Merchant+ | Search/filter orders, create new order form, order table |
| 10 | `/orders/[orderNumber]` | Merchant+ | Order details, items, shipment card, reschedule delivery date/slot, cancel order, request expedited shipping |
| 11 | `/shipments` | Merchant+ | Shipment tracking table, delayed filter toggle, courier scan timestamps, expedite action |
| 12 | `/customers` | Merchant+ | Search customers, add customer form (name, phone, email, preferred language, opt-out) |
| 13 | `/customers/[id]` | Merchant+ | Customer CRM profile, order history, previous calls, support tickets |
| 14 | `/products` | Merchant+ | Search catalog, Add Product form (name, code/SKU, category, price, stock, warranty, return window, description) |
| 15 | `/products/[id]` | Merchant+ | Product specs, warranty, return window, ratings, verified reviews list, Add Review form |
| 16 | `/returns` | Merchant+ | Return & refund queue with `Needs Manager Approval` badges, Approve / Reject review buttons with reviewer note |
| 17 | `/tickets` | Merchant+ | Filter by status (`open`, `in_progress`, etc.), create support ticket form |
| 18 | `/tickets/[id]` | Merchant+ | Ticket details, update status/priority/assignee, reply message + Internal Note toggle |
| 19 | `/voice-agent` | Merchant+ | Greetings & Calling Rules form (Business Display Name, Assistant Name, English/Hindi Greetings, Support Phone Number, Voice Style ID, IST Calling Hours Start/End, Recording consent announcement checkbox), **Test Assistant Replies** live simulator (`Customer Phone`, question box, specialist/intent/approval badges, `Store records checked:`) |
| 20 | `/knowledge-base` | Merchant+ | `Policy Search:` status badge, Add Policy/FAQ text form (title, category: Policy/Shipping/Warranty/Manual/FAQ, body), Upload PDF/TXT file, Test Policy Lookup search with match %, saved documents list & delete |
| 21 | `/integrations` | Merchant+ | Merchant connection cards (`Phone Calling`, `Speech Recognition`, `Assistant Voice Output`, `AI Support Assistant`, `Browser Voice Calling`) + Demo Mode banner. **Admin-only section** (only for `super_admin`): `Vector Search Store`, `Cache & Background Queue` |
| 22 | `/team` | Merchant+ | Team directory, Add/Invite Member form (name, username, email, password, role), toggle escalation availability |
| 23 | `/billing` | Merchant+ | Active Plan, Monthly Voice Calls progress bar, Support Tickets progress bar, Estimated Monthly Spend, Workspace Activity History table (formatted event labels, `Voice Session`, `Workspace #...`) |
| 24 | `/settings` | Merchant+ | Workspace Profile & Access update, Two-Step Verification (Setup Authenticator App key, verify 6-digit code, turn off), Active Device Sessions (list, revoke single, Sign Out All Devices), Recent Login History |
| 25 | `/monitoring` | **Admin-Only** | Non-`super_admin` sees `Platform Administrator Access Required` gate. `super_admin` sees live 10s-polling HTTP Requests/5xx, LLM Tokens/failures, Voice Errors/lines, Slow Queries, Database & Replication (`Read Replica`, `PgBouncer Pool`, `Pool Size`), Cache & State Store (`Backend`, `Circuit Breaker`, `Hits / Misses`, `Stampede Locks`), Tenant Fair-Share Quotas |

---

## 7. Authentication, Session Security & 7-Role RBAC Matrix

Exact permission mapping verified from `app/services/auth_service.py`:

- **Legacy aliases auto-normalized:** `owner -> business_owner`, `admin -> org_admin`, `supervisor -> manager`, `agent -> support_agent`.

| Role | `platform:superadmin` | `billing:manage` | `team:manage` | `settings:write` | `kb:write` | `refunds:approve` | `audit:read` | `tickets:write` | `voice:outbound` | `crm:write` / `orders:write` | `crm:read` / `orders:read` / `analytics:read` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`super_admin`** | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| **`business_owner`** | — | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| **`org_admin`** | — | — | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| **`manager`** | — | — | — | — | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| **`support_agent`** | — | — | — | — | — | — | — | Yes | Yes | Yes | Yes |
| **`analyst`** | — | — | — | — | — | — | Yes | — | — | — | Yes |
| **`read_only`** | — | — | — | — | — | — | — | — | — | — | Yes |

### Default Accounts & Sign-Up Behavior
- **Seeded Platform Admin (`app/db/seed.py`):** Configured from `.env` (`ADMIN_DEFAULT_USERNAME` & `ADMIN_DEFAULT_PASSWORD`) → receives `role="super_admin"` inside `ShopEase Demo Store` (`tenant-shopease-demo`).
- **New Store Sign-Up (`POST /auth/signup`):** Always receives `role="business_owner"` inside its own brand-new isolated `Tenant` (cannot access `/api/v1/infra/metrics` or assign `super_admin` in `/api/team`).

---

## 8. AI Multi-Agent System Architecture (LangGraph — 7 Agents + Verifier)

Implemented in `app/agents/graph.py`, `app/agents/state.py`, and `app/agents/tools.py`.

```mermaid
flowchart TD
    START([Customer Turn]) --> Quota["VoiceAgentOrchestrator<br/>1. Tenant AI RPM & Daily Token Quota Check<br/>2. Load AgentConfiguration + Redis History (last 12 msgs)<br/>3. Preload CRM Customer Orders Context"]
    Quota -->|Quota Exceeded| QEsc["Return human_handoff immediately"]
    Quota -->|Allowed| SUP["Agent 1: Supervisor<br/>Intent Classification + Confidence + Entity Extraction<br/>+ Follow-up Context Carry-Forward (last_order_number)"]

    SUP -->|"error_count >= 2 OR 2x low-conf"| HANDOFF["Agent 7: Escalation / Human Handoff<br/>transfer_to_human + Notification + Audit Log"]
    SUP -->|order_management| ORD["Agent 2: Order Agent<br/>Lookup / Reschedule / Cancel"]
    SUP -->|delivery_tracking| DEL["Agent 3: Delivery Agent<br/>Track / Delay Ticket / Confirmed Expedite"]
    SUP -->|refund| REF["Agent 4: Return & Refund Agent<br/>Status / Eligibility / Return + Rs.2000 Approval"]
    SUP -->|product_info| PROD["Agent 5: Product Knowledge Agent<br/>Catalog Specs + Verified Reviews"]
    SUP -->|customer_support| CS["Agent 6: Customer Support Agent<br/>Hybrid RAG Policy Search + Ticket Creation"]
    SUP -->|human_handoff| HANDOFF

    ORD --> CheckErr{Specialist Error?}
    DEL --> CheckErr
    REF --> CheckErr
    PROD --> CheckErr
    CS --> CheckErr

    CheckErr -->|Yes, no reply| HANDOFF
    CheckErr -->|No| VER["Response Verifier Guard<br/>1. Block hallucinated ORD-/TRK- IDs<br/>2. Block false expedited delivery promises"]
    VER --> END([END -> Save Redis State + Metering + Reply])
    HANDOFF --> END
```

### Shared State (`AgentState`)
Tracks: `call_sid`, `tenant_id`, `caller_phone`, `user_message`, `language`, `history`, `customer_context`, `last_order_number`, `llm_provider_override`, `llm_model_override`, `agent_display_name`, `intent`, `intent_confidence`, `low_confidence_streak`, `extracted_order_number`, `extracted_tracking_number`, `extracted_date`, `extracted_slot`, `extracted_query`, `extracted_reason`, `current_agent`, `tool_results`, `requires_human_approval`, `handoff_required`, `handoff_reason`, `verification_passed`, `verification_notes`, `error_count`, `final_response`.

### LLM Provider Strategy (`app/services/llm_service.py`)
1. Uses tenant override (`AgentConfiguration.llm_provider` / `llm_model`) or `.env` default (`gemini` with `gemini-3.1-flash-lite`).
2. Retries transient `429/502/503/504` once (`0.25s` backoff).
3. On failure, trips a **30s provider circuit breaker** and **fails over to the secondary provider** (`gemini <-> openai`) *only if* its API key is configured.
4. If no LLM key is configured (Demo Mode), falls back cleanly to deterministic bilingual keyword/regex intent classification (`_fallback_extract_intent`) and grounded tool-based Hindi/English responses — **never invents fake order/tracking data**.

### All Backend Tools (`app/agents/tools.py` — 18 primary tools + 4 wrappers/helpers)
1. `get_current_datetime()` — Confirmed live IST & UTC time
2. `get_customer_details(customer_id_or_phone)` — Tenant-scoped CRM profile
3. `get_customer_orders(customer_id_or_phone)` (+ wrapper `lookup_customer_orders_tool`) — Recent 5 orders
4. `get_order_details(order_number)` (+ wrapper `lookup_order_tool`) — Status, payment, amount, delivery slot, address
5. `track_shipment(tracking_or_order)` — Latest recorded courier scan + timestamp (labeled *not live GPS*) + delay flag
6. `get_estimated_delivery(order_number)` — Verified ETA & slot
7. `check_delivery_options(order_number)` — Checks courier `expedited_available` flag
8. `request_expedited_delivery(order_number)` — Upgrades *only* when confirmed available
9. `reschedule_delivery_tool(order_number, new_date, new_slot)` — Updates delivery preference
10. `cancel_order_tool(order_number, reason)` — Cancels eligible pre-delivery order
11. `get_product_details(query_or_id)` — Price, stock, warranty, return window, specs
12. `get_product_reviews(query_or_id)` (+ combined helper `search_products_tool`) — Avg rating, review count, quotes, reported issues
13. `check_return_eligibility(order_number)` — Validates return policy rules
14. `create_return_request(order_number, reason, call_sid)` (+ alias `initiate_refund_tool`) — Return + refund workflow (HITL if `> Rs. 2000`)
15. `check_refund_status(order_number)` — Latest refund transaction status
16. `create_support_ticket(customer_id_or_phone, issue, ...)` — Opens linked `SupportTicket`
17. `transfer_to_human(call_sid, reason)` — Marks `handoff_required=True`, notifies operators, logs audit event
18. `search_knowledge_base_tool(query)` — Top 3 hybrid RAG policy matches with `[Source: ...]` citations

---

## 9. Hybrid Multilingual RAG Pipeline

Implemented in `app/services/rag_service.py`:

1. **Ingestion:**
   - Supports pasted text (`POST /api/knowledge`) or file upload (`PDF`/`TXT`, `POST /api/knowledge/upload` via `pypdf`).
   - Splits content via `chunk_text(chunk_size=550, overlap=80)`.
   - Stores SQL `KnowledgeDocument` (`chunk_count`, `vector_indexed`).
   - Attempts async upsert into **Qdrant** collection (if `QDRANT_URL` is configured).
2. **Multilingual Tokenization & Synonyms:**
   - Regex supports Latin + Devanagari (`U+0900–U+097F`).
   - Removes English/Hinglish/Hindi stopwords.
   - Maps bilingual synonyms to canonical concepts (e.g., `refund`, `wapas`, `paise`, `रिफंड`, `वापसी` -> `_c_refund`).
3. **Embeddings (`embed_texts`):**
   - Uses Gemini embeddings / OpenAI embeddings when configured, else deterministic **128-dim multilingual hashed embedding** fallback (zero external crash).
4. **Hybrid Retrieval & Reranking (`search_knowledge`):**
   - Computes **Okapi BM25** lexical scores across tenant document chunks.
   - Computes **vector cosine similarity** (Qdrant tenant-filtered search when active, else local embeddings).
   - Combines rankings using **Reciprocal Rank Fusion (RRF)** (`bm25_rank` + `vec_rank`).
   - Applies multilingual/exact-code reranking (`_rerank_score`).
   - Internal backend labels: `qdrant-hybrid-rrf-rerank` or `hybrid-bm25-rrf-rerank` (shown on merchant UI simply as `Enhanced Search Active` vs `Built-in Store Search`).

---

## 10. Voice Calling Pipeline & All Voice Options

Implemented in `app/routes/voice.py`, `app/services/stt_service.py`, `app/services/tts_service.py`, `app/services/livekit_service.py`:

| Component | Live Mode | Fallback / Demo Mode | Key Behavior / Settings |
| :--- | :--- | :--- | :--- |
| **Telephony (PSTN)** | Twilio REST + TwiML webhooks | Setup Required message (no fake Connected status) | Multi-tenant DID lookup (`inbound_phone_number`), `tenant_max_concurrent_calls` guard, trial-account `status_callback` retry |
| **Voice Turn Mode** | Media Streams WS (`USE_MEDIA_STREAMS=true` + HTTPS) | TwiML `<Gather>` speech/DTMF turn mode | Signed `ws_stream` JWT on WS, RMS VAD energy threshold `350.0` for **barge-in** (`clear` event), `16` silent frames (`~320ms`) turn cutoff |
| **Speech-to-Text (STT)** | Deepgram (`STT_PROVIDER=deepgram`) or Whisper (`STT_PROVIDER=whisper`) | Twilio `<Gather>` speech transcript | Pure-Python G.711 mu-law decoder, `speech_confidence_threshold=0.45`, `max_silence_retries=2`, Hindi/Hinglish/Devanagari auto-detection |
| **Text-to-Speech (TTS)** | ElevenLabs Multilingual v2 (`eleven_multilingual_v2`) | Twilio `Polly.Aditi` | Per-tenant `voice_id` override, `store_audio_clip_shared()` saves clips in Redis (300s TTL) so any stateless backend instance can serve `/voice/audio/{audio_id}` |
| **Browser Voice (WebRTC)** | LiveKit Room JWT (`LIVEKIT_URL` + key/secret) | `mode: "demo-unconfigured"` with plain setup copy | Triggered from `/live-calls` → `Start Web Call` |

---

## 11. Complete End-to-End Flows (Diagrams)

### A. Inbound Phone Call Flow

```mermaid
sequenceDiagram
    actor Customer
    participant Twilio
    participant VoiceAPI as "FastAPI /voice/*"
    participant Redis
    participant Graph as "LangGraph 7-Agent Pool"
    participant DB as "SQL DB (Tenant Scoped)"
    participant TTS as "ElevenLabs / Polly"

    Customer->>Twilio: Dials store support number
    Twilio->>VoiceAPI: POST /voice/incoming (signature verified)
    VoiceAPI->>DB: Lookup Tenant by called DID + check CallRecord
    VoiceAPI->>Redis: Check tenant_max_concurrent_calls
    alt USE_MEDIA_STREAMS=true & HTTPS
        VoiceAPI-->>Twilio: TwiML Connect Stream (wss://.../voice/media-stream?token=ws_jwt)
        Twilio->>VoiceAPI: WS audio frames (G.711 mu-law)
        VoiceAPI->>VoiceAPI: VAD energy >= 350 -> barge-in clear; 16 silent frames -> STT
    else Standard TwiML Gather
        VoiceAPI->>TTS: Synthesize tenant greeting (en-IN / hi-IN)
        VoiceAPI-->>Twilio: TwiML Gather + Play/Say
        Twilio->>VoiceAPI: POST /voice/respond (SpeechResult, Confidence)
    end
    VoiceAPI->>Graph: VoiceAgentOrchestrator.process_turn()
    Graph->>DB: Run specialist tools (orders, tracking, reviews, RAG, refunds, tickets)
    Graph->>Graph: verify_response_node checks grounded IDs & promises
    Graph->>Redis: Save history (last 12 msgs) & last_order_number
    Graph->>DB: Meter tokens, latency & estimated USD cost
    VoiceAPI->>TTS: Synthesize reply (or Polly.Aditi fallback)
    VoiceAPI-->>Twilio: Play audio / TwiML response (or transfer if handoff_required)
    Twilio->>VoiceAPI: POST /voice/status (completed)
    VoiceAPI->>DB: Finalize duration, AI summary & free active line slot
```

### B. Return & High-Value Refund Approval Flow

```mermaid
flowchart LR
    A["Customer asks to return ORD-XXXX"] --> B["Supervisor -> Refund Agent"]
    B --> C["check_return_eligibility()"]
    C -->|Not eligible| D["Honest refusal + reason explained"]
    C -->|Eligible| E["create_return_request()"]
    E --> F{"Order amount > Rs. 2,000?"}
    F -->|No| G["Auto-approved (reviewed_by: auto-policy)"]
    F -->|Yes| H["pending_approval + Notification + Audit Log"]
    H --> I["Manager opens /returns -> Approves or Rejects"]
    I --> J["Updates RefundTransaction + ReturnRequest + AuditLog"]
```

### C. Auth Session, CSRF & Refresh Rotation Flow

```mermaid
sequenceDiagram
    actor User
    participant Web as "Next.js (web/src/lib/api.ts)"
    participant Auth as "FastAPI /auth/*"
    participant DB as "UserSession + RefreshTokenRecord"

    User->>Web: Sign in (/login)
    Web->>Auth: POST /auth/login (credentials)
    Auth->>DB: Verify Argon2id/bcrypt, lockout check, LoginAttempt
    Auth-->>Web: Set HttpOnly Cookies (shopease_access 15m, shopease_refresh 7d) + shopease_csrf
    Web->>Auth: Mutating API call with X-CSRF-Token header
    alt Access cookie expired (401)
        Web->>Auth: POST /auth/refresh (with X-CSRF-Token)
        Auth->>DB: Verify unused refresh hash, rotate token in same family_id
        Note over Auth,DB: Reuse of already-used refresh token revokes entire family!
        Auth-->>Web: Fresh cookies -> Retry original request seamlessly
    end
```

### D. Compliant Outbound Follow-Up Campaign Flow

1. User triggers campaign from `/analytics` (`POST /api/campaigns/followup`) with `campaign_type` (`order_update`, `delivery_delay`, `refund_followup`, `csat_survey`, `scheduled_callback`).
2. Checks `voice:outbound` permission → monthly subscription quota (`check_subscription_quota`).
3. Checks `idempotency_key` in Redis/state store (prevents duplicate calls).
4. Checks customer `marketing_opt_out` (DND compliance) and store **IST calling hours** (`AgentConfiguration.calling_hours_start/end`).
5. Dispatches to Celery queue `ai_followups` (Redis/RabbitMQ broker configured hone par) ya inline async fallback — logs `CallRecord`, `Notification`, and `AuditLog`.

---

## 12. Database Schema, Indexes, Migrations & Demo Data

Defined in `app/db/models.py` (**27 SQLAlchemy ORM tables** + `schema_migrations` tracking table = 28 total):

| Category | Tables |
| :--- | :--- |
| **Tenancy & Auth (9)** | `tenants`, `users`, `user_sessions`, `refresh_tokens`, `auth_action_tokens`, `login_attempts`, `webauthn_passkeys`, `tenant_members`, `agent_configurations` |
| **E-Commerce & CRM (6)** | `customers`, `products`, `product_reviews`, `orders`, `order_items`, `shipments` |
| **Voice & Support (5)** | `calls`, `call_transcripts`, `call_summaries`, `support_tickets`, `ticket_messages` |
| **Returns & KB (3)** | `return_requests`, `refund_transactions`, `knowledge_documents` |
| **SaaS Ops & Billing (4)** | `notifications`, `audit_logs`, `subscriptions`, `usage_records` |

*(Note: Total ORM classes = 27 tables — core 22 SaaS models + 5 enterprise auth lifecycle tables: `user_sessions`, `refresh_tokens`, `auth_action_tokens`, `login_attempts`, `webauthn_passkeys`; plus `schema_migrations` created by `app/db/migrations.py`.)*

### Scaling & Migrations
- **Composite Indexes:** `ix_orders_tenant_status_created`, `ix_calls_tenant_started`, `ix_calls_tenant_status`, `ix_transcripts_tenant_call_created`, `ix_tickets_tenant_status_priority`, `ix_notifications_tenant_created`, `ix_audit_logs_tenant_created`, `ix_usage_tenant_period_metric`.
- **SQLite Concurrency:** Automatic `PRAGMA journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=5000`.
- **PostgreSQL Scaling:** Read replica routing (`get_read_db` when `DATABASE_READ_URL` is set), `statement_timeout=5000ms`, PgBouncer compatibility (`use_pgbouncer=True` disables prepared stmt cache), slow-query counter (`>= 250ms`).
- **Auto Migrations (`app/db/migrations.py`):** Applies `001_tenant_did_and_composite_indexes` and `002_phase4_ai_latency_cost_metering` idempotently at startup.
- **Postgres DDL Scripts (`infra/db/`):** `001_enterprise_indexes.sql`, `002_phase4_metering_columns.sql`, `pgbouncer.ini`, `postgres_partitioning.sql` (monthly range partitioning template).

### Seeded Demo Data (`ShopEase Demo Store`, `tenant-shopease-demo`)
- **Plan:** `growth` (`2500` calls/mo, `5000` tickets/mo).
- **Products (sample verified catalog):** `SHP-AUD-101` (`ShopEase SonicPods Pro ANC Earbuds`, Rs. 2499, 4.5★), plus smartwatch, keyboard, charger products with verified reviews & reported issues.
- **Customers & Orders:** `Rahul Sharma` (`+919876543210`, `ORD-1001`, `in_transit`), `Priya Nair` (`+919811223344`, `ORD-1002`, `delivered`, Rs. 3499 return queued for manager approval), `Amit Verma` (`+919900112233`, `ORD-1003`, `delivered`).
- **Demo Calls, Tickets & KB:** Pre-seeded bilingual calls (`CA_DEMO_1002`, `CA_DEMO_1003`, etc.), pending manager-approval refund, and policy KB documents.

---

## 13. Complete Backend API & WebSocket Reference

> **Dual Mounting:** Every app router (`commerce`, `support_ai`, `ops_team`, `analytics_automation`, `admin`) is mounted at **both `/api/*` and `/api/v1/*`**. `auth_router` is mounted at **both `/auth/*` and `/api/v1/auth/*`**. `voice_router` is mounted at **`/voice/*`**.

### System & Observability (`app/main.py`)
- `GET /` — Service status
- `GET /health` — Non-secret provider readiness flags (`twilio_configured`, `stt_configured`, `tts_configured`, `llm_configured`, `public_url_configured`, `state_backend`)
- `GET /health/live` — Liveness probe
- `GET /health/ready` — Deep DB connectivity check (`SELECT 1`)
- `GET /metrics` — Prometheus exposition format
- `GET /metrics/summary` — JSON runtime metrics summary

### Authentication (`/auth/*` & `/api/v1/auth/*`)
- `POST /signup` · `POST /login` · `POST /refresh` · `POST /logout` · `POST /logout-all`
- `GET /me` · `GET /sessions` · `DELETE /sessions/{session_id}` · `GET /login-history`
- `POST /verify-email` · `POST /forgot-password` · `POST /reset-password`
- `POST /mfa/setup` · `POST /mfa/verify` · `POST /mfa/disable`
- `GET /oauth/google/url` · `POST /oauth/google/callback`
- `POST /passkeys/challenge` · `POST /passkeys/register`

### CRM & E-Commerce (`commerce_api.py`, `/api/*` & `/api/v1/*`)
- Customers: `GET /customers` · `POST /customers` · `GET /customers/{customer_id}`
- Orders: `GET /orders` · `POST /orders` · `GET /orders/{order_number}`
- Shipments: `GET /shipments` · `GET /shipments/{tracking_or_order}` · `POST /shipments/{order_number}/expedite`
- Products: `GET /products` · `POST /products` · `GET /products/{product_id}` · `POST /products/{product_id}/reviews`
- Returns: `GET /returns` · `POST /returns`

### AI Support, RAG & Tickets (`support_ai_api.py`, `/api/*` & `/api/v1/*`)
- Knowledge Base: `GET /knowledge` · `POST /knowledge` · `POST /knowledge/upload` · `POST /knowledge/search` · `DELETE /knowledge/{doc_id}`
- Tickets: `GET /tickets` · `POST /tickets` · `GET /tickets/{ticket_id}` · `POST /tickets/{ticket_id}/messages` · `PATCH /tickets/{ticket_id}`
- Agent Config: `GET /settings/agent` · `PUT /settings/agent`

### Voice Ops, Team, Storage & Infra (`ops_team_api.py`, `/api/*` & `/api/v1/*`)
- Voice Ops: `POST /voice/livekit-token` · `GET /calls/live`
- Team RBAC: `GET /team` · `POST /team` · `PATCH /team/{member_id}`
- Integrations: `GET /integrations` · `POST /integrations/validate-url`
- Object Storage: `POST /storage/upload` · `GET /storage/signed/{object_key:path}`
- Workspace: `GET /workspace` · `PATCH /workspace`
- Platform Admin Only: `GET /infra/metrics` (`platform:superadmin`)

### Analytics, Campaigns, Billing & Audit (`analytics_automation_api.py`)
- `GET /analytics/ai-insights` · `POST /campaigns/followup`
- `GET /notifications` · `POST /notifications/{notification_id}/read`
- `GET /billing` · `GET /audit-logs` (`audit:read`)

### Dashboard, Calls, Refunds & Simulator (`admin_api.py`)
- `GET /analytics` (includes `voice_mode: "live" | "demo"`)
- `GET /calls` · `GET /calls/{call_sid}`
- `PATCH /orders/{order_number}/delivery` · `POST /orders/{order_number}/cancel`
- `GET /refunds` · `POST /refunds/{refund_id}/review`
- `POST /simulator/turn`

### Voice Webhooks & Streaming (`voice.py`, `/voice/*`)
- `POST /voice/incoming` (Twilio sig) · `POST /voice/respond` (Twilio sig) · `POST /voice/menu` (Twilio sig) · `POST /voice/status` (Twilio sig)
- `POST /voice/outgoing` (`voice:outbound` + quota check)
- `GET /voice/audio/{audio_id}` (shared TTS MP3 clip)
- `POST /voice/process-audio` (audio upload -> STT -> LangGraph -> TTS)
- `WS /voice/media-stream` (signed `ws_stream` JWT + real-time VAD/barge-in)

---

## 14. Background Workers, Queues, Caching & Cost Metering

- **Celery App (`app/workers/celery_app.py`):**
  - Supports **Redis** (`redis://`) ya **RabbitMQ** (`amqp://` with `confirm_publish=True`).
  - `task_acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`, `task_soft_time_limit=90s`, `task_time_limit=120s`, timezone `Asia/Kolkata`.
  - **5 Queues:** `shopease_default`, `ai_followups`, `knowledge_embeddings`, `ai_summaries`, `dead_letter_queue`.
- **Celery Tasks (`app/workers/tasks.py`):**
  - `shopease.dispatch_followup_call` (exponential backoff, `max_retries=4`, DLQ on exhaustion)
  - `shopease.ingest_knowledge_async` (`max_retries=3`, Qdrant embeddings)
  - `shopease.summarize_call_async` (`max_retries=2`, post-call summary & sentiment)
  - `shopease.handle_dead_letter` (logs failed jobs for replay/alerting)
- **Redis State & Cache Store (`app/services/state_store.py`):**
  - Timed **half-open circuit breaker** (opens 30s → exponential backoff up to 300s; auto-recovers when Redis returns).
  - Distributed lock (`SET NX PX`) preventing cache stampedes (`stampede_locks` counter).
  - Hit/miss metrics (`cache_hits`, `cache_misses`) and automatic local memory fallback for single-node dev/testing.
- **Turn Cost Metering (`app/services/business_service.py:estimate_turn_cost_usd`):**
  - LLM tokens: `$0.00015 / 1k tokens`
  - ElevenLabs TTS chars: `$0.00030 / 1k chars`
  - PSTN/STT voice duration: `$0.014 / minute`
  - Persists onto `CallRecord` (`ai_turns`, `avg_latency_ms`, `estimated_cost_usd`) and monthly `UsageRecord`.

---

## 15. Security Architecture & Guardrails

1. **Middleware (`app/middleware/security.py`):**
   - Body payload caps: `1 MB` JSON APIs, `10 MB` for `/knowledge/upload` & `/storage/upload` (`413`).
   - Dual rate limiting: Global IP RPM (`RATE_LIMIT_REQUESTS_PER_MINUTE=60`) + stricter Auth burst cap (`min(limit, 30)`). Exempt: `/health`, `/metrics`, `/voice/audio/`.
   - Trusted proxy IP resolution (`TRUSTED_PROXY_CIDRS`).
   - Security headers: `X-Request-ID`, `X-Process-Time-Ms`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy`, `Strict-Transport-Security` (in production), `Cache-Control: no-store` on `/auth*`.
2. **Webhook & WebSocket Security:** Twilio HMAC signature verification (`TWILIO_VALIDATE_SIGNATURE=true` or auto-enforced in `production` when Twilio creds exist), signed `ws_stream` JWT for `/voice/media-stream`.
3. **Log & Network Hygiene:** `PIIMaskingFilter` scrubs sensitive patterns from logs; `validate_safe_external_url()` blocks SSRF to private/loopback/metadata IPs.
4. **Tenant Isolation & RBAC:** Every query scopes by `ctx.tenant_id`, enforced server-side via `require_permissions(...)`. Cross-tenant access blocked across CRM, orders, calls, RAG, tickets, storage, and infra metrics.
5. **AI Guardrails:** `verify_response_node` blocks ungrounded `ORD-`/`TRK-` IDs and false expedited delivery promises; high-value refunds (`> Rs. 2000`) always require manager approval.

---

## 16. All Configuration & Environment Options

All options from `app/config.py` (set inside `.env` — **never commit real secrets**):

| Group | Environment Variables & Defaults |
| :--- | :--- |
| **Core App** | `APP_NAME="ShopEase AI Voice Agent"`, `APP_ENV="development"`, `HOST="0.0.0.0"`, `PORT=8000`, `LOG_LEVEL="INFO"`, `PUBLIC_BASE_URL=""` |
| **Twilio Voice** | `TWILIO_ACCOUNT_SID=""`, `TWILIO_AUTH_TOKEN=""`, `TWILIO_PHONE_NUMBER=""`, `HUMAN_SUPPORT_PHONE_NUMBER=""`, `TWILIO_VALIDATE_SIGNATURE=false`, `ALLOW_UNSIGNED_WEBHOOKS=false`, `USE_MEDIA_STREAMS=false`, `TRUSTED_PROXY_CIDRS="127.0.0.1,::1"` |
| **STT & TTS** | `STT_PROVIDER="deepgram"` (`deepgram` \| `whisper`), `DEEPGRAM_API_KEY=""`, `ELEVENLABS_API_KEY=""`, `ELEVENLABS_VOICE_ID="EXAVITQu4vr4xnSDxMaL"`, `ELEVENLABS_MODEL_ID="eleven_multilingual_v2"`, `MAX_SILENCE_RETRIES=2`, `SPEECH_CONFIDENCE_THRESHOLD=0.45` |
| **LLM** | `LLM_PROVIDER="gemini"` (`gemini` \| `openai`), `GEMINI_API_KEY=""`, `GEMINI_MODEL="gemini-3.1-flash-lite"`, `OPENAI_API_KEY=""`, `OPENAI_MODEL="gpt-4o-mini"` |
| **Database** | `DATABASE_URL="sqlite+aiosqlite:///./shopease.db"`, `DATABASE_READ_URL=""`, `USE_PGBOUNCER=false`, `DB_POOL_SIZE=20`, `DB_MAX_OVERFLOW=30`, `DB_STATEMENT_TIMEOUT_MS=5000`, `SLOW_QUERY_THRESHOLD_MS=250.0` |
| **Auth & Security** | `JWT_SECRET_KEY=""` (required in production), `JWT_ALGORITHM="HS256"`, `ACCESS_TOKEN_EXPIRE_MINUTES=15`, `REFRESH_TOKEN_EXPIRE_DAYS=7`, `COOKIE_SECURE=false`, `COOKIE_SAMESITE="lax"`, `GOOGLE_CLIENT_ID=""`, `GOOGLE_CLIENT_SECRET=""`, `MAX_FAILED_LOGINS=5`, `LOCKOUT_MINUTES=15`, `ADMIN_DEFAULT_USERNAME=""`, `ADMIN_DEFAULT_PASSWORD=""`, `CORS_ORIGINS`, `RATE_LIMIT_REQUESTS_PER_MINUTE=60` |
| **Infra & Quotas** | `REDIS_URL="redis://localhost:6379/0"`, `QDRANT_URL=""`, `QDRANT_API_KEY=""`, `LIVEKIT_URL=""`, `LIVEKIT_API_KEY=""`, `LIVEKIT_API_SECRET=""`, `CELERY_BROKER_URL=""`, `CELERY_RESULT_BACKEND=""`, `S3_BUCKET=""`, `S3_ENDPOINT_URL=""`, `S3_REGION="ap-south-1"`, `S3_ACCESS_KEY=""`, `S3_SECRET_KEY=""`, `OBJECT_STORAGE_DIR="storage"`, `CACHE_TTL_SECONDS=60`, `TENANT_AI_RPM_LIMIT=120`, `TENANT_DAILY_TOKEN_BUDGET=250000`, `TENANT_MAX_CONCURRENT_CALLS=25` |
| **Frontend Proxy** | `BACKEND_INTERNAL_URL="http://127.0.0.1:8000"` (`web/next.config.mjs`) |

---

## 17. Deployment, CI/CD, Monitoring & Testing Options

### Docker Compose Services (`docker-compose.yml`)
- **Default Stack:** `postgres` (`5432`), `redis` (`6379`), `qdrant` (`6333`), `backend` (`8000`), `celery_worker`, `web` (`3000`), `frontend` legacy (`5173`).
- **Optional Profiles:**
  - `--profile rabbitmq`: adds `rabbitmq` (`5672` AMQP, `15672` UI)
  - `--profile enterprise`: adds `pgbouncer` (`6432`), `prometheus` (`9090`), `grafana` (`3001`)
  - `--profile monitoring`: adds `prometheus` (`9090`) & `grafana` (`3001`)

### Local Run Commands (Windows PowerShell)
```powershell
# 1. Backend
cd D:\calling-agent
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 2. Frontend (Next.js)
cd D:\calling-agent\web
npm run dev   # or npm run build; npm run start

# 3. Tests & AI Eval
cd D:\calling-agent
.\.venv\Scripts\python.exe -m pytest -v --tb=short
.\.venv\Scripts\python.exe evals\run_ai_eval.py
```

### CI/CD (`.github/workflows/ci.yml`)
- On push/PR to `main`: runs `backend-verify` (`pytest -v` on Python 3.12), `frontend-verify` (`npm ci && npm run build` on Node 20), and `docker-smoke` (`docker compose build backend web celery_worker` on `main`).

### Load, Failure & Backup Tools
- `tests/load/k6_load_suite.js` — Scenarios: health/readiness, order/call reads, voice webhook burst, auth throttle spike (`p95 < 500ms`, `p99 < 1200ms`, `5xx < 1%`).
- `tests/load/run_local_load_and_failure_test.py` & `seed_scale_benchmark.py` — Local load & fault drills.
- `scripts/backup_and_verify.py` — Backup & restore verification.

---

## 18. UI/UX Design System & Visual Architecture

ShopEase ka frontend (`D:\calling-agent\web\`) ek clean, commercial SaaS design system follow karta hai — no clutter, no heavy animations, light & dark mode support, aur non-technical store owners ke liye crisp visual hierarchy.

### A. Color Tokens (`web/src/app/globals.css`)

| CSS Variable | Light Mode (`:root`) | Dark Mode (`.dark`) | Usage |
| :--- | :--- | :--- | :--- |
| `--bg` | `#f8f9fb` | `#09090b` | Page canvas background |
| `--surface` | `#ffffff` | `#111114` | Cards, sidebar, top header |
| `--surface-muted` | `#f2f4f7` | `#18181b` | Table headers, active nav items, neutral pills, subtle callouts |
| `--border` | `#e4e7ec` | `#27272a` | Hairline dividers & card borders |
| `--border-strong` | `#d0d5dd` | `#3f3f46` | Inputs, outline buttons, dashed empty states |
| `--ink` | `#101828` | `#fafafa` | Primary headings & body text |
| `--ink-muted` | `#475467` | `#a1a1aa` | Subtitles, labels, metadata |
| `--accent` | `#0f766e` | `#14b8a6` | Primary teal accent (buttons, active icons, links, charts) |
| `--accent-soft` | `#f0fdfa` | `rgba(20, 184, 166, 0.12)` | Soft accent highlight background |
| `--accent-secondary` | `#101828` | `#e4e4e7` | High-contrast secondary controls |

*(Note: `tailwind.config.ts` uses `darkMode: "class"`, toggled via `ThemeProvider.tsx` persisting `shopease_theme` in `localStorage`. Native dark controls use `color-scheme: dark`. Unused legacy `brand.*` orange entries remain in `tailwind.config.ts`.)*

### B. Typography & Branding
- **Sans Font (`--font-sans`):** `Plus Jakarta Sans` (`display: "swap"`, `font-feature-settings: "cv02", "cv03", "cv04", "cv11"`, antialiased).
- **Mono Font (`--font-mono`):** `JetBrains Mono` (reference codes, phone numbers, counts, telemetry metrics).
- **Numeric Alignment:** `.tabular-nums` helper ensures KPIs & table columns align evenly.
- **Brand Mark & Favicon:** Geometric 5-bar voice waveform SVG (`BrandMark` in `SaaSShell.tsx` + `web/src/app/icon.svg` rounded square `#0f172a` with white waveform bars).

### C. Layout Shell & Responsive Grid (`web/src/components/SaaSShell.tsx`)
- **Desktop (`lg+`):** Fixed `w-60` left sidebar (`border-r`) + flexible right column with `h-14` top header + centered main container (`max-w-7xl p-5 sm:p-7`).
- **Mobile (`<lg`):** Collapsible overlay drawer sidebar (`fixed inset-0 z-50`) triggered by hamburger button with click-outside backdrop.
- **Top Header Utilities:** Quick order/call search (`w-52`, `md+`), truthful status pill (`Live Calling Active` green dot / `Demo Mode` amber dot, `xl+`), Light/Dark toggle button.
- **Chart Palette (Recharts):** Primary `#0f766e` (Inbound / AI Resolved), Slate `#64748b` (Outbound), Sky `#0284c7`, Amber `#d97706`.

### D. Reusable UI Primitives (`web/src/components/ui.tsx`)
- **`Card`:** `rounded-lg border border-[var(--border)] bg-[var(--surface)] p-5 shadow-[0_1px_2px_rgba(16,24,40,0.04)]`
- **`Button` (5 variants):** `default` (high-contrast ink), `primary` (teal accent), `outline`, `ghost`, `danger` (`bg-red-600`) — shared disabled styling (`opacity-45`).
- **`Input`:** `rounded-md border-[var(--border-strong)]` with teal focus ring (`ring-[var(--accent)]/15`).
- **`Badge` (5 semantic tones):** `neutral`, `green` (Connected/Completed/Resolved), `amber` (Setup Required/Pending/Demo Mode), `red` (Escalated/Failed/Urgent/Revoked), `blue` (Teal-tinted info/Current).
- **`EmptyState`:** Dashed border card with clear title + next-step description.

### E. UX, Language & State-Handling Rules
- **Merchant vs Platform Admin Separation:** Business owners see plain commerce/support terminology; server telemetry, DB pools, cache circuit breakers, and vector/queue cards live exclusively behind `platform:superadmin` (`/monitoring` + Admin-only section in `/integrations`).
- **Formatting Layer (`web/src/lib/format.ts`):** Converts internal enums/IDs into human-readable labels via `formatStatusLabel`, `formatRoleLabel`, `formatLanguageLabel`, `formatSpecialistLabel`, `formatIntentLabel`, `formatCategoryLabel`, `formatLoginReason`, `formatAuditEvent` (maps `livekit_room -> Voice Session`, `tenant -> Workspace`, shortens UUIDs), `formatDeviceLabel` (maps raw User-Agent to `Chrome on Windows`, etc.), and `toFriendlyError`.
- **Resilient UI States:** Every screen provides loading states, actionable empty states, friendly error banners, and confirmation before destructive actions (e.g., order cancellation, sign out all devices).

---

## 19. Latest Bug Fixes, Verified Test Results & Honest Limitations

### Recent Bug Fixes Applied & Verified (2026-12-25)
1. **Missing favicon (`404 /favicon.ico` console error):** Added `web/src/app/icon.svg` matching ShopEase `BrandMark` (`GET /icon.svg -> 200`).
2. **Broken Tailwind opacity fragments (`/50`, `/60`):** Cleaned across 8 pages (`analytics`, `orders`, `orders/[orderNumber]`, `settings`, `team`, `calls`, `customers`, `tickets`).
3. **Unnecessary API refetch loop on `/analytics`:** Fixed `loadAll` `useCallback` dependency bug (`customerId` caused full refetch on dropdown selection) → `setCustomerId((prev) => prev || custs[0].id)` with `[]` deps.
4. **Unauthorized background polling on `/monitoring`:** Stopped 10s `setInterval` polling when `authorized !== true`.
5. **Contradictory `/integrations` status banner vs header pill:** Separated core calling (`twilio` + `llm`) from optional channels (`Standard Mode` / `Setup Required`) so active live calling no longer shows a contradictory `"Demo Mode"` banner.
6. **Raw User-Agent strings on `/settings`:** Added `formatDeviceLabel()` in `web/src/lib/format.ts` and wired it into Active Device Sessions (`Chrome on Windows` instead of `Mozilla/5.0 ...`).
7. **Pluralization typo on `/billing`:** Fixed `1 calls` / `1 tickets` / `1 follow-ups` → singular/plural (`1 call · 0 tickets · 0 follow-ups`).
8. **Duplicate token estimate overwrite in `app/agents/graph.py`:** Removed conflicting second `est_tokens` calculation (`// 4` overwriting `// 3`) so metered usage and returned `AgentTurnResult.tokens_used` stay identical.

### Verified Results (Latest Local Checks in `D:\calling-agent`)
- **Broken Tailwind scan (`rg`):** `0` remaining matches (`exit 1`).
- **Next.js Production Build (`web/`, `npm run build`):** Passed (`exit 0`, all `25` app routes + `/icon.svg` + `/_not-found` = `27` routes).
- **Pytest (`tests/`, Phases 1–7 + Enterprise E1–E6):** **`45 passed, 1 warning in 58.90s`** (`0` failed, `0` skipped, `exit 0`).
- **AI & RAG Eval (`evals/run_ai_eval.py`):** Passed (`exit 0`) — `intent_accuracy: 1.0`, `tool_selection_accuracy: 1.0`, `grounded_rate: 1.0`, `rag_recall_at_3: 1.0`, `rag_top1_accuracy: 1.0`, `rag_mrr_at_3: 1.0` (`15` intent cases, `8` RAG cases, `0` failures).
- **Live Playwright Smoke Check (`http://localhost:3000` + `http://127.0.0.1:8000`):**
  - `/icon.svg`: **`200`**
  - `/integrations`: header pill `Live Calling Active`, matching non-contradictory banner
  - `/billing`: `1 call · 0 tickets · 0 follow-ups`, `Voice Session` & `Workspace #...`
  - `/settings`: `Chrome on Windows` (`hasRawMozilla: false`)
  - `/monitoring` (merchant account): `Platform Administrator Access Required`
  - Console Errors: **`[]`** · HTTP 4xx/5xx Responses: **`[]`**

### Known Limitations & Remaining Items
1. **External Services Depending on `.env` Keys:** Local runs use standard/fallback modes where optional keys aren't set (**Speech Recognition**, **Assistant Voice Output** `Polly.Aditi`, **Browser Voice Calling** LiveKit unconfigured, **Qdrant** local hybrid index, **Redis** circuit-breaker local memory fallback). Phone Calling (`+17372508034`) and AI Support Assistant showed `Connected` in local `.env` during the walkthrough.
2. **Legacy Vite SPA (`frontend/src/App.jsx`):** Still retained in the repo with old developer jargon (`Call SID`, `HITL Approval Created`, `Twilio`, `DB & Redis state`). Recommend retiring it if unused.
3. **Minor Non-Blocking Items:**
   - `Product Code / SKU` label on `/products`.
   - Editable `Voice Style ID` text input on `/voice-agent` (could become a named speaker dropdown).
   - `eslint` is not installed in `web/package.json` (`next lint` prompts interactively to configure ESLint).
   - Third-party `LangChainPendingDeprecationWarning` (`allowed_objects`) emitted from inside `langgraph`.
4. **Remote Hosting Sync:** Local UI language cleanup, RBAC separation, `format.ts` updates, and bug fixes are **not yet pushed/deployed** to GitHub/Vercel until committed and redeployed.
5. **Load Claim Discipline:** High-scale targets (e.g., 10M+ registered users / thousands of concurrent calls) are *architectural designs*, not proven production guarantees, until full cloud staging k6/failure tests are run against PostgreSQL, PgBouncer, Redis Cluster, and Twilio/STT/TTS concurrency limits.

---

### Related Existing Docs in Repo
- [docs/CUSTOMER_INTELLIGENCE_ML.md](file:///D:/calling-agent/docs/CUSTOMER_INTELLIGENCE_ML.md) — Phase 1–8 AI Customer Intelligence, Churn, Multilingual Sentiment, Ticket Priority, MLflow MLOps, Drift & 4-Config RAG Evaluation documentation (exact measured metrics & caveats)
- [PROJECT_AUDIT/UI_UX_LANGUAGE_AUDIT.md](file:///D:/calling-agent/PROJECT_AUDIT/UI_UX_LANGUAGE_AUDIT.md) — Complete merchant vs admin UI copy audit
- [docs/ENTERPRISE_ARCHITECTURE.md](file:///D:/calling-agent/docs/ENTERPRISE_ARCHITECTURE.md) — Enterprise scaling & DR architecture
- [docs/DEPLOYMENT.md](file:///D:/calling-agent/docs/DEPLOYMENT.md) — Deployment runbook
- `PROJECT_AUDIT/` — 13 earlier deep technical audit & interview prep docs
