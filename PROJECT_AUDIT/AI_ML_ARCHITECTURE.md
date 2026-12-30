# AI / ML & Agentic Architecture Audit — ShopEase

## 1. AI Scope Reality Check: GenAI Agent System (No Custom ML Training)

ShopEase is strictly an **API-driven Agentic GenAI + Speech Integration platform**:
- **Supervised / Unsupervised / Deep Learning Training:** **None.** There are no datasets, feature engineering pipelines, train/test splits, PyTorch/TensorFlow/scikit-learn training scripts, or serialized model weights (`.pkl`, `.pt`, `.onnx`) in the codebase.
- **Local ML Runtimes:** Avoided by design (`requirements.txt` contains zero PyTorch, Transformers, or sentence-transformers packages) so the system runs on an **8 GB RAM / CPU-only** machine and lightweight serverless containers.

---

## 2. LLM & Speech Models / Providers Used

| Component | Module | Primary Provider & Version | Fallback Provider / Mechanism | Observed Limitations |
| :--- | :--- | :--- | :--- | :--- |
| **LLM Reasoning & Classification** | `app/services/llm_service.py` | Google Gemini REST (`gemini-3.1-flash-lite` default) or OpenAI (`gpt-4o-mini`) | Cross-provider 30s circuit-breaker failover + deterministic regex/template extractor (`_fallback_extract_intent` w/ confidence scores) | Honors per-tenant `AgentConfiguration.llm_provider` / `llm_model` overrides via `VoiceAgentOrchestrator`. |
| **Speech-to-Text (STT)** | `app/services/stt_service.py` | Deepgram REST (`nova-2`, `smart_format=true`) or OpenAI Whisper (`whisper-1`) | Twilio `<Gather input="speech">` transcripts (`assess_twilio_speech`); pure Python G.711 mu-law VAD (`mulaw_rms_energy`) | Hindi/Hinglish keyword detection (`detect_language_hint`) triggers `hi-IN` on Devanagari Unicode (`U+0900..U+097F`) or 1+ of 35 transliterated Hindi keywords (`HINDI_KEYWORDS`). |
| **Text-to-Speech (TTS)** | `app/services/tts_service.py` | ElevenLabs REST (`eleven_multilingual_v2`, default voice `EXAVITQu4vr4xnSDxMaL`) | Twilio `<Say voice="Polly.Aditi">` bilingual fallback | Synthesized audio clips are stored in memory (`_AUDIO_CLIPS`, cap 100) + base64 JSON inside Redis (`tts_clip:{clip_id}`, TTL `300s`). |
| **Real-Time WebRTC Token** | `app/services/livekit_service.py` | LiveKit HS256 JWT Room Tokens | Unconfigured status payload (`mode="demo-unconfigured"`) | Generates room tokens only; no server-side LiveKit media agent subscribes/publishes audio in rooms. |

---

## 3. LangGraph 7-Agent Architecture (`app/agents/graph.py`)

```mermaid
flowchart TD
    START((START)) --> SUP["1. Supervisor Node\n(llm.classify_intent + error guard >= 2)"]
    SUP -->|order_management| ORD["2. Order Management\n(lookup, reschedule, cancel)"]
    SUP -->|delivery_tracking| DEL["3. Delivery Agent\n(track, expedite check/request, delay ticket)"]
    SUP -->|refund| REF["4. Refund Agent\n(status, eligibility, HITL refund request)"]
    SUP -->|product_info| PRD["5. Product Info\n(catalog specs + verified reviews)"]
    SUP -->|customer_support| CSP["6. Customer Support\n(KB RAG search + ticket creation)"]
    SUP -->|human_handoff| HUM["7. Human Handoff\n(call handoff flag + notification + audit log)"]

    ORD & DEL & REF & PRD & CSP -->|_route_after_specialist\nerror_count > 0 and no reply| HUM
    ORD & DEL & REF & PRD & CSP -->|normal| END((END))
    HUM --> END
```

### Agent State, Context & Verification (`app/agents/state.py` & `graph.py`)
- **State Schema (`AgentState` TypedDict):** Carries `call_sid`, `tenant_id`, `caller_phone`, `customer_context` (CRM profile + recent order summary preloaded from DB), `last_order_number`, `user_message`, `language`, `history` (last 12 turns), `intent`, `intent_confidence`, `low_confidence_streak`, extracted entities, `current_agent`, `tool_results`, `requires_human_approval`, `handoff_required`, `handoff_reason`, `verification_passed`, `verification_notes`, `llm_provider_override`, `llm_model_override`, `agent_display_name`, and `final_response`.
- **Response Verification Guardrail (`verify_response_node`):** Runs after every specialist response to verify every cited `ORD-*`/`TRK-*` identifier appears in grounded tool outputs and catches contradictory expedited promises before returning/speaking the final response. Two consecutive low-confidence turns (`< 0.50`) automatically escalate to `human_handoff`.
- **Short-Term Memory & Quotas (`VoiceAgentOrchestrator.process_turn`):** Stored in `ConversationStateStore` (`call_state:{call_sid}`, TTL `3600s`, carrying `history`, `last_order_number`, `low_confidence_streak`); enforces sliding 60s RPM cap (`tenant_ai_rpm_limit`) and daily token budget (`tenant_daily_token_budget`), plus persists turn latency & metered USD spend via `record_turn_metering`.

### Tool Calling Mechanism (`app/agents/tools.py`)
- **15+ Named Python Tool Functions:** `get_current_datetime`, `get_customer_details`, `get_customer_orders`, `get_order_details`, `track_shipment`, `get_estimated_delivery`, `check_delivery_options`, `request_expedited_delivery`, `reschedule_delivery_tool`, `cancel_order_tool`, `get_product_details`, `get_product_reviews`, `search_products_tool` (multi-token scored catalog search), `check_return_eligibility`, `create_return_request`, `check_refund_status`, `create_support_ticket`, `transfer_to_human`, `search_knowledge_base_tool`.

### Prompt Templates (`app/agents/graph.py` & `llm_service.py`)
1. **Intent Router Prompt (`llm_service.py:260-269`):** Instructs JSON output across 6 intents plus normalization of speech-recognition errors (`"Audi 10001"` -> `"ORD-1001"`).
2. **Voice Persona Prompt (`graph.py:35-54`):** Injects current IST datetime, Hindi Devanagari/Hinglish vs Indian English style constraint (`1-3` sentences, zero markdown/bullets), and anti-hallucination guardrails (never call recorded courier scan live GPS, never invent reviews/delivery promises).
3. **Call Summarizer Prompt (`llm_service.py:310-313`):** 1–2 sentence post-call summary.

---

## 4. Retrieval-Augmented Generation (RAG) Analysis (`app/services/rag_service.py`)

| Stage | Implementation in `app/services/rag_service.py` | Verified Behavior |
| :--- | :--- | :--- |
| **Document Extraction** | `extract_text_from_upload_async` | `.pdf` parsed via `pypdf.PdfReader` offloaded to worker thread via `asyncio.to_thread()`; validates `%PDF` magic header on upload. |
| **Chunking** | `chunk_text(chunk_size=550, overlap=80)` | Normalizes whitespace and splits documents into overlapping slices (`step = 470`). |
| **Embedding Model** | `embed_texts()` | Uses **Gemini `gemini-embedding-001` / `text-embedding-004`** (`x-goog-api-key`) or **OpenAI `text-embedding-3-small`** when API keys are set, with zero-dep multilingual bag-of-concepts + char-trigram fallback (`_multilingual_hashed_embedding`, 128-dim) supporting English/Hinglish/Devanagari synonyms. |
| **Vector Database (Primary)** | `AsyncQdrantClient` (`_try_qdrant_upsert`, `_try_qdrant_search`, `delete_knowledge_vectors`) | Async non-blocking Qdrant client using deterministic **UUIDv5** point IDs (`_point_uuid`), tenant-filtered `query_points()`, and Qdrant point cleanup on `DELETE /api/knowledge/{doc_id}`. |
| **Hybrid Fusion & Reranker** | `search_knowledge()` (`_bm25_scores` + RRF + `_rerank_score`) | Combines Okapi **BM25** lexical relevance, dense vector cosine similarity via **Reciprocal Rank Fusion (`rrf_k=60`)**, and bilingual phrase/SKU/title cross-signal reranking (`backend="qdrant-hybrid-rrf-rerank"` or `"hybrid-bm25-rrf-rerank"`). |

---

## 5. AI Evaluation & Guardrails (`evals/run_ai_eval.py`)

- **Automated Evaluation Suite (`evals/run_ai_eval.py`):** Evaluates **15** multilingual (English, Hinglish, Devanagari Hindi) agent turns and **8** cross-lingual RAG retrieval queries:
  - Verified offline eval scores: **1.000 Intent Accuracy**, **1.000 Tool Selection Accuracy**, **1.000 Groundedness Rate**, **1.000 RAG Recall@3**, and **1.000 MRR@3**.
- **Guardrails Present:**
  - `verify_response_node` blocks unverified order/tracking IDs and contradictory delivery claims; 2 consecutive low-confidence turns escalate to human agents.
  - HITL enforcement (`HIGH_VALUE_REFUND_THRESHOLD = 2000.0`) prevents automatic refunds above Rs. 2,000.
