"""Phase 2 tests: Customer churn dataset integrity, training, SHAP explanations, and persistence."""

import json
import pandas as pd
import pytest

from app.db.models import Customer, DEFAULT_TENANT_ID
from app.ml.config import DATASETS_DIR
from app.ml.features.churn_features import CHURN_FEATURES
from app.ml.inference.churn_service import predict_and_log_customer_churn, score_feature_row
from app.ml.training.train_churn import train_and_compare_churn_models
from sqlalchemy import select


def test_churn_dataset_integrity_and_missingness():
    csv_path = DATASETS_DIR / "churn_v1.csv"
    assert csv_path.exists()
    df = pd.read_csv(csv_path)
    assert len(df) == 3000
    assert set(CHURN_FEATURES).issubset(df.columns)
    assert set(df["split"].unique()) == {"train", "val", "test"}
    assert df["customer_key"].nunique() == 3000  # zero duplicate/leak rows
    # Ensure mild missingness exists to verify median imputation
    assert int(df["days_since_last_purchase"].isna().sum()) > 0
    pos_rate = float(df["churned"].mean())
    assert 0.10 <= pos_rate <= 0.45


def test_churn_training_comparison_and_shap_inference(tmp_path):
    report = train_and_compare_churn_models(
        version_tag="test_v1",
        artifact_dir=tmp_path,
        update_latest=False,
        log_mlflow=False,
    )
    assert report["dataset_source"] == "synthetic_experimental"
    assert report["is_experimental"] is True
    assert set(report["comparison"].keys()) == {
        "logistic_regression",
        "random_forest",
        "xgboost",
        "lightgbm",
    }
    test_auc = float(report["holdout_test_metrics"]["roc_auc"])
    assert 0.65 <= test_auc < 0.99  # realistic noisy signal, no leakage
    assert len(report["global_shap_importance"]) == len(CHURN_FEATURES)

    # High-risk vs low-risk behavioral separation + missing value handling
    high_risk = score_feature_row(
        {
            "purchase_frequency": 1,
            "total_spend": 899.0,
            "days_since_last_purchase": 140,
            "order_cancellations": 3,
            "refund_count": 2,
            "complaint_count": 4,
            "delivery_delays": 3,
            "support_interactions": 6,
            "avg_sentiment_score": -0.8,
            "engagement_score": 12.0,
            "account_age_days": 220,
        }
    )
    low_risk = score_feature_row(
        {
            "purchase_frequency": 9,
            "total_spend": 24000.0,
            "days_since_last_purchase": None,  # tests imputation
            "order_cancellations": 0,
            "refund_count": 0,
            "complaint_count": 0,
            "delivery_delays": 0,
            "support_interactions": 1,
            "avg_sentiment_score": 0.8,
            "engagement_score": 88.0,
            "account_age_days": 380,
        }
    )
    assert 0.0 <= high_risk["churn_probability"] <= 1.0
    assert high_risk["churn_probability"] > low_risk["churn_probability"]
    assert high_risk["risk_category"] in {"medium", "high"}
    assert len(high_risk["reasons"]) >= 1
    assert high_risk["recommended_action"]


@pytest.mark.asyncio
async def test_churn_db_persistence_and_tenant_isolation(client):
    from app.db.database import get_session_factory

    factory = get_session_factory()
    async with factory() as db:
        cust = await db.scalar(select(Customer).where(Customer.tenant_id == DEFAULT_TENANT_ID))
        assert cust is not None
        res = await predict_and_log_customer_churn(db, DEFAULT_TENANT_ID, cust.id)
        assert res["prediction_id"] > 0
        assert res["dataset_source"] == "synthetic_experimental"
        with pytest.raises(ValueError):
            await predict_and_log_customer_churn(db, "tenant-other-nonexistent", cust.id)
