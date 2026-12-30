"""Canonical churn feature definitions and live tenant-scoped SQLAlchemy extractor."""

from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    CallRecord,
    CallSummary,
    Customer,
    Order,
    RefundTransaction,
    Shipment,
    SupportTicket,
)

CHURN_FEATURES: list[str] = [
    "purchase_frequency",
    "total_spend",
    "days_since_last_purchase",
    "order_cancellations",
    "refund_count",
    "complaint_count",
    "delivery_delays",
    "support_interactions",
    "avg_sentiment_score",
    "engagement_score",
    "account_age_days",
]

FEATURE_LABELS: dict[str, str] = {
    "purchase_frequency": "Purchase frequency",
    "total_spend": "Total spending",
    "days_since_last_purchase": "Days since last purchase",
    "order_cancellations": "Order cancellations",
    "refund_count": "Refund requests",
    "complaint_count": "Support complaints",
    "delivery_delays": "Delivery delays",
    "support_interactions": "Support interactions",
    "avg_sentiment_score": "Recent call sentiment",
    "engagement_score": "Store engagement score",
    "account_age_days": "Account tenure (days)",
}

_SENTIMENT_NUMERIC = {"positive": 0.75, "neutral": 0.0, "negative": -0.75}


def _to_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def extract_customer_churn_features(
    db: AsyncSession,
    tenant_id: str,
    customer_id: int,
) -> tuple[dict[str, float | None], dict[str, object]]:
    """
    Compute live tenant-isolated churn features from ShopEase ORM tables using the
    exact same feature schema as offline training.

    Returns (feature_dict, data_sufficiency_meta).
    """
    customer = await db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.tenant_id == tenant_id)
    )
    if customer is None:
        raise ValueError(f"Customer {customer_id} not found in tenant {tenant_id}.")

    now = datetime.now(timezone.utc)
    created_utc = _to_utc(customer.created_at) or now
    account_age_days = max(1.0, float((now - created_utc).days))

    orders = list(
        (
            await db.execute(
                select(Order)
                .where(Order.tenant_id == tenant_id, Order.customer_id == customer.id)
                .order_by(Order.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    purchase_frequency = float(len(orders))
    total_spend = round(sum(float(o.total_amount or 0.0) for o in orders if o.status != "cancelled"), 2)
    order_cancellations = float(sum(1 for o in orders if o.status in {"cancelled", "canceled"}))

    last_order_dt = _to_utc(orders[0].created_at) if orders else None
    days_since_last_purchase: float | None = (
        max(0.0, float((now - last_order_dt).days)) if last_order_dt else None
    )

    order_ids = [o.id for o in orders]
    delivery_delays = 0.0
    if order_ids:
        delayed_cnt = await db.scalar(
            select(func.count(Shipment.id)).where(
                Shipment.tenant_id == tenant_id,
                Shipment.order_id.in_(order_ids),
                Shipment.is_delayed.is_(True),
            )
        )
        delivery_delays = float(delayed_cnt or 0)

    refund_count = float(
        (
            await db.scalar(
                select(func.count(RefundTransaction.id)).where(
                    RefundTransaction.tenant_id == tenant_id,
                    RefundTransaction.customer_id == customer.id,
                )
            )
        )
        or 0
    )

    complaint_count = float(
        (
            await db.scalar(
                select(func.count(SupportTicket.id)).where(
                    SupportTicket.tenant_id == tenant_id,
                    SupportTicket.customer_id == customer.id,
                )
            )
        )
        or 0
    )

    calls = list(
        (
            await db.execute(
                select(CallRecord).where(
                    CallRecord.tenant_id == tenant_id,
                    CallRecord.customer_id == customer.id,
                )
            )
        )
        .scalars()
        .all()
    )
    call_ids = [c.id for c in calls]
    support_interactions = float(len(calls) + int(complaint_count))

    avg_sentiment_score: float | None = None
    if call_ids:
        sent_rows = (
            await db.execute(
                select(CallSummary.sentiment).where(
                    CallSummary.tenant_id == tenant_id,
                    CallSummary.call_id.in_(call_ids),
                )
            )
        ).scalars().all()
        mapped = [_SENTIMENT_NUMERIC.get(str(s).lower(), 0.0) for s in sent_rows if s]
        if mapped:
            avg_sentiment_score = round(sum(mapped) / len(mapped), 3)

    # Derived proxy engagement score (0..100) matching training range without leaking target
    recency_penalty = (days_since_last_purchase or 60.0) * 0.28
    engagement_score = round(
        max(0.0, min(100.0, 58.0 + 4.5 * min(purchase_frequency, 8.0) - recency_penalty)),
        1,
    )

    features: dict[str, float | None] = {
        "purchase_frequency": purchase_frequency,
        "total_spend": total_spend,
        "days_since_last_purchase": days_since_last_purchase,
        "order_cancellations": order_cancellations,
        "refund_count": refund_count,
        "complaint_count": complaint_count,
        "delivery_delays": delivery_delays,
        "support_interactions": support_interactions,
        "avg_sentiment_score": avg_sentiment_score,
        "engagement_score": engagement_score,
        "account_age_days": account_age_days,
    }
    sufficiency = {
        "orders_observed": len(orders),
        "calls_observed": len(calls),
        "tickets_observed": int(complaint_count),
        "sparse_history": len(orders) < 2 and len(calls) < 1,
    }
    return features, sufficiency
