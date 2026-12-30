# System Architecture — ShopEase

## 1. Deployment & Component Architecture

ShopEase is engineered as a **modular monolith backend** (FastAPI) paired with a **Next.js 14 frontend**, optional asynchronous workers (Celery), and swappable state/database/AI/voice adapters.

```mermaid
flowchart TB
    subgraph Clients["External Clients & Channels"]
        WebUser["Merchant / Team Browser"]
        EndCaller["End Customer Phone (PSTN)"]
    end

    subgraph Edge["Gateway / Proxy Layer"]
        NextJS["Next.js 14 Portal (web/:3000)\nrewrites /api, /auth, /voice, /health, /metrics"]
        Nginx["Optional Nginx Gateway\n(infra/nginx/gateway.conf)"]
        TwilioEdge["Twilio Voice Edge\n(TwiML Webhooks & Media Stream WSS)"]
    end

    subgraph AppCore["FastAPI Backend (app/main.py:8000)"]
        Middleware["SecurityAndRateLimitMiddleware\n1MB/10MB caps · IP/Auth RL · Security Headers · Metrics"]
        Routers["Versioned & Compat Routers\n/auth, /api/*, /api/v1/*, /voice/*"]
        AuthSvc["auth_service.py\nJWT + HttpOnly Cookies + CSRF + MFA + Serverless Hydration"]
        Orch["VoiceAgentOrchestrator\nLangGraph 7-Node StateGraph + 15+ Tools"]
        BizSvc["business_service & ticket_service\nMulti-tenant CRM, Orders, Shipments, HITL Refunds"]
        VoiceSvc["stt_service · tts_service · livekit_service · rag_service"]
    end

    subgraph ExternalProviders["External Cloud APIs (Optional / Env-Driven)"]
        Gemini["Google Gemini REST"]
        OpenAI["OpenAI Chat & Whisper"]
        Deepgram["Deepgram Nova-2 STT"]
        ElevenLabs["ElevenLabs Multilingual v2 TTS"]
        LiveKit["LiveKit Cloud / Server"]
    end

    subgraph DataInfra["Persistence, Cache & Async"]
        DB[("SQLite (Dev / Vercel /tmp)\nor PostgreSQL (+PgBouncer / Replica)")]
        Redis[("Redis 7 (State/Cache/Locks)\nwith In-Memory Circuit Breaker Fallback")]
        Qdrant[("Qdrant Vector DB\nwith Local DB Hybrid Fallback")]
        Storage[("Local Disk /storage\nor S3 Presigned Objects")]
        Celery["Celery Worker\n(app/workers/tasks.py)"]
    end

    WebUser --> NextJS
    NextJS --> Middleware
    WebUser -.-> Nginx
    EndCaller --> TwilioEdge --> Middleware
    Middleware --> Routers
    Routers --> AuthSvc & Orch & BizSvc & VoiceSvc
    Orch --> Gemini & OpenAI & BizSvc
    VoiceSvc --> Deepgram & OpenAI & ElevenLabs & LiveKit & Qdrant
    AuthSvc & BizSvc --> DB & Redis
    VoiceSvc --> Storage & Redis
    Routers --> Celery --> Redis
```

---

## 2. Backend Module Structure (`app/`)

| Layer | Directory / File | Architectural Responsibility |
| :--- | :--- | :--- |
| **Entry Point & Composition** | `app/main.py` | Lifespan DB init + demo seeding, CORS, `SecurityAndRateLimitMiddleware`, mounts `/auth`, `/api`, `/api/v1`, `/voice`, `/health*`, `/metrics*`. |
| **Configuration** | `app/config.py` | `pydantic-settings` `Settings` cached via `@lru_cache`; validates `JWT_SECRET_KEY` presence in production; exposes `has_*_credentials()` helpers. |
| **Database Layer** | `app/db/{database,migrations,models,seed}.py`, `infra/db/migrations/` | Dual async engines (`get_engine`, `get_read_engine`), single-session read auth, WAL + `NullPool` SQLite concurrency, versioned `schema_migrations` runner, 27 ORM tables, idempotent demo store seeder. |
| **Gateway Middleware** | `app/middleware/security.py` | Body size caps (1 MB API / 10 MB uploads), trusted-proxy IP & auth rate limiting (`rl:ip:*`, `rl:auth:*`), security headers (`CSP`, `XFO`, `HSTS`), Prometheus latency instrumentation. |
| **API Routers** | `app/routes/{auth,admin_api,commerce_api,support_ai_api,ops_team_api,analytics_automation_api,voice}.py` | Thin HTTP/WebSocket controllers with `require_permissions(...)` RBAC, read-replica routing, and Subscription `429` quota enforcement. |
| **Agent Layer** | `app/agents/{state,tools,graph}.py`, `evals/run_ai_eval.py` | LangGraph `StateGraph` w/ CRM context preload, `verify_response_node`, per-tenant overrides, 2-turn low-confidence escalation, and bilingual offline eval harness. |
| **Domain & AI Services** | `app/services/*.py` | Business workflows & metering, ticket service, hybrid BM25/semantic RAG (`AsyncQdrantClient`), LLM circuit breaker, STT VAD/API client, ElevenLabs TTS (`voice_id_override`), LiveKit JWT, S3/local signed object storage, Redis state store. |
| **Security Helpers** | `app/utils/{security_filters,twilio_security}.py` | PII redaction filter (`PIIMaskingFilter`) attached to root logger, SSRF URL validator, `should_validate_twilio_signature()` validator. |
| **Async Workers** | `app/workers/{celery_app,tasks}.py` | Celery queues (`ai_followups`, `knowledge_embeddings`, `ai_summaries`, `dead_letter_queue`) over Redis or RabbitMQ (`amqp://`), Twilio follow-up dialing, async KB indexing, idempotency, DLQ. |

---

## 3. Frontend Architecture (`web/` vs `frontend/`)

### Primary Frontend: `web/` (Next.js 14 App Router + TypeScript)
- **Routing Strategy:** Client-rendered pages (`"use client"`) wrapped in `SaaSShell` (`web/src/components/SaaSShell.tsx`) sharing a responsive sidebar, workspace quick-search (`ORD-`, `CA`/`SIM-`), dark/light `ThemeProvider`, and global auth check (`GET /auth/me`).
- **API Proxy (`web/next.config.mjs`):** Uses Next.js `rewrites()` to proxy `/api/*`, `/auth/*`, `/voice/*`, `/health`, and `/metrics` to `BACKEND_INTERNAL_URL` (`http://127.0.0.1:8000` locally, `https://shopease-voice-api.vercel.app` on Vercel). Because requests remain same-origin to the browser, `HttpOnly`, `SameSite=lax` cookies bind natively to the frontend origin without cross-origin CORS cookie loss.
- **Auth Resilience (`web/src/lib/api.ts`):** Every state-mutating request attaches `X-CSRF-Token` read from `shopease_csrf`; concurrent `401` responses share one `_refreshInFlight` promise calling `POST /auth/refresh`.
- **Styling & Visualization:** Tailwind CSS + CSS custom variables (`globals.css`), `lucide-react` icons, `recharts` analytics charts on `/dashboard` and `/analytics`.

### Legacy Frontend: `frontend/` (Vite + React 18)
- Kept in repo at `D:\calling-agent\frontend` (`vite.config.js`, `src/App.jsx`, `src/api.js`) covering 5 basic tabs (`overview`, `calls`, `refunds`, `customers`, `simulator`). Superseded by `web/`.

---

## 4. Dual Deployment Modes Observed

| Mode | Triggered By | Database & State | Auth Behavior |
| :--- | :--- | :--- | :--- |
| **Local Development (`8GB RAM`)** | `.env` (`sqlite+aiosqlite:///./shopease.db`) | Local SQLite file `shopease.db` + Redis (or automatic in-memory fallback) | Strict `UserSession` + `RefreshTokenRecord` lookup in local SQLite |
| **Docker Compose Full Stack** | `docker-compose.yml` | PostgreSQL 16 + Redis 7 + Qdrant + Celery Worker + optional `enterprise`/`monitoring` profiles (PgBouncer, Prometheus, Grafana) | Strict PostgreSQL + Redis distributed state & locks |
| **Vercel Serverless Split** | `.vercel_api` -> `shopease-voice-api` + `web/` -> `shopease-voice-ai` | Ephemeral container-local `/tmp/shopease.db` + in-memory store (`VERCEL=1`) | Signed JWT claims + `sv1.` refresh tokens auto-hydrate missing `/tmp` SQLite user/tenant/session rows across serverless containers |
