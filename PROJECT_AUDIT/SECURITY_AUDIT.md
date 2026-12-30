# Security Audit — ShopEase

> **Confidentiality:** No live secret values, tokens, SIDs, or passwords from `.env` are reproduced in this report.

---

## 1. Security Controls Already Implemented (Verified)

| Control | Verified Location | Implementation |
| :--- | :--- | :--- |
| **Password Hashing** | `app/services/auth_service.py:152-164` | Argon2id (`argon2.PasswordHasher`) primary hashing + backward-compatible `bcrypt.checkpw` check. |
| **HttpOnly Cookies + CSRF Double-Submit** | `app/services/auth_service.py:234-271, 604-608` | `shopease_access` (`HttpOnly`, 15m), `shopease_refresh` (`HttpOnly`, `path=/auth`, 7d), `shopease_csrf` + `hmac.compare_digest` verification on state-mutating cookie requests. |
| **Refresh Token Rotation & Reuse Theft Revocation** | `app/services/auth_service.py:588-735` | Single-use hashed `RefreshTokenRecord`; replay of a previously used refresh token revokes the entire `family_id` and `UserSession`. |
| **Brute-Force Lockout & Suspicious IP Alerts** | `app/services/auth_service.py:440-533` | Progressive account lock (`5` failures -> `15m` lock -> `423 Locked`), login history tracking, unfamiliar IP `Notification`. |
| **TOTP MFA** | `app/routes/auth.py:482-565` | `pyotp` enrollment + 5-minute MFA login challenge JWT (`typ="mfa_challenge"`). |
| **SQL Injection Prevention** | `app/services/*.py`, `app/routes/*.py` | Parameterized SQLAlchemy 2.0 ORM queries (`select().where(...)`, `.ilike()`) with zero string-interpolated raw SQL execution. |
| **Security Headers & Body Caps** | `app/middleware/security.py:30-105` | 1 MB default / 10 MB upload cap (`413`), dual IP/Auth bucket throttling (`429`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `CSP`, `Permissions-Policy`, `HSTS` in production, `Cache-Control: no-store` on `/auth*`. |
| **SSRF Guard & PII Log Redaction** | `app/utils/security_filters.py` | Rejects non-HTTPS, localhost, `.local`/`.internal`, AWS IMDS & private/loopback/reserved IPs; masks emails, phones, Bearer tokens, and KV secrets in root logger (`PIIMaskingFilter`). |
| **Signed Object Storage URLs** | `app/services/object_storage.py` | Tenant path sanitization + traversal check + expiring HMAC-SHA256 / S3 SigV4 URLs. |

---

## 2. Prioritized Security Findings & Remediation Status

### CRITICAL / HIGH Priority *(Resolved in Optimization Phase 4A)*

#### [HIGH-01] ~~Unauthenticated Voice AI Turn Endpoint (`POST /voice/process-audio`)~~ — **RESOLVED**
- **Updated Files:** `app/routes/voice.py`
- **Resolution:** Added `ctx: TenantContext = Depends(require_permissions("voice:outbound"))` authentication + tenant scoping (`tenant_id=ctx.tenant_id`) on both `POST /voice/process-audio` and `POST /voice/outgoing`, blocking unauthenticated API cost exhaustion and cross-tenant probing (verified `401` when unauthenticated in `test_phase1_2_voice.py`).

#### [HIGH-02] ~~Incomplete RBAC Enforcement on Mutating Business Endpoints~~ — **RESOLVED**
- **Updated Files:** `app/routes/{admin_api,commerce_api,support_ai_api,analytics_automation_api,ops_team_api,voice}.py`
- **Resolution:** Enforced explicit `require_permissions(...)` (`crm:write`, `orders:write`, `kb:write`, `tickets:write`, `voice:outbound`, `audit:read`) across mutating endpoints and simulator/campaign triggers. Verified `403 Forbidden` for `read_only` / `analyst` users in `test_phase7_security.py::test_phase4a_rbac_write_guards_and_multitenant_did_routing`.

#### [HIGH-03] ~~Unauthenticated Twilio Media Streams WebSocket & Disabled Local Signature Default~~ — **RESOLVED**
- **Updated Files:** `app/routes/voice.py`, `app/services/auth_service.py`, `app/config.py`, `app/utils/twilio_security.py`
- **Resolution:** Added `Settings.should_validate_twilio_signature()` (enforced automatically when `app_env=="production"` and Twilio credentials are set unless `allow_unsigned_webhooks=True`). `WS /voice/media-stream` requires a short-lived signed `ws_token` (`create_ws_stream_token` / `decode_ws_stream_token`, `typ="ws_stream"`) and rejects unauthenticated sockets with WS close `4401`.

---

### MEDIUM Priority

#### [MED-01] Stateless Vercel `/tmp` SQLite Mode Softens Cross-Container Logout Revocation (When Redis Absent)
- **File:** `app/services/auth_service.py`
- **Status:** **Architectural Limitation (Env-Dependent):** Fixed to stop false `401` login redirect loops across Vercel Lambda containers; connect Neon/Supabase PostgreSQL + Upstash Redis in production for strict global revocation.

#### [MED-02] ~~Global Uniqueness on `tracking_number` + Inbound Multi-Tenant Routing Gap~~ — **RESOLVED**
- **Updated Files:** `app/db/models.py`, `app/db/migrations.py`, `app/routes/voice.py`, `app/routes/support_ai_api.py`
- **Resolution:** Replaced global `Shipment.tracking_number` unique constraint with composite `uq_tenant_tracking_number(tenant_id, tracking_number)`. Added `AgentConfiguration.inbound_phone_number` + `_resolve_tenant_by_called_number()` to route inbound calls by dialed DID (`To`) to the matching tenant.

#### [MED-03] ~~Unbounded Upload Buffering & Missing PDF Magic-Byte Check~~ — **PARTIALLY RESOLVED**
- **Updated Files:** `app/routes/support_ai_api.py`, `app/routes/ops_team_api.py`, `app/middleware/security.py`
- **Resolution:** Added chunked upload byte-limit enforcement (5 MB KB / 10 MB object storage -> `413`), `/storage/upload` middleware cap, and `%PDF` magic-header validation on `.pdf` uploads. *(Antivirus/ClamAV scanning remains external infrastructure.)*

#### [MED-04] ~~Middleware Rate Limiter Key Spoofing via `X-Forwarded-For`~~ — **RESOLVED**
- **Updated Files:** `app/middleware/security.py`, `app/config.py` (`trusted_proxy_cidrs`)
- **Resolution:** `_resolve_client_ip()` trusts `X-Forwarded-For` **only** when the peer TCP socket matches `TRUSTED_PROXY_CIDRS` (e.g., `127.0.0.1,::1` or internal proxy CIDRs).

#### [MED-05] `web/next.config.mjs` Uses Rewrites Without Edge CSP / Auth Header Stripping + Unused WebAuthn Assertion
- `auth_service` / `auth.py` implements `/auth/passkeys/register` without cryptographic WebAuthn verification or login assertion; `object_storage` `download_signed_asset` returns `application/octet-stream` without `Content-Disposition: attachment` and original sanitized filename.

---

### LOW Priority

- **[LOW-01] Seeded Admin Credentials Pattern in `.env.example` / Vercel Env:** Demo account `admin` / `shopease-dev-admin` exists on demo deployment (`README.md` clearly documents it as demo credentials); must be rotated/disabled for real merchant production (`docs/DEPLOYMENT.md`).
- **[LOW-02] `POST /api/integrations/validate-url` DNS Check Disabled (`resolve_dns=False` in `ops_team_api.py:343`):** Static IP/scheme check runs, but DNS rebinding / hostname resolving to private IPs isn't checked at validation time when `resolve_dns=False`.
- **[LOW-03] Metrics & Readiness Info Exposure:** `/health` and `/metrics` are unauthenticated; `/metrics/summary` exposes STT/LLM provider names (`deepgram`, `gemini`, model version).
- **[LOW-04] Local Dev `.env` Present on Disk (Gitignored):** Contains local developer provider keys (`twilio_configured=True`, `llm_configured=True`); correctly excluded by `.gitignore`.
