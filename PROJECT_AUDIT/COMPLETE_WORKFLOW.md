# Complete Execution Workflow — ShopEase

## 1. Application Startup & Initialization

```
uvicorn app.main:app (or Vercel ASGI wrapper app)
   │
   ├── 1. get_settings() loads .env / OS environment variables via pydantic-settings
   │       └─ Ensures JWT_SECRET_KEY exists (ephemeral in dev, ValueError if empty in production)
   ├── 2. Registers PIIMaskingFilter on root logger & CORS + SecurityAndRateLimitMiddleware
   ├── 3. Mounts routers on /auth, /api/*, /api/v1/*, /voice/*, /health*, /metrics*
   └── 4. lifespan() executes at boot:
           ├─ init_db(): checks legacy SQLite schema; runs Base.metadata.create_all() for 27 tables
           └─ seed_initial_data(db): idempotently seeds default tenant ('tenant-shopease-demo'),
              default owner user (if ADMIN_DEFAULT_* set), 4 products + reviews, 3 customers,
              3 orders + items + shipments, 3 KB docs, and 14 demo calls/transcripts/summaries
```

---

## 2. Web Authentication & Protected Dashboard Request Flow

```mermaid
sequenceDiagram
    actor User as Merchant Browser
    participant Next as Next.js Proxy (web/)
    participant MW as Security Middleware
    participant Auth as auth.py / auth_service.py
    participant DB as SQLite / Postgres

    User->>Next: POST /auth/login {username, password}
    Next->>MW: Proxy to BACKEND_INTERNAL_URL/auth/login
    MW->>MW: Check 1MB cap + IP rate limit + auth rate limit
    MW->>Auth: authenticate_with_security()
    Auth->>DB: Verify Argon2id/bcrypt hash + lockout check + log LoginAttempt
    alt MFA Enabled
        Auth-->>User: 200 {mfa_required: true, mfa_challenge_token}
        User->>Auth: POST /auth/mfa/verify {code, challenge_token}
    end
    Auth->>DB: Insert UserSession + RefreshTokenRecord
    Auth-->>User: 200 + Set-Cookie(shopease_access [15m HttpOnly], shopease_refresh [7d HttpOnly /auth], shopease_csrf)

    par SaaSShell & Page Load Concurrent Calls
        User->>Next: GET /auth/me (Cookie: shopease_access)
        User->>Next: GET /api/analytics (Cookie: shopease_access)
    end
    Next->>Auth: get_current_tenant_context()
    Auth->>Auth: Decode JWT + verify session (or hydrate /tmp SQLite if VERCEL=1)
    Auth-->>User: 200 JSON (Tenant-scoped data)

    alt Access Cookie Expired (401)
        User->>User: apiRequest() deduplicates via _refreshInFlight
        User->>Auth: POST /auth/refresh (+ X-CSRF-Token)
        Auth->>DB: rotate_refresh_token() -> marks old used, issues new cookies
        User->>Auth: Retry original request transparently
    end
```

---

## 3. Live Inbound Phone Call Workflow (`Twilio TwiML` & `Media Streams`)

```mermaid
sequenceDiagram
    actor Caller as Customer Mobile
    participant Twilio as Twilio Voice
    participant Voice as app/routes/voice.py
    participant State as ConversationStateStore
    participant Orch as VoiceAgentOrchestrator
    participant TTS as TextToSpeechService

    Caller->>Twilio: Dials store phone number
    Twilio->>Voice: POST /voice/incoming (CallSid, From, To)
    Voice->>Voice: verify_twilio_signature() + concurrency limit check
    Voice->>State: Track CallSid in voice_active:tenant-shopease-demo
    Voice->>Voice: Load greeting_en & greeting_hi from AgentConfiguration
    Voice->>TTS: synthesize(greeting_en)
    alt ELEVENLABS_API_KEY configured
        Voice-->>Twilio: TwiML <Gather input="speech dtmf" action="/voice/respond"><Play>.../voice/audio/{id}</Play></Gather>
    else Fallback mode
        Voice-->>Twilio: TwiML <Gather><Say voice="Polly.Aditi">...</Say></Gather>
    end

    Caller->>Twilio: Speaks in Hindi or English
    Twilio->>Voice: POST /voice/respond (SpeechResult, Confidence)
    Voice->>Voice: SpeechToTextService.assess_twilio_speech()
    alt Silence (> max_silence_retries)
        Voice-->>Twilio: Closing message + <Hangup/>
    else Low Confidence (< 0.45)
        Voice-->>Twilio: Ask caller to repeat + <Gather>
    else Valid Speech
        Voice->>Orch: process_turn(db, CallSid, caller_phone, stt.text, stt.language)
        Orch-->>Voice: AgentTurnResult(reply_text, agent_name, handoff_required, ...)
        alt handoff_required == True
            Voice->>TTS: Speak transfer message
            Voice-->>Twilio: <Dial>HUMAN_SUPPORT_PHONE_NUMBER</Dial> (or <Hangup/>)
        else Continue Call
            Voice->>TTS: Speak reply + followup + <Gather>
        end
    end

    Caller->>Twilio: Hangs up
    Twilio->>Voice: POST /voice/status (CallStatus, CallDuration)
    Voice->>Voice: LLMService.summarize_call() + finalize_call_record()
```

### Real-Time WebSocket Alternative (`WS /voice/media-stream`)
When `USE_MEDIA_STREAMS=true` and `PUBLIC_BASE_URL` uses `https://`:
1. `/voice/incoming` returns `<Connect><Stream url="wss://.../voice/media-stream"/></Connect>`.
2. `twilio_media_stream` receives base64 8kHz G.711 mu-law frames (`event: "media"`).
3. `mulaw_rms_energy(chunk)` measures RMS loudness:
   - `>= 350.0`: Active speech detected; if AI was playing (`ai_playing=True`), sends `{"event": "clear"}` immediately (barge-in interruption).
   - Trailing `>= 25` silent frames (~500ms) with buffer `>= 1600` bytes flushes utterance → `transcribe_audio_bytes()` (Deepgram/Whisper) → `VoiceAgentOrchestrator.process_turn()` → `synthesize(..., output_format="ulaw_8000")` → sends base64 audio frames back over WebSocket.

---

## 4. Simulator, Return Approval & Campaign Workflows

1. **Dashboard Simulator (`POST /api/simulator/turn`):** Authenticated user submits text prompt → `get_or_create_call_record` + `append_transcript` → `VoiceAgentOrchestrator.process_turn` → `summarize_call` → `finalize_call_record`.
2. **HITL Refund Flow (`app/services/business_service.py`):**
   - Refund `<= Rs. 2000`: `create_refund_request` creates `ReturnRequest` + `RefundTransaction` with `status="approved"`, sets `order.status="refunded"`, logs `AuditLog`.
   - Refund `> Rs. 2000`: sets `requires_human_approval=True`, `status="pending_approval"`. Manager approves/rejects via `/returns` → `POST /api/refunds/{id}/review`.
3. **Follow-up Campaign Flow (`POST /api/campaigns/followup`):**
   - `trigger_compliant_followup` checks `idempotency_key` in `ConversationStateStore` (`idem:{tenant_id}:followup:{key}`).
   - Checks customer `marketing_opt_out` (blocks `csat_survey` / `scheduled_callback` if opted out).
   - Checks `_within_calling_hours` against IST (`Asia/Kolkata`) tenant window.
   - Dispatches Celery task `dispatch_followup_task` if `CELERY_BROKER_URL` is set (else inline async fallback), records `CallRecord`, `Notification`, `AuditLog`, and `UsageRecord`.

---

## 5. Error Handling Summary

- **Database/Startup:** `GET /health/ready` returns `503` on SQL failure; slow queries exceeding `250ms` log warnings (`_slow_query_count`).
- **Redis Loss:** `ConversationStateStore` opens circuit breaker with exponential cooldown (`30s` -> `300s`) and falls back seamlessly to local `_memory_store` + `_local_locks`.
- **LLM API Failure:** `LLMService` retries transient `429/502/503/504` once, opens a 30s provider circuit breaker, fails over to configured secondary provider (`gemini` <-> `openai`), and falls back cleanly to deterministic template replies (`_fallback_extract_intent`).
- **Specialist Agent Exception:** Each LangGraph specialist increments `error_count`; `_route_after_specialist` routes automatically to `human_handoff` escalation if no reply was generated.
- **Voice Webhook Exception:** Global `try/except` around `/voice/incoming` and `/voice/respond` guarantees valid TwiML `<Say>...<Hangup/></Response>` XML instead of dropping calls with 500 HTML.
