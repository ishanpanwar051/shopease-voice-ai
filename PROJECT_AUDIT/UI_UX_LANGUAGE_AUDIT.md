# ShopEase – User Interface Language, UX & Role Separation Audit Report

**Audit Date:** 2026-12-20  
**Scope:** Active Next.js SaaS frontend (`D:/calling-agent/web/src`, 25 App Router pages + shell/API helpers) and backend UI-facing endpoints/messages (`app/routes/`, `app/services/`, `app/workers/`, `app/db/seed.py`).

---

## 1. Executive Summary & Architectural Separation (Step 3)

Previously, merchant-facing screens exposed internal AI/infrastructure concepts (`Credentials Missing`, `Offline Deterministic Fallback`, `Twilio`, `ElevenLabs`, `HITL`, `chunks`, `LLM Tokens`, `CSRF`, `TOTP MFA`, `celery-redis-queue`) alongside infrastructure telemetry accessible to ordinary store owners (`/api/v1/infra/metrics` checked `analytics:read`).

This update establishes strict UX and permission separation:

- **Merchant Workspace (`business_owner`, `org_admin`, `manager`, `support_agent`, `analyst`, `read_only`):** Sees business operations and plain support terminology across navigation, connected services, policy management, call logs, analytics, billing, and account security.
- **Platform Admin (`super_admin` with `platform:superadmin` permission):** Retains technical observability on `/monitoring` (`Platform Admin · System Telemetry`) and backend service cards (`Vector Search Store` / `Cache & Background Queue`) on `/integrations`.
- **Server-Side Enforcement:**
  - `GET /api/v1/infra/metrics` now requires `platform:superadmin` (`app/routes/ops_team_api.py`).
  - `POST /api/team` blocks non-`super_admin` callers from assigning `super_admin` (`app/routes/ops_team_api.py`).
  - `GET /api/integrations` returns `is_platform_admin` and `audience: "merchant" | "admin"`, masking internal URLs/flags unless `is_platform_admin` is true (`app/routes/ops_team_api.py`).
  - Seeded default admin (`ADMIN_DEFAULT_USERNAME`) receives `role="super_admin"` (`app/db/seed.py`), while store signups via `POST /auth/signup` receive `role="business_owner"` (`app/routes/auth.py`).

---

## 2. Inventory & Original-to-Replacement Mapping (Deliverables 1–4)

| Original Term / Copy | Recommended & Implemented Replacement | Page / Component / Endpoint | Classification |
|---|---|---|---|
| `Voice Support Cloud` | `Voice Customer Support` | `web/src/components/SaaSShell.tsx` | Merchant-facing |
| `Live Monitor`, `Call Logs`, `AI Analytics` | `Live Calls`, `Call History`, `Support Insights` | `web/src/components/SaaSShell.tsx` | Merchant-facing |
| `Catalog`, `Tickets`, `Voice Agent`, `Knowledge Base`, `Integrations`, `Billing & Audit` | `Products`, `Support Tickets`, `Phone Assistant`, `Policies & FAQs`, `Connected Services`, `Plan & Usage` | `web/src/components/SaaSShell.tsx` | Merchant-facing |
| Static `Voice Pipeline Ready` header badge | Dynamic `Live Calling` / `Demo Mode` pill from `analytics.voice_mode` linking to `/integrations` | `web/src/components/SaaSShell.tsx`, `app/routes/admin_api.py` | Merchant-facing |
| Unformatted role slugs (`business_owner`, `support_agent`, etc.) | `formatRoleLabel` (`Business Owner`, `Support Agent`, `Platform Admin`, etc.) | `web/src/lib/format.ts`, `SaaSShell.tsx`, `team/page.tsx`, `settings/page.tsx` | Merchant / Admin |
| `System Telemetry` (`/monitoring`) visible in general sidebar | Placed in `ADMIN_NAV_GROUP` (`Platform Admin`), hidden unless `isPlatformAdminUser(...)` | `web/src/components/SaaSShell.tsx`, `web/src/app/monitoring/page.tsx` | Admin-only |
| `Credentials Missing` (`twilio`, `livekit`) | `Setup Required` + `"Phone calling is not connected yet. Complete the setup to start receiving and making calls."` | `app/routes/ops_team_api.py`, `web/src/app/integrations/page.tsx` | Merchant-facing |
| `Offline Deterministic Fallback` (`llm`) | `Demo Mode` + `"Demo Mode – Your AI assistant is currently running in demonstration mode."` | `app/routes/ops_team_api.py`, `web/src/app/integrations/page.tsx` | Merchant-facing |
| Vendor-named cards (`Twilio Telephony`, `Deepgram STT`, `ElevenLabs TTS`, `LangGraph`, `LiveKit`) | `Speech Recognition`, `Assistant Voice Output`, `AI Support Assistant`, `Browser Voice Calling` | `app/routes/ops_team_api.py`, `web/src/app/integrations/page.tsx` | Merchant-facing |
| `LIVEKIT_URL` / `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` env hints | `"Browser voice calling is not enabled yet. Complete setup to talk with customers from the browser."` | `app/services/livekit_service.py`, `web/src/app/live-calls/page.tsx` | Merchant-facing |
| `TWILIO_ACCOUNT_SID` / `PUBLIC_BASE_URL` `.env` error hints | Plain merchant setup explanation when outbound calling is unconfigured | `app/routes/voice.py` | Merchant-facing |
| `Qdrant` & `Redis` provider cards visible to all users | Tagged `audience: "admin"`, hidden from non-`super_admin` on `/integrations`, raw config masked server-side | `app/routes/ops_team_api.py`, `web/src/app/integrations/page.tsx` | Admin-only |
| `"Indexed ... chunks via hybrid BM25 + semantic index."` | `"Added '<title>' (<N> searchable sections) to Help Center."` | `app/services/rag_service.py` | Merchant-facing |
| `chunks` / `"Retrieved via hybrid-bm25-rrf-rerank"` | `"{d.chunk_count} sections"` / `"Top matching policy answers"` / `"Policy Search: Enhanced Search Active"` or `"Built-in Store Search"` | `web/src/app/knowledge-base/page.tsx` | Merchant-facing |
| `Avg AI Turn Latency`, `conf 90%`, `LLM Tokens`, `TTS chars` | `Customer Satisfaction`, `Speech Clarity`, `Estimated Monthly Spend`, `Average Cost per Call`, `Customer Mood on Calls` | `web/src/app/analytics/page.tsx` | Merchant-facing |
| `Inbound DID Number (Twilio)`, `ElevenLabs Voice ID`, `Tool trace` | `Support Phone Number`, `Voice Style ID`, `Store records checked:` | `web/src/app/voice-agent/page.tsx` | Merchant-facing |
| `Generate Room Token` / `Browser Voice Room` | `Start Web Call` / `Browser Voice Session` | `web/src/app/live-calls/page.tsx` | Merchant-facing |
| `supervisor`, `order_management`, `delivery_agent`, `refund_agent`, `product_info`, `customer_support`, `human_handoff` | `formatSpecialistLabel` (`Virtual Receptionist`, `Order Specialist`, `Delivery Specialist`, `Returns Specialist`, `Product Specialist`, `Support Specialist`, `Team Escalation`) | `web/src/lib/format.ts`, `calls/[callSid]/page.tsx`, `voice-agent/page.tsx` | Merchant-facing |
| `"HITL"` / `"HITL review"` | `"awaiting manager approval"` / `"Refund Approval Needed"` / `"Needs Manager Approval"` | `app/db/seed.py`, `web/src/lib/format.ts`, `returns/page.tsx` | Merchant-facing |
| `celery-redis-queue` / `inline-async-fallback` in user-facing summaries | Removed from `CallRecord.summary`, `Notification`, and response message (`dispatch_mode` key preserved for API compatibility) | `app/workers/tasks.py` | Merchant-facing |
| `TOTP MFA` / `otpauth://` | `Two-Step Verification` / `Set Up Authenticator App` (with plain setup key) | `web/src/app/settings/page.tsx`, `web/src/app/login/page.tsx` | Merchant-facing |
| `"Run /auth/mfa/setup before verifying."` / `"Invalid 6-digit TOTP code."` | Plain setup & 6-digit code error messages | `app/routes/auth.py` | Merchant-facing |
| `"Unauthorized"` / `"Request failed (status)"` | Friendly session-expired, permission, and `"We couldn't connect to this service. Please try again."` messages via `toFriendlyError` | `web/src/lib/api.ts`, `web/src/lib/format.ts` | Merchant-facing |
| Raw status & audit strings (`in_progress`, `in_transit`, `pending_approval`, `tenant.signup`, etc.) | `formatStatusLabel`, `formatAuditEvent`, `formatLoginReason`, `formatLanguageLabel`, `formatCategoryLabel` | `web/src/lib/format.ts` & merchant pages (`orders`, `shipments`, `tickets`, `calls`, `billing`, `returns`, etc.) | Merchant-facing |
| `HTTP Requests`, `LLM Tokens`, `Voice Errors`, `Slow Queries`, `PgBouncer Pool`, `Circuit Breaker`, `Memory Fallback (Local Mode)`, `Hits / Misses`, `Stampede Locks` | Preserved intact inside gated `Platform Admin · System Telemetry` dashboard | `web/src/app/monitoring/page.tsx`, `app/routes/ops_team_api.py` | Admin-only |

---

## 3. Modified & Added Files (Deliverable 5)

### Frontend (`D:/calling-agent/web/src/`)
- **Added:** `web/src/lib/format.ts`
- **Modified:** `web/src/lib/api.ts`, `web/src/components/SaaSShell.tsx`
- **Modified (all 25 App Router pages):**
  - `web/src/app/page.tsx`
  - `web/src/app/login/page.tsx`
  - `web/src/app/signup/page.tsx`
  - `web/src/app/dashboard/page.tsx`
  - `web/src/app/live-calls/page.tsx`
  - `web/src/app/calls/page.tsx`
  - `web/src/app/calls/[callSid]/page.tsx`
  - `web/src/app/analytics/page.tsx`
  - `web/src/app/billing/page.tsx`
  - `web/src/app/voice-agent/page.tsx`
  - `web/src/app/knowledge-base/page.tsx`
  - `web/src/app/orders/page.tsx`
  - `web/src/app/orders/[orderNumber]/page.tsx`
  - `web/src/app/shipments/page.tsx`
  - `web/src/app/customers/page.tsx`
  - `web/src/app/customers/[id]/page.tsx`
  - `web/src/app/products/page.tsx`
  - `web/src/app/products/[id]/page.tsx`
  - `web/src/app/returns/page.tsx`
  - `web/src/app/tickets/page.tsx`
  - `web/src/app/tickets/[id]/page.tsx`
  - `web/src/app/team/page.tsx`
  - `web/src/app/settings/page.tsx`
  - `web/src/app/integrations/page.tsx`
  - `web/src/app/monitoring/page.tsx`

### Backend & Tests (`D:/calling-agent/`)
- `app/db/seed.py`
- `app/routes/ops_team_api.py`
- `app/services/livekit_service.py`
- `app/routes/voice.py`
- `app/services/rag_service.py`
- `app/workers/tasks.py`
- `app/routes/admin_api.py`
- `app/routes/auth.py`
- `tests/test_phase_e6_monitoring.py`
- `tests/test_phase4_saas_ops_team.py`

---

## 4. Verification & Regression Test Results (Deliverable 6)

All checks below ran cleanly after the final edit:

1. **Next.js Production Build (`cd D:\calling-agent\web; npm run build`)**
   - Result: **Passed (`exit 0`)**, compiled cleanly with TypeScript & lint verification across all 26 Next.js routes (25 app routes + `/_not-found`).
2. **Backend Automated Test Suite (`.\.venv\Scripts\python.exe -m pytest -v --tb=short`)**
   - Result: **`45 passed` in 76.76s (`exit 0`)**, 0 failed, 0 skipped.
   - Verified merchant `business_owner` receives `403` on `/api/v1/infra/metrics` while `super_admin` receives `200`, verified `is_platform_admin` flag and plain setup copy on `/api/integrations`, verified secret strings (`AUTH_TOKEN`, `API_SECRET`) are absent from `/api/integrations` details, and verified `POST /api/team` blocks non-`super_admin` role escalation (`403`/`422`).
3. **AI & RAG Grounding Evaluation (`.\.venv\Scripts\python.exe evals\run_ai_eval.py`)**
   - Result: **Passed (`exit 0`)** — `intent_accuracy: 1.0`, `tool_selection_accuracy: 1.0`, `grounded_rate: 1.0`, `rag_recall_at_3: 1.0`, `rag_top1_accuracy: 1.0`, `rag_mrr_at_3: 1.0` across 15 intent cases and 8 RAG cases (`0` failures).
4. **Static Codebase Jargon Scan (`rg` on `web\src` and `app\`)**
   - Result: Zero developer jargon strings found in rendered merchant JSX copy outside internal identifiers (`chunk_count`, `livekit_configured`, `sku`, `getCsrfToken`) and gated Platform Admin sections.

---

## 5. Remaining Technical Terminology Requiring Attention (Deliverable 7)

1. **Legacy Vite SPA (`D:\calling-agent\frontend\src\App.jsx`)**: Retained in the repository separately from the Next.js app (`web\src`). Still contains developer copy (`Call SID` on line 364, `Test Supervisor, Order, Refund, Product, Support, and Human Handoff routing live with DB & Redis state` on line 518, `HITL Approval Created` on line 542, `Trigger Real Outbound Twilio Call` on lines 553–555). Recommend deprecating/removing `frontend/` or updating it if still mounted anywhere.
2. **`Product Code / SKU` (`web/src/app/products/page.tsx:120`, `products/[id]/page.tsx`)**: Shows `SKU` alongside `Product Code` (standard commerce term, though `Product Code` alone is friendlier for non-technical store owners).
3. **`Voice Style ID` (`web/src/app/voice-agent/page.tsx:162`)**: Displays an editable voice identifier text box rather than a human-named voice dropdown (e.g., Hindi/English speaker presets).
4. **Technical Call Reference & Session IP (`web/src/app/live-calls/page.tsx:200`, `calls/[callSid]/page.tsx:51`, `settings/page.tsx:247`)**: Call rows link by `call_sid` (`CA...`) and active device sessions show `IP: <address>`; displaying customer name/phone or city/browser primarily with the reference ID tucked underneath would feel cleaner.
5. **Internal Voice Diagnostic Errors (`app/services/tts_service.py:106`)**: Internal `TTSResult.error` strings still reference `ELEVENLABS_API_KEY` and `Twilio Polly fallback` for server logs (not surfaced to merchants).
6. **Remote Deployment Sync**: Any hosted deployment will not reflect these local UI language and RBAC updates until committed and redeployed.
