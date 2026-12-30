# API & Endpoint Audit — ShopEase

**OpenAPI Path Count:** `137` HTTP route entries + `1` WebSocket endpoint (`/voice/media-stream`).
Why `137`? Every router except `voice_router` and `root/health/metrics` is mounted **twice** in `app/main.py` (`lines 66-77`): both unversioned (`/auth/*`, `/api/*`) and versioned (`/api/v1/auth/*`, `/api/v1/*`). The tables below document every unique logical endpoint cleanly.

**Auth Legend:**
- `Public`: No JWT/cookie required.
- `TwilioSig`: Validates `X-Twilio-Signature` **only when** `TWILIO_VALIDATE_SIGNATURE=true` (bypassed when `false`).
- `SignedURL`: HMAC-SHA256 `expires` + `sig` query parameters (`ObjectStorageService`).
- `TenantAuth`: `get_current_tenant_context` (Bearer JWT OR `shopease_access` cookie + `X-CSRF-Token` on non-GET; scopes queries to `ctx.tenant_id`).
- `Perm(X)`: Server-side `require_permissions(X)`.

---

## 1. System, Health & Observability Endpoints (`app/main.py`)

| Method | Route | Purpose | Auth | Parameters / Body | Response Summary | DB / Store |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `GET` | `/` | Service readiness info | `Public` | None | `{service, status, docs, health}` | None |
| `GET` | `/health` | Config & service status flags | `Public` | None | `{status, environment, *_configured, state_backend}` | StateStore |
| `GET` | `/health/live` | Liveness probe | `Public` | None | `{status: "alive"}` | None |
| `GET` | `/health/ready` | Deep DB connectivity probe | `Public` | None | `200 {status: "ready", database}` or `503` | `SELECT 1` |
| `GET` | `/metrics` | Prometheus text exposition | `Public` | None | `text/plain` Prometheus metrics | In-memory counters |
| `GET` | `/metrics/summary` | JSON metrics snapshot | `Public` | None | `{service, stt_provider, llm_provider, ...}` | None |

---

## 2. Authentication, Sessions, MFA & Passkeys (`app/routes/auth.py`)
*(Mounted at `/auth/*` and `/api/v1/auth/*`)*

| Method | Route | Purpose | Auth | Body / Params | Function & DB Interaction |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/auth/signup` | Create isolated workspace + owner + cookies | `Public` | `SignupRequest` (`business_name`, `full_name`, `email`, `username`, `password`) | `signup_tenant` -> inserts `Tenant`, `User`, `TenantMember`, `AgentConfiguration`, `Subscription`, `AuditLog`, `UserSession`, `RefreshTokenRecord` |
| `POST` | `/auth/login` | JSON or form login w/ lockout & MFA check | `Public` | `LoginRequest` (`username`, `password`) or Form | `login` -> `authenticate_with_security` (`Users`, `LoginAttempts`, `Notifications`) -> `issue_session_tokens` |
| `POST` | `/auth/refresh` | Rotate `shopease_refresh` cookie (+ CSRF check) | Refresh Cookie + CSRF | None | `refresh_session` -> `rotate_refresh_token` (`RefreshTokenRecord`, `UserSession`, reuse theft revocation) |
| `POST` | `/auth/logout` | Revoke active session + clear cookies | `TenantAuth` | None | `logout_current_session` -> `UserSession.is_revoked=True` + `revoked_sess:{sid}` |
| `POST` | `/auth/logout-all` | Revoke all active device sessions for user | `TenantAuth` | None | `logout_all_devices` -> `revoke_all_user_sessions` |
| `GET` | `/auth/sessions` | List recent device sessions (`limit=20`) | `TenantAuth` | None | `list_my_sessions` -> `UserSession` |
| `DELETE` | `/auth/sessions/{session_id}` | Revoke single device session by ID | `TenantAuth` | Path: `session_id` | `revoke_specific_session` -> `UserSession` + cache |
| `GET` | `/auth/login-history` | List user's last 25 login attempts | `TenantAuth` | None | `get_my_login_history` -> `LoginAttempt` |
| `POST` | `/auth/verify-email` | Verify user email with one-time token | `Public` | `VerifyEmailRequest` (`token`) | `verify_email_address` -> `AuthActionToken`, updates `User.email_verified` |
| `POST` | `/auth/forgot-password` | Issue one-time password reset token | `Public` | `ForgotPasswordRequest` (`email`) | `forgot_password` -> inserts `AuthActionToken` |
| `POST` | `/auth/reset-password` | Reset password & revoke all sessions | `Public` | `ResetPasswordRequest` (`token`, `new_password`) | `reset_password` -> updates `User.hashed_password`, revokes `UserSession` |
| `POST` | `/auth/mfa/setup` | Generate TOTP secret & `otpauth://` URI | `TenantAuth` | None | `setup_mfa_totp` -> updates `User.mfa_secret` |
| `POST` | `/auth/mfa/verify` | Verify TOTP enrollment or MFA login challenge | Challenge or `TenantAuth` | `MFAVerifyRequest` (`code`, `challenge_token`) | `verify_mfa_code` -> activates `mfa_enabled` or issues session tokens |
| `POST` | `/auth/mfa/disable` | Disable TOTP MFA | `TenantAuth` | None | `disable_mfa` -> clears `User.mfa_enabled` & `mfa_secret` |
| `GET` | `/auth/oauth/google/url` | Get Google OAuth URL if configured | `Public` | None | `get_google_oauth_url` -> reads `Settings` |
| `POST` | `/auth/oauth/google/callback` | Verify Google ID token & login/signup | `Public` | `GoogleOAuthCallbackRequest` (`id_token`, `business_name`) | `google_oauth_callback` -> calls `oauth2.googleapis.com/tokeninfo`, creates/loads `User` & `Tenant` |
| `POST` | `/auth/passkeys/challenge` | Generate passkey registration challenge | `TenantAuth` | None | `create_passkey_challenge` -> `StateStore` (`passkey_chal:{uid}`) |
| `POST` | `/auth/passkeys/register` | Store WebAuthn credential metadata | `TenantAuth` | `PasskeyRegisterRequest` | `register_passkey` -> inserts `WebAuthnPasskey` *(Note: no passkey login endpoint exists)* |
| `GET` | `/auth/me` | Return current profile, role, permissions, tenant | `TenantAuth` | None | `get_authenticated_profile` -> returns `TenantContext` metadata |

---

## 3. Core Dashboard, Calls, Simulator & Refunds (`app/routes/admin_api.py`)
*(Mounted at `/api/*` and `/api/v1/*`)*

| Method | Route | Purpose | Auth | Params / Body | Function & DB Interaction |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/analytics` | Tenant KPI summary + status/lang/daily charts | `TenantAuth` | None | `get_analytics` -> `get_read_db`, `CallRecord`, `Customer`, `Order`, `RefundTransaction`, `SupportTicket` |
| `GET` | `/api/calls` | List recent tenant calls | `TenantAuth` | Query: `limit` (1–200), `direction` | `list_calls` -> `CallRecord` |
| `GET` | `/api/calls/{call_sid}` | Get call metadata + chronological transcripts | `TenantAuth` | Path: `call_sid` | `get_call_detail` -> `CallRecord` + `CallTranscript` |
| `PATCH` | `/api/orders/{order_number}/delivery` | Reschedule delivery date/slot | `TenantAuth` *(No write perm check!)* | Body: `DeliveryRescheduleRequest` | `update_order_delivery` -> `Order`, `Shipment`, `AuditLog` |
| `POST` | `/api/orders/{order_number}/cancel` | Cancel active order | `TenantAuth` *(No write perm check!)* | Body: `CancelOrderRequest` | `cancel_order_endpoint` -> `Order`, `AuditLog` |
| `GET` | `/api/refunds` | List tenant refunds (HITL pending + resolved) | `TenantAuth` | None | `list_refunds` -> `RefundTransaction` |
| `POST` | `/api/refunds/{refund_id}/review` | Approve or reject HITL refund | `Perm("refunds:approve")` | Path: `refund_id`; Body: `RefundReviewRequest` | `review_refund` -> updates `RefundTransaction` & `Order.status`, writes `AuditLog` |
| `POST` | `/api/simulator/turn` | Execute multi-agent turn from Studio UI | `TenantAuth` | Body: `SimulatorTurnRequest` (`call_sid`, `caller_phone`, `message`) | `simulate_voice_turn` -> `VoiceAgentOrchestrator` + `CallRecord`/`CallTranscript` + `summarize_call` |

---

## 4. CRM, Orders, Shipments, Products & Returns (`app/routes/commerce_api.py`)
*(Mounted at `/api/*` and `/api/v1/*`)*

| Method | Route | Purpose | Auth | Params / Body | Function & DB Interaction |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/customers` | Search/filter customers | `TenantAuth` | Query: `q`, `language`, `opt_out` | `list_customers` -> `Customer` |
| `POST` | `/api/customers` | Create CRM customer | `TenantAuth` *(No `crm:write` perm!)* | `CreateCustomerRequest` | `create_customer` -> `Customer`, `AuditLog` |
| `GET` | `/api/customers/{customer_id}` | Customer profile + orders, calls, tickets, refunds | `TenantAuth` | Path: `customer_id` | `get_customer_detail` -> 5 tenant tables |
| `GET` | `/api/orders` | Search/filter orders | `TenantAuth` | Query: `q`, `status` | `list_orders` -> `Order` + `Customer` + `Shipment` |
| `POST` | `/api/orders` | Create order + items + initial shipment | `TenantAuth` *(No `orders:write` perm!)* | `CreateOrderRequest` | `create_order` -> `Order`, `OrderItem`, `Shipment`, `AuditLog` |
| `GET` | `/api/orders/{order_number}` | Detailed order view | `TenantAuth` | Path: `order_number` | `get_order_detail` -> `Order`, `OrderItem`, `Shipment`, `RefundTransaction` |
| `GET` | `/api/shipments` | List shipments (filter delayed/status) | `TenantAuth` | Query: `delayed_only`, `status` | `list_shipments` -> `Shipment` |
| `GET` | `/api/shipments/{tracking_or_order}` | Track shipment + delivery options | `TenantAuth` | Path: `tracking_or_order` | `get_shipment` -> `Shipment` |
| `POST` | `/api/shipments/{order_number}/expedite` | Upgrade shipment to expedited when eligible | `TenantAuth` *(No `orders:write` perm!)* | Path: `order_number` | `request_expedited_delivery` -> `Shipment`, `Order`, `AuditLog` |
| `GET` | `/api/products` | List/search store catalog | `TenantAuth` | Query: `q`, `category` | `list_products` -> `Product` |
| `POST` | `/api/products` | Add product to catalog | `TenantAuth` *(No write perm!)* | `CreateProductRequest` | `create_product` -> `Product` |
| `GET` | `/api/products/{product_id}` | Product specs, warranty & reviews | `TenantAuth` | Path: `product_id` | `get_product_detail` -> `Product`, `ProductReview` |
| `POST` | `/api/products/{product_id}/reviews` | Add verified review & recalculate rating | `TenantAuth` | `CreateReviewRequest` | `add_product_review` -> `ProductReview`, updates `Product.avg_rating` |
| `GET` | `/api/returns` | List return requests | `TenantAuth` | Query: `status` | `list_returns` -> `ReturnRequest` |
| `POST` | `/api/returns` | Create return & refund request | `TenantAuth` | `CreateReturnRequestPayload` | `create_return` -> `ReturnRequest`, `RefundTransaction` |

---

## 5. Knowledge Base (RAG), Support Tickets & AI Config (`app/routes/support_ai_api.py`)
*(Mounted at `/api/*` and `/api/v1/*`)*

| Method | Route | Purpose | Auth | Params / Body | Function & DB Interaction |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/knowledge` | List KB docs + Qdrant status | `TenantAuth` | None | `list_knowledge_docs` -> `KnowledgeDocument` |
| `POST` | `/api/knowledge` | Ingest plain text/Markdown KB doc | `TenantAuth` *(No `kb:write` perm!)* | `CreateKnowledgeTextRequest` | `create_knowledge_doc` -> `KnowledgeDocument` + Qdrant optional upsert |
| `POST` | `/api/knowledge/upload` | Upload PDF/TXT/MD file (5MB limit in handler) | `TenantAuth` *(No `kb:write` perm!)* | Form: `title`, `doc_type`, `file` | `upload_knowledge_file` -> `pypdf` + `KnowledgeDocument` |
| `POST` | `/api/knowledge/search` | Hybrid Qdrant/DB semantic policy search | `TenantAuth` | `KnowledgeSearchRequest` | `search_knowledge_endpoint` -> `rag_service.search_knowledge` |
| `DELETE` | `/api/knowledge/{doc_id}` | Delete KB document | `TenantAuth` *(No `kb:write` perm!)* | Path: `doc_id` | `delete_knowledge_doc` -> `KnowledgeDocument` |
| `GET` | `/api/tickets` | List tenant tickets | `TenantAuth` | Query: `status`, `priority` | `list_tickets_endpoint` -> `SupportTicket` + `Customer` |
| `POST` | `/api/tickets` | Open support ticket | `TenantAuth` *(No `tickets:write` perm!)* | `CreateTicketRequest` | `create_ticket_endpoint` -> `SupportTicket`, `TicketMessage`, `Notification` |
| `GET` | `/api/tickets/{ticket_id}` | Get ticket + message thread | `TenantAuth` | Path: `ticket_id` | `get_ticket_endpoint` -> `SupportTicket`, `TicketMessage` |
| `POST` | `/api/tickets/{ticket_id}/messages` | Append agent reply or internal note | `TenantAuth` *(No `tickets:write` perm!)* | `AddTicketMessageRequest` | `reply_to_ticket` -> `TicketMessage` |
| `PATCH` | `/api/tickets/{ticket_id}` | Update status, priority, assignee | `TenantAuth` *(No `tickets:write` perm!)* | `UpdateTicketRequest` | `update_ticket_endpoint` -> `SupportTicket`, `AuditLog` |
| `GET` | `/api/settings/agent` | Fetch tenant AI voice agent config (cached 120s) | `TenantAuth` | None | `get_agent_config` -> `StateStore` / `AgentConfiguration` |
| `PUT` | `/api/settings/agent` | Save AI config + invalidate versioned cache | `Perm("settings:write")` | `AgentConfigUpdateRequest` | `update_agent_config` -> `AgentConfiguration`, `AuditLog`, cache bump |

---

## 6. Voice Ops, Team, Storage, Integrations & Infra (`app/routes/ops_team_api.py`)
*(Mounted at `/api/*` and `/api/v1/*`)*

| Method | Route | Purpose | Auth | Params / Body | Function & DB Interaction |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/voice/livekit-token` | Generate LiveKit room JWT | `TenantAuth` | `LiveKitTokenRequest` | `issue_livekit_token` -> `AuditLog` |
| `GET` | `/api/calls/live` | Active/escalated calls + agent availability | `TenantAuth` | None | `get_live_calls_and_agents` -> `CallRecord`, `TenantMember`, `User` |
| `GET` | `/api/team` | List workspace members & roles | `TenantAuth` | None | `list_team_members` -> `TenantMember`, `User` |
| `POST` | `/api/team` | Create & add workspace member | `Perm("team:manage")` | `AddTeamMemberRequest` | `add_team_member` -> `User`, `TenantMember`, `AuditLog` |
| `PATCH` | `/api/team/{member_id}` | Update role or handoff availability | `TenantAuth` + role checks in handler | `UpdateTeamMemberRequest` | `update_team_member` -> `TenantMember` |
| `GET` | `/api/integrations` | Show configured vs fallback integration status | `TenantAuth` | None | `get_integrations_status` -> `Settings` + `StateStore` |
| `POST` | `/api/integrations/validate-url` | SSRF check on webhook URLs | `Perm("settings:write")` | `ValidateWebhookUrlRequest` | `validate_integration_webhook_url` -> `validate_safe_external_url` |
| `POST` | `/api/storage/upload` | Upload tenant binary asset (10MB cap) | `TenantAuth` | Query: `category`; File | `upload_tenant_asset` -> `ObjectStorageService` |
| `GET` | `/api/storage/signed/{object_key}` | Download asset via expiring HMAC signature | `SignedURL` | Query: `expires`, `sig` | `download_signed_asset` -> `ObjectStorageService` |
| `GET` | `/api/infra/metrics` | Runtime HTTP/LLM, DB pool, Redis & quota stats | `Perm("analytics:read")` | None | `get_infrastructure_metrics` -> `metrics_service`, `get_db_diagnostics`, `StateStore` |
| `GET` | `/api/workspace` | Current workspace metadata | `TenantAuth` | None | `get_workspace_profile` |
| `PATCH` | `/api/workspace` | Rename workspace | `Perm("settings:write")` | `UpdateWorkspaceRequest` | `update_workspace_profile` -> `Tenant`, `AuditLog` |

---

## 7. Analytics, Campaigns, Notifications & Billing (`app/routes/analytics_automation_api.py`)
*(Mounted at `/api/*` and `/api/v1/*`)*

| Method | Route | Purpose | Auth | Params / Body | Function & DB Interaction |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/analytics/ai-insights` | AI vs Human resolution, sentiment, common queries & complaints | `TenantAuth` | None | `get_ai_analytics_insights` -> `get_read_db` across 5 tables |
| `POST` | `/api/campaigns/followup` | Schedule/trigger DND- & IST-compliant follow-up | `TenantAuth` *(No `voice:outbound` perm!)* | `FollowupCampaignRequest` + optional `X-Idempotency-Key` | `launch_followup_campaign` -> `trigger_compliant_followup` |
| `GET` | `/api/notifications` | Latest 40 tenant alerts | `TenantAuth` | None | `list_notifications` -> `Notification` |
| `POST` | `/api/notifications/{notification_id}/read` | Mark alert read | `TenantAuth` | Path: `notification_id` | `mark_notification_read` -> `Notification` |
| `GET` | `/api/billing` | Monthly plan limits + usage totals (`YYYY-MM`) | `TenantAuth` | None | `get_billing_and_usage` -> `Subscription`, `UsageRecord` |
| `GET` | `/api/audit-logs` | Latest 50 security/business audit events | `TenantAuth` | None | `list_audit_logs` -> `AuditLog` |

---

## 8. Telephony & Voice Pipeline Endpoints (`app/routes/voice.py`)
*(Mounted ONLY at `/voice/*`, no `/api/v1` prefix)*

| Method | Route | Purpose | Auth | Params / Body | Notes / Findings |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/voice/incoming` | Twilio inbound call webhook (TwiML or Stream) | `TwilioSig` *(off in dev)* | Form: `CallSid`, `From`, `To`, `CallStatus` | Hardcodes `DEFAULT_TENANT_ID`; enforces concurrent call cap (`25`). |
| `POST` | `/voice/respond` | TwiML `<Gather>` conversational turn handler | `TwilioSig` *(off in dev)* | Form: `CallSid`, `From`, `To`, `SpeechResult`, `Confidence`, `Digits` | Runs STT guard -> `VoiceAgentOrchestrator` -> TTS/Polly -> TwiML loop or `<Dial>` handoff. |
| `POST` | `/voice/menu` | Legacy DTMF menu callback (`1`/`2`) | `TwilioSig` *(off in dev)* | Form: `CallSid`, `Digits` | Speaks bilingual prompt and gathers speech. |
| `POST` | `/voice/outgoing` | Place real Twilio outbound call | `TenantAuth` *(No `voice:outbound` perm!)* | `OutgoingCallRequest` (`to_number` E.164) | Uses **blocking** `twilio.rest.Client` inside `async def`; retries without `status_callback` on Twilio trial accounts. |
| `POST` | `/voice/status` | Twilio completion status callback + call summary | `TwilioSig` *(off in dev)* | Form: `CallSid`, `CallStatus`, `CallDuration` | Summarizes via LLM, clears active call counter in `StateStore`. |
| `GET` | `/voice/audio/{audio_id}` | Serve synthesized ElevenLabs clip | `Public` (random 16-hex ID, 300s TTL) | Path: `audio_id` | Reads from `StateStore` (`tts_clip:{id}`) or process dict fallback. |
| `POST` | `/voice/process-audio` | End-to-end audio/text STT -> Agent -> TTS test API | **None (`Public` — Security Risk!)** | Form/File: `audio`, `text_override`, `caller_phone`, `call_sid` | Unauthenticated endpoint accessing `DEFAULT_TENANT_ID` data & paid LLM/STT/TTS pipelines! |
| `WS` | `/voice/media-stream` | Twilio bi-directional Media Stream WebSocket | **None (`Public`)** | JSON Twilio `start`/`media`/`stop` events | Mu-law VAD + barge-in `clear` + Deepgram/Whisper + LangGraph + ElevenLabs `ulaw_8000`. |

---

## 9. Disconnected Routes & Frontend Wiring Summary
- **Backend-Only Endpoints (Zero `web/src/` callers):** `/auth/verify-email`, `/auth/forgot-password`, `/auth/reset-password`, `/auth/logout-all`, `/auth/oauth/google/*`, `/auth/passkeys/*`, `/api/storage/*`, `/api/integrations/validate-url`, `/voice/process-audio`, `WS /voice/media-stream`, `/voice/incoming|respond|menu|status|audio` (Twilio-called webhooks).
- **Frontend Calls Checked (`web/src/`):** All Next.js frontend API paths match mounted FastAPI routes — **0 broken/404 UI API paths** were detected in the Next.js codebase (`web/src/`).
