# Performance & Scalability Audit — ShopEase

> **Verification Note:** High-concurrency capacity (`10K / 100K / 1M` users) requires provisioned multi-node cloud infrastructure (`infra/`, Kubernetes, managed Postgres/Redis) and cannot be claimed without multi-node production load testing. Below are exact **verified local single-node measurements** executed after Phase 4 optimizations.

---

## 1. Verified Runtime, Load & Build Observations

| Check Executed | Observed Result | Source |
| :--- | :--- | :--- |
| Full Pytest Suite (`45` tests, isolated SQLite + Argon2id + ASGI) | **45/45 passed in 49.14s** (`~1.09s/test`; improved from `57.65s` across 40 tests after async Argon2 offloading + single-session read dependencies) | `.venv\Scripts\python.exe -m pytest -v` |
| Bilingual AI & RAG Offline Eval (`23` cases) | **1.000 Intent Accuracy (`15/15`), 1.000 Tool Selection (`15/15`), 1.000 Grounded Rate, 1.000 RAG Recall@3 & MRR@3 (`8/8`)** | `.venv\Scripts\python.exe evals\run_ai_eval.py` |
| Local Concurrency & Failure Benchmark (Uvicorn port `8765`, WAL SQLite, `25` concurrent) | `/health/ready`: **86.19 RPS** (`0%` 5xx, P95 `405.41ms`) · `/api/v1/orders`: **51.53 RPS** (`0%` 5xx, P95 `853.35ms`) · `/voice/incoming`: **12.42 RPS** (`0%` 5xx, P95 `3807.1ms`) · `/metrics`: **147.23 RPS** (`0%` 5xx, P95 `185.45ms`) · Redis + LLM Outage Drills: **`true`** | `tests/load/run_local_load_and_failure_test.py` |
| Next.js 14 Production Build (`23` routes compiled + tree-shaken) | **Compiled cleanly**, zero TS/ESLint errors | `npm run build` in `web/` |

*(Note: During initial 25-concurrency load testing, `api_v1_orders_read_spike` exposed a real SQLite connection-pool deadlock caused by holding both `get_db` in `get_current_tenant_context` and `get_read_db` in `GET` handlers over SQLite's default 15-connection QueuePool. Resolved cleanly via SQLite WAL + `NullPool` and `get_read_tenant_context`, eliminating `100%` timeouts down to `0.0%` 5xx errors.)*

---

## 2. Performance Bottlenecks — Resolved vs Remaining

### A. Synchronous Blocking I/O Inside `async def` Handlers — **RESOLVED**
1. **Async Qdrant Client (`app/services/rag_service.py`):** Switched to `AsyncQdrantClient` for non-blocking vector search, upsert, and cleanup.
2. **Async Twilio REST Client (`app/routes/voice.py`):** Wrapped `twilio.rest.Client.calls.create(...)` in `asyncio.to_thread()`.
3. **Async PDF Parsing (`app/services/rag_service.py`):** Added `extract_text_from_upload_async` using `asyncio.to_thread()` inside `/api/knowledge/upload`.
4. **CPU-Bound Argon2id Offloading (`app/services/auth_service.py`):** Added `hash_password_async` and `verify_password_async` via `asyncio.to_thread()` across login, signup, reset, and team invites.

### B. Database & ORM Scaling Optimizations — **RESOLVED (Except Ephemeral Vercel `/tmp`)**
1. **SQL Analytics Aggregation (`analytics_automation_api.py` & `business_service.py`):** Consolidated `/analytics` and `/analytics/ai-insights` to SQL `COUNT`, `SUM(CASE ...)`, `AVG`, and `GROUP BY` queries via `get_read_db`.
2. **Read Replica + Single-Session Auth (`commerce_api.py`, `support_ai_api.py`, `ops_team_api.py`, `auth_service.py`):** Wired `get_read_tenant_context` + `get_read_db` across all list/detail `GET` endpoints; tuned SQLite WAL mode + `NullPool` to avoid QueuePool starvation.
3. **Hybrid Candidate Pool Pre-Filtering (`rag_service.py`):** Dense remote embeddings are computed only on the top BM25 candidate slice rather than blindly embedding every chunk on query.
4. **Remaining Infra Condition:** Production serverless deployments using `/tmp/shopease.db` still require connecting managed Neon/RDS PostgreSQL + Upstash Redis for persistent multi-container state.

### C. AI Voice Latency Budget — **OPTIMIZED (Streaming STT/TTS Upgrade Path Open)**
- Media Streams trailing silence VAD threshold tuned from ~500ms (`25` frames) down to ~320ms (`16` frames) while preserving barge-in interruption clearing (`voice.py`), and per-tenant `AgentConfiguration.voice_id` wired dynamically.
- **Remaining Latency Opportunity:** Full-duplex streaming WebSocket STT (Deepgram live WS) + streaming ElevenLabs WebSocket TTS + single-pass `bind_tools` LLM calling can reduce live cloud turn latency below `<700ms`.

### D. Caching & Worker Architecture Gaps
- **Positive:** `ConversationStateStore` provides timed circuit breaker (`30s` exponential backoff to `300s`), distributed Redis `SET NX PX` stampede locks (`get_or_set_cached`), and versioned cache keys (`bump_cache_version`).
- **Gap:** When `REDIS_URL` is unreachable (`redis` unset/offline), all caching, rate limits (`rl:ip:*`), AI token budgets (`ai_tokens:*`), and `call_state:*` degrade to single-process Python `_memory_store` dicts — invalid across multiple Uvicorn/Gunicorn workers. Also TTS clips are cached as base64 JSON strings in Redis (`tts_clip:{clip_id}`), consuming ~33% extra Redis RAM vs storing audio in S3/R2.

---

## 3. Infrastructure Blueprint to Scale Cleanly

| User Scale Target | Database & Caching Tier | Compute & Voice Workers | Critical Code Changes Needed |
| :--- | :--- | :--- | :--- |
| **10,000 Users** *(~100–500 concurrent)* | Managed PostgreSQL 16 (single primary + PgBouncer transaction pool `pool_size=40`), Managed Redis (`call_state`, sessions, rate limits) | 2–4 stateless FastAPI instances behind Nginx/ALB (`infra/nginx/gateway.conf`), 1 Next.js SSR node, 1 Celery worker | Move `QdrantClient` & Twilio REST to `AsyncQdrantClient` / `asyncio.to_thread`; offload `hash_password`/`verify_password` & `pypdf` to threadpool; connect Neon/RDS + Redis. |
| **100,000 Users** *(~1k–5k concurrent)* | PostgreSQL Primary + 1–2 Read Replicas (`DATABASE_READ_URL`), Redis Cluster, External Qdrant Cloud + S3/R2 audio storage | Dedicated API pods + separate **Voice Processing pool** (`/voice/*` + WS) + autoscaled Celery workers (`ai_followups`, `knowledge_embeddings`) | Replace `/voice/incoming` `DEFAULT_TENANT_ID` with tenant phone routing; switch `/analytics/ai-insights` to SQL `GROUP BY`/materialized summaries; run single-call combined LLM tool prompt instead of 2 serial LLM calls + stream TTS audio; Alembic migrations. |
| **1,000,000+ Users** *(~10k–50k+ concurrent)* | Partitioned PostgreSQL (`calls`, `call_transcripts`, `audit_logs` via `infra/db/postgres_partitioning.sql`), tenant-keyed sharding/Citus when write IOPS saturate, Qdrant HNSW sharding, CDN + WAF (Cloudflare) | Kubernetes HPA autoscaling API pods on latency/CPU, Celery workers on queue depth, dedicated LiveKit WebRTC/SIP media fleet with streaming STT/TTS | Stream Deepgram WebSocket STT + stream LLM tokens + stream ElevenLabs WebSocket audio chunks (<600ms turn latency); precompute KB embeddings offline via Celery (`ingest_knowledge_async`); Redis/DB backplane for Prometheus multi-pod scraping + OpenTelemetry tracing. |
