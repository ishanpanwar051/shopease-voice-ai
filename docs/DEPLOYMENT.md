# Production Deployment Guide — ShopEase AI Voice Calling SaaS

## 1. Prerequisites
- Python 3.12+ (or Docker + Docker Compose)
- Node.js 20+ (for the Next.js TypeScript SaaS portal)
- Cloud / Managed Services:
  - **Telephony**: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`
  - **Speech-to-Text**: `DEEPGRAM_API_KEY` (recommended) or `OPENAI_API_KEY` (Whisper)
  - **Text-to-Speech**: `ELEVENLABS_API_KEY` (falls back to `Polly.Aditi` when unconfigured)
  - **LLM**: `GEMINI_API_KEY` or `OPENAI_API_KEY`
  - **Vector Search**: `QDRANT_URL` (optional Qdrant Cloud / Docker Qdrant; hybrid DB fallback when unset)
  - **Real-Time Voice Rooms**: `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` (optional WebRTC rooms)

---

## 2. Production Environment Checklist
Before deploying with `APP_ENV=production`:
1. Set a strong random `JWT_SECRET_KEY` (32+ chars) — startup rejects empty secrets in production.
2. Rotate `ADMIN_DEFAULT_PASSWORD` or remove it after onboarding initial workspace owners.
3. Point `DATABASE_URL` to managed PostgreSQL:
   ```env
   DATABASE_URL=postgresql+asyncpg://<user>:<password>@<rds-endpoint>:5432/shopease_db
   ```
4. Configure `REDIS_URL` & `CELERY_BROKER_URL` pointing to Redis / ElastiCache.
5. Configure `QDRANT_URL` pointing to Qdrant (`http://qdrant:6333` in Compose or Qdrant Cloud).
6. Set `PUBLIC_BASE_URL` to your HTTPS API ingress (`https://api.shopease.yourdomain.com`).
7. Enforce Twilio webhook signatures & restrict CORS:
   ```env
   TWILIO_VALIDATE_SIGNATURE=true
   CORS_ORIGINS=https://app.shopease.yourdomain.com
   ```

---

## 3. Full Stack with Docker Compose
Starts PostgreSQL, Redis, Qdrant, FastAPI Backend, Celery Worker, and Next.js Web SaaS:
```powershell
docker compose up --build -d
```
- **Next.js SaaS Portal**: `http://localhost:3000`
- **FastAPI Backend & Swagger**: `http://localhost:8000/docs`
- **Health Check & Metrics**: `http://localhost:8000/health` & `http://localhost:8000/metrics`
- **Qdrant Vector UI**: `http://localhost:6333/dashboard`
- **Legacy Vite Admin UI (optional)**: `http://localhost:5173`

---

## 4. AWS-Ready Architecture Blueprint
- **Compute**: Deploy `backend` (Uvicorn/Gunicorn workers), `celery_worker`, and `web` (Next.js) as **Amazon ECS Fargate** services behind an **Application Load Balancer (ALB)** with HTTPS ACM certificates (`PUBLIC_BASE_URL`).
- **Database**: **Amazon RDS PostgreSQL 16** (Multi-AZ) mapped via `DATABASE_URL` (`postgresql+asyncpg://...`). All 22 tables enforce strict `tenant_id` scoping.
- **State & Background Jobs**: **Amazon ElastiCache for Redis** powering both shared conversation history (`state_store.py`) and Celery follow-up campaigns (`app/workers/celery_app.py`).
- **Vector Store**: **Qdrant Cloud** or self-hosted Qdrant on ECS/EBS mapped via `QDRANT_URL` + `QDRANT_API_KEY`.
- **Secrets**: Store Twilio, Deepgram, ElevenLabs, Gemini/OpenAI, LiveKit, and JWT keys in **AWS Secrets Manager**.

---

## 5. 8GB RAM Laptop Compatibility Notes
- Zero heavy local ML weights or PyTorch checkpoints are loaded into memory; embeddings (`rag_service.py`), LLMs (`llm_service.py`), STT, and TTS remain lightweight and CPU/RAM friendly.
- When Docker containers (PostgreSQL, Redis, Qdrant, Celery) are turned off locally, ShopEase cleanly runs on SQLite + in-memory conversation state + local hybrid RAG fallback + inline async campaign dispatch for testing and development.


## Enterprise Scalability, High Availability & Disaster Recovery (Phase E1-E6)

Full architecture diagrams, STRIDE threat model, RTO/RPO targets, and 3-stage scaling plans live in [`docs/ENTERPRISE_ARCHITECTURE.md`](ENTERPRISE_ARCHITECTURE.md).

### 1. PgBouncer, Read Replicas & Partitioning
- Configure `DATABASE_URL` via PgBouncer (`USE_PGBOUNCER=true` on port `6432`, see `infra/db/pgbouncer.ini`) with transaction pooling and `statement_cache_size=0`.
- Configure `DATABASE_READ_URL` to route heavy read-only analytics and audit queries onto a PostgreSQL read replica via `get_read_db()`.
- Apply `infra/db/postgres_partitioning.sql` in production to create range-partitioned `calls_partitioned`, `call_transcripts_partitioned`, `audit_logs_partitioned`, `notifications_partitioned`, and `usage_records_partitioned` tables.

### 2. Signed Object Storage & Redis Circuit Breaker
- Set `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, and `S3_SECRET_KEY` for AWS SigV4 pre-signed uploads/downloads (`POST /api/v1/storage/upload` + `GET /api/v1/storage/signed/{key}`). When left empty, local HMAC-SHA256 expiring signed storage is used for dev/staging.
- Redis automatically trips a 30-second half-open circuit breaker on outages and serves single-flight locks + shared TTS audio clips cleanly from local fallback without crashing API requests.

### 3. Observability Stack (Prometheus + Grafana + Nginx)
- Scrape backend metrics directly from `GET /metrics` (or view JSON telemetry at `GET /api/v1/infra/metrics` and `/monitoring` in the Next.js Admin UI).
- Launch optional Prometheus + Grafana containers with:
  ```bash
  docker compose --profile monitoring up -d
  ```
- Import `infra/monitoring/grafana-dashboard.json` into Grafana and load `infra/monitoring/alert_rules.yml` in Prometheus.
- Front FastAPI instances with `infra/nginx/gateway.conf` for HTTP/2 TLS termination and `/api/v1` upstream load balancing.

### 4. Automated Backup Verification Drill
Test backup creation and SQLite/DB integrity restoration before trusting backups:
```bash
.venv\Scripts\python.exe scripts\backup_and_verify.py --source shopease.db --out .tmp_backups
```

### 5. Load, Scale & Failure Benchmarking
- Seed an isolated 10,000-user synthetic benchmark database (never touches `shopease.db`):
  ```bash
  .venv\Scripts\python.exe tests\load\seed_scale_benchmark.py --users 10000 --tenants 100
  ```
- Run live async concurrency benchmarks & outage failure drills:
  ```bash
  .venv\Scripts\python.exe tests\load\run_local_load_and_failure_test.py --base-url http://127.0.0.1:8000 --concurrency 40 --requests 200
  ```
- Run k6 distributed load & spike scenarios:
  ```bash
  k6 run -e BASE_URL=http://127.0.0.1:8000 -e TARGET_VUS=100 tests\load\k6_load_suite.js
  ```
