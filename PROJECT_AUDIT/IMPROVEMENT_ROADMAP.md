# Prioritized Improvement Roadmap — ShopEase

Improvements below are prioritized directly from findings verified in the audit of `D:\calling-agent`.

---

## P0 — Critical Bug Fixes & Security Hardening *(Completed in Phase 4A–4B)*

| Priority | Item | Status | Action Taken |
| :-: | :--- | :--- | :--- |
| **1** | Secure `/voice/process-audio` & `WS /voice/media-stream` | **Done** | Enforced `require_permissions("voice:outbound")` on `/voice/process-audio` & `/voice/outgoing`; added signed `ws_token` verification (`4401`) on `WS /voice/media-stream`. |
| **2** | Enforce RBAC Permissions on Mutating Endpoints | **Done** | Enforced `require_permissions(...)` (`orders:write`, `crm:write`, `kb:write`, `tickets:write`, `voice:outbound`, `audit:read`) across routers. |
| **3** | Fix Offline Classifier & Custom Product Lookup + Guardrails | **Done** | Fixed `ORD-` + location routing, replaced 12-word keyword filter with tokenized `search_products`, added `customer_context` preload, `verify_response_node`, and 2-turn low-confidence escalation. |
| **4** | Enforce `TWILIO_VALIDATE_SIGNATURE` in Production | **Done** | Added `should_validate_twilio_signature()` automatically enforcing Twilio signatures in production unless `allow_unsigned_webhooks=true`. |

---

## P1 — Core SaaS & AI Functionality *(Completed in Phase 4A, 4D & 4E)*

| Priority | Area | Status | Action Taken |
| :-: | :--- | :--- | :--- |
| **5** | Multi-Tenant Inbound Phone Routing | **Done** | Added `AgentConfiguration.inbound_phone_number`, `_resolve_tenant_by_called_number`, and DID input on `/voice-agent`. |
| **6** | Respect Per-Tenant `AgentConfiguration` Settings | **Done** | Wired tenant `agent_name`, `llm_provider`, `llm_model`, and `voice_id` overrides at runtime. |
| **7** | Schema Versioning + Tenant Constraints | **Done** | Added `uq_tenant_tracking_number`, versioned SQL migration runner (`app/db/migrations.py`), and `infra/db/migrations/*.sql`. |
| **8** | Celery Twilio Dialing, Async KB Ingestion & Quotas | **Done** | Implemented Twilio dispatch in `dispatch_followup_task`, `ingest_knowledge_async_task`, AMQP/RabbitMQ config, and HTTP `429` Subscription quota enforcement + cost metering. |

---

## P2 — AI / ML & Voice Pipeline Upgrades

1. **Hybrid Semantic/BM25/RRF/Reranker RAG (`app/services/rag_service.py`):** **Done** — Gemini/OpenAI embeddings + multilingual BM25/RRF/reranker + UUIDv5 + Qdrant vector delete cleanup.
2. **Bilingual AI / RAG Evaluation Suite (`evals/run_ai_eval.py`):** **Done** — 23-case English/Hinglish/Hindi eval passing `1.000` intent, tool, groundedness, and RAG Recall@3.
3. **Dynamic LLM Tool Calling (`bind_tools`) & Streaming STT/TTS:** Remaining optimization to reduce live cloud voice turn latency below `<700ms`.
4. **LiveKit Browser Voice Agent:** Connect Python LiveKit worker + `@livekit/components-react` in `/live-calls` when enabling browser WebRTC calling.

---

## P3 — Backend, Database & Performance Enhancements *(Completed in Phase 4D & Phase 6)*

1. **Eliminate Blocking Sync Calls in Async Workers:** **Done** (`AsyncQdrantClient`, `asyncio.to_thread` on Twilio/PDF/Argon2id).
2. **Push Aggregations to SQL & Single-Session Read Replica Routing:** **Done** (`analytics_automation_api.py`, `business_service.py`, `get_read_tenant_context`, SQLite WAL + `NullPool`).
3. **Middleware Rate-Limit & Upload Hardening (`app/middleware/security.py`):** **Done** (`TRUSTED_PROXY_CIDRS` + chunked upload limits + `%PDF` header check).

---

## P4 — Frontend UI/UX & Cleanup

1. **Wire Missing Backend Auth Flows in Next.js (`web/`):** Add Forgot Password, Reset Password, Email Verification banner, and optional Google OAuth button cleanly.
2. **Retire or Archive Legacy `frontend/` Vite App:** Remove duplication (`frontend/`) once confirmed unnecessary, simplifying Docker Compose and maintenance.
3. **Connect Store/Courier/Payment Webhooks (Real Production Onboarding):** Add Shopify/WooCommerce order webhook + Shiprocket/Delhivery tracking adapter + Razorpay/Stripe refund disbursement integration behind modular provider interfaces.
4. **Production Cloud Setup Checklist:** Run backend on Neon/RDS PostgreSQL + Upstash Redis (instead of Vercel `/tmp` SQLite) + S3/R2 object storage + Prometheus/Grafana alerts (`infra/monitoring/alert_rules.yml`).
