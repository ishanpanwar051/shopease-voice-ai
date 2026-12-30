# ShopEase — Complete Summary of Changes (`git diff` vs `10560b9`)

> **Git Baseline:** `10560b9` (`Fix Vercel cross-container session hydration and concurrent refresh race`)
> **Workspace:** `D:\calling-agent`
> **Scope:** `63` tracked modified files (`+3,489 / -1,021` lines) + `55` new untracked project/doc/test/ML files (including `CHANGES_SUMMARY.md`; excluding `web/tsconfig.tsbuildinfo` build cache)
> **Remote Status:** All changes listed below are **local only** — not yet committed, pushed to GitHub, or redeployed to Vercel.

---

## 1. High-Level Overview of What Changed

| Workstream | Summary | Key Outputs |
| :--- | :--- | :--- |
| **A. Enterprise Optimization** | Conditional multi-agent LangGraph routing, hybrid BM25 + vector + RRF + rerank RAG, bilingual support, RabbitMQ/Celery async jobs, RBAC write guards, multi-tenant DID routing, token/call metering & quota enforcement, SQL migrations, AI/RAG eval harness. | `app/services/rag_service.py` (`+714` diff), `app/agents/graph.py`, `app/routes/voice.py`, `app/workers/*`, `app/db/migrations.py`, `evals/run_ai_eval.py` |
| **B. Technical Audit & Master Docs** | Full read-only technical audit + interview prep (`13` docs), UI/UX copy audit (`1` doc), and unified master architecture doc. | `PROJECT_AUDIT/` (`14` files), `SHOPEASE_COMPLETE_DOCUMENTATION.md` |
| **C. UI/UX Language Cleanup & RBAC Separation** | Replaced developer/infra jargon across merchant screens with plain business English; isolated server/infra/telemetry controls to `platform:superadmin` (`/monitoring` + admin section of `/integrations`); added central formatting layer. | `web/src/lib/format.ts`, `web/src/app/monitoring/page.tsx`, `web/src/components/SaaSShell.tsx`, all `web/src/app/**/page.tsx` |
| **D. Bug Fix Pass (8 Fixes)** | Added missing favicon, cleaned broken Tailwind opacity classes across 8 pages, fixed `/analytics` refetch loop, stopped unauthorized `/monitoring` polling, fixed contradictory `/integrations` Demo banner, humanized `/settings` device User-Agent, fixed `/billing` pluralization, removed duplicate token estimate in `graph.py`. | `web/src/app/icon.svg`, `web/src/lib/format.ts`, `app/agents/graph.py`, `analytics`, `monitoring`, `integrations`, `settings`, `billing` |
| **E. AI Customer Intelligence & MLOps (Phases 1–8)** | Added churn prediction (LR/RF/XGB/LGBM + SHAP), multilingual sentiment/emotion/urgency (DistilBERT + lexical fallback), 4-class bilingual ticket priority (`critical` escalation), MLflow SQLite tracking & approval-gated registry, PSI/KS drift monitoring, 4-config 28-case RAG evaluation, and 8-tab `/intelligence` UI. | `app/ml/` (`23` files), `app/routes/intelligence_api.py`, `web/src/app/intelligence/page.tsx`, `requirements-ml.txt`, `5` new test files, `docs/CUSTOMER_INTELLIGENCE_ML.md` |

---

## 2. Detailed Changes by Track

### A. Enterprise Optimization (Backend, AI, RAG, Security & SaaS)
- **AI / Multi-Agent (`app/agents/graph.py`, `app/agents/state.py`, `app/services/llm_service.py`):** Upgraded LangGraph conditional routing, customer context handling, response verification, confidence-based human escalation, and removed duplicate `est_tokens` overwrite (`// 4` overwriting `// 3`).
- **RAG (`app/services/rag_service.py`):** Implemented hybrid BM25 + semantic vector retrieval with Reciprocal Rank Fusion (RRF), reranking, and multilingual Hindi/English retrieval.
- **Voice & Telephony (`app/routes/voice.py`, `app/services/livekit_service.py`, `app/services/tts_service.py`, `app/utils/twilio_security.py`):** Hardened Twilio signature validation, Media Streams / interruption handling, voice ID config, and multi-tenant DID routing.
- **Background Workers & Infra (`app/workers/celery_app.py`, `app/workers/tasks.py`, `docker-compose.yml`, `app/config.py`):** Added Celery + RabbitMQ task routing/config, idempotency/DLQ coverage, and updated Docker services.
- **Database & Migrations (`app/db/database.py`, `app/db/models.py`, `app/db/seed.py`, `app/db/migrations.py`, `infra/db/migrations/`):** Added SQL migration scripts (`001_enterprise_indexes.sql`, `002_phase4_metering_columns.sql`), Python migration runner (`003_customer_intelligence_ml_tables`), metering columns, and `7` additive ML/MLOps ORM tables.
- **Security, RBAC & Metering (`app/middleware/security.py`, `app/services/auth_service.py`, `app/services/business_service.py`, `app/routes/{admin_api,analytics_automation_api,auth,commerce_api,ops_team_api,support_ai_api}.py`):** Tightened RBAC write guards, tenant isolation checks, call/token cost metering, and subscription quota enforcement. Extended ticket priority regex/notification checks in `support_ai_api.py` and `ticket_service.py` to accept `critical` alongside `urgent`.
- **Eval Harness (`evals/run_ai_eval.py`):** Added automated intent, tool-selection, grounding, and RAG retrieval evaluation script.

### B. UI/UX Language Audit & Cleanup (Frontend)
- Created [web/src/lib/format.ts](file:///D:/calling-agent/web/src/lib/format.ts) providing `formatStatusLabel`, `formatRoleLabel`, `formatLanguageLabel`, `formatSpecialistLabel`, `formatIntentLabel`, `formatCategoryLabel`, `formatLoginReason`, `formatAuditEvent`, `formatDeviceLabel`, and `toFriendlyError`.
- Replaced technical developer jargon (e.g., `Twilio`, `Redis`, `Circuit Breaker`, `Polly.Aditi`, `Credentials Missing`, `Fallback / Demo`, `LiveKit Room`, raw User-Agent strings) on merchant-facing pages with plain business copy.
- Separated **Merchant** vs **Platform Admin** (`platform:superadmin`) interfaces on `/monitoring` and `/integrations`, and updated navigation in [SaaSShell.tsx](file:///D:/calling-agent/web/src/components/SaaSShell.tsx) to include **Intelligence**.
- Fixed `web/src/app/tickets/page.tsx` priority dropdowns to include `critical`.
- Updated `web/src/lib/api.ts` for cleaner error handling / API helpers.

### C. Bug Fixes Pass (8 Fixes)
1. Added missing favicon [web/src/app/icon.svg](file:///D:/calling-agent/web/src/app/icon.svg) (eliminated `404 /favicon.ico` console error).
2. Removed broken Tailwind opacity utility fragments (`/50`, `/60`) across 8 pages (`analytics`, `orders`, `orders/[orderNumber]`, `settings`, `team`, `calls`, `customers`, `tickets`).
3. Fixed unnecessary full API refetch loop on `/analytics` when changing customer dropdown.
4. Stopped 10-second `setInterval` background polling on `/monitoring` when `authorized !== true`.
5. Fixed contradictory `"Demo Mode"` banner vs `"Live Calling Active"` pill on `/integrations`.
6. Mapped raw `Mozilla/5.0 ...` User-Agent strings on `/settings` via `formatDeviceLabel()` (e.g., `Chrome on Windows`).
7. Fixed singular/plural formatting on `/billing` (`1 call · 0 tickets · 0 follow-ups`).
8. Removed conflicting second `est_tokens` calculation in `app/agents/graph.py`.

### D. AI Customer Intelligence, ML, MLOps & Advanced RAG Eval (Phases 1–8)
- **ML Dependencies:** Added [requirements-ml.txt](file:///D:/calling-agent/requirements-ml.txt) (CPU PyTorch, `pandas<3.0`, `scipy`, `scikit-learn` 1.10.0, `xgboost`, `lightgbm`, `shap`, `joblib`, `transformers`, `sentencepiece`, `mlflow-skinny` 3.19.0, `alembic`). Core `requirements.txt` kept slim.
- **Gitignore:** Added `artifacts/` to `.gitignore`.
- **Database Schema:** Added `7` tables in `app/db/models.py` + migration `003_customer_intelligence_ml_tables`: `MLDatasetVersion`, `MLModelRegistry`, `ChurnPrediction`, `SentimentPrediction`, `TicketPriorityPrediction`, `MLDriftReport`, `RAGEvalRun`.
- **Datasets (`app/ml/datasets/`):** Deterministic generator + dataset cards producing `churn_v1.csv` (`3,000` rows, synthetic), `ticket_priority_v1.csv` (`2,400` rows, synthetic, 6% boundary noise), `sentiment_eval_v1.csv` (`56` curated holdout samples), `rag_eval_v2.json` (`28` bilingual cases / `6` docs).
- **Models & Services (`app/ml/{features,training,inference,monitoring,evaluation}/`):**
  - Churn: LR / RF / XGBoost / LightGBM comparison + 5-fold CV + SHAP explanations (`logistic_regression` winner, holdout ROC-AUC **`0.8506`**, PR-AUC **`0.6878`**, F1 **`0.5432`**).
  - Ticket Priority: Bilingual TF-IDF + numeric + categorical LR / RF / LightGBM (`logistic_regression` winner, holdout Macro-F1 **`0.9516`**, Critical Recall **`0.9859`**; verified genuine `480/480` val tie with RF).
  - Sentiment / Emotion / Urgency: PII-masked EN/Hinglish/Hindi service with lazy DistilBERT (`0.5000` acc — review-model domain-shift diagnostic documented) + lexical fallback (`0.9107` acc).
  - MLOps: MLflow 3.19 SQLite backend (`artifacts/mlflow/mlflow.db`, 23 runs), approval-gated registry (never auto-promotes), PSI + KS-test drift monitor (`overall_drift_detected=false` baseline).
  - RAG Eval: 4-config ablation (`bm25_only`, `vector_only`, `hybrid_rrf`, `hybrid_rrf_rerank`; top MRR **`0.8929`** on `hybrid_rrf_rerank`, top Recall@3 **`0.9643`** on `bm25_only`; theoretical max P@3 is `0.3333`).
- **API & Frontend:** Mounted [intelligence_api.py](file:///D:/calling-agent/app/routes/intelligence_api.py) at `/api/intelligence/*` & `/api/v1/intelligence/*`; built 8-tab dashboard at [web/src/app/intelligence/page.tsx](file:///D:/calling-agent/web/src/app/intelligence/page.tsx) with Sentiment domain-shift caveat banner, RAG `P@3` ceiling note, and admin-only MLOps button gating.
- **Test-Artifact Isolation Fixes:** Added `artifact_dir`, `update_latest`, `write_artifact`, and `log_mlflow` flags across training/eval modules so `pytest` never overwrites `*_candidate_latest*` or `sentiment_eval_latest.json`.
- **Full Documentation:** Created [docs/CUSTOMER_INTELLIGENCE_ML.md](file:///D:/calling-agent/docs/CUSTOMER_INTELLIGENCE_ML.md) and linked it from [SHOPEASE_COMPLETE_DOCUMENTATION.md](file:///D:/calling-agent/SHOPEASE_COMPLETE_DOCUMENTATION.md#L799-L804).

---

## 3. All Modified Tracked Files (`63` Files, `+3,489 / -1,021`)

### Root & Config
| File | Diff | Notes |
| :--- | :--- | :--- |
| `.gitignore` | `+1` | Ignores `artifacts/` |
| `README.md` | `17 +-` | Updated docs/overview |
| `docker-compose.yml` | `+16` | Broker / service configuration |

### Backend (`app/`)
| File | Diff |
| :--- | :--- |
| `app/agents/graph.py` | `215 +-` |
| `app/agents/state.py` | `11 +-` |
| `app/config.py` | `+13` |
| `app/db/database.py` | `26 +-` |
| `app/db/models.py` | `168 +-` |
| `app/db/seed.py` | `29 +-` |
| `app/main.py` | `+2` |
| `app/middleware/security.py` | `38 +-` |
| `app/routes/admin_api.py` | `31 +-` |
| `app/routes/analytics_automation_api.py` | `221 +-` |
| `app/routes/auth.py` | `11 +-` |
| `app/routes/commerce_api.py` | `57 +-` |
| `app/routes/ops_team_api.py` | `203 +-` |
| `app/routes/support_ai_api.py` | `63 +-` |
| `app/routes/voice.py` | `232 +-` |
| `app/services/auth_service.py` | `78 +-` |
| `app/services/business_service.py` | `232 +-` |
| `app/services/livekit_service.py` | `3 +-` |
| `app/services/llm_service.py` | `138 +-` |
| `app/services/rag_service.py` | `714 +-` |
| `app/services/ticket_service.py` | `5 +-` |
| `app/services/tts_service.py` | `3 +-` |
| `app/utils/twilio_security.py` | `2 +-` |
| `app/workers/celery_app.py` | `60 +-` |
| `app/workers/tasks.py` | `118 +-` |

### Tests (`tests/`)
| File | Diff |
| :--- | :--- |
| `tests/test_phase1_2_voice.py` | `23 +-` |
| `tests/test_phase3_4_agents.py` | `+103` |
| `tests/test_phase3_saas_rag_tickets_agents.py` | `+113` |
| `tests/test_phase4_saas_ops_team.py` | `25 +-` |
| `tests/test_phase5_6_saas_analytics_security.py` | `+76` |
| `tests/test_phase7_security.py` | `+89` |
| `tests/test_phase_e5_queues_quotas.py` | `+103` |
| `tests/test_phase_e6_monitoring.py` | `28 +-` |

### Frontend (`web/`)
| File | Diff |
| :--- | :--- |
| `web/src/app/analytics/page.tsx` | `86 +-` |
| `web/src/app/billing/page.tsx` | `85 +-` |
| `web/src/app/calls/[callSid]/page.tsx` | `31 +-` |
| `web/src/app/calls/page.tsx` | `31 +-` |
| `web/src/app/customers/[id]/page.tsx` | `19 +-` |
| `web/src/app/customers/page.tsx` | `29 +-` |
| `web/src/app/dashboard/page.tsx` | `33 +-` |
| `web/src/app/integrations/page.tsx` | `102 +-` |
| `web/src/app/knowledge-base/page.tsx` | `37 +-` |
| `web/src/app/live-calls/page.tsx` | `57 +-` |
| `web/src/app/login/page.tsx` | `7 +-` |
| `web/src/app/monitoring/page.tsx` | `333 +-` |
| `web/src/app/orders/[orderNumber]/page.tsx` | `21 +-` |
| `web/src/app/orders/page.tsx` | `17 +-` |
| `web/src/app/page.tsx` | `6 +-` |
| `web/src/app/products/[id]/page.tsx` | `9 +-` |
| `web/src/app/products/page.tsx` | `19 +-` |
| `web/src/app/returns/page.tsx` | `19 +-` |
| `web/src/app/settings/page.tsx` | `57 +-` |
| `web/src/app/shipments/page.tsx` | `15 +-` |
| `web/src/app/signup/page.tsx` | `5 +-` |
| `web/src/app/team/page.tsx` | `25 +-` |
| `web/src/app/tickets/[id]/page.tsx` | `17 +-` |
| `web/src/app/tickets/page.tsx` | `19 +-` |
| `web/src/app/voice-agent/page.tsx` | `71 +-` |
| `web/src/components/SaaSShell.tsx` | `78 +-` |
| `web/src/lib/api.ts` | `15 +-` |

---

## 4. All New / Untracked Files

### ML, MLOps & Intelligence API (`app/ml/`, `app/routes/`, `requirements-ml.txt`)
- `requirements-ml.txt`
- `app/routes/intelligence_api.py`
- `app/ml/__init__.py`
- `app/ml/bootstrap.py`
- `app/ml/config.py`
- `app/ml/datasets/__init__.py`, `data_cards.md`, `generate_datasets.py`
- `app/ml/features/__init__.py`, `churn_features.py`, `text_preprocess.py`, `ticket_features.py`
- `app/ml/training/__init__.py`, `train_churn.py`, `train_ticket_priority.py`, `evaluate_sentiment.py`
- `app/ml/inference/__init__.py`, `churn_service.py`, `priority_service.py`, `sentiment_service.py`
- `app/ml/monitoring/__init__.py`, `drift_monitor.py`, `mlflow_tracker.py`
- `app/ml/evaluation/__init__.py`, `rag_evaluator.py`

### Database Migrations & Evals
- `app/db/migrations.py`
- `infra/db/migrations/001_enterprise_indexes.sql`
- `infra/db/migrations/002_phase4_metering_columns.sql`
- `evals/run_ai_eval.py`

### New Tests
- `tests/test_intelligence_api.py`
- `tests/test_ml_churn.py`
- `tests/test_ml_mlops_and_rag_eval.py`
- `tests/test_ml_sentiment.py`
- `tests/test_ml_ticket_priority.py`

### Frontend New Files
- `web/src/app/icon.svg`
- `web/src/app/intelligence/page.tsx`
- `web/src/components/intelligence/types.ts`
- `web/src/lib/format.ts`

### Documentation & Audit Reports
- `SHOPEASE_COMPLETE_DOCUMENTATION.md`
- `docs/CUSTOMER_INTELLIGENCE_ML.md`
- `CHANGES_SUMMARY.md` *(this file)*
- `PROJECT_AUDIT/PROJECT_OVERVIEW.md`
- `PROJECT_AUDIT/COMPLETE_FEATURES.md`
- `PROJECT_AUDIT/SYSTEM_ARCHITECTURE.md`
- `PROJECT_AUDIT/COMPLETE_WORKFLOW.md`
- `PROJECT_AUDIT/AI_ML_ARCHITECTURE.md`
- `PROJECT_AUDIT/TECHNOLOGY_STACK.md`
- `PROJECT_AUDIT/API_DOCUMENTATION.md`
- `PROJECT_AUDIT/DATABASE_DOCUMENTATION.md`
- `PROJECT_AUDIT/SECURITY_AUDIT.md`
- `PROJECT_AUDIT/PERFORMANCE_AUDIT.md`
- `PROJECT_AUDIT/BUGS_AND_MISSING_FEATURES.md`
- `PROJECT_AUDIT/IMPROVEMENT_ROADMAP.md`
- `PROJECT_AUDIT/INTERVIEW_PREPARATION.md`
- `PROJECT_AUDIT/UI_UX_LANGUAGE_AUDIT.md`

### Generated / Ignored (Do Not Commit)
- `web/tsconfig.tsbuildinfo` *(TypeScript incremental build cache — recommend adding to `.gitignore` or excluding from commit)*
- `artifacts/` *(already ignored in `.gitignore`; contains local datasets, `.joblib` models, and `mlflow.db`)*

---

## 5. Latest Verification Status

- **Pytest:** `57 passed, 1 warning in 121.37s` (`exit 0`, run with `SHOPEASE_DISABLE_TRANSFORMER=1`).
- **Next.js Production Build (`web/`):** Passed (`exit 0`, all `28` routes including `/intelligence` at `8.96 kB`).
- **AI & RAG Eval (`evals/run_ai_eval.py`):** Passed (`exit 0`, `1.0` across all `6` metrics on `15` intent + `8` RAG cases).
- **Live Browser Smoke Check (`/intelligence`, merchant `qa_playback_2026`):** All `8` tabs loaded cleanly in light & dark mode, `0` console errors, `0` HTTP 4xx/5xx responses, admin-only MLOps buttons properly hidden.
