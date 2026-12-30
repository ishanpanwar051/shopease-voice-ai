# ShopEase — AI Voice Calling, Customer Support & Customer Intelligence SaaS

> **Live Demo (Earlier Build):** https://shopease-voice-ai.vercel.app  
> **Backend API & Swagger Docs:** https://shopease-voice-api.vercel.app/docs *(Health: `/health`)*  
> **GitHub Repository:** https://github.com/ishanpanwar051/shopease-voice-ai  
> **Demo Sign-In:** `admin@shopease.local` / `shopease-dev-admin` — or click **Get started** to create an isolated store workspace.  
> *(Note: Public Vercel demo runs on serverless ephemeral SQLite + deterministic tool fallback mode with no private billing keys exposed. Latest local upgrades in `D:\calling-agent` — `/intelligence`, ML/MLOps, UI jargon cleanup, and bug fixes — have not been pushed/redeployed yet.)*

A multi-tenant, production-oriented **AI Autonomous Voice Calling, Customer Support & E-commerce Customer Intelligence SaaS Platform** built with **FastAPI**, **Next.js 14 (TypeScript, Tailwind CSS, Recharts)**, **LangGraph (7 Agents / 15+ Tools)**, **Twilio**, **Deepgram**, **ElevenLabs**, **LiveKit**, **Qdrant**, **PostgreSQL / SQLite**, **Redis / RabbitMQ / Celery**, **scikit-learn / XGBoost / LightGBM / SHAP / DistilBERT / MLflow**, and **Docker** — engineered to run comfortably on an **8 GB RAM laptop**.

---

## Key Capabilities

### 1. Multi-Tenant AI Voice Support SaaS
- **7-Agent LangGraph Orchestrator (`app/agents/graph.py` & `app/agents/tools.py`):**
  1. `supervisor` — Bilingual intent classification & entity extraction (`ORDER`, `TRACKING`, `DATE`, `SLOT`)
  2. `order_management` — Real-time order status, rescheduling, and cancellations
  3. `delivery_agent` — Shipment tracking with scan timestamps, delay detection → automatic `SupportTicket`, and **courier-confirmed expedited delivery checks** (never fabricates faster dates)
  4. `refund_agent` — Return policy validation, return requests, refund status, and human approval (HITL) for large refunds (`> Rs. 2000`)
  5. `product_info` — Specifications, warranty, return window, and verified customer review summaries
  6. `customer_support` — Knowledge Base RAG answers with source citations (`pypdf` + Qdrant adapter / local hybrid fallback)
  7. `human_handoff` — Escalation notifications & Twilio `<Dial>` human transfer
- **Real-Time Voice & Telephony (`app/routes/voice.py`, `app/services/`):**
  - Twilio webhooks + signature verification + Media Streams WebSocket + multi-tenant DID routing (`inbound_phone_number`)
  - Deepgram / Whisper STT (`stt_service.py`), ElevenLabs multilingual TTS / `Polly.Aditi` fallback (`tts_service.py`), LiveKit WebRTC token service (`livekit_service.py`)
- **Hybrid Multilingual RAG (`app/services/rag_service.py`):**
  - Gemini (`gemini-embedding-001` / `text-embedding-004`) & OpenAI (`text-embedding-3-small`) embeddings + Okapi BM25 + Reciprocal Rank Fusion (`RRF`) + Hindi/Hinglish/English reranker + `AsyncQdrantClient` UUIDv5 IDs
  - Anti-hallucination `verify_response_node`, preloaded CRM/order `customer_context`, and low-confidence human escalation
- **Automated Compliant Follow-Ups (`app/workers/`):**
  - Celery + Redis / RabbitMQ (`amqp://`) tasks for `order_update`, `delivery_delay`, `refund_followup`, `csat_survey`, and `scheduled_callback` enforcing DND (`marketing_opt_out`), calling hours (`09:00-21:00 IST`), idempotency, retries, and DLQ

### 2. Enterprise Security, RBAC & Multi-Tenant Architecture
- **Authentication (`HttpOnly` Cookies + CSRF):** Argon2id password hashing (offloaded via `asyncio.to_thread`), 15m JWT access tokens + rotating 7d refresh tokens with family revocation on token theft/reuse, TOTP MFA, progressive lockout, suspicious IP logging, signed WebSocket stream tokens (`ws_token`). Tokens are never stored in `localStorage`.
- **7-Role Server-Side RBAC:** `super_admin`, `business_owner`, `org_admin`, `manager`, `support_agent`, `analyst`, and `read_only` enforced via `require_permissions(...)`.
- **Merchant vs Platform Admin UI Separation:** Plain business English across merchant screens (`web/src/lib/format.ts`); server telemetry, DB pools, cache circuit breakers, and model promotion controls live behind `platform:superadmin` (`/monitoring`, admin section in `/integrations`, MLOps actions in `/intelligence`).
- **Database Scalability:** `22` core commerce/voice/support tables + `7` ML/MLOps tables (+ enterprise auth/session tables), primary/read-replica routing (`DATABASE_READ_URL`), composite indexes, SQL migrations (`app/db/migrations.py`, `infra/db/migrations/`), PgBouncer (`infra/db/pgbouncer.ini`), PostgreSQL partitioning DDL (`infra/db/postgres_partitioning.sql`), and backup drill script (`scripts/backup_and_verify.py`).
- **Observability:** Prometheus `/metrics`, Grafana dashboard, alert rules, `/monitoring` admin dashboard, PII log masking, and GitHub Actions CI/CD (`.github/workflows/ci.yml`).

### 3. AI Customer Intelligence, ML, MLOps & RAG Evaluation (`app/ml/`, `/intelligence`)
> **Integrity Notice:** Because the local database only has `3` seeded customers, `3` orders, `2` tickets, and `2` policy docs, all supervised ML models are trained on **reproducible synthetic experimental datasets** (`synthetic_experimental`) and registered as `candidate` only — never auto-promoted to `production` without explicit `platform:superadmin` approval.

| Module | Winning Model / Engine | Holdout / Eval Metrics | Key Caveat |
| :--- | :--- | :--- | :--- |
| **Customer Churn** (`3,000` rows, `18.67%` pos) | `logistic_regression` (`v1_20261225_115013`) | ROC-AUC `0.8506`, PR-AUC `0.6878`, F1 `0.5432`, Recall `0.7395`, Brier `0.1611` | Compared vs RF/XGBoost/LightGBM + 5-fold CV + SHAP (`days_since_last_purchase` top driver). |
| **Ticket Priority** (`2,400` rows, 4 classes) | `logistic_regression` (`v1_20261225_115036`) | Macro-F1 `0.9516`, Weighted-F1 `0.9458`, Critical Recall `0.9859` | Genuine `480/480` val tie with RF at 6% synthetic noise ceiling; `critical` triggers escalation alerts. |
| **Sentiment / Emotion / Urgency** (`56` curated samples) | DistilBERT (`lxyuan/distilbert-base-multilingual-cased-sentiments-student`) | Accuracy `0.5000`, Macro-F1 `0.4167`, Emotion F1 `0.4435`, Urgency F1 `0.6352` | Review-distilled zero-shot domain shift (`0` neutrals predicted on support queries). |
| **Sentiment Fallback** (`56` curated samples) | `bilingual-lexical-fallback-v1` | Accuracy `0.9107`, Macro-F1 `0.9124`, Emotion F1 `0.9196`, Urgency F1 `0.6920` | Deterministic cue baseline (`en`/`hinglish`/`hindi_devanagari`), not generalized NLU. |
| **RAG Ablation** (`28` bilingual cases, `6` docs, `K=3`) | `hybrid_rrf_rerank` vs `bm25_only` | `hybrid_rrf_rerank`: MRR `0.8929`, NDCG@3 `0.9022`, R@3 `0.9286`, P@3 `0.3095`, Faithfulness `0.9494` | `bm25_only` led R@3 (`0.9643`) & Faithfulness (`0.9736`); max P@3 is `0.3333` (1 gold doc / `K=3`). |
| **MLOps & Drift** | MLflow 3.19 SQLite + PSI/KS (`scipy`) | Baseline `overall_drift_detected=false`, `drift_share=0.0` (`23` MLflow runs) | Local SQLite tracking in `artifacts/mlflow/mlflow.db`. |

Full metrics, SHA-256 dataset provenance, raw DistilBERT logit diagnostics, and API contracts: [`docs/CUSTOMER_INTELLIGENCE_ML.md`](docs/CUSTOMER_INTELLIGENCE_ML.md).

---

## Frontend Pages (`web/`, `26` App Pages / `28` Build Routes)

Built with **Next.js 14 App Router, TypeScript, Tailwind CSS, Lucide Icons, Light/Dark Mode, and Recharts**:
- **Public & Auth:** `/`, `/login`, `/signup`
- **Operations & Overview:** `/dashboard`, `/analytics`, `/intelligence` (8 tabs: Overview, Customer Churn, Sentiment, Ticket Priority, Model Performance, MLOps & Drift, RAG Evaluation, Customer Insights), `/live-calls`, `/calls`, `/calls/[callSid]`
- **CRM & Commerce:** `/customers`, `/customers/[id]`, `/orders`, `/orders/[orderNumber]`, `/shipments`, `/products`, `/products/[id]`, `/returns`
- **Support & AI Studio:** `/tickets`, `/tickets/[id]` (supports `low` / `medium` / `high` / `urgent` / `critical`), `/voice-agent`, `/knowledge-base`
- **Admin, Billing & Platform:** `/team`, `/integrations`, `/billing`, `/settings`, `/monitoring` (`platform:superadmin` only)
- Plus `/icon.svg` and `/_not-found` (`28` total routes in `next build`).

---

## Project Structure

```text
D:\calling-agent/
├── .venv/                             # Python 3.12 virtual environment
├── .env / .env.example                # Secrets & environment config template
├── requirements.txt                   # Slim core backend dependencies
├── requirements-ml.txt                # Optional ML/NLP/MLflow stack (CPU PyTorch, sklearn, XGB, LGBM, SHAP, Transformers)
├── docker-compose.yml                 # Postgres, Redis, RabbitMQ profile, Qdrant, FastAPI, Celery, Next.js Web
├── bin/cloudflared.exe                # Cloudflare HTTPS tunnel for Twilio webhooks
├── CHANGES_SUMMARY.md                 # Complete diff inventory vs commit 10560b9
├── SHOPEASE_COMPLETE_DOCUMENTATION.md # Master end-to-end architecture & feature documentation
├── docs/
│   ├── CUSTOMER_INTELLIGENCE_ML.md    # Phases 1-8 ML, MLOps, DistilBERT diagnostic & RAG eval report
│   ├── ENTERPRISE_ARCHITECTURE.md     # 12 enterprise architecture diagrams & scaling plan
│   └── DEPLOYMENT.md                  # Docker & AWS-ready production deployment guide
├── PROJECT_AUDIT/                     # 14 technical audit, UI/UX language audit & interview prep docs
├── app/
│   ├── config.py                      # Pydantic settings
│   ├── main.py                        # FastAPI app, middleware, API versioning (/api & /api/v1)
│   ├── middleware/                    # Security headers, rate limiting, PII masking
│   ├── agents/                        # 7-agent LangGraph orchestrator & 15+ tenant-scoped tools
│   ├── db/                            # SQLAlchemy models, primary/read-replica engine, migrations & seeder
│   ├── ml/                            # Datasets, features, training, inference, MLflow, drift & RAG evaluator
│   ├── routes/                        # auth, commerce, support_ai, ops_team, analytics_automation, admin, voice, intelligence
│   ├── services/                      # auth, business, rag, ticket, livekit, llm, stt, tts, state_store
│   └── workers/                       # Celery + Redis/RabbitMQ compliant follow-up & async workers
├── evals/run_ai_eval.py               # Bilingual intent, tool, grounding & RAG eval harness
├── infra/                             # SQL migrations, PgBouncer, partitioning DDL, Prometheus/Grafana
├── web/                               # Next.js 14 TypeScript SaaS portal (26 pages + format.ts)
├── frontend/                          # Legacy Vite SPA (retained)
└── tests/                             # Full Pytest suite (57 tests across Phases 1-7, E1-E6 & ML/MLOps)
```

---

## Quick Start (Local Windows PowerShell)

### 1. Start FastAPI Backend
*(Set `SHOPEASE_DISABLE_TRANSFORMER=1` for lightweight CPU/RAM fallback mode on 8 GB laptops.)*
```powershell
cd D:\calling-agent
$env:SHOPEASE_DISABLE_TRANSFORMER='1'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 2. Build & Start Next.js Frontend
```powershell
cd D:\calling-agent\web
npm run build
npm run start -- -p 3000
```
Open:
- App: http://localhost:3000
- Login: http://localhost:3000/login *(or `/signup` for a fresh isolated store workspace)*
- Customer Intelligence & MLOps: http://localhost:3000/intelligence
- Swagger API Docs: http://127.0.0.1:8000/docs

### 3. Optional: Bootstrap ML Stack & Experiments
```powershell
cd D:\calling-agent
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe -m app.ml.bootstrap
# Include pretrained DistilBERT Transformer evaluation (~500 MB download once):
.\.venv\Scripts\python.exe -m app.ml.bootstrap --transformer
```

### 4. Run Verification Suites
```powershell
cd D:\calling-agent
$env:SHOPEASE_DISABLE_TRANSFORMER='1'
.\.venv\Scripts\python.exe -m pytest -v --tb=short
.\.venv\Scripts\python.exe evals\run_ai_eval.py
```

---

## Latest Verified Results (2026-12-25)

- **Pytest:** `57 passed, 1 warning in 121.37s` (`exit 0`; warning is third-party `LangChainPendingDeprecationWarning` inside `langgraph`).
- **Next.js Production Build:** Passed (`exit 0`, all `28` routes including `/intelligence` at `8.96 kB`).
- **AI & RAG Eval (`evals/run_ai_eval.py`):** Passed (`exit 0`, `1.0` across all `6` metrics on `15` intent + `8` RAG cases).
- **Live Browser Verification (`/intelligence` as merchant):** All `8` tabs rendered cleanly in light & dark mode, `0` console errors, `0` HTTP 4xx/5xx responses, admin-only MLOps controls properly hidden.

---

## Documentation Index

### Root Docs
- [`SHOPEASE_COMPLETE_DOCUMENTATION.md`](SHOPEASE_COMPLETE_DOCUMENTATION.md) — Master architecture, features & workflow guide
- [`CHANGES_SUMMARY.md`](CHANGES_SUMMARY.md) — Exact `git diff` inventory vs commit `10560b9`

### `docs/` Folder
- [`docs/CUSTOMER_INTELLIGENCE_ML.md`](docs/CUSTOMER_INTELLIGENCE_ML.md) — Full ML, NLP, MLOps & RAG eval report
- [`docs/ENTERPRISE_ARCHITECTURE.md`](docs/ENTERPRISE_ARCHITECTURE.md) — Enterprise scaling & HA architecture diagrams
- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) — Production deployment checklist & runbook

### `PROJECT_AUDIT/` Folder (`14` Docs)
- `PROJECT_OVERVIEW.md`, `COMPLETE_FEATURES.md`, `SYSTEM_ARCHITECTURE.md`, `COMPLETE_WORKFLOW.md`
- `AI_ML_ARCHITECTURE.md`, `TECHNOLOGY_STACK.md`, `API_DOCUMENTATION.md`, `DATABASE_DOCUMENTATION.md`
- `SECURITY_AUDIT.md`, `PERFORMANCE_AUDIT.md`, `BUGS_AND_MISSING_FEATURES.md`, `IMPROVEMENT_ROADMAP.md`
- `INTERVIEW_PREPARATION.md`, `UI_UX_LANGUAGE_AUDIT.md`
