# Interview Preparation Guide — ShopEase

*(Every answer below reflects verified code and architecture in `D:\calling-agent`. Never overclaim custom ML training or unproven load numbers.)*

---

## 1. Two-Minute Project Introduction (Elevator Pitch)

> "I built **ShopEase**, a multi-tenant AI voice calling and customer support SaaS platform for e-commerce stores using **FastAPI, Next.js 14, SQLAlchemy 2.0, Redis, and LangGraph**.
>
> Instead of making end customers use a web portal, ShopEase connects phone calls through Twilio webhooks and Media Streams WebSockets, transcribes bilingual **English and Hindi/Hinglish** speech, and routes turns through a **7-node LangGraph workflow** (`Supervisor`, Order Management, Delivery Tracking, Return & Refund, Product Info, Customer Support, and Human Handoff).
>
> To prevent LLM hallucinations, the agent cannot invent order dates, tracking scans, reviews, or refund approvals — every reply is grounded in 15+ backend SQL/RAG tools, and refunds above **Rs. 2,000** automatically pause for **Human-in-the-Loop manager approval** in the merchant SaaS dashboard. I also implemented enterprise security controls including HttpOnly cookie sessions with rotating refresh-token reuse detection, CSRF double-submit protection, TOTP MFA, 7-role RBAC, Redis circuit breakers, and strict multi-tenant data isolation verified by 40 automated pytest tests."

---

## 2. Core Architecture, Tech Choices & Trade-Offs

- **Why FastAPI + Async SQLAlchemy?** Voice/LLM webhooks are I/O-bound (waiting on external STT/LLM/TTS REST calls and DB reads); Python `async/await` handles concurrent waiting cleanly without extra threads, while SQLAlchemy 2.0 supports both local SQLite (8 GB RAM laptop friendly) and production PostgreSQL + PgBouncer + read replicas.
- **Why API-based LLMs/STT/TTS instead of local models?** Running Whisper-large + Llama/Qwen + Coqui TTS locally needs a dedicated GPU and >16 GB VRAM. Using Gemini/OpenAI, Deepgram, and ElevenLabs via async `httpx` with circuit breakers keeps footprint under an 8 GB RAM CPU laptop and Vercel serverless limits.
- **Why LangGraph `StateGraph` with deterministic specialist routing instead of free-form ReAct loops?** Voice calls demand low latency (1–2 LLM calls/turn) and zero unsafe DB writes. Routing via `supervisor_node` -> specialist node -> strict tool execution guarantees safety and bounded latency.
- **Why Next.js `rewrites()` proxy (`web/next.config.mjs`)?** Keeps `/api/*` and `/auth/*` same-origin with the browser so `HttpOnly`, `SameSite=lax` cookies work cleanly without cross-origin CORS credential issues.

---

## 3. Honest Limitations & How to Defend Them Confidently

1. **"Is this ML training or GenAI systems engineering?"**
   - *"It is an Applied GenAI + Voice Backend SaaS system — no custom neural models were trained. For RAG document retrieval on lightweight CPU/serverless hardware, we implemented a 64-dim `blake2b` hashed vector + lexical overlap hybrid fallback alongside optional Qdrant vector search, and upgrading `_hashed_embedding` to Gemini/OpenAI dense embeddings is a 1-function swap."*
2. **"How do you test without paid Twilio/ElevenLabs keys in CI?"**
   - *"Every external provider (LLM, STT, TTS, Qdrant, Redis, Celery) has clean fallback adapters (`Polly.Aditi`, regex intent classifier, hybrid local DB search, in-memory state store) and mocked integration tests, so all 40 pytest suites run deterministically offline in ~1 minute."*
3. **"What bottlenecks did you find in your own code audit?"**
   - *"Our audit identified: (a) serverless ephemeral `/tmp` SQLite vs shared Postgres, (b) `QdrantClient` and `twilio.rest.Client` running synchronously inside `async def`, (c) hardcoded 12-product keyword bias in `product_info_node`, (d) missing permission checks on some write routes, and (e) needing an automated golden-dataset LLM/RAG eval suite."* (Self-awareness in audits impresses senior interviewers!)

---

## 4. 30 Technical Interview Questions & Grounded Answers

### Section A: GenAI, LangGraph & RAG (1–10)

**Q1. Walk through one turn inside `VoiceAgentOrchestrator.process_turn`.**
A: `app/agents/graph.py` first checks sliding-window tenant AI RPM and daily token budgets in Redis/StateStore (`ai_rl:*`, `ai_tokens:*`). It loads the last 12 turns from `call_state:{call_sid}`, compiles and invokes the 7-node `StateGraph`, records metered usage (`UsageRecord`), updates history, and returns `AgentTurnResult`.

**Q2. How do the 7 LangGraph agents communicate?**
A: Through the typed shared `AgentState` dictionary (`app/agents/state.py`) passed from `START -> supervisor_node -> _route_from_supervisor` conditional edge -> one specialist node (`order_management`, `delivery_agent`, `refund_agent`, `product_info`, `customer_support`, or `human_handoff`) -> `_route_after_specialist` -> `END` (or `human_handoff` on error).

**Q3. How do you prevent the LLM from hallucinating order status or live GPS tracking?**
A: Two ways: (1) Deterministic tool calls in `app/agents/tools.py` query real tenant-scoped DB tables first (`get_order_details`, `track_shipment`), and (2) `_format_voice_prompt` explicitly instructs the LLM to cite only tool outputs, never claim courier scan timestamps are live GPS, and never promise unconfirmed expedited dates.

**Q4. Explain the difference between native `bind_tools` vs your current tool architecture.**
A: Currently `supervisor_node` uses `llm.classify_intent()` (JSON extraction) and each specialist runs Python conditional logic over `app/agents/tools.py`, then passes tool strings to `llm.generate_reply()`. It trades multi-step autonomous reasoning for strict execution control and predictable <=2 LLM calls per voice turn.

**Q5. How does your LLM resilience / circuit breaker work (`app/services/llm_service.py`)?**
A: `LLMService.generate_reply` invokes the primary provider (`gemini` or `openai`) with 1 transient retry (`429/502/503/504`). On failure, `_trip_circuit(provider)` opens a 30s monotonic cooldown, automatically failing over to the secondary provider if its key is configured, and finally falling back to deterministic regex/template replies.

**Q6. How does your Knowledge Base RAG pipeline (`app/services/rag_service.py`) work?**
A: `extract_text_from_upload` extracts PDFs via `pypdf.PdfReader` or UTF-8 text; `chunk_text` splits into 550-character passages with 80-character overlap; `_try_qdrant_upsert` optionally indexes into Qdrant (`shopease_kb` collection with `tenant_id` filter); otherwise `search_knowledge` falls back to `local-db-hybrid` scoring (`0.45 * cosine(_hashed_embedding) + 0.55 * lexical_overlap`).

**Q7. What is a limitation of `_hashed_embedding` vs neural embeddings?**
A: `_hashed_embedding` hashes exact word tokens into 64 dimensions (`blake2b`), so it acts like compressed Bag-of-Words — synonyms like `"damaged"` and `"broken"` won't match semantically without shared stems.

**Q8. How does Human-in-the-Loop (HITL) work for refunds?**
A: `business_service.create_refund_request` validates eligibility (delivered within 7 days or cancelled, no active duplicate refund). Orders `<= Rs. 2000` auto-approve (`status="approved"`), while orders `> Rs. 2000` (`HIGH_VALUE_REFUND_THRESHOLD`) create `RefundTransaction` with `status="pending_approval"` and `requires_human_approval=True` until a role with `refunds:approve` reviews it at `POST /api/refunds/{id}/review`.

**Q9. How do you handle bilingual Hindi and English calls?**
A: `detect_language_hint` (`app/services/stt_service.py`) checks Devanagari Unicode (`U+0900..U+097F`) or common transliterated Hinglish keywords (`HINDI_KEYWORDS`), passes `language="hi-IN"` vs `"en-IN"` into `_format_voice_prompt`, and synthesizes speech with ElevenLabs `eleven_multilingual_v2` or Twilio `Polly.Aditi`.

**Q10. How did you handle a failure in a specialist node?**
A: Every specialist wraps logic in `try/except`, increments `error_count`, sets `handoff_reason`, and `_route_after_specialist` routes automatically to `human_handoff_node` if `error_count > 0` without a `final_response`. Additionally, `supervisor_node` short-circuits immediately if `error_count >= 2`.

---

### Section B: Voice Telephony & Streaming (11–16)

**Q11. Compare Twilio `<Gather>` webhooks (`/voice/respond`) vs Media Streams (`/voice/media-stream`).**
A: `/voice/respond` relies on Twilio's built-in speech recognition returning HTTP form callbacks (`SpeechResult`, `Confidence`), simpler and compatible everywhere. `WS /voice/media-stream` streams raw 8kHz G.711 mu-law frames bi-directionally, allowing custom RMS VAD, barge-in interruption (`event: "clear"`), and Deepgram/Whisper audio transcription.

**Q12. How do you detect silence and unclear speech?**
A: In `<Gather>` mode, `assess_twilio_speech` flags empty text as `is_silence` (incrementing `silence_count` in Redis up to `max_silence_retries=2` before hanging up) and `confidence < 0.45` as `is_unclear`. In audio uploads/streams, `mulaw_rms_energy` checks decoded PCM energy (`< 180.0` silence, `>= 350.0` speech).

**Q13. How does barge-in interruption work in `twilio_media_stream`?**
A: When incoming audio frame RMS energy crosses `350.0` while `ai_playing` is `True`, the backend immediately emits `{"event": "clear", "streamSid": stream_sid}` over the WebSocket to stop Twilio audio playback before buffering the caller's new speech.

**Q14. Why did you store ElevenLabs audio clips in Redis (`store_audio_clip_shared`) instead of only RAM?**
A: In multi-instance deployments, Instance A handles `/voice/respond` and returns `<Play>https://.../voice/audio/{id}</Play>`, while Twilio's audio fetch (`GET /voice/audio/{id}`) might hit Instance B. Storing base64 audio in `ConversationStateStore` (`tts_clip:{id}`, 300s TTL) shares clips across instances.

**Q15. How is Twilio trial outbound compatibility handled in `/voice/outgoing`?**
A: Twilio trial accounts reject `status_callback` parameters with `"limited parameter access"`. `make_outgoing_call` (`app/routes/voice.py:422-430`) catches that `TwilioRestException` and retries `client.calls.create` with minimal parameters (`to`, `from_`, `url`).

**Q16. What is missing to run real multi-tenant inbound voice calling?**
A: `/voice/incoming` currently uses `DEFAULT_TENANT_ID`. In production we need a `To` phone-number lookup table mapping each merchant's Twilio DID to their `tenant_id`.

---

### Section C: Backend, Security, Database & Distributed Systems (17–30)

**Q17. Explain your cookie + CSRF authentication design (`auth_service.py`).**
A: Login issues three cookies: `shopease_access` (`HttpOnly`, 15m JWT), `shopease_refresh` (`HttpOnly`, `path=/auth`, 7d rotating token), and `shopease_csrf` (readable by JS). Mutating browser requests require `X-CSRF-Token` matching `shopease_csrf` via constant-time `hmac.compare_digest`.

**Q18. How does refresh-token reuse theft detection work?**
A: Every refresh generates a new `RefreshTokenRecord` sharing a `family_id` and marks the old one `is_used=True`. If an attacker replays an already-used token (`rec.is_used` or `rec.is_revoked`), `rotate_refresh_token` revokes the entire `family_id`, revokes the `UserSession`, writes an `AuditLog` (`auth.refresh_token_reuse_detected`), and caches `revoked_sess:{sid}`.

**Q19. What concurrency bug did you fix on the frontend refresh flow (`web/src/lib/api.ts`)?**
A: Concurrent React requests failing together with `401` previously fired simultaneous `POST /auth/refresh` calls with the same refresh token — triggering false reuse-theft session revocation! Adding a single-flight `_refreshInFlight` promise ensures only one refresh request executes and concurrent callers await it.

**Q20. How did you fix cross-container login redirects on Vercel serverless (`auth_service.py`)?**
A: Vercel Python functions use container-local `/tmp/shopease.db`. Parallel requests hitting Container #2 couldn't find `UserSession` created on Container #1 and returned `401`. For ephemeral `/tmp` SQLite deployments, `_is_ephemeral_serverless_sqlite` allows verified HS256 JWTs + signed `sv1.` refresh tokens to auto-hydrate tenant/user/session rows (`_ensure_serverless_principal`) without weakening strict DB checks on PostgreSQL/local dev.

**Q21. Why did you choose Argon2id with bcrypt fallback?**
A: Argon2id (`argon2-cffi`) is memory-hard and OWASP-recommended against GPU/ASIC cracking, while supporting `bcrypt.checkpw` preserves backward compatibility for any legacy hashes.

**Q22. How is multi-tenant isolation enforced across 27 tables?**
A: Every business table includes an indexed `tenant_id` column; every service function (`business_service.py`, `ticket_service.py`, `rag_service.py`) filters explicitly by `tenant_id == ctx.tenant_id` derived exclusively from the verified JWT/session (`get_current_tenant_context`), never trusting client-supplied `tenant_id`.

**Q23. What happens when Redis goes down?**
A: `ConversationStateStore` (`app/services/state_store.py`) trips a half-open circuit breaker (`30s` escalating to `300s`), automatically serving `get_json`, `set_json`, rate counters, and `asyncio.Lock` locally from `_memory_store` until Redis recovers.

**Q24. How do you prevent cache stampedes on `/api/settings/agent`?**
A: `get_or_set_cached` acquires a distributed Redis `SET NX PX` lock (`acquire_lock`), double-checks cache before querying DB, and uses `bump_cache_version` on `PUT /api/settings/agent` to invalidate stale versions immediately.

**Q25. Explain `get_db` vs `get_read_db` and PgBouncer configuration (`app/db/database.py`).**
A: `get_read_db` routes read-only analytics (`analytics`, `ai-insights`, `billing`, `audit-logs`) to `DATABASE_READ_URL` if configured, falling back to primary when unset. When `USE_PGBOUNCER=true`, asyncpg sets `statement_cache_size=0` and `prepared_statement_cache_size=0` because PgBouncer transaction pooling multiplexes backend connections across clients.

**Q26. How do you protect external webhooks and logs (`security_filters.py`)?**
A: `validate_safe_external_url` enforces `https://` and blocks loopback, `.local`/`.internal`, AWS metadata, and private IP ranges against SSRF. `PIIMaskingFilter` redacts phones, emails, Bearer tokens, and secret query/key-value strings from Python logs.

**Q27. How are outbound follow-up campaigns protected against duplicate execution and DND violations?**
A: `trigger_compliant_followup` (`app/workers/tasks.py`) deduplicates via `X-Idempotency-Key` cached in `StateStore`, blocks `csat_survey` and `scheduled_callback` when `customer.marketing_opt_out` is true, validates IST `calling_hours_start..end`, and records dead-letter alerts (`record_dead_letter_event`) if the Celery broker fails.

**Q28. How do you serve private tenant files safely (`object_storage.py`)?**
A: Filenames are sanitized against path traversal and scoped under `{tenant_id}/{category}/...`; downloads require verifying HMAC-SHA256 signature + expiry timestamp (`verify_local_signature` with `hmac.compare_digest`), or generate AWS S3 SigV4 pre-signed URLs when `S3_*` creds exist.

**Q29. What happens if PostgreSQL tables grow into millions of call rows?**
A: `infra/db/postgres_partitioning.sql` provides monthly `RANGE` partitioning DDL on `started_at` / `created_at` with `(tenant_id, timestamp DESC)` composite indexes, plus future tenant-hash sharding notes when single-node primary writes saturate.

**Q30. What P0 fixes would you prioritize before onboarding paying enterprise customers?**
A: (1) Connect managed PostgreSQL + Redis + Alembic migrations, (2) lock down `/voice/process-audio` and `WS /voice/media-stream`, (3) add explicit `require_permissions(...)` guards on all write routes, (4) map inbound Twilio `To` phone numbers to tenants, and (5) swap hashed RAG embeddings for semantic embeddings + run an automated evaluation suite + k6 load tests against staging.
