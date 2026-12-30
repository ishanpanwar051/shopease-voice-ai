"""Phase 5 SaaS AI Analytics, Automated Follow-Up Campaigns, Notifications & Billing APIs."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db, get_read_db
from app.db.models import (
    AuditLog,
    CallRecord,
    CallSummary,
    CallTranscript,
    Notification,
    ProductReview,
    Shipment,
    Subscription,
    SupportTicket,
    UsageRecord,
)
from app.services.auth_service import (
    TenantContext,
    get_current_tenant_context,
    get_read_tenant_context,
    require_permissions,
)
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
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Compute real-time tenant AI vs human performance, sentiment, queries, and complaints via SQL aggregation."""
    call_agg = (
        await db.execute(
            select(
                func.count(CallRecord.id),
                func.coalesce(
                    func.sum(
                        case(
                            ((CallRecord.resolved_by_ai.is_(True)) & (CallRecord.handoff_required.is_(False)), 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(func.sum(case((CallRecord.handoff_required.is_(True), 1), else_=0)), 0),
                func.coalesce(
                    func.sum(case((CallRecord.status.in_(["failed", "no-answer", "busy"]), 1), else_=0)),
                    0,
                ),
                func.coalesce(func.avg(CallRecord.duration_seconds), 0.0),
            ).where(CallRecord.tenant_id == ctx.tenant_id)
        )
    ).one()
    total_calls = int(call_agg[0] or 0)
    ai_resolved = int(call_agg[1] or 0)
    human_escalated = int(call_agg[2] or 0)
    failed_ai = int(call_agg[3] or 0)
    avg_dur = round(float(call_agg[4] or 0.0), 1) if total_calls else 0.0
    cost_agg = (
        await db.execute(
            select(
                func.coalesce(func.avg(func.nullif(CallRecord.avg_latency_ms, 0.0)), 0.0),
                func.coalesce(func.sum(CallRecord.estimated_cost_usd), 0.0),
            ).where(CallRecord.tenant_id == ctx.tenant_id)
        )
    ).one()
    avg_ai_latency_ms = round(float(cost_agg[0] or 0.0), 1)
    total_estimated_cost_usd = round(float(cost_agg[1] or 0.0), 4)
    avg_conf = await db.scalar(
        select(func.avg(CallTranscript.confidence)).where(CallTranscript.tenant_id == ctx.tenant_id)
    )
    period_ym = datetime.now(timezone.utc).strftime("%Y-%m")
    meter_rows = (
        await db.execute(
            select(UsageRecord.metric_name, func.sum(UsageRecord.quantity))
            .where(
                UsageRecord.tenant_id == ctx.tenant_id,
                UsageRecord.period_ym == period_ym,
                UsageRecord.metric_name.in_(["llm_tokens", "tts_characters"]),
            )
            .group_by(UsageRecord.metric_name)
        )
    ).all()
    meter_map = {str(m): float(q or 0.0) for m, q in meter_rows}

    summary_sentiments = (
        await db.execute(
            select(CallSummary.sentiment, func.count(CallSummary.id))
            .where(CallSummary.tenant_id == ctx.tenant_id)
            .group_by(CallSummary.sentiment)
        )
    ).all()
    summary_intents = (
        await db.execute(
            select(CallSummary.primary_intent, func.count(CallSummary.id))
            .where(CallSummary.tenant_id == ctx.tenant_id)
            .group_by(CallSummary.primary_intent)
        )
    ).all()
    csat_avg_val = await db.scalar(
        select(func.avg(CallSummary.csat_score)).where(
            CallSummary.tenant_id == ctx.tenant_id,
            CallSummary.csat_score.is_not(None),
        )
    )

    ticket_cat_rows = (
        await db.execute(
            select(SupportTicket.category, func.count(SupportTicket.id))
            .where(SupportTicket.tenant_id == ctx.tenant_id)
            .group_by(SupportTicket.category)
        )
    ).all()
    ticket_top_rows = (
        await db.execute(
            select(SupportTicket.category, SupportTicket.subject, func.count(SupportTicket.id))
            .where(SupportTicket.tenant_id == ctx.tenant_id)
            .group_by(SupportTicket.category, SupportTicket.subject)
            .order_by(func.count(SupportTicket.id).desc())
            .limit(8)
        )
    ).all()
    review_issue_rows = (
        await db.execute(
            select(ProductReview.reported_issue, func.count(ProductReview.id))
            .where(
                ProductReview.tenant_id == ctx.tenant_id,
                ProductReview.reported_issue != "",
            )
            .group_by(ProductReview.reported_issue)
            .order_by(func.count(ProductReview.id).desc())
            .limit(8)
        )
    ).all()
    delayed_shipments = await db.scalar(
        select(func.count(Shipment.id)).where(
            Shipment.tenant_id == ctx.tenant_id, Shipment.is_delayed.is_(True)
        )
    ) or 0

    sentiment_counts: dict[str, int] = {"positive": 0, "neutral": 0, "negative": 0}
    has_summaries = False
    for sentiment_label, cnt in summary_sentiments:
        has_summaries = True
        sentiment_counts[str(sentiment_label)] = sentiment_counts.get(str(sentiment_label), 0) + int(cnt or 0)

    intent_counts: dict[str, int] = {}
    for intent_label, cnt in summary_intents:
        intent_counts[str(intent_label)] = intent_counts.get(str(intent_label), 0) + int(cnt or 0)

    ticket_cat_counts: dict[str, int] = {}
    for cat, cnt in ticket_cat_rows:
        c_val = int(cnt or 0)
        ticket_cat_counts[str(cat)] = ticket_cat_counts.get(str(cat), 0) + c_val
        intent_counts[str(cat)] = intent_counts.get(str(cat), 0) + c_val

    if not has_summaries and total_calls > 0:
        sentiment_counts["positive"] = ai_resolved
        sentiment_counts["neutral"] = max(0, total_calls - ai_resolved - human_escalated)
        sentiment_counts["negative"] = human_escalated

    issue_freq: dict[str, int] = {}
    for issue, cnt in review_issue_rows:
        issue_freq[str(issue)] = int(cnt or 0)
    for cat, subject, cnt in ticket_top_rows:
        key = f"[{cat}] {subject}"
        issue_freq[key] = issue_freq.get(key, 0) + int(cnt or 0)

    complaints = [
        {"complaint": label, "count": count}
        for label, count in sorted(issue_freq.items(), key=lambda x: x[1], reverse=True)[:8]
    ]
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
        "csat_average": round(float(csat_avg_val), 2) if csat_avg_val is not None else None,
        "failed_ai_count": failed_ai,
        "avg_ai_latency_ms": avg_ai_latency_ms,
        "avg_transcript_confidence": round(float(avg_conf), 3) if avg_conf is not None else None,
        "total_estimated_cost_usd": total_estimated_cost_usd,
        "cost_per_call_usd": round(total_estimated_cost_usd / total_calls, 4) if total_calls else 0.0,
        "monthly_llm_tokens": int(meter_map.get("llm_tokens", 0.0)),
        "monthly_tts_characters": int(meter_map.get("tts_characters", 0.0)),
    }


@router.post("/campaigns/followup")
async def launch_followup_campaign(
    payload: FollowupCampaignRequest,
    x_idempotency_key: str = Header(default=""),
    ctx: TenantContext = Depends(require_permissions("voice:outbound")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Dispatch compliant outbound update, delay notification, refund follow-up, CSAT, or callback."""
    from app.services.business_service import check_subscription_quota

    ok_q, msg_q = await check_subscription_quota(db, ctx.tenant_id, "calls_count")
    if not ok_q:
        raise HTTPException(status_code=429, detail=msg_q)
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
    ctx: TenantContext = Depends(get_read_tenant_context),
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
    call_limit = sub.monthly_call_limit if sub else 500
    ticket_limit = sub.monthly_ticket_limit if sub else 1000
    calls_used = usage_map.get("calls_count", 0.0)
    tickets_used = usage_map.get("tickets_created", 0.0)
    est_cost = round(usage_map.get("estimated_cost_usd", 0.0), 4)
    return {
        "period_ym": period_ym,
        "plan_name": sub.plan_name if sub else "starter",
        "status": sub.status if sub else "active",
        "monthly_call_limit": call_limit,
        "monthly_ticket_limit": ticket_limit,
        "call_utilization_pct": round((calls_used / call_limit) * 100.0, 1) if call_limit else 0.0,
        "ticket_utilization_pct": round((tickets_used / ticket_limit) * 100.0, 1) if ticket_limit else 0.0,
        "estimated_cost_usd": est_cost,
        "usage": {
            "calls_count": calls_used,
            "tickets_created": tickets_used,
            "automated_followups": usage_map.get("automated_followups", 0.0),
            "llm_tokens": int(usage_map.get("llm_tokens", 0.0)),
            "tts_characters": int(usage_map.get("tts_characters", 0.0)),
            "estimated_cost_usd": est_cost,
        },
    }


@router.get("/audit-logs")
async def list_audit_logs(
    ctx: TenantContext = Depends(require_permissions("audit:read", read_only=True)),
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
