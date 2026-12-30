# ShopEase ML Dataset Cards & Provenance

> **Integrity Disclosure:** As audited in Phase 0, `shopease.db` contains only 3 customers, 3 orders, 2 support tickets, and 2 policy documents. All training datasets below are **reproducible synthetic experimental datasets** (seeded via `app/ml/datasets/generate_datasets.py`). Models trained on them are **always labeled `experimental / synthetic_experimental`** until validated on sufficient real merchant history.

| Dataset | Rows | Type | Split | Purpose |
| :--- | ---: | :--- | :--- | :--- |
| `churn_v1.csv` | 3,000 | `synthetic_experimental` | 60% train / 20% val / 20% test | Customer churn binary classification + SHAP + drift baseline |
| `ticket_priority_v1.csv` | 2,400 | `synthetic_experimental` | 60% train / 20% val / 20% test | 4-class bilingual ticket priority classification (`low`, `medium`, `high`, `critical`) |
| `sentiment_eval_v1.csv` | 56 | `curated_eval_only` | 100% holdout test | Pretrained Transformer evaluation across EN / Hinglish / Devanagari HI |
| `rag_eval_v2.json` | 28 cases / 6 docs | `curated_eval_only` | 100% eval | Multi-config retrieval + grounding evaluation |

## Leakage Controls & Limitations
- **Churn:** Features mimic behavioral history strictly *before* the prediction cutoff; ~2% missingness injected in `days_since_last_purchase`, `avg_sentiment_score`, and `engagement_score` to test imputation pipelines; Gaussian noise (`sigma=0.95`) prevents unrealistic 1.0 AUC.
- **Ticket Priority:** Contains 6% boundary label noise across adjacent severities so classifiers generalize rather than memorize templates.
- **Sentiment Eval:** Never trained on; covers sarcasm/anger/frustration/neutral/satisfaction across English, Hinglish, and Devanagari Hindi. Small benchmark (56 rows) — scores are directional benchmarks, not production SLAs.
- **RAG Eval:** 28 bilingual queries across 6 policy documents. Useful for comparing retrieval configurations relative to one another; **do not** cite as production accuracy guarantees.
