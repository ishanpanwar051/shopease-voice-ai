# Bugs, Code Smells & Missing Features Audit — ShopEase

All findings below were directly observed in code reading (`D:\calling-agent`) or verified during runtime/test checks.

---

## 1. Functional & Logic Bugs (Phase 4 Resolution Status)

### [BUG-01] ~~Offline Fallback Intent Classifier Misses Natural Tracking Queries~~ — **FIXED & VERIFIED**
- **Updated File:** `app/services/llm_service.py` (`_fallback_extract_intent`)
- **Resolution:** Handles natural English/Hinglish/Devanagari queries combining `where`/`kahan`/`कहाँ` + `ORD-`/`TRK-`, differentiates policy FAQs vs refund action requests, and emits normalized `confidence` (`1.000` offline intent accuracy on `evals/run_ai_eval.py`).

### [BUG-02] ~~Hardcoded 12-Product Keyword List Breaks Custom Catalog Lookups~~ — **FIXED & VERIFIED**
- **Updated Files:** `app/services/business_service.py` (`search_products`), `app/agents/graph.py` (`product_info_node`)
- **Resolution:** Upgraded `search_products()` to tokenized stopword-filtered scored search across name, category, description, and SKU so custom merchant catalog items match accurately (`test_phase4b_intent_product_context_verification_and_escalation`).

### [BUG-03] ~~Per-Tenant `AgentConfiguration` LLM/Voice Settings Ignored at Runtime~~ — **FIXED & VERIFIED**
- **Updated Files:** `app/agents/graph.py`, `app/services/llm_service.py`, `app/services/tts_service.py`, `app/routes/voice.py`
- **Resolution:** Runtime agent turns now preload `AgentConfiguration` (`agent_name`, `llm_provider`, `llm_model`) and voice responses pass tenant `voice_id` into `TextToSpeechService.synthesize(..., voice_id_override=...)`.

### [BUG-04] ~~Qdrant Point ID Collision Beyond 1,000 Chunks & Orphaned Vectors~~ — **FIXED & VERIFIED**
- **Updated Files:** `app/services/rag_service.py`, `app/routes/support_ai_api.py`
- **Resolution:** Switched to collision-free UUIDv5 point IDs (`_point_uuid`) and wired `delete_knowledge_vectors()` inside `DELETE /api/knowledge/{doc_id}`.

### [BUG-05] ~~Inbound PSTN Calls Hardcode `DEFAULT_TENANT_ID`~~ — **FIXED & VERIFIED**
- **Updated Files:** `app/db/models.py`, `app/routes/voice.py`, `app/routes/support_ai_api.py`
- **Resolution:** Added `AgentConfiguration.inbound_phone_number` + `_resolve_tenant_by_called_number()` to route dialed Twilio `To` numbers to their owning tenant workspace.

### [BUG-06] ~~Missing `ingest_knowledge_async` Task & Unwired Celery Outbound Dispatch~~ — **FIXED & VERIFIED**
- **Updated Files:** `app/workers/tasks.py`, `app/workers/celery_app.py`, `docker-compose.yml`
- **Resolution:** Implemented `ingest_knowledge_async_task`, `summarize_call_async_task`, and Twilio REST outbound dialing inside `dispatch_followup_task`, plus AMQP/RabbitMQ transport options.

### [BUG-07] ~~Sync Blocking SDK Calls Inside `async def` Routes~~ — **FIXED & VERIFIED**
- **Updated Files:** `app/services/rag_service.py`, `app/routes/voice.py`, `app/services/auth_service.py`
- **Resolution:** Upgraded Qdrant to `AsyncQdrantClient` and offloaded `twilio.rest.Client`, `pypdf.PdfReader`, and Argon2id hashing/verification to worker threads via `asyncio.to_thread()`.

---

## 2. Remaining External Integrations & UI Roadmap Items

1. **Full Alembic Migration Graph (Optional):** `app/db/migrations.py` + `infra/db/migrations/*.sql` track ordered schema versions (`schema_migrations`), while complex column drops/renames in PostgreSQL can be extended with full Alembic revisions if needed.
2. **Additional Auth UI Flows (`web/`):** Backend implements `/auth/forgot-password`, `/auth/reset-password`, `/auth/verify-email`, `/auth/oauth/google/*`, `/auth/passkeys/challenge|register`, while `web/` currently focuses on `/login`, `/signup`, MFA `/settings`, and RBAC `/team`.
3. **Live Storefront Webhook & Courier/Payment APIs:** Order placement webhook (Shopify/WooCommerce), live external courier APIs (Shiprocket/Delhivery), and payment gateway refund disbursement (Razorpay/Stripe) remain clean integration points over existing DB workflows.
4. **LiveKit WebRTC Browser Media Worker:** `/api/voice/livekit-token` issues room tokens cleanly; adding an interactive LiveKit WebRTC browser agent (`@livekit/components-react` + Python worker) would enable live browser mic voice calls alongside Twilio PSTN.
5. **Legacy Frontend Consolidation:** Retiring duplicate Vite SPA (`frontend/`) remains optional cleanup once confirmed unneeded.
