"""Phase 5 SaaS AI Analytics, Automated Follow-Up Campaigns, Notifications & Billing APIs."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db, get_read_db
from app.db.models import (
    AuditLog,
    CallRecord,
    CallSummary,
    Notification,
    ProductReview,
    Shipment,
    Subscription,
    SupportTicket,
    UsageRecord,
)
from app.services.auth_service import TenantContext, get_current_tenant_context
from app.workers.tasks import trigger_compliant_followup

router = APIRouter(tags=["Analytics, Automation & Billing"])


class FollowupCampaignRequest(BaseModel):
    """Payload to schedule or trigger a policy-compliant outbound follow-up."""

    customer_id: int = Field(..., ge=1)
    campaign_type: str = Field(
        ...,
        pattern=r"^(order_update|delivery_delay|refund_followup|csat_survey|scheduled_callback)$",
    )
    order_number: str = Field(default="", max_length=40)
    scheduled_for: str = Field(default="", max_length=64)
    custom_note: str = Field(default="", max_length=300)
    respect_calling_hours: bool = Field(default=True)
    idempotency_key: str = Field(default="", max_length=120)


@router.get("/analytics/ai-insights")
async def get_ai_analytics_insights(
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Compute real-time tenant AI vs human performance, sentiment, queries, and complaints."""
    calls = list(
        (
            await db.execute(select(CallRecord).where(CallRecord.tenant_id == ctx.tenant_id))
        ).scalars().all()
    )
    summaries = list(
        (
            await db.execute(select(CallSummary).where(CallSummary.tenant_id == ctx.tenant_id))
        ).scalars().all()
    )
    tickets = list(
        (
            await db.execute(select(SupportTicket).where(SupportTicket.tenant_id == ctx.tenant_id))
        ).scalars().all()
    )
    reviews = list(
        (
            await db.execute(
                select(ProductReview).where(
                    ProductReview.tenant_id == ctx.tenant_id,
                    ProductReview.reported_issue != "",
                )
            )
        ).scalars().all()
    )
    delayed_shipments = await db.scalar(
        select(func.count(Shipment.id)).where(
            Shipment.tenant_id == ctx.tenant_id, Shipment.is_delayed.is_(True)
        )
    ) or 0

    ai_resolved = sum(1 for c in calls if c.resolved_by_ai and not c.handoff_required)
    human_escalated = sum(1 for c in calls if c.handoff_required)
    failed_ai = sum(1 for c in calls if c.status in {"failed", "no-answer", "busy"})

    sentiment_counts: dict[str, int] = {"positive": 0, "neutral": 0, "negative": 0}
    intent_counts: dict[str, int] = {}
    csat_values: list[int] = []
    for s in summaries:
        sentiment_counts[s.sentiment] = sentiment_counts.get(s.sentiment, 0) + 1
        intent_counts[s.primary_intent] = intent_counts.get(s.primary_intent, 0) + 1
        if s.csat_score is not None:
            csat_values.append(s.csat_score)

    ticket_cat_counts: dict[str, int] = {}
    for t in tickets:
        ticket_cat_counts[t.category] = ticket_cat_counts.get(t.category, 0) + 1
        intent_counts[t.category] = intent_counts.get(t.category, 0) + 1

    # Derive sentiment distribution from calls even before structured CallSummary rows populate
    if not summaries and calls:
        sentiment_counts["positive"] = ai_resolved
        sentiment_counts["neutral"] = max(0, len(calls) - ai_resolved - human_escalated)
        sentiment_counts["negative"] = human_escalated

    complaints: list[dict[str, object]] = []
    issue_freq: dict[str, int] = {}
    for r in reviews:
        issue_freq[r.reported_issue] = issue_freq.get(r.reported_issue, 0) + 1
    for t in tickets:
        key = f"[{t.category}] {t.subject}"
        issue_freq[key] = issue_freq.get(key, 0) + 1
    for label, count in sorted(issue_freq.items(), key=lambda x: x[1], reverse=True)[:8]:
        complaints.append({"complaint": label, "count": count})

    avg_dur = round(sum(c.duration_seconds for c in calls) / len(calls), 1) if calls else 0.0
    delivery_complaints = ticket_cat_counts.get("delivery_delay", 0) + int(delayed_shipments)

    return {
        "ai_vs_human": [
            {"name": "AI Resolved", "value": ai_resolved},
            {"name": "Human Escalated", "value": human_escalated},
            {"name": "Missed / Failed", "value": failed_ai},
        ],
        "sentiment_breakdown": [{"name": k, "value": v} for k, v in sentiment_counts.items()],
        "common_queries": [
            {"query": k, "count": v}
            for k, v in sorted(intent_counts.items(), key=lambda x: x[1], reverse=True)
        ],
        "common_complaints": complaints,
        "delivery_complaints_count": delivery_complaints,
        "avg_resolution_seconds": avg_dur,
        "csat_average": round(sum(csat_values) / len(csat_values), 2) if csat_values else None,
        "failed_ai_count": failed_ai,
    }


@router.post("/campaigns/followup")
async def launch_followup_campaign(
    payload: FollowupCampaignRequest,
    x_idempotency_key: str = Header(default=""),
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Dispatch compliant outbound update, delay notification, refund follow-up, CSAT, or callback."""
    idem = payload.idempotency_key.strip() or x_idempotency_key.strip()
    ok, msg, details = await trigger_compliant_followup(
        db,
        tenant_id=ctx.tenant_id,
        customer_id=payload.customer_id,
        campaign_type=payload.campaign_type,
        order_number=payload.order_number,
        scheduled_for=payload.scheduled_for,
        custom_note=payload.custom_note,
        respect_calling_hours=payload.respect_calling_hours,
        idempotency_key=idem,
        actor_name=ctx.user.username,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"message": msg, **details}


@router.get("/notifications")
async def list_notifications(
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    """List tenant notifications (escalation alerts, delay alerts, follow-up jobs)."""
    res = await db.execute(
        select(Notification)
        .where(Notification.tenant_id == ctx.tenant_id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(40)
    )
    return [
        {
            "id": n.id,
            "channel": n.channel,
            "title": n.title,
            "message": n.message,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat() if n.created_at else None,
        }
        for n in res.scalars().all()
    ]


@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: int,
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Mark a tenant notification as read."""
    notif = await db.scalar(
        select(Notification).where(
            Notification.id == notification_id, Notification.tenant_id == ctx.tenant_id
        )
    )
    if notif is None:
        raise HTTPException(status_code=404, detail="Notification not found.")
    notif.is_read = True
    await db.commit()
    return {"message": "Notification marked read."}


@router.get("/billing")
async def get_billing_and_usage(
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Return tenant SaaS plan and metered usage totals for the current YYYY-MM period."""
    sub = await db.scalar(
        select(Subscription).where(Subscription.tenant_id == ctx.tenant_id)
    )
    period_ym = datetime.now(timezone.utc).strftime("%Y-%m")
    usage_rows = (
        await db.execute(
            select(UsageRecord.metric_name, func.sum(UsageRecord.quantity))
            .where(UsageRecord.tenant_id == ctx.tenant_id, UsageRecord.period_ym == period_ym)
            .group_by(UsageRecord.metric_name)
        )
    ).all()
    usage_map = {str(metric): float(qty or 0.0) for metric, qty in usage_rows}
    return {
        "period_ym": period_ym,
        "plan_name": sub.plan_name if sub else "starter",
        "status": sub.status if sub else "active",
        "monthly_call_limit": sub.monthly_call_limit if sub else 500,
        "monthly_ticket_limit": sub.monthly_ticket_limit if sub else 1000,
        "usage": {
            "calls_count": usage_map.get("calls_count", 0.0),
            "tickets_created": usage_map.get("tickets_created", 0.0),
            "automated_followups": usage_map.get("automated_followups", 0.0),
        },
    }


@router.get("/audit-logs")
async def list_audit_logs(
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> list[dict[str, object]]:
    """List recent security & business action audit logs strictly scoped to the tenant."""
    res = await db.execute(
        select(AuditLog)
        .where(AuditLog.tenant_id == ctx.tenant_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(50)
    )
    return [
        {
            "id": a.id,
            "actor_name": a.actor_name,
            "action": a.action,
            "resource_type": a.resource_type,
            "resource_id": a.resource_id,
            "details_json": a.details_json,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in res.scalars().all()
    ]
