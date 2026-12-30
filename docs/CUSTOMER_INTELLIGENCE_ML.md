# ShopEase — AI Customer Intelligence, ML, MLOps & RAG Evaluation

> **Data & Model Integrity Statement:** As audited in Phase 0, the local `shopease.db` workspace contained only `3` customers, `3` orders, `2` support tickets, and `2` policy documents. Accordingly, all supervised ML models documented here were trained on **reproducible synthetic experimental datasets** (`synthetic_experimental`) and all NLP/RAG benchmarks were evaluated on small curated holdout sets (`curated_eval_only`). **Do not present these metrics as production SLA guarantees** until retrained and validated on real merchant history.

---

## 1. Architecture Overview

ShopEase preserves all existing FastAPI, Next.js, LangGraph, RAG, CRM, RBAC, and voice-calling capabilities while adding a modular **ML / MLOps / Evaluation layer** under `app/ml/`, exposed via tenant-isolated APIs at `/api/intelligence/*` (and `/api/v1/intelligence/*`) and unified in the `/intelligence` Next.js dashboard.

```mermaid
flowchart LR
    UI["Next.js /intelligence<br/>8-Tab Dashboard"] --> API["FastAPI<br/>app/routes/intelligence_api.py"]
    API --> CHURN["Churn Service<br/>LR/RF/XGB/LGBM + SHAP"]
    API --> SENT["Sentiment Service<br/>DistilBERT / Lexical Fallback"]
    API --> PRIO["Ticket Priority Service<br/>TF-IDF + Tabular (4-Class)"]
    API --> MLOPS["MLOps & Drift<br/>MLflow SQLite + PSI/KS"]
    API --> RAGEVAL["RAG Evaluator<br/>4-Config Ablation (28 Cases)"]
    CHURN --> DB[("SQLAlchemy DB<br/>7 New ML Tables")]
    SENT --> DB
    PRIO --> DB
    MLOPS --> DB
    RAGEVAL --> DB
    MLOPS --> MLF[("MLflow 3.19<br/>artifacts/mlflow/mlflow.db")]
```

### Design Principles
- **Right tool for the task:** Traditional tabular/linear/GBDT models handle structured predictions (churn, ticket priority) with sub-millisecond inference and explainability; LLMs remain scoped to conversational reasoning.
- **No silent model promotion:** Retrained models always register with `status="candidate"`. Promoting a model to `production` requires explicit `platform:superadmin` approval via `/api/v1/intelligence/models/{model_id}/promote`.
- **Lean core dependencies:** Heavy ML packages live in [requirements-ml.txt](file:///D:/calling-agent/requirements-ml.txt) (CPU PyTorch, `scikit-learn` 1.10.0, `xgboost`, `lightgbm`, `shap`, `transformers`, `sentencepiece`, `mlflow-skinny` 3.19.0, `alembic`) so core app deployments stay slim.
- **Laptop-friendly runtime:** Verified on `7.65 GB RAM` / `12` CPU cores with CPU-only inference (`device=-1`, lazy Transformer loading, `SHOPEASE_DISABLE_TRANSFORMER=1` toggle for lightweight/offline execution).

---

## 2. Database Schema & Persistence

Migration `003_customer_intelligence_ml_tables` in [migrations.py](file:///D:/calling-agent/app/db/migrations.py) adds 7 additive ORM tables to [models.py](file:///D:/calling-agent/app/db/models.py):

| Table | Purpose | Tenant Isolated |
| :--- | :--- | :--- |
| `MLDatasetVersion` | SHA-256 dataset provenance, row counts, source classification | Global catalog |
| `MLModelRegistry` | Model version, MLflow run ID, `candidate`/`production`/`archived` status, approver audit fields | Global catalog |
| `ChurnPrediction` | Customer churn probability, risk bucket, SHAP reasons JSON, retention action, feature snapshot | Yes (`tenant_id`) |
| `SentimentPrediction` | PII-masked text preview, script bucket, sentiment, emotion, urgency, confidence | Yes (`tenant_id`) |
| `TicketPriorityPrediction` | Predicted priority (`low`/`medium`/`high`/`critical`), class probabilities, top features, escalation flag | Yes (`tenant_id`) |
| `MLDriftReport` | PSI & KS-test feature drift reports (`overall_drift_detected`, `drift_share`) | Global monitor |
| `RAGEvalRun` | Per-config retrieval + grounding metrics, per-case breakdown, failure slice | Global benchmark |

Additionally, [support_ai_api.py](file:///D:/calling-agent/app/routes/support_ai_api.py) and [ticket_service.py](file:///D:/calling-agent/app/services/ticket_service.py) were extended to support `critical` priority alongside existing `urgent` tickets, and [tickets/page.tsx](file:///D:/calling-agent/web/src/app/tickets/page.tsx) exposes `critical` in both priority dropdowns.

---

## 3. Datasets & Provenance (`app/ml/datasets/`)

Generated deterministically (`seed=42`) via [generate_datasets.py](file:///D:/calling-agent/app/ml/datasets/generate_datasets.py). Full cards live in [data_cards.md](file:///D:/calling-agent/app/ml/datasets/data_cards.md) and [manifest.json](file:///D:/calling-agent/artifacts/datasets/manifest.json).

| Dataset | Rows | Classification | Splits | SHA-256 |
| :--- | ---: | :--- | :--- | :--- |
| `churn_v1.csv` | `3,000` (`pos_rate=0.1867`) | `synthetic_experimental` | `1,800` / `600` / `600` | `0daf192fe3e722722fcabca318db4fa0736b2a5b7ee4eaf20cdce347140c7409` |
| `ticket_priority_v1.csv` | `2,400` (`low:677, med:806, high:594, crit:323`) | `synthetic_experimental` | `1,440` / `480` / `480` | `2579e6c4ec7b1ca4e571fd5b0c727005267902382269ec984749d71f477b74de` |
| `sentiment_eval_v1.csv` | `56` (`en-IN:30, hi-IN:26`) | `curated_eval_only` | `100%` holdout (never trained on) | `76c8cee3b652844d89c15cd96b66f3726a44255f1f513b7165e07aea91132312` |
| `rag_eval_v2.json` | `28` cases / `6` docs (`en-IN:16, hi-IN:12`) | `curated_eval_only` | `100%` eval | `c6a14f03884068faafe83f7a86ed78874576ef879fff60dfbd44a50aba320802` |

### Leakage & Realism Controls
- **Churn:** ~2% missingness injected in `days_since_last_purchase`, `avg_sentiment_score`, and `engagement_score` to exercise `SimpleImputer(strategy="median")`; Gaussian noise (`sigma=0.95`) prevents artificial `1.0` AUC; unique `customer_key` values across splits.
- **Ticket Priority:** 6% boundary label noise across adjacent severities.
- **Sentiment Eval:** Never trained on; covers anger, frustration, neutral questions, satisfaction, Hinglish, and Devanagari Hindi.

---

## 4. Model Training, Selection & Actual Measured Results

### 4.1 Customer Churn Prediction (`train_churn.py`)
- **Features (11):** `purchase_frequency`, `total_spend`, `days_since_last_purchase`, `order_cancellations`, `refund_count`, `complaint_count`, `delivery_delays`, `support_interactions`, `avg_sentiment_score`, `engagement_score`, `account_age_days`.
- **Imbalance & Tuning:** `class_weight="balanced"` / `scale_pos_weight` + `StratifiedKFold(5)` + `RandomizedSearchCV(scoring="roc_auc")`. Winner chosen strictly on **validation** ROC-AUC, then evaluated once on the untouched holdout test split.
- **Artifact / Run:** `v1_20261225_115013` · MLflow run `d2e81da477454194bd5eb94f333aabb6` · Registry ID `1` (`status="candidate"`).

| Model | CV ROC-AUC | Val ROC-AUC | Val PR-AUC | Val F1 | Val Precision | Val Recall | Val Brier |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`logistic_regression` (winner)** | `0.8422` | `0.8664` | `0.6857` | `0.5819` | `0.4628` | `0.7838` | `0.1509` |
| `random_forest` | `0.8318` | `0.8606` | `0.6499` | `0.5899` | `0.4910` | `0.7387` | `0.1414` |
| `xgboost` | `0.8354` | `0.8583` | `0.6338` | `0.5776` | `0.4819` | `0.7207` | `0.1322` |
| `lightgbm` | `0.8308` | `0.8500` | `0.6417` | `0.5694` | `0.4633` | `0.7387` | `0.1407` |

**Holdout Test Metrics (`logistic_regression`, `alpha=10.0`, threshold `0.5`):**
- ROC-AUC: **`0.8506`** · PR-AUC: **`0.6878`** · F1: **`0.5432`** · Precision: **`0.4293`** · Recall: **`0.7395`** · Brier: **`0.1611`**
- Confusion matrix (`[[TN, FP], [FN, TP]]`): `[[364, 117], [31, 88]]`

**Top Global SHAP Importance (`mean_abs_shap`):**
`days_since_last_purchase` (`0.707`), `purchase_frequency` (`0.4092`), `engagement_score` (`0.3159`), `delivery_delays` (`0.2764`), `avg_sentiment_score` (`0.1944`), `order_cancellations` (`0.1413`), `support_interactions` (`0.1383`), `total_spend` (`0.1345`), `complaint_count` (`0.1304`), `refund_count` (`0.0741`), `account_age_days` (`0.0112`).

---

### 4.2 Intelligent Ticket Priority Classification (`train_ticket_priority.py`)
- **Features:** Bilingual `TfidfVectorizer(ngram_range=(1,2), token_pattern=r"(?u)\b[\w\u0900-\u097f]{2,}\b")` on `message_text` + numeric (`sentiment_score`, `delivery_delay_days`, `previous_complaints`, `order_value`, `customer_order_count`) + categorical (`order_status`, `refund_status`, `language` via `OneHotEncoder`).
- **Artifact / Run:** `v1_20261225_115036` · MLflow run `b9da151f0f164862b0f4b678773c9b0d` · Registry ID `2` (`status="candidate"`).
- **Business Rule:** `critical` predictions set `escalate_recommended=True` and emit an in-app escalation `Notification` to assist human agents (never auto-executes irreversible decisions).

| Model | CV Macro-F1 (std) | Val Macro-F1 | Val Weighted-F1 | Val Critical Recall |
| :--- | ---: | ---: | ---: | ---: |
| **`logistic_regression` (winner)** | `0.9400` (`0.0146`) | `0.9292` | `0.9290` | `0.9545` |
| `random_forest` | `0.9400` (`0.0146`) | `0.9292` | `0.9290` | `0.9545` |
| `lightgbm` | `0.9297` (`0.0124`) | `0.9276` | `0.9269` | `0.9545` |

> **Diagnostic Note (Verified LR vs RF Tie):** An independent prediction check confirmed `480/480` exact agreement (`0` diffs) between `logistic_regression` and `random_forest` on the synthetic validation set (`0.9516` Macro-F1 for both on test). This occurs because the synthetic structured features cleanly separate the 4 priority tiers right up to the injected 6% boundary noise ceiling. In addition, `top_features` surfaces template order-ID tokens (`text: 1890`, `text: ord 1890`), reinforcing why real ticket data must replace synthetic templates before production routing.

**Holdout Test Metrics (`logistic_regression`, Macro-F1 `0.9516`, Weighted-F1 `0.9458`, Critical Recall `0.9859`):**

| Class | Precision | Recall | F1 | Support |
| :--- | ---: | ---: | ---: | ---: |
| `low` | `0.9280` | `0.9667` | `0.9469` | `120` |
| `medium` | `0.9308` | `0.9193` | `0.9250` | `161` |
| `high` | `0.9600` | `0.9375` | `0.9486` | `128` |
| `critical` | `0.9859` | `0.9859` | `0.9859` | `71` |

Holdout Confusion Matrix (`rows=True, cols=Pred`, order `[low, medium, high, critical]`):
`[[116, 4, 0, 0], [9, 148, 4, 0], [0, 7, 120, 1], [0, 0, 1, 70]]`

---

### 4.3 Multilingual Sentiment, Emotion & Urgency (`sentiment_service.py`, `evaluate_sentiment.py`)
Evaluated strictly on the untouched 56-sample `sentiment_eval_v1.csv` benchmark with PII masking (`phone`/`email` redacted before logging).

| Engine / Model | Accuracy | Sentiment Macro-F1 | Emotion Macro-F1 | Urgency Macro-F1 | EN (`n=36`) Acc | Hinglish (`n=9`) Acc | Hindi (`n=11`) Acc |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Transformer (`lxyuan/distilbert-base-multilingual-cased-sentiments-student`)** | **`0.5000`** | `0.4167` | `0.4435` | `0.6352` | `0.5278` | `0.4444` | `0.4545` |
| **Lexical Fallback (`bilingual-lexical-fallback-v1`)** | **`0.9107`** | `0.9124` | `0.9196` | `0.6920` | `0.8611` | `1.0000` | `1.0000` |

- **Transformer Confusion Matrix (`[negative, neutral, positive]`):** `[[10, 5, 4], [11, 0, 8], [0, 0, 18]]` (MLflow run `f9b72b8004524b6ca063d92fed449fba`).
- **Lexical Fallback Confusion Matrix:** `[[17, 2, 0], [0, 19, 0], [0, 3, 15]]`.
- **Root-Cause Diagnostic (Why DistilBERT Underperformed):** Raw logit inspection showed classic **product-review domain shift**:
  - `"Worst shopping experience ever, I want to escalate to a manager."` → `positive: 0.6150`, `negative: 0.1955`, `neutral: 0.1895`
  - `"I have been waiting for my order for 5 days. Nobody is helping me."` → `neutral: 0.4779`, `negative: 0.3651`, `positive: 0.1569`
  - `"Please tell me the current status of order ORD-1001."` → `positive: 0.3907`, `neutral: 0.3123`, `negative: 0.2970`
  The student model was distilled from star-rated product reviews, so it predicted `0` true neutrals out of `19` support-inquiry messages. `/intelligence` surfaces an explicit amber **domain-shift caveat** whenever the Transformer accuracy is below `0.70`.
- **Script-bucket note:** `detect_language_bucket()` classified 6 romanized Hinglish sentences without explicit Hinglish markers into `en` (hence `en n=36`, `hinglish n=9` vs `30/26` metadata counts).
- **Honest interpretation:** The lexical fallback is deterministic and scores high on the curated benchmark cues, **not** generalized NLU; sarcasm and unseen phrasing will drop accuracy.

---

## 5. Advanced RAG Evaluation (`app/ml/evaluation/rag_evaluator.py`)

Measured on `rag_eval_v2.json` (`28` bilingual cases across `6` policy docs, `K=3`, isolated temp SQLite DB).

> **Metric Ceiling Note:** Because each query has `1` gold relevant document and `K=3`, the theoretical maximum `Precision@3` is **`1/3 = 0.3333`**. Scores of `0.3095–0.3214` correspond to `92.86%–96.43%` Recall@3.

| Config | P@3 | R@3 | MRR | NDCG@3 | Context Precision | Context Recall | Faithfulness | Answer Relevancy | Hallucination Risk Rate |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `bm25_only` | `0.3214` | `0.9643` | `0.8869` | `0.9069` | `0.8869` | `0.9736` | `0.9736` | `0.3437` | `0.0357` |
| `vector_only` | `0.3095` | `0.9286` | `0.8095` | `0.8401` | `0.8095` | `0.9494` | `0.9494` | `0.3874` | `0.0714` |
| `hybrid_rrf` | `0.3095` | `0.9286` | `0.8750` | `0.8890` | `0.8750` | `0.9494` | `0.9494` | `0.3621` | `0.0714` |
| **`hybrid_rrf_rerank`** | `0.3095` | `0.9286` | **`0.8929`** | `0.9022` | **`0.8929`** | `0.9494` | `0.9494` | `0.3548` | `0.0714` |

**Key Observation:** `hybrid_rrf_rerank` achieved the highest **MRR (`0.8929`)** and **Context Precision (`0.8929`)**, meaning it placed the right doc at rank #1 most often, while `bm25_only` led Recall@3 (`0.9643`) and Faithfulness (`0.9736`) on this small lexical-rich corpus. Evaluation uses **offline deterministic RAGAS-style proxies** (no paid LLM-judge calls required).

---

## 6. MLOps Workflow (`app/ml/monitoring/`)

- **Experiment Tracking:** `mlflow-skinny` 3.19.0 backed by SQLite (`sqlite:///artifacts/mlflow/mlflow.db`, enabled via `alembic`) with 4 experiments: `shopease_churn_prediction`, `shopease_ticket_priority`, `shopease_sentiment_eval`, `shopease_rag_evaluation` (fallback file store guarded with `MLFLOW_ALLOW_FILE_STORE=true`).
- **Approval-Gated Registry:** `register_candidate_model()` always creates `status="candidate"`. Calling `promote_model_with_approval()` (requires `platform:superadmin`) marks the approved model `production`, archives the prior `production` model for that task, and writes an `audit_logs` record (`ml_model.promoted`).
- **Data Drift Monitoring (`drift_monitor.py`):** Computes **PSI** (Population Stability Index) and two-sample **KS-test** (`scipy`) per feature against the training reference distribution. Baseline run logged `overall_drift_detected=false`, `drift_share=0.0`. Platform Admins can run live checks or simulated shift tests from `/intelligence` → **MLOps & Drift**.

---

## 7. API Endpoints (`app/routes/intelligence_api.py`)

Mounted under both `/api/intelligence/*` and `/api/v1/intelligence/*`.

| Method | Path | Permission / Guard | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/overview` | `get_read_tenant_context` | Unified KPI overview, distributions, drift & RAG snapshots |
| `GET` | `/churn/customers` | `get_read_tenant_context` | Tenant customers + latest churn scores & probability bins |
| `POST` | `/churn/predict/{customer_id}` | `analytics:read` | Live feature extraction + SHAP churn score for 1 customer |
| `POST` | `/churn/score-all` | `analytics:read` | Batch churn scoring inside authenticated tenant |
| `POST` | `/sentiment/analyze` | `get_current_tenant_context` | Analyze EN/Hinglish/HI message & persist masked preview |
| `GET` | `/sentiment/history` | `get_read_tenant_context` | Tenant sentiment/emotion/urgency breakdown & history |
| `POST` | `/tickets/predict-priority` | `get_current_tenant_context` | 4-class priority prediction + auto sentiment + escalation flag |
| `GET` | `/tickets/predictions` | `get_read_tenant_context` | Tenant ticket priority distribution & logs |
| `GET` | `/models/performance` | `get_read_tenant_context` | Latest CV/holdout reports + confusion matrices + sentiment eval |
| `GET` | `/models/registry` | `get_read_tenant_context` | Model registry rows & SHA-256 dataset versions |
| `POST` | `/models/{model_id}/promote` | `platform:superadmin` | Explicit admin approval gate to promote candidate → production |
| `POST` | `/models/{model_id}/archive` | `platform:superadmin` | Archive model without promoting replacement |
| `POST` | `/retrain/{task_name}` | `platform:superadmin` | Train fresh `candidate` (`churn` or `ticket_priority`) |
| `GET` | `/drift/reports` | `get_read_tenant_context` | Historical PSI/KS drift reports |
| `POST` | `/drift/check` | `platform:superadmin` | Run live or simulated-shift drift check |
| `GET` | `/rag/evaluations` | `get_read_tenant_context` | Historical multi-config RAG evaluation runs |
| `POST` | `/rag/evaluate` | `kb:write` | Run 4-config 28-case RAG evaluation suite |
| `GET` | `/customers/{customer_id}/insights` | `get_read_tenant_context` | Unified customer orders, delays, churn & tickets |

---

## 8. Running & Reproducing Locally

```powershell
# 1. Install optional ML stack into existing venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt

# 2. Generate datasets, train candidate models, run RAG eval & baseline drift check
.\.venv\Scripts\python.exe -m app.ml.bootstrap

# Optional: include pretrained DistilBERT Transformer sentiment evaluation (~500 MB download once)
.\.venv\Scripts\python.exe -m app.ml.bootstrap --transformer

# 3. Start backend (set SHOPEASE_DISABLE_TRANSFORMER=1 for low-RAM fast fallback mode)
$env:SHOPEASE_DISABLE_TRANSFORMER='1'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 4. Build & start Next.js frontend
cd web
npm run build
npm run start -- -p 3000
```

> **Note:** Training scripts (`train_churn.py`, `train_ticket_priority.py`), `evaluate_sentiment.py`, and `rag_evaluator.py` expose `artifact_dir`, `update_latest`, `write_artifact`, and `log_mlflow` flags so automated tests never clobber `artifacts/models/*_latest*`.

---

## 9. Verification Summary (2026-12-25)

- **Pytest (`SHOPEASE_DISABLE_TRANSFORMER=1 .\.venv\Scripts\python.exe -m pytest -v --tb=short`):** **`57 passed, 1 warning in 121.37s`** (`exit 0`, including all 12 new ML/MLOps/RAG/API tests and all 45 existing ShopEase voice/RAG/SaaS/security tests; warning is third-party `LangChainPendingDeprecationWarning` inside `langgraph`).
- **Existing AI/RAG Harness (`evals/run_ai_eval.py`):** Passed (`exit 0`, `1.0` across all 6 metrics on 15 intent + 8 RAG cases).
- **Next.js Production Build (`web/`, `npm run build`):** Passed (`exit 0`, all `28` routes incl. `/intelligence` at `8.96 kB`).
- **Live Browser Verification (`http://localhost:3000/intelligence` as merchant `qa_playback_2026`):**
  - All 8 tabs rendered cleanly in light & dark mode; `0` console errors; `0` HTTP 4xx/5xx responses.
  - Confirmed `Experimental Models Notice`, Sentiment domain-shift caveat banner, and RAG `P@3` theoretical-max `0.3333` note.
  - Confirmed live actions succeeded (`Score All Customers` → `Scored 0 customers` for empty demo store; `Analyze Message` → `negative / frustration / high (82%)`; `Predict Priority` → `CRITICAL (92%)` with `Escalate to Human Now`).
  - Confirmed RBAC: all 5 admin-only MLOps controls (`Approve & Promote`, `Archive`, `Train Churn Candidate`, `Train Priority Candidate`, `Run Live Drift Check`) were hidden for the merchant role.

---

## 10. Known Limitations & Future Improvements

1. **Synthetic training data:** Replace `churn_v1.csv` and `ticket_priority_v1.csv` with anonymized real merchant histories (minimum 6–12 months) before promoting any model to `production`.
2. **DistilBERT domain shift on support queries:** Fine-tune a multilingual encoder (`xlm-roberta-base` or `microsoft/mdeberta-v3-base`) on real Indian e-commerce support tickets (EN/Hinglish/HI), or benchmark `cardiffnlp/twitter-xlm-roberta-base-sentiment`, to fix neutral-class recall.
3. **Offline RAGAS proxy vs LLM-as-a-judge:** Current Faithfulness/Relevancy use deterministic lexical overlap proxies; add optional LLM-as-a-judge evaluation on a larger (>150 query) real policy corpus.
4. **Template order IDs in Ticket Priority features:** Synthetic IDs (`ord 1890`) leaked into TF-IDF top features; scrub order IDs via regex normalization (`<ORDER_ID>`) in `ticket_features.py` when training on real tickets.
5. **Remote deployment sync:** All Phase 1–8 changes remain local in `D:\calling-agent` (`artifacts/` is `.gitignore`d) and have not been committed/pushed to GitHub/Vercel yet.
6. **Hardware scope:** MLflow tracking uses local SQLite (`artifacts/mlflow/mlflow.db`) and CPU inference suited to `7.65 GB RAM`; production deployments should point `MLFLOW_TRACKING_URI` at a managed PostgreSQL/object-storage server and run model training in isolated CI/worker containers.
