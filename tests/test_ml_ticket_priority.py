"""Phase 4 tests: 4-class Ticket Priority classification, confusion matrix & Critical escalation."""

import pytest
from sqlalchemy import select

from app.db.models import DEFAULT_TENANT_ID, Notification
from app.ml.inference.priority_service import predict_and_log_ticket_priority, predict_priority
from app.ml.training.train_ticket_priority import train_and_compare_priority_models


def test_ticket_priority_training_and_predictions(tmp_path):
    report = train_and_compare_priority_models(
        version_tag="test_v1",
        artifact_dir=tmp_path,
        update_latest=False,
        log_mlflow=False,
    )
    assert set(report["comparison"].keys()) == {"logistic_regression", "random_forest", "lightgbm"}
    metrics = report["holdout_test_metrics"]
    assert metrics["macro_f1"] >= 0.75
    assert len(metrics["confusion_matrix"]) == 4

    crit = predict_priority(
        message_text="Money deducted twice for order ORD-1002 and unauthorized payment charged, escalate immediately!",
        sentiment_score=-0.9,
        order_status="delayed",
        refund_status="stuck",
        delivery_delay_days=6,
        previous_complaints=3,
        order_value=9500.0,
    )
    assert crit["predicted_priority"] in {"high", "critical"}
    assert set(crit["probabilities"].keys()) == {"low", "medium", "high", "critical"}

    low = predict_priority(
        message_text="Thank you, just checking the warranty duration and invoice copy.",
        sentiment_score=0.7,
        order_status="delivered",
        refund_status="none",
        delivery_delay_days=0,
        previous_complaints=0,
        order_value=999.0,
    )
    assert low["predicted_priority"] in {"low", "medium"}


@pytest.mark.asyncio
async def test_critical_ticket_priority_emits_notification(client):
    from app.db.database import get_session_factory

    factory = get_session_factory()
    async with factory() as db:
        res = await predict_and_log_ticket_priority(
            db,
            tenant_id=DEFAULT_TENANT_ID,
            ticket_id=None,
            message_text="Fraud alert: money deducted twice and legal complaint soon!",
            sentiment_score=-0.95,
            order_status="delayed",
            refund_status="stuck",
            delivery_delay_days=7,
            previous_complaints=4,
            order_value=14000.0,
        )
        assert res["prediction_id"] > 0
        if res["escalate_recommended"]:
            notifs = (
                await db.execute(select(Notification).where(Notification.tenant_id == DEFAULT_TENANT_ID))
            ).scalars().all()
            assert any("Critical Ticket Escalation" in n.title for n in notifs)
