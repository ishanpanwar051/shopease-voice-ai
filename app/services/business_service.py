"""Tenant-isolated e-commerce, call logging, refund workflow, and analytics services."""

import json
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import (
    DEFAULT_TENANT_ID,
    AuditLog,
    CallRecord,
    CallSummary,
    CallTranscript,
    Customer,
    Notification,
    Order,
    OrderItem,
    Product,
    ProductReview,
    RefundTransaction,
    ReturnRequest,
    Shipment,
    Subscription,
    SupportTicket,
    UsageRecord,
)

ALLOWED_SLOTS = (
    "09:00 AM - 12:00 PM",
    "10:00 AM - 02:00 PM",
    "02:00 PM - 06:00 PM",
    "06:00 PM - 09:00 PM",
)
HIGH_VALUE_REFUND_THRESHOLD = 2000.0


async def record_audit_log(
    db: AsyncSession,
    tenant_id: str,
    action: str,
    actor_name: str = "system",
    actor_user_id: str | None = None,
    resource_type: str = "",
    resource_id: str = "",
    details_json: str = "{}",
) -> None:
    """Persist a tenant-scoped audit trail event."""
    db.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            actor_name=actor_name,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id),
            details_json=details_json,
        )
    )


async def record_usage(
    db: AsyncSession,
    tenant_id: str,
    metric_name: str,
    quantity: float = 1.0,
) -> None:
    """Record metered SaaS usage for the current YYYY-MM billing period."""
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    db.add(
        UsageRecord(
            tenant_id=tenant_id,
            metric_name=metric_name,
            quantity=quantity,
            period_ym=period,
        )
    )


def estimate_turn_cost_usd(
    llm_tokens: int = 0,
    tts_chars: int = 0,
    voice_seconds: float = 0.0,
) -> float:
    """Estimate transparent unit cost (USD) across LLM tokens, ElevenLabs TTS chars, and PSTN/STT minutes."""
    llm_cost = (max(0, llm_tokens) / 1000.0) * 0.00015
    tts_cost = (max(0, tts_chars) / 1000.0) * 0.00030
    voice_cost = (max(0.0, voice_seconds) / 60.0) * 0.014
    return round(llm_cost + tts_cost + voice_cost, 6)


async def record_turn_metering(
    db: AsyncSession,
    call_sid: str,
    tenant_id: str,
    latency_ms: float = 0.0,
    llm_tokens: int = 0,
    tts_chars: int = 0,
    voice_seconds: float = 0.0,
) -> float:
    """Persist per-turn latency & cost onto CallRecord and monthly UsageRecord counters."""
    turn_cost = estimate_turn_cost_usd(llm_tokens=llm_tokens, tts_chars=tts_chars, voice_seconds=voice_seconds)
    record = await db.scalar(
        select(CallRecord).where(CallRecord.call_sid == call_sid, CallRecord.tenant_id == tenant_id)
    )
    if record is not None:
        prev_turns = int(record.ai_turns or 0)
        new_turns = prev_turns + 1
        prev_avg = float(record.avg_latency_ms or 0.0)
        record.ai_turns = new_turns
        if latency_ms > 0:
            record.avg_latency_ms = round(((prev_avg * prev_turns) + latency_ms) / new_turns, 2)
        record.estimated_cost_usd = round(float(record.estimated_cost_usd or 0.0) + turn_cost, 6)

    if llm_tokens > 0:
        await record_usage(db, tenant_id=tenant_id, metric_name="llm_tokens", quantity=float(llm_tokens))
    if tts_chars > 0:
        await record_usage(db, tenant_id=tenant_id, metric_name="tts_characters", quantity=float(tts_chars))
    if turn_cost > 0:
        await record_usage(db, tenant_id=tenant_id, metric_name="estimated_cost_usd", quantity=turn_cost)
    await db.commit()
    return turn_cost


async def check_subscription_quota(
    db: AsyncSession,
    tenant_id: str,
    metric_name: str,
) -> tuple[bool, str]:
    """Enforce monthly Subscription limits cleanly before creating metered calls or tickets."""
    sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    if sub is not None and sub.status.lower() == "suspended":
        return False, "Subscription is suspended. Please update billing to continue."

    limit_map = {
        "calls_count": int(sub.monthly_call_limit) if sub else 500,
        "tickets_created": int(sub.monthly_ticket_limit) if sub else 1000,
    }
    limit = limit_map.get(metric_name)
    if limit is None or limit <= 0:
        return True, ""

    period_ym = datetime.now(timezone.utc).strftime("%Y-%m")
    used = await db.scalar(
        select(func.coalesce(func.sum(UsageRecord.quantity), 0.0)).where(
            UsageRecord.tenant_id == tenant_id,
            UsageRecord.period_ym == period_ym,
            UsageRecord.metric_name == metric_name,
        )
    ) or 0.0
    if float(used) >= limit:
        label = "monthly call" if metric_name == "calls_count" else "monthly ticket"
        return False, f"Tenant {label} quota reached ({int(used)}/{limit} for {period_ym}). Upgrade plan to continue."
    return True, ""


async def get_customer_by_phone(
    db: AsyncSession, phone: str, tenant_id: str = DEFAULT_TENANT_ID
) -> Customer | None:
    """Find a customer within a tenant matching phone number."""
    cleaned = phone.strip()
    if not cleaned:
        return None
    result = await db.execute(
        select(Customer).where(Customer.tenant_id == tenant_id, Customer.phone == cleaned)
    )
    customer = result.scalar_one_or_none()
    if customer is not None:
        return customer

    digits = "".join(ch for ch in cleaned if ch.isdigit())
    if len(digits) >= 10:
        tail = digits[-10:]
        result = await db.execute(
            select(Customer).where(Customer.tenant_id == tenant_id, Customer.phone.endswith(tail))
        )
        return result.scalar_one_or_none()
    return None


async def get_order_by_number(
    db: AsyncSession, order_number: str, tenant_id: str = DEFAULT_TENANT_ID
) -> Order | None:
    """Fetch a tenant-scoped order with customer, items, and shipment."""
    normalized = order_number.strip().upper()
    result = await db.execute(
        select(Order)
        .options(
            selectinload(Order.customer),
            selectinload(Order.shipment),
            selectinload(Order.items),
        )
        .where(
            Order.tenant_id == tenant_id,
            func.upper(Order.order_number) == normalized,
        )
    )
    return result.scalar_one_or_none()


async def list_orders_for_customer(
    db: AsyncSession, customer_id: int, tenant_id: str = DEFAULT_TENANT_ID
) -> list[Order]:
    """Return all tenant-scoped orders belonging to a customer newest first."""
    result = await db.execute(
        select(Order)
        .where(Order.tenant_id == tenant_id, Order.customer_id == customer_id)
        .order_by(Order.created_at.desc())
    )
    return list(result.scalars().all())


async def reschedule_order_delivery(
    db: AsyncSession,
    order_number: str,
    new_date: str,
    new_slot: str | None = None,
    tenant_id: str = DEFAULT_TENANT_ID,
) -> tuple[bool, str, Order | None]:
    """Update delivery date and optional slot for an eligible active order."""
    order = await get_order_by_number(db, order_number, tenant_id=tenant_id)
    if order is None:
        return False, f"Order {order_number} was not found.", None

    if order.status in {"delivered", "cancelled", "refunded"}:
        return (
            False,
            f"Order {order.order_number} is already '{order.status}' and cannot be rescheduled.",
            order,
        )

    try:
        parsed_date = datetime.strptime(new_date.strip(), "%Y-%m-%d").date()
    except ValueError:
        return False, "Please provide delivery date in YYYY-MM-DD format.", order

    if parsed_date < datetime.now(timezone.utc).date():
        return False, "Delivery date cannot be in the past.", order

    order.delivery_date = parsed_date.strftime("%Y-%m-%d")
    if new_slot:
        order.delivery_slot = new_slot.strip()

    await record_audit_log(
        db,
        tenant_id=tenant_id,
        action="order.delivery_rescheduled",
        resource_type="order",
        resource_id=order.order_number,
        details_json=f'{{"delivery_date": "{order.delivery_date}"}}',
    )
    await db.commit()
    await db.refresh(order)
    return (
        True,
        f"Delivery for {order.order_number} rescheduled to {order.delivery_date} ({order.delivery_slot}).",
        order,
    )


async def cancel_order(
    db: AsyncSession,
    order_number: str,
    reason: str = "Customer requested cancellation",
    tenant_id: str = DEFAULT_TENANT_ID,
) -> tuple[bool, str, Order | None]:
    """Cancel an order if it has not yet been delivered or refunded."""
    order = await get_order_by_number(db, order_number, tenant_id=tenant_id)
    if order is None:
        return False, f"Order {order_number} was not found.", None

    if order.status in {"delivered", "cancelled", "refunded"}:
        return False, f"Order {order.order_number} cannot be cancelled because status is '{order.status}'.", order

    order.status = "cancelled"
    await record_audit_log(
        db,
        tenant_id=tenant_id,
        action="order.cancelled",
        resource_type="order",
        resource_id=order.order_number,
    )
    await db.commit()
    await db.refresh(order)
    return True, f"Order {order.order_number} has been cancelled ({reason}).", order


async def check_refund_eligibility(
    db: AsyncSession,
    order_number: str,
    tenant_id: str = DEFAULT_TENANT_ID,
) -> tuple[bool, str, Order | None]:
    """Verify whether an order qualifies for a return/refund request."""
    order = await get_order_by_number(db, order_number, tenant_id=tenant_id)
    if order is None:
        return False, f"Order {order_number} was not found.", None

    if order.status == "refunded":
        return False, f"Order {order.order_number} has already been refunded.", order

    existing = await db.execute(
        select(RefundTransaction).where(
            RefundTransaction.tenant_id == tenant_id,
            RefundTransaction.order_id == order.id,
            RefundTransaction.status.in_(["pending_approval", "approved", "processed"]),
        )
    )
    if existing.scalar_one_or_none() is not None:
        return False, f"A refund request is already active for {order.order_number}.", order

    if order.status not in {"delivered", "cancelled"}:
        return (
            False,
            f"Order {order.order_number} is currently '{order.status}'. Please cancel it or wait until delivery before requesting a refund.",
            order,
        )

    if order.status == "delivered" and order.delivered_at is not None:
        delivered_at = order.delivered_at
        if delivered_at.tzinfo is None:
            delivered_at = delivered_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - delivered_at > timedelta(days=7):
            return False, f"Order {order.order_number} is past the 7-day return window.", order

    return True, f"Order {order.order_number} (Rs. {order.total_amount:.0f}) is eligible for a refund.", order


async def create_refund_request(
    db: AsyncSession,
    order_number: str,
    reason: str,
    call_sid: str = "",
    tenant_id: str = DEFAULT_TENANT_ID,
) -> tuple[bool, str, RefundTransaction | None]:
    """Create a return record + refund transaction with HITL approval routing."""
    eligible, message, order = await check_refund_eligibility(db, order_number, tenant_id=tenant_id)
    if not eligible or order is None:
        return False, message, None

    requires_hitl = order.total_amount > HIGH_VALUE_REFUND_THRESHOLD
    status_value = "pending_approval" if requires_hitl else "approved"
    reviewed_by = "" if requires_hitl else "auto-policy"

    ret_req = ReturnRequest(
        tenant_id=tenant_id,
        order_id=order.id,
        customer_id=order.customer_id,
        call_sid=call_sid,
        reason=reason.strip() or "Customer requested return/refund",
        eligibility_checked=True,
        eligibility_note=message,
        status="pending_review" if requires_hitl else "approved",
        reviewed_by=reviewed_by,
    )
    db.add(ret_req)
    await db.flush()

    refund = RefundTransaction(
        tenant_id=tenant_id,
        return_request_id=ret_req.id,
        order_id=order.id,
        customer_id=order.customer_id,
        call_sid=call_sid,
        amount=order.total_amount,
        reason=reason.strip() or "Customer requested refund",
        status=status_value,
        requires_human_approval=requires_hitl,
        reviewed_by=reviewed_by,
        reviewer_note="Auto-approved under policy threshold" if not requires_hitl else "Awaiting supervisor review",
    )
    if not requires_hitl:
        order.status = "refunded"

    db.add(refund)
    await record_audit_log(
        db,
        tenant_id=tenant_id,
        action="refund.created",
        resource_type="refund_transaction",
        resource_id=order.order_number,
        details_json=f'{{"requires_human_approval": {str(requires_hitl).lower()}}}',
    )
    await db.commit()
    await db.refresh(refund)

    if requires_hitl:
        msg = (
            f"Refund request #{refund.id} for {order.order_number} (Rs. {refund.amount:.0f}) has been created "
            "and sent to our support supervisor for approval."
        )
    else:
        msg = (
            f"Refund request #{refund.id} for {order.order_number} (Rs. {refund.amount:.0f}) is approved! "
            "The amount will reflect in 3-5 business days."
        )
    return True, msg, refund


async def review_refund_request(
    db: AsyncSession,
    refund_id: int,
    decision: str,
    reviewer: str,
    note: str = "",
    tenant_id: str = DEFAULT_TENANT_ID,
) -> tuple[bool, str, RefundTransaction | None]:
    """Admin human-in-the-loop decision (approved or rejected) scoped by tenant."""
    result = await db.execute(
        select(RefundTransaction)
        .options(selectinload(RefundTransaction.order))
        .where(RefundTransaction.id == refund_id, RefundTransaction.tenant_id == tenant_id)
    )
    refund = result.scalar_one_or_none()
    if refund is None:
        return False, f"Refund request #{refund_id} not found.", None

    normalized = decision.strip().lower()
    if normalized not in {"approved", "rejected"}:
        return False, "Decision must be 'approved' or 'rejected'.", refund

    refund.status = normalized
    refund.reviewed_by = reviewer
    refund.reviewer_note = note.strip() or f"Marked {normalized} by {reviewer}"
    if normalized == "approved" and refund.order is not None:
        refund.order.status = "refunded"

    await record_audit_log(
        db,
        tenant_id=tenant_id,
        actor_name=reviewer,
        action=f"refund.{normalized}",
        resource_type="refund_transaction",
        resource_id=str(refund.id),
    )
    await db.commit()
    await db.refresh(refund)
    return True, f"Refund request #{refund.id} marked as {normalized}.", refund


async def search_products(
    db: AsyncSession, query: str, tenant_id: str = DEFAULT_TENANT_ID
) -> list[Product]:
    """Search tenant-scoped store products with multi-token matching for natural questions."""
    import re

    base_stmt = select(Product).options(selectinload(Product.reviews)).where(Product.tenant_id == tenant_id)
    cleaned = query.strip()
    if not cleaned:
        result = await db.execute(base_stmt.order_by(Product.id))
        return list(result.scalars().all())

    q = f"%{cleaned}%"
    result = await db.execute(
        base_stmt.where(
            or_(
                Product.name.ilike(q),
                Product.category.ilike(q),
                Product.sku.ilike(q),
                Product.description.ilike(q),
            )
        )
    )
    direct = list(result.scalars().all())
    if direct:
        return direct

    stopwords = {
        "this", "that", "what", "when", "where", "which", "about", "with", "good", "best",
        "quality", "review", "reviews", "rating", "price", "cost", "warranty", "stock",
        "details", "specs", "tell", "check", "please", "product", "item", "have", "does",
        "kitne", "kaisa", "kaisi", "accha", "batao", "bataiye", "iska", "iski", "hain",
    }
    tokens = [
        tok for tok in re.findall(r"[a-zA-Z0-9\u0900-\u097f]{3,}", cleaned.lower())
        if tok not in stopwords
    ]
    if not tokens:
        return []

    all_prods = list((await db.execute(base_stmt.order_by(Product.id))).scalars().all())
    scored: list[tuple[int, Product]] = []
    for p in all_prods:
        hay = f"{p.name} {p.category} {p.sku} {p.description}".lower()
        hits = sum(1 for t in tokens if t in hay)
        if hits > 0:
            scored.append((hits, p))
    scored.sort(key=lambda pair: (-pair[0], pair[1].id))
    return [p for _, p in scored]


async def get_or_create_call_record(
    db: AsyncSession,
    call_sid: str,
    direction: str = "inbound",
    from_number: str = "",
    to_number: str = "",
    tenant_id: str = DEFAULT_TENANT_ID,
) -> CallRecord:
    """Fetch existing CallRecord by CallSid or create a new tenant-scoped one."""
    result = await db.execute(select(CallRecord).where(CallRecord.call_sid == call_sid))
    record = result.scalar_one_or_none()
    if record is not None:
        return record

    lookup_phone = from_number if direction == "inbound" else to_number
    customer = await get_customer_by_phone(db, lookup_phone, tenant_id=tenant_id)
    record = CallRecord(
        tenant_id=tenant_id,
        call_sid=call_sid,
        direction=direction,
        from_number=from_number,
        to_number=to_number,
        customer_id=customer.id if customer else None,
        status="in_progress",
        language=customer.preferred_language if customer else "en-IN",
    )
    db.add(record)
    await record_usage(db, tenant_id=tenant_id, metric_name="calls_count", quantity=1.0)
    await db.commit()
    await db.refresh(record)
    return record


async def append_transcript(
    db: AsyncSession,
    call_id: int,
    speaker: str,
    text: str,
    agent_name: str = "supervisor",
    language: str = "en-IN",
    confidence: float = 1.0,
    tenant_id: str = DEFAULT_TENANT_ID,
    latency_ms: float = 0.0,
) -> CallTranscript:
    """Persist a single conversational turn to call_transcripts."""
    entry = CallTranscript(
        tenant_id=tenant_id,
        call_id=call_id,
        speaker=speaker,
        agent_name=agent_name,
        text=text,
        language=language,
        confidence=confidence,
        latency_ms=latency_ms,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry


async def finalize_call_record(
    db: AsyncSession,
    call_sid: str,
    status: str,
    duration_seconds: int = 0,
    handoff_required: bool | None = None,
    handoff_reason: str = "",
    summary: str = "",
) -> CallRecord | None:
    """Update call status, duration, AI resolution flag, and post-call summary."""
    result = await db.execute(select(CallRecord).where(CallRecord.call_sid == call_sid))
    record = result.scalar_one_or_none()
    if record is None:
        return None

    record.status = status
    if duration_seconds > 0:
        record.duration_seconds = duration_seconds
    if handoff_required is not None:
        record.handoff_required = handoff_required
        record.resolved_by_ai = not handoff_required
    if handoff_reason:
        record.handoff_reason = handoff_reason
    if summary:
        record.summary = summary
    if status in {"completed", "failed", "busy", "no-answer", "canceled", "transferred"}:
        record.ended_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(record)
    return record


async def get_analytics_summary(
    db: AsyncSession, tenant_id: str = DEFAULT_TENANT_ID
) -> dict[str, object]:
    """Compute real-time tenant-scoped call, ticket, CSAT, and refund metrics using consolidated SQL aggregates."""
    call_stats = (
        await db.execute(
            select(
                func.count(CallRecord.id),
                func.coalesce(func.sum(case((CallRecord.direction == "inbound", 1), else_=0)), 0),
                func.coalesce(func.sum(case((CallRecord.direction == "outbound", 1), else_=0)), 0),
                func.coalesce(
                    func.sum(case((CallRecord.status.in_(["completed", "transferred"]), 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (CallRecord.status.in_(["no-answer", "busy", "failed", "canceled"]), 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(func.avg(CallRecord.duration_seconds), 0.0),
                func.coalesce(func.sum(case((CallRecord.handoff_required.is_(True), 1), else_=0)), 0),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                (CallRecord.resolved_by_ai.is_(True)) & (CallRecord.handoff_required.is_(False)),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
            ).where(CallRecord.tenant_id == tenant_id)
        )
    ).one()

    (
        total_calls,
        inbound_calls,
        outbound_calls,
        successful_calls,
        missed_calls,
        avg_duration,
        handoff_count,
        ai_resolved_count,
    ) = call_stats

    total_calls = int(total_calls or 0)
    inbound_calls = int(inbound_calls or 0)
    outbound_calls = int(outbound_calls or 0)
    successful_calls = int(successful_calls or 0)
    missed_calls = int(missed_calls or 0)
    avg_duration = float(avg_duration or 0.0)
    handoff_count = int(handoff_count or 0)
    ai_resolved_count = int(ai_resolved_count or 0)

    pending_refunds = await db.scalar(
        select(func.count(RefundTransaction.id)).where(
            RefundTransaction.tenant_id == tenant_id,
            RefundTransaction.status == "pending_approval",
        )
    ) or 0
    total_customers = await db.scalar(
        select(func.count(Customer.id)).where(Customer.tenant_id == tenant_id)
    ) or 0
    total_orders = await db.scalar(
        select(func.count(Order.id)).where(Order.tenant_id == tenant_id)
    ) or 0
    total_tickets = await db.scalar(
        select(func.count(SupportTicket.id)).where(SupportTicket.tenant_id == tenant_id)
    ) or 0
    avg_csat = await db.scalar(
        select(func.avg(CallSummary.csat_score)).where(
            CallSummary.tenant_id == tenant_id, CallSummary.csat_score.is_not(None)
        )
    )

    ai_resolution_rate = round((ai_resolved_count / total_calls) * 100.0, 1) if total_calls else 0.0
    human_escalation_rate = round((handoff_count / total_calls) * 100.0, 1) if total_calls else 0.0

    return {
        "total_calls": total_calls,
        "inbound_calls": inbound_calls,
        "outbound_calls": outbound_calls,
        "successful_calls": successful_calls,
        "answered_calls": successful_calls,
        "missed_calls": missed_calls,
        "average_duration_seconds": round(avg_duration, 1),
        "ai_resolution_rate": ai_resolution_rate,
        "human_handoff_count": handoff_count,
        "human_escalation_rate": human_escalation_rate,
        "customer_satisfaction": round(float(avg_csat), 2) if avg_csat is not None else None,
        "pending_refunds": int(pending_refunds),
        "total_customers": int(total_customers),
        "total_orders": int(total_orders),
        "total_tickets": int(total_tickets),
    }


async def search_customers(
    db: AsyncSession,
    tenant_id: str,
    q: str = "",
    language: str = "",
    opt_out: bool | None = None,
) -> list[Customer]:
    """Search and filter tenant-scoped CRM customers."""
    stmt = (
        select(Customer)
        .options(selectinload(Customer.orders))
        .where(Customer.tenant_id == tenant_id)
    )
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Customer.name.ilike(like),
                Customer.phone.ilike(like),
                Customer.email.ilike(like),
                Customer.external_customer_id.ilike(like),
            )
        )
    if language.strip():
        stmt = stmt.where(Customer.preferred_language == language.strip())
    if opt_out is not None:
        stmt = stmt.where(Customer.marketing_opt_out.is_(opt_out))
    result = await db.execute(stmt.order_by(Customer.created_at.desc(), Customer.id.desc()))
    return list(result.scalars().all())


async def create_customer(
    db: AsyncSession,
    tenant_id: str,
    name: str,
    phone: str,
    email: str = "",
    preferred_language: str = "en-IN",
    marketing_opt_out: bool = False,
    notes: str = "",
    actor_name: str = "system",
) -> tuple[bool, str, Customer | None]:
    """Create a tenant-scoped CRM customer preventing duplicate phone numbers per tenant."""
    cleaned_phone = phone.strip()
    existing = await db.execute(
        select(Customer).where(Customer.tenant_id == tenant_id, Customer.phone == cleaned_phone)
    )
    if existing.scalar_one_or_none() is not None:
        return False, f"Customer with phone {cleaned_phone} already exists in this workspace.", None

    customer = Customer(
        tenant_id=tenant_id,
        external_customer_id=f"CUST-{uuid.uuid4().hex[:6].upper()}",
        name=name.strip(),
        phone=cleaned_phone,
        email=email.strip(),
        preferred_language=preferred_language.strip() or "en-IN",
        marketing_opt_out=marketing_opt_out,
        notes=notes.strip(),
    )
    db.add(customer)
    await record_audit_log(
        db,
        tenant_id=tenant_id,
        actor_name=actor_name,
        action="customer.created",
        resource_type="customer",
        resource_id=cleaned_phone,
    )
    await db.commit()
    await db.refresh(customer)
    return True, f"Customer '{customer.name}' created.", customer


async def get_customer_detail(
    db: AsyncSession, customer_id: int, tenant_id: str
) -> dict[str, object] | None:
    """Return full tenant-scoped CRM profile with orders, calls, tickets, and refunds."""
    res = await db.execute(
        select(Customer)
        .options(selectinload(Customer.orders).selectinload(Order.shipment))
        .where(Customer.id == customer_id, Customer.tenant_id == tenant_id)
    )
    customer = res.scalar_one_or_none()
    if customer is None:
        return None

    calls_res = await db.execute(
        select(CallRecord)
        .where(CallRecord.tenant_id == tenant_id, CallRecord.customer_id == customer.id)
        .order_by(CallRecord.started_at.desc())
        .limit(20)
    )
    tickets_res = await db.execute(
        select(SupportTicket)
        .where(SupportTicket.tenant_id == tenant_id, SupportTicket.customer_id == customer.id)
        .order_by(SupportTicket.created_at.desc())
        .limit(20)
    )
    refunds_res = await db.execute(
        select(RefundTransaction)
        .where(RefundTransaction.tenant_id == tenant_id, RefundTransaction.customer_id == customer.id)
        .order_by(RefundTransaction.created_at.desc())
        .limit(20)
    )

    return {
        "id": customer.id,
        "external_customer_id": customer.external_customer_id,
        "name": customer.name,
        "phone": customer.phone,
        "email": customer.email,
        "preferred_language": customer.preferred_language,
        "marketing_opt_out": customer.marketing_opt_out,
        "notes": customer.notes,
        "created_at": customer.created_at.isoformat() if customer.created_at else None,
        "orders": [
            {
                "id": o.id,
                "order_number": o.order_number,
                "status": o.status,
                "payment_status": o.payment_status,
                "total_amount": o.total_amount,
                "items_summary": o.items_summary,
                "delivery_date": o.delivery_date,
                "tracking_number": o.shipment.tracking_number if o.shipment else "",
            }
            for o in customer.orders
        ],
        "calls": [
            {
                "call_sid": c.call_sid,
                "direction": c.direction,
                "status": c.status,
                "duration_seconds": c.duration_seconds,
                "resolved_by_ai": c.resolved_by_ai,
                "summary": c.summary,
                "started_at": c.started_at.isoformat() if c.started_at else None,
            }
            for c in calls_res.scalars().all()
        ],
        "tickets": [
            {
                "id": t.id,
                "ticket_number": t.ticket_number,
                "subject": t.subject,
                "priority": t.priority,
                "status": t.status,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in tickets_res.scalars().all()
        ],
        "refunds": [
            {
                "id": r.id,
                "amount": r.amount,
                "status": r.status,
                "reason": r.reason,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in refunds_res.scalars().all()
        ],
    }


async def create_order_for_customer(
    db: AsyncSession,
    tenant_id: str,
    customer_id: int,
    product_id: int,
    quantity: int,
    shipping_address: str,
    delivery_date: str = "",
    courier_name: str = "BlueDart Express",
    expedited_available: bool = False,
    actor_name: str = "system",
) -> tuple[bool, str, Order | None]:
    """Create a tenant-scoped Order, OrderItem, and Shipment record from catalog inventory."""
    cust = await db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.tenant_id == tenant_id)
    )
    if cust is None:
        return False, "Customer not found in this workspace.", None

    product = await db.scalar(
        select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id)
    )
    if product is None:
        return False, "Product not found in this workspace.", None

    qty = max(1, quantity)
    total = round(product.price * qty, 2)
    est_date = delivery_date.strip() or (
        datetime.now(timezone.utc) + timedelta(days=5)
    ).strftime("%Y-%m-%d")
    order_num = f"ORD-{uuid.uuid4().hex[:6].upper()}"

    order = Order(
        tenant_id=tenant_id,
        order_number=order_num,
        customer_id=cust.id,
        status="in_transit",
        payment_status="paid",
        total_amount=total,
        items_summary=f"{product.name} x{qty}",
        delivery_date=est_date,
        shipping_address=shipping_address.strip() or "Registered Customer Address",
    )
    db.add(order)
    await db.flush()

    db.add(
        OrderItem(
            tenant_id=tenant_id,
            order_id=order.id,
            product_id=product.id,
            product_name=product.name,
            quantity=qty,
            unit_price=product.price,
        )
    )
    db.add(
        Shipment(
            tenant_id=tenant_id,
            order_id=order.id,
            tracking_number=f"TRK-{uuid.uuid4().hex[:8].upper()}-{order.id}",
            courier_name=courier_name.strip() or "BlueDart Express",
            status="in_transit",
            current_location="Origin Fulfillment Center",
            last_location_at=datetime.now(timezone.utc),
            estimated_delivery_date=est_date,
            is_delayed=False,
            expedited_available=expedited_available,
            expedited_fee=199.0 if expedited_available else 0.0,
        )
    )
    if product.stock_qty >= qty:
        product.stock_qty -= qty
    await record_audit_log(
        db,
        tenant_id=tenant_id,
        actor_name=actor_name,
        action="order.created",
        resource_type="order",
        resource_id=order.order_number,
    )
    await db.commit()
    await db.refresh(order)
    return True, f"Order {order.order_number} created.", order


async def list_shipments(
    db: AsyncSession,
    tenant_id: str,
    delayed_only: bool = False,
    status: str = "",
) -> list[Shipment]:
    """List tenant-scoped shipments joined with orders and customers."""
    stmt = (
        select(Shipment)
        .options(selectinload(Shipment.order).selectinload(Order.customer))
        .where(Shipment.tenant_id == tenant_id)
    )
    if delayed_only:
        stmt = stmt.where(Shipment.is_delayed.is_(True))
    if status.strip():
        stmt = stmt.where(Shipment.status == status.strip())
    res = await db.execute(stmt.order_by(Shipment.updated_at.desc(), Shipment.id.desc()))
    return list(res.scalars().all())


async def get_shipment_by_tracking(
    db: AsyncSession, tracking_or_order: str, tenant_id: str
) -> Shipment | None:
    """Look up shipment strictly within tenant by tracking number or order number."""
    needle = tracking_or_order.strip().upper()
    if not needle:
        return None
    res = await db.execute(
        select(Shipment)
        .options(selectinload(Shipment.order).selectinload(Order.customer))
        .join(Order, Shipment.order_id == Order.id)
        .where(
            Shipment.tenant_id == tenant_id,
            or_(
                func.upper(Shipment.tracking_number) == needle,
                func.upper(Order.order_number) == needle,
            ),
        )
    )
    return res.scalar_one_or_none()


async def check_delivery_options(
    db: AsyncSession, order_number: str, tenant_id: str
) -> tuple[bool, str, dict[str, object]]:
    """Inspect verified courier shipment options without fabricating expedited availability."""
    order = await get_order_by_number(db, order_number, tenant_id=tenant_id)
    if order is None:
        return False, f"Order {order_number} was not found.", {}
    shipment = order.shipment
    if shipment is None:
        return (
            False,
            f"Courier tracking & expedited options are not yet synced for {order.order_number}.",
            {"order_number": order.order_number, "expedited_available": False, "estimated_delivery_date": order.delivery_date},
        )
    info = {
        "order_number": order.order_number,
        "tracking_number": shipment.tracking_number,
        "courier_name": shipment.courier_name,
        "status": shipment.status,
        "estimated_delivery_date": shipment.estimated_delivery_date or order.delivery_date,
        "is_delayed": shipment.is_delayed,
        "delay_reason": shipment.delay_reason,
        "expedited_available": shipment.expedited_available,
        "expedited_requested": shipment.expedited_requested,
        "expedited_fee": shipment.expedited_fee,
        "current_location": shipment.current_location,
        "last_location_at": shipment.last_location_at.isoformat() if shipment.last_location_at else None,
    }
    if shipment.expedited_available:
        return (
            True,
            f"Expedited delivery is confirmed available via {shipment.courier_name} (fee Rs. {shipment.expedited_fee:.0f}).",
            info,
        )
    return (
        False,
        f"Courier ({shipment.courier_name}) confirms expedited delivery is NOT available for {order.order_number}; estimated delivery remains {info['estimated_delivery_date']}.",
        info,
    )


async def request_expedited_delivery(
    db: AsyncSession,
    order_number: str,
    tenant_id: str,
    actor_name: str = "system",
) -> tuple[bool, str, Shipment | None]:
    """Request courier expedited upgrade ONLY when courier/merchant flag confirms availability."""
    order = await get_order_by_number(db, order_number, tenant_id=tenant_id)
    if order is None:
        return False, f"Order {order_number} was not found.", None
    shipment = order.shipment
    if shipment is None:
        return False, f"Courier tracking is unavailable for {order.order_number}; cannot request expedited delivery.", None
    if not shipment.expedited_available:
        return (
            False,
            f"Expedited delivery is unavailable from {shipment.courier_name} for {order.order_number}.",
            shipment,
        )
    if shipment.expedited_requested:
        return True, f"Expedited delivery is already confirmed for {order.order_number} (ETA {shipment.estimated_delivery_date}).", shipment

    shipment.expedited_requested = True
    try:
        cur_dt = datetime.strptime(shipment.estimated_delivery_date or order.delivery_date, "%Y-%m-%d").date()
        today = datetime.now(timezone.utc).date()
        new_dt = max(today + timedelta(days=1), cur_dt - timedelta(days=2))
        shipment.estimated_delivery_date = new_dt.strftime("%Y-%m-%d")
        order.delivery_date = shipment.estimated_delivery_date
    except ValueError:
        pass

    await record_audit_log(
        db,
        tenant_id=tenant_id,
        actor_name=actor_name,
        action="shipment.expedite_requested",
        resource_type="shipment",
        resource_id=shipment.tracking_number,
        details_json=json.dumps({"order_number": order.order_number, "new_eta": shipment.estimated_delivery_date}),
    )
    await db.commit()
    await db.refresh(shipment)
    return (
        True,
        f"Expedited delivery confirmed via {shipment.courier_name}! Updated estimated delivery for {order.order_number}: {shipment.estimated_delivery_date}.",
        shipment,
    )


async def create_product(
    db: AsyncSession,
    tenant_id: str,
    sku: str,
    name: str,
    category: str,
    price: float,
    stock_qty: int = 10,
    description: str = "",
    specifications_json: str = "{}",
    return_window_days: int = 7,
    warranty_info: str = "1 Year Manufacturer Warranty",
    actor_name: str = "system",
) -> tuple[bool, str, Product | None]:
    """Create a tenant-scoped store product."""
    cleaned_sku = sku.strip().upper()
    dup = await db.scalar(
        select(Product).where(Product.tenant_id == tenant_id, func.upper(Product.sku) == cleaned_sku)
    )
    if dup is not None:
        return False, f"Product SKU {cleaned_sku} already exists.", None

    product = Product(
        tenant_id=tenant_id,
        sku=cleaned_sku,
        name=name.strip(),
        category=category.strip() or "General",
        price=float(price),
        stock_qty=max(0, stock_qty),
        description=description.strip(),
        specifications_json=specifications_json.strip() or "{}",
        return_window_days=max(0, return_window_days),
        warranty_info=warranty_info.strip() or "1 Year Manufacturer Warranty",
    )
    db.add(product)
    await record_audit_log(
        db,
        tenant_id=tenant_id,
        actor_name=actor_name,
        action="product.created",
        resource_type="product",
        resource_id=cleaned_sku,
    )
    await db.commit()
    await db.refresh(product)
    return True, f"Product '{product.name}' created.", product


async def add_product_review(
    db: AsyncSession,
    tenant_id: str,
    product_id: int,
    customer_name: str,
    rating: int,
    comment: str,
    title: str = "",
    reported_issue: str = "",
    verified_purchase: bool = True,
) -> tuple[bool, str, ProductReview | None]:
    """Add a verified customer review and recalculate tenant product average rating."""
    res = await db.execute(
        select(Product)
        .options(selectinload(Product.reviews))
        .where(Product.id == product_id, Product.tenant_id == tenant_id)
    )
    product = res.scalar_one_or_none()
    if product is None:
        return False, "Product not found in this workspace.", None

    clamped_rating = max(1, min(5, int(rating)))
    review = ProductReview(
        tenant_id=tenant_id,
        product_id=product.id,
        customer_name=customer_name.strip(),
        rating=clamped_rating,
        title=title.strip(),
        comment=comment.strip(),
        reported_issue=reported_issue.strip(),
        verified_purchase=verified_purchase,
    )
    db.add(review)
    await db.flush()

    ratings = [r.rating for r in product.reviews] + [clamped_rating]
    product.review_count = len(ratings)
    product.avg_rating = round(sum(ratings) / len(ratings), 2)
    await db.commit()
    await db.refresh(review)
    return True, "Product review added.", review


async def list_returns(
    db: AsyncSession, tenant_id: str, status: str = ""
) -> list[dict[str, object]]:
    """List tenant-scoped ReturnRequests joined with order, customer, and refund info."""
    stmt = (
        select(ReturnRequest, Order, Customer)
        .join(Order, ReturnRequest.order_id == Order.id)
        .join(Customer, ReturnRequest.customer_id == Customer.id)
        .where(ReturnRequest.tenant_id == tenant_id)
    )
    if status.strip():
        stmt = stmt.where(ReturnRequest.status == status.strip())
    res = await db.execute(stmt.order_by(ReturnRequest.created_at.desc(), ReturnRequest.id.desc()))
    rows = res.all()
    return [
        {
            "id": ret.id,
            "order_number": order.order_number,
            "order_status": order.status,
            "order_amount": order.total_amount,
            "customer_name": cust.name,
            "customer_phone": cust.phone,
            "reason": ret.reason,
            "eligibility_checked": ret.eligibility_checked,
            "eligibility_note": ret.eligibility_note,
            "status": ret.status,
            "reviewed_by": ret.reviewed_by,
            "call_sid": ret.call_sid,
            "created_at": ret.created_at.isoformat() if ret.created_at else None,
        }
        for ret, order, cust in rows
    ]
