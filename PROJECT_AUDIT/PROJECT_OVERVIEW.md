# Project Overview — ShopEase AI Voice Calling & Customer Support SaaS

> **Audit Scope:** Static + runtime audit of repository `D:\calling-agent` (`127` source, config, infrastructure, test, and frontend files, excluding `.venv`, `node_modules`, `.next`, `.git`, `.vercel*`, and build caches).

---

## 1. What Problem Does ShopEase Solve?

E-commerce businesses receive repetitive inbound support phone calls and require proactive outbound customer notifications around:
- **Order status, payment confirmation, delivery slot rescheduling, and cancellations**
- **Shipment tracking and delay explanations** without promising unverified delivery speedups
- **Return & refund eligibility checks** with automated approvals under policy thresholds and **human-in-the-loop (HITL)** escalation for high-value refunds
- **Product specifications, warranty, and verified customer review questions**
- **Store policy FAQ queries** (PDF/text manuals and shipping/refund policies)
- **Human specialist escalation** when issues cannot be resolved or when callers ask for a human agent

ShopEase addresses this as a **multi-tenant B2B SaaS platform** where:
1. **End Customers (Buyers)** do **not** sign in to any web UI — they interact via standard **PSTN phone calls** (Twilio webhooks / Media Streams WebSocket) in **English or Hindi/Hinglish**.
2. **Store Owners, Managers, Support Agents, and Analysts** sign in to a **Next.js SaaS Dashboard** (`web/`) to manage customers, orders, shipments, products, policy documents, AI agent voice settings, refunds, support tickets, team permissions, and call analytics.

---

## 2. Intended Users & Access Model

| Role (Normalized in `app/services/auth_service.py`) | Legacy Alias | Typical User | Primary Workspace Responsibilities |
| :--- | :--- | :--- | :--- |
| `super_admin` | — | Platform Operator | Unrestricted cross-role permission set (`platform:superadmin` + all 13 operational permissions) |
| `business_owner` | `owner` | Store Founder / Tenant Admin | Billing/usage visibility, workspace settings, team invites, refund approvals, AI config |
| `org_admin` | `admin` | Operations Administrator | All store CRM, order, KB, ticket, team management, settings, audit logs |
| `manager` | `supervisor` | Support Team Lead | High-value refund approvals (`refunds:approve`), KB, orders, tickets, outbound calls |
| `support_agent` | `agent` | Human Escalation Specialist | Assigned support tickets, live call monitoring, CRM updates, outbound follow-ups |
| `analyst` | — | Ops / BI Analyst | Analytics, AI insights, order/CRM reads, audit logs |
| `read_only` | — | Auditor / Viewer | Read-only CRM, order, and analytics views *(see `SECURITY_AUDIT.md` for route enforcement gaps)* |
| **End Customer** *(no dashboard login)* | Caller | Retail Buyer | Places inbound PSTN calls or receives outbound calls via Twilio webhooks (`/voice/*`) |

---

## 3. High-Level Capabilities & Execution Architecture

```
End Customer Phone ──▶ Twilio Edge ──▶ FastAPI Voice Router (/voice/*)
                                           │
                                           ▼
                               STT Service (Twilio Gather / Deepgram / Whisper)
                                           │
                                           ▼
                        VoiceAgentOrchestrator (LangGraph 7-Node Graph)
                         ├─ Supervisor Node (LLMService intent + regex fallback)
                         ├─ Order, Delivery, Refund, Product, Support, Escalation Nodes
                         ├─ Backend Tools (SQLAlchemy tenant queries + RAG search)
                         └─ ConversationStateStore (Redis w/ circuit breaker -> memory)
                                           │
                                           ▼
                               TTS Service (ElevenLabs -> Twilio Polly.Aditi fallback)
                                           │
                                           ▼
Store Admin / Team ──▶ Next.js Web App (26 pages, web/) ──▶ FastAPI /api/v1 & /auth
                                                                   │
                                                                   ▼
                                           SQLAlchemy Async ORM (27 tables, SQLite/Postgres)
```

---

## 4. Major Features vs. Secondary / Legacy Components

### Core Features
- **Multi-Tenant Authentication & Sessions:** Cookie-based auth (`shopease_access`, `shopease_refresh`, `shopease_csrf`), Argon2id/bcrypt password hashing, refresh rotation + reuse theft detection, TOTP MFA, lockout after 5 failed attempts, 7-role permission matrix, and ephemeral serverless SQLite cross-container session hydration.
- **Voice Telephony & Audio Pipeline:** Twilio TwiML webhooks (`/voice/incoming`, `/voice/respond`, `/voice/menu`, `/voice/status`, `/voice/outgoing`), Twilio Media Streams WebSocket (`/voice/media-stream`) with G.711 mu-law RMS VAD + barge-in interruption handling, Deepgram/Whisper STT adapters, ElevenLabs TTS + shared audio cache (`/voice/audio/{audio_id}`).
- **LangGraph 7-Node Orchestrator:** `supervisor`, `order_management`, `delivery_agent`, `refund_agent`, `product_info`, `customer_support`, and `human_handoff` wired via `langgraph.graph.StateGraph` with tool grounding (`app/agents/tools.py`).
- **E-Commerce CRM & Operations:** Tenant-isolated Customers, Products + Reviews, Orders + OrderItems, Shipments + Expedited flags, ReturnRequests + RefundTransactions (`HIGH_VALUE_REFUND_THRESHOLD = 2000.0`), SupportTickets + TicketMessages.
- **Knowledge Base & Hybrid Multilingual RAG:** PDF (`%PDF` magic checked)/TXT/Markdown ingestion offloaded via `asyncio.to_thread()`, Gemini/OpenAI semantic embeddings + multilingual Hindi/Hinglish/English BM25 + RRF + cross-signal reranker, `AsyncQdrantClient` with UUIDv5 IDs & deletion cleanup (`rag_service.py`).
- **Automated Evaluation & Concurrency Benchmarks (`evals/`, `tests/load/`):** Bilingual 23-case eval harness (`evals/run_ai_eval.py`) and async HTTP concurrency + failure-drill benchmark (`tests/load/run_local_load_and_failure_test.py`).
- **Enterprise Next.js SaaS Portal (`web/`):** 26 App Router pages (`/` landing, `/login`, `/signup`, `/dashboard`, `/voice-agent`, `/live-calls`, `/calls`, `/calls/[callSid]`, `/customers`, `/customers/[id]`, `/orders`, `/orders/[orderNumber]`, `/shipments`, `/products`, `/products/[id]`, `/returns`, `/tickets`, `/tickets/[id]`, `/knowledge-base`, `/analytics`, `/team`, `/integrations`, `/billing`, `/settings`, `/monitoring`).

### Secondary, Supporting & Legacy Components
- **Legacy Single-Tenant Frontend (`frontend/`):** React + Vite SPA (`frontend/src/App.jsx`, `frontend/Dockerfile`) targeting `/api/*` and `/auth/*` without the full Next.js SaaS module pages; retained in repo from earlier project phases.
- **Observability & Scale Blueprints (`infra/`, `scripts/`, `tests/load/`):** Prometheus `/metrics` exposition, Grafana dashboard template, alert rules, Nginx gateway config, PgBouncer transaction pool config, PostgreSQL range partitioning DDL, SQLite/Postgres backup verification script (`scripts/backup_and_verify.py`), and `k6` + Python load test scripts.
- **Background Worker Plumbing (`app/workers/`):** Celery app (`Redis` or `RabbitMQ` `amqp://` broker support) + Twilio outbound follow-up dialing (`dispatch_followup_task`), async KB vector indexing (`ingest_knowledge_async_task`), post-call summary persistence (`summarize_call_async_task`), DND/IST calling-hours enforcement, idempotency deduplication, and DLQ handling.

---

## 5. What Happens When a User Opens and Uses ShopEase

1. **Merchant Visits Web App (`web/`):** Next.js serves `/` (`web/src/app/page.tsx`) with an interactive 3-scenario demo preview (`Live Call Experience`), then `/login` or `/signup`.
2. **Authentication:** Submitting `/login` hits Next.js rewrite `/auth/login` → FastAPI `app/routes/auth.py:login`, setting HttpOnly `shopease_access` (15m), `shopease_refresh` (7d), and JS-readable `shopease_csrf`.
3. **Workspace Navigation:** Protected routes wrap content in `SaaSShell` (`web/src/components/SaaSShell.tsx`), which calls `GET /auth/me` and `GET /api/analytics` using credentials + automatic single-flight refresh retry (`web/src/lib/api.ts:tryRefreshSession`).
4. **Testing or Running Support:** Store admins configure greetings in `/voice-agent` (`PUT /api/settings/agent`), upload policy docs in `/knowledge-base`, run text conversation tests via `POST /api/simulator/turn`, place manual Twilio calls via `POST /voice/outgoing`, or review refunds (`POST /api/refunds/{refund_id}/review`).
5. **Inbound Customer Call (`PSTN -> Twilio`):** Twilio hits `POST /voice/incoming` → greeting played via ElevenLabs MP3 `<Play>` or Polly.Aditi `<Say>` → customer speech gathered to `POST /voice/respond` (or streamed via `WS /voice/media-stream`) → `VoiceAgentOrchestrator.process_turn()` → response spoken back → `POST /voice/status` summarizes and closes the call record.

---

## 6. Observed Project Strengths & Reality Check

| Dimension | Verified Reality in Codebase |
| :--- | :--- |
| **Architecture Maturity (GenAI + Backend)** | Clean separation between FastAPI routes (`app/routes/`), domain services (`app/services/`), LangGraph workflow (`app/agents/`), 27 ORM tables (`app/db/models.py`), and Next.js 14 App Router UI (`web/`). |
| **Automated Test Coverage** | All **40 pytest tests** across 14 test modules passed (`python -m pytest -v`) using isolated temporary SQLite databases and deterministic mock/fallback modes. |
| **Live Cloud Config Dependencies** | Core e-commerce CRUD, auth, simulator, hybrid DB search, and analytics work standalone. Live PSTN calls, neural STT/TTS, live LLM generation, Qdrant vector search, WebRTC LiveKit, Redis clustering, and Google OAuth require external service credentials and/or PostgreSQL + Redis infrastructure. |
| **Classical ML Presence** | **None.** This is a **GenAI / Agentic AI + Backend SaaS** project; it does not train custom scikit-learn/PyTorch models or use neural embedding models locally (embeddings are deterministic `blake2b` token hashes). |
