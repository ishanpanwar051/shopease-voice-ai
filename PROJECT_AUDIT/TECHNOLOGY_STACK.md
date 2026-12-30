# Technology Stack Audit — ShopEase

Every package and infrastructure dependency in `requirements.txt`, `web/package.json`, `frontend/package.json`, `docker-compose.yml`, and `infra/` is categorized below by whether it is **Actively Used**, **Conditionally Used (Fallback-Ready)**, or **Declared / Template Only**.

---

## 1. Programming Languages
| Technology | Where Used | Why Used | Active Status |
| :--- | :--- | :--- | :--- |
| **Python 3.12** | `app/`, `tests/`, `scripts/` | Async FastAPI backend, LangGraph agent orchestration, SQLAlchemy 2.0 ORM, pytest suite. | **Actively Used** (`Python 3.12.10` verified in `.venv`). |
| **TypeScript 5.6** | `web/src/` | Type-safe Next.js 14 App Router UI pages, API client (`web/src/lib/api.ts`), shared components. | **Actively Used** (`npm run build` compiled). |
| **JavaScript (ES / JSX)** | `frontend/src/`, `tests/load/k6_load_suite.js`, `web/next.config.mjs` | Legacy Vite React SPA and k6 load test suite. | **Partially Active** (`frontend/` is legacy; `k6_load_suite.js` is external CLI load script). |
| **SQL (PostgreSQL DDL)** | `infra/db/postgres_partitioning.sql` | Declarative monthly `RANGE` partitioning script for `calls`, `call_transcripts`, `audit_logs`. | **Blueprint / Manual DDL** (not auto-executed by `init_db()`). |

---

## 2. Frontend Technologies
| Package / Tool | Version (`web/package.json`) | Used In | Status |
| :--- | :--- | :--- | :--- |
| **Next.js** | `^14.2.21` (`14.2.35` installed) | `web/src/app/*`, `web/next.config.mjs` rewrites | **Actively Used** (26 App Router pages built & deployed). |
| **React / React DOM** | `^18.3.1` | `web/` & `frontend/` | **Actively Used**. |
| **Tailwind CSS / PostCSS** | `^3.4.15` | `web/src/app/globals.css`, `web/tailwind.config.ts` | **Actively Used**. |
| **Recharts** | `^2.13.3` | `web/src/app/dashboard/page.tsx`, `web/src/app/analytics/page.tsx` | **Actively Used** (`AreaChart`, `PieChart`, `BarChart`). |
| **Lucide React** | `^0.460.0` | `web/src/components/SaaSShell.tsx` & pages, `frontend/src/App.jsx` | **Actively Used**. |
| **clsx / tailwind-merge** | `^2.1.1` / `^2.5.4` | `web/src/components/ui.tsx` | **Actively Used**. |
| **Vite** *(Legacy)* | `^5.4.11` | `frontend/` (`vite.config.js`) | **Legacy Duplicate** (retained in repo alongside Next.js `web/`). |

---

## 3. Backend Frameworks & Core Libraries
| Package (`requirements.txt`) | Modules Depending On It | Why Used | Status |
| :--- | :--- | :--- | :--- |
| **fastapi (`>=0.115.0`)** | `app/main.py`, `app/routes/*.py`, `app/services/auth_service.py` | Async REST + WebSocket API framework with OpenAPI schema generation & dependency injection. | **Actively Used**. |
| **uvicorn[standard] (`>=0.32.0`)** | `Dockerfile`, local runtime | ASGI server running `app.main:app`. | **Actively Used**. |
| **pydantic-settings (`>=2.6.0`)** | `app/config.py` | Typed env config loading + validation (`Settings`). | **Actively Used**. |
| **python-dotenv (`>=1.0.1`)** | Loaded via `pydantic-settings` `env_file=".env"` | Development `.env` parsing. | **Actively Used**. |
| **python-multipart (`>=0.0.12`)** | `app/routes/voice.py`, `app/routes/support_ai_api.py`, `app/routes/ops_team_api.py` | Twilio form webhooks (`Form(...)`) & PDF/audio `UploadFile` uploads. | **Actively Used**. |
| **httpx (`>=0.27.0`)** | `app/services/{llm,stt,tts}_service.py`, `app/routes/auth.py`, `tests/` | Async HTTP calls to Gemini, OpenAI, Deepgram, Whisper, ElevenLabs, Google tokeninfo, + pytest `ASGITransport`. | **Actively Used**. |

---

## 4. AI / LLM / RAG / Voice Technologies
| Package / External API | Modules Depending On It | Why Used | Status |
| :--- | :--- | :--- | :--- |
| **langgraph (`>=0.2.0`)** | `app/agents/graph.py` | Compiles `StateGraph(AgentState)` with conditional routing across 7 agent nodes. | **Actively Used**. |
| **langchain-core (`>=0.3.0`)** | Listed in `requirements.txt` (transitive dep of `langgraph`) | LangGraph core schema compatibility (`langsmith`/`langchain_core`). | **Declared / Transitive** (not imported directly in `app/`). |
| **pypdf (`>=5.0.0`)** | `app/services/rag_service.py` | Extracts text from uploaded store policy PDFs. | **Actively Used**. |
| **qdrant-client (`>=1.12.0`)** | `app/services/rag_service.py` (`AsyncQdrantClient`) | Optional async vector search/upsert/delete + tenant filtering with UUIDv5 IDs. | **Conditional** (falls back to `hybrid-bm25-rrf-rerank` when `QDRANT_URL` unset; stripped in serverless `.vercel_api`). |
| **twilio (`>=9.3.0`)** | `app/routes/voice.py`, `app/utils/twilio_security.py`, `app/workers/tasks.py` | TwiML XML generation (`VoiceResponse`, `Gather`, `Stream`), async-offloaded REST `Client` outbound calls & Celery follow-ups, `RequestValidator`. | **Actively Used** (outbound live calls require Twilio creds). |
| **Google Gemini API / OpenAI API** | `app/services/llm_service.py`, `app/services/rag_service.py`, `app/services/stt_service.py` | Intent classification, response generation, call summarization, semantic embeddings (`gemini-embedding-001`/`text-embedding-3-small`), Whisper STT. | **Conditional via `httpx`** (regex/BM25/multilingual fallback when keys absent or offline). |
| **Deepgram / ElevenLabs APIs** | `app/services/stt_service.py`, `app/services/tts_service.py` | Audio stream/file STT (`nova-2`) and Hindi/English TTS (`eleven_multilingual_v2`). | **Conditional via `httpx`** (Twilio `<Gather>` & `<Say voice="Polly.Aditi">` fallback when unconfigured). |
| **LiveKit JWT** | `app/services/livekit_service.py` | Signs HS256 WebRTC room access tokens using `PyJWT`. | **Conditional** (returns `demo-unconfigured` status without `LIVEKIT_*` env vars). |

---

## 5. Databases, Caching, Workers & Auth
| Package / Tech | Modules Depending On It | Why Used | Status |
| :--- | :--- | :--- | :--- |
| **sqlalchemy (`>=2.0.35`)** | `app/db/*`, `app/services/*`, `app/routes/*` | Async ORM across 27 tables + read-replica session factory + slow-query event hooks. | **Actively Used**. |
| **aiosqlite (`>=0.20.0`)** | `app/db/database.py` | Async SQLite driver for local dev, pytest, and Vercel ephemeral `/tmp`. | **Actively Used**. |
| **asyncpg (`>=0.30.0`)** | `app/db/database.py` | Async PostgreSQL driver for Docker/production DB + PgBouncer mode. | **Conditional** (used when `DATABASE_URL` uses `postgresql+asyncpg://`). |
| **greenlet (`>=3.1.0`)** | Required by SQLAlchemy async engine | AsyncIO greenlet bridge for SQLAlchemy. | **Actively Used**. |
| **redis (`>=5.2.0`)** | `app/services/state_store.py` | Conversation state (`call_state:*`), rate limits, TTS clips, cache stampede locks, revocations. | **Conditional** (circuits open to local `_memory_store` if Redis unreachable). |
| **celery (`>=5.4.0`) + kombu/AMQP** | `app/workers/celery_app.py`, `app/workers/tasks.py` | Follow-up campaigns (Twilio REST), async KB ingestion (`ingest_knowledge_async`), post-call summaries (`summarize_call_async`), and DLQ routing over Redis or RabbitMQ (`amqp://`). | **Conditional** (falls back to inline execution when `CELERY_BROKER_URL` unset; RabbitMQ profile in `docker-compose.yml`). |
| **argon2-cffi (`>=23.1.0`) / bcrypt (`>=4.2.0`)** | `app/services/auth_service.py` | Password hashing (`Argon2id` primary, `bcrypt` legacy verification). | **Actively Used**. |
| **PyJWT (`>=2.9.0`)** | `app/services/auth_service.py`, `app/services/livekit_service.py` | HS256 JWT access tokens, MFA challenge tokens, serverless refresh tokens (`sv1.`), LiveKit room tokens. | **Actively Used**. |
| **pyotp (`>=2.9.0`)** | `app/routes/auth.py` | TOTP 6-digit MFA secret generation & verification. | **Actively Used**. |

---

## 6. Cloud, DevOps, Testing & Monitoring
| Technology | Where Used | Why Used | Status |
| :--- | :--- | :--- | :--- |
| **Docker & Docker Compose** | `Dockerfile`, `web/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml` | Local/server multi-container orchestration (`postgres`, `redis`, `qdrant`, `backend`, `celery_worker`, `web`, `frontend`, `pgbouncer`, `prometheus`, `grafana`). | **Ready Blueprint** (`infra/` + Compose defined; live deployment currently runs on Vercel). |
| **Vercel (`shopease-voice-ai` & `shopease-voice-api`)** | `web/next.config.mjs` + `.vercel_api` build script | Cloud hosting for Next.js frontend + FastAPI serverless API. | **Actively Deployed** (`https://shopease-voice-ai.vercel.app`). |
| **GitHub Actions CI/CD** | `.github/workflows/ci.yml` | Runs `pytest -v`, Next.js `npm run build`, and `docker compose build`. | **Configured**. |
| **prometheus-client (`>=0.21.0`)** | `app/services/metrics_service.py`, `app/main.py` | Exposes `/metrics` Prometheus counters/histograms + `/api/v1/infra/metrics` telemetry. | **Actively Used** (Prometheus/Grafana containers in `infra/monitoring/` are optional Compose profile). |
| **pytest / pytest-asyncio** | `pytest.ini`, `tests/test_*.py` | 45 unit, integration, tenant-isolation, RAG/eval, worker, quota, and security regression tests. | **Actively Used** (45/45 passed in `49.14s`). |
| **AI Eval & Load Suites (`evals/`, `k6`)** | `evals/run_ai_eval.py`, `tests/load/k6_load_suite.js`, `tests/load/run_local_load_and_failure_test.py` | Bilingual English/Hinglish/Hindi agent + RAG eval (`23` cases) and local HTTP concurrency/outage drills. | **Actively Verified** (`evals`: `1.000` scores; local load: 0% 5xx under 25-concurrency burst). |
| **Cloudflare Tunnel (`bin/cloudflared.exe`)** | `bin/cloudflared.exe` | Local HTTPS tunnel for Twilio webhook dev testing. | **Local Utility** (binary stored in `bin/`). |
