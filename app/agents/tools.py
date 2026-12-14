"""All 15+ tenant-isolated business tools invoked by LangGraph specialist agents."""

from datetime import datetime, timedelta, timezone
import json
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import DEFAULT_TENANT_ID, CallRecord, Customer, Notification, Product, RefundTransaction
from app.services import business_service, rag_service, ticket_service


def get_current_datetime() -> str:
    """Tool 1: Return confirmed live UTC and IST date/time for accurate scheduling."""
    ist = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    utc = datetime.now(timezone.utc)
    return f"IST: {ist.strftime('%A, %d %B %Y %I:%M %p IST')} | UTC: {utc.strftime('%Y-%m-%d %H:%M UTC')}"


async def get_customer_details(
    db: AsyncSession, customer_id_or_phone: str | int, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """Tool 2: Fetch verified CRM customer profile scoped to tenant."""
    customer = None
    if isinstance(customer_id_or_phone, int) or str(customer_id_or_phone).isdigit():
        cid = int(customer_id_or_phone)
        customer = await db.scalar(
            select(Customer).where(Customer.id == cid, Customer.tenant_id == tenant_id)
        )
    if customer is None:
        customer = await business_service.get_customer_by_phone(
            db, str(customer_id_or_phone), tenant_id=tenant_id
        )
    if customer is None:
        return "No verified customer account was found in this workspace."
    return (
        f"Customer #{customer.id} ({customer.external_customer_id}): {customer.name}, "
        f"Phone={customer.phone}, Preferred Language={customer.preferred_language}, "
        f"Marketing Opt-Out={customer.marketing_opt_out}."
    )


async def get_customer_orders(
    db: AsyncSession, customer_id_or_phone: str | int, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """Tool 3: List verified tenant-scoped orders belonging to a customer."""
    customer = None
    if isinstance(customer_id_or_phone, int) or str(customer_id_or_phone).isdigit():
        cid = int(customer_id_or_phone)
        customer = await db.scalar(
            select(Customer).where(Customer.id == cid, Customer.tenant_id == tenant_id)
        )
    if customer is None:
        customer = await business_service.get_customer_by_phone(
            db, str(customer_id_or_phone), tenant_id=tenant_id
        )
    if customer is None:
        return "No customer account was found linked to this identifier."
    orders = await business_service.list_orders_for_customer(db, customer.id, tenant_id=tenant_id)
    if not orders:
        return f"Customer {customer.name} found, but there are no orders on file."
    lines = [
        f"{o.order_number}: {o.items_summary} | status={o.status} | amount=Rs.{o.total_amount:.0f} | delivery={o.delivery_date} ({o.delivery_slot})"
        for o in orders[:5]
    ]
    return f"Customer: {customer.name} ({customer.phone}). Orders: " + "; ".join(lines)


async def lookup_customer_orders_tool(
    db: AsyncSession, phone: str, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """Backward-compatible wrapper for get_customer_orders."""
    return await get_customer_orders(db, phone, tenant_id=tenant_id)


async def get_order_details(
    db: AsyncSession, order_number: str, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """Tool 4: Retrieve verified order status, payment status, items, and delivery schedule."""
    order = await business_service.get_order_by_number(db, order_number, tenant_id=tenant_id)
    if order is None:
        return f"Order {order_number} not found."
    return (
        f"Order {order.order_number}: {order.items_summary}. Status: {order.status} (Payment: {order.payment_status}). "
        f"Amount: Rs.{order.total_amount:.0f}. Scheduled delivery: {order.delivery_date} ({order.delivery_slot}). "
        f"Address: {order.shipping_address}."
    )


async def lookup_order_tool(
    db: AsyncSession, order_number: str, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """Backward-compatible wrapper for get_order_details."""
    return await get_order_details(db, order_number, tenant_id=tenant_id)


async def track_shipment(
    db: AsyncSession, tracking_or_order: str, tenant_id: str = DEFAULT_TENANT_ID
) -> tuple[str, bool, str]:
    """Tool 5: Fetch latest courier scan location + timestamp; returns (summary, is_delayed, order_number)."""
    shipment = await business_service.get_shipment_by_tracking(
        db, tracking_or_order, tenant_id=tenant_id
    )
    if shipment is None:
        return (
            f"Courier tracking data is currently unavailable for '{tracking_or_order}'.",
            False,
            "",
        )
    ts = (
        shipment.last_location_at.strftime("%Y-%m-%d %H:%M UTC")
        if shipment.last_location_at
        else "timestamp unavailable"
    )
    order_no = shipment.order.order_number if shipment.order else tracking_or_order
    delay_text = f" DELAY ALERT: {shipment.delay_reason}." if shipment.is_delayed else ""
    msg = (
        f"Tracking {shipment.tracking_number} via {shipment.courier_name} (Order {order_no}): "
        f"Status={shipment.status}. Latest recorded courier scan: '{shipment.current_location}' as of {ts} "
        f"(not live GPS). Estimated delivery: {shipment.estimated_delivery_date}.{delay_text}"
    )
    return msg, bool(shipment.is_delayed), order_no


async def get_estimated_delivery(
    db: AsyncSession, order_number: str, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """Tool 6: Return verified estimated delivery date and time slot."""
    order = await business_service.get_order_by_number(db, order_number, tenant_id=tenant_id)
    if order is None:
        return f"Order {order_number} not found."
    eta = order.shipment.estimated_delivery_date if order.shipment else order.delivery_date
    return f"Verified estimated delivery for {order.order_number}: {eta} (slot {order.delivery_slot})."


async def check_delivery_options(
    db: AsyncSession, order_number: str, tenant_id: str = DEFAULT_TENANT_ID
) -> tuple[bool, str]:
    """Tool 7: Verify whether expedited delivery is supported by the courier/merchant API."""
    ok, msg, _ = await business_service.check_delivery_options(db, order_number, tenant_id=tenant_id)
    return ok, msg


async def request_expedited_delivery(
    db: AsyncSession, order_number: str, tenant_id: str = DEFAULT_TENANT_ID
) -> tuple[bool, str]:
    """Tool 8: Request expedited delivery ONLY when courier availability flag is confirmed."""
    ok, msg, _ = await business_service.request_expedited_delivery(
        db, order_number=order_number, tenant_id=tenant_id, actor_name="delivery_agent"
    )
    return ok, msg


async def reschedule_delivery_tool(
    db: AsyncSession,
    order_number: str,
    new_date: str,
    new_slot: str | None = None,
    tenant_id: str = DEFAULT_TENANT_ID,
) -> str:
    """Update delivery date/slot for an eligible active order."""
    _, message, _ = await business_service.reschedule_order_delivery(
        db, order_number, new_date, new_slot, tenant_id=tenant_id
    )
    return message


async def cancel_order_tool(
    db: AsyncSession, order_number: str, reason: str, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """Cancel an order before delivery."""
    _, message, _ = await business_service.cancel_order(db, order_number, reason, tenant_id=tenant_id)
    return message


async def get_product_details(
    db: AsyncSession, query_or_id: str | int, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """Tool 9: Fetch verified product specs, pricing, stock, warranty, and return window."""
    if isinstance(query_or_id, int) or str(query_or_id).isdigit():
        p = await db.scalar(
            select(Product).where(Product.id == int(query_or_id), Product.tenant_id == tenant_id)
        )
        products = [p] if p is not None else []
    else:
        products = await business_service.search_products(db, str(query_or_id), tenant_id=tenant_id)
    if not products:
        products = await business_service.search_products(db, "", tenant_id=tenant_id)
    if not products:
        return "No matching products found in the verified store catalog."
    lines: list[str] = []
    for p in products[:3]:
        try:
            specs = json.loads(p.specifications_json or "{}")
            spec_str = ", ".join(f"{k}: {v}" for k, v in list(specs.items())[:4])
        except json.JSONDecodeError:
            spec_str = ""
        lines.append(
            f"{p.name} (SKU {p.sku}): Rs.{p.price:.0f}, Stock={p.stock_qty}, "
            f"Warranty={p.warranty_info}, ReturnWindow={p.return_window_days} days. "
            f"Specs: [{spec_str or p.description}]"
        )
    return " | ".join(lines)


async def get_product_reviews(
    db: AsyncSession, query_or_id: str | int, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """Tool 10: Retrieve verified customer ratings, review summaries, and reported issues."""
    stmt = select(Product).options(selectinload(Product.reviews)).where(Product.tenant_id == tenant_id)
    products: list[Product] = []
    if isinstance(query_or_id, int) or str(query_or_id).isdigit():
        res = await db.execute(stmt.where(Product.id == int(query_or_id)))
        products = list(res.scalars().all())
    else:
        products = await business_service.search_products(db, str(query_or_id), tenant_id=tenant_id)
    if not products:
        return "No product review evidence found in the database."
    summaries: list[str] = []
    for p in products[:2]:
        reviews = p.reviews or []
        issues = [r.reported_issue for r in reviews if r.reported_issue]
        top_quotes = [f"{r.rating}/5 ({r.customer_name}): {r.comment}" for r in reviews[:2]]
        summaries.append(
            f"{p.name}: Avg Rating {p.avg_rating:.1f}/5 across {p.review_count} verified reviews. "
            f"Quotes: {'; '.join(top_quotes) or 'None logged yet'}. "
            f"Reported issues: {', '.join(issues) if issues else 'None reported'}."
        )
    return " | ".join(summaries)


async def search_products_tool(
    db: AsyncSession, query: str, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """Combined product specs + reviews helper for catalog inquiries."""
    details = await get_product_details(db, query, tenant_id=tenant_id)
    reviews = await get_product_reviews(db, query, tenant_id=tenant_id)
    return f"{details} || Verified Review Evidence: {reviews}"


async def check_return_eligibility(
    db: AsyncSession, order_number: str, tenant_id: str = DEFAULT_TENANT_ID
) -> tuple[bool, str]:
    """Tool 11: Validate merchant return & refund rules for an order."""
    ok, msg, _ = await business_service.check_refund_eligibility(db, order_number, tenant_id=tenant_id)
    return ok, msg


async def create_return_request(
    db: AsyncSession,
    order_number: str,
    reason: str,
    call_sid: str = "",
    tenant_id: str = DEFAULT_TENANT_ID,
) -> tuple[str, bool]:
    """Tool 12: Validate eligibility and create return request + authorized refund workflow."""
    ok, message, refund = await business_service.create_refund_request(
        db, order_number=order_number, reason=reason, call_sid=call_sid, tenant_id=tenant_id
    )
    requires_approval = bool(ok and refund is not None and refund.requires_human_approval)
    return message, requires_approval


async def initiate_refund_tool(
    db: AsyncSession,
    order_number: str,
    reason: str,
    call_sid: str = "",
    tenant_id: str = DEFAULT_TENANT_ID,
) -> tuple[str, bool]:
    """Backward-compatible alias for create_return_request."""
    return await create_return_request(db, order_number, reason, call_sid, tenant_id=tenant_id)


async def check_refund_status(
    db: AsyncSession, order_number: str, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """Tool 13: Look up latest verified refund transaction status for an order."""
    order = await business_service.get_order_by_number(db, order_number, tenant_id=tenant_id)
    if order is None:
        return f"Order {order_number} was not found."
    res = await db.execute(
        select(RefundTransaction)
        .where(RefundTransaction.tenant_id == tenant_id, RefundTransaction.order_id == order.id)
        .order_by(RefundTransaction.created_at.desc())
    )
    refund = res.scalars().first()
    if refund is None:
        return f"No refund request exists yet for {order.order_number}."
    return (
        f"Refund #{refund.id} for {order.order_number} (Rs.{refund.amount:.0f}): "
        f"status={refund.status}, note='{refund.reviewer_note}'."
    )


async def create_support_ticket(
    db: AsyncSession,
    customer_id_or_phone: str | int,
    issue: str,
    category: str = "general",
    priority: str = "medium",
    order_number: str = "",
    call_sid: str = "",
    tenant_id: str = DEFAULT_TENANT_ID,
) -> str:
    """Tool 14: Open a verified tenant SupportTicket linked to the customer."""
    customer = None
    if isinstance(customer_id_or_phone, int) or str(customer_id_or_phone).isdigit():
        customer = await db.scalar(
            select(Customer).where(
                Customer.id == int(customer_id_or_phone), Customer.tenant_id == tenant_id
            )
        )
    if customer is None:
        customer = await business_service.get_customer_by_phone(
            db, str(customer_id_or_phone), tenant_id=tenant_id
        )
    if customer is None:
        return "Could not create ticket because customer profile was not found."

    call_rec = (
        await db.scalar(
            select(CallRecord).where(CallRecord.call_sid == call_sid, CallRecord.tenant_id == tenant_id)
        )
        if call_sid
        else None
    )
    _, msg, _ = await ticket_service.create_ticket(
        db,
        tenant_id=tenant_id,
        customer_id=customer.id,
        subject=issue[:160],
        category=category,
        priority=priority,
        order_number=order_number,
        call_id=call_rec.id if call_rec else None,
        initial_message=issue,
        sender_type="ai",
        sender_name="ShopEase AI",
    )
    return msg


async def transfer_to_human(
    db: AsyncSession,
    call_sid: str,
    reason: str = "Caller requested human escalation",
    tenant_id: str = DEFAULT_TENANT_ID,
) -> str:
    """Tool 15: Mark active call for human handoff and notify tenant operators."""
    if call_sid:
        call_rec = await db.scalar(
            select(CallRecord).where(CallRecord.call_sid == call_sid, CallRecord.tenant_id == tenant_id)
        )
        if call_rec is not None:
            call_rec.handoff_required = True
            call_rec.resolved_by_ai = False
            call_rec.handoff_reason = reason[:255]
    db.add(
        Notification(
            tenant_id=tenant_id,
            title=f"Human handoff triggered ({call_sid or 'live call'})",
            message=reason[:500],
        )
    )
    await business_service.record_audit_log(
        db,
        tenant_id=tenant_id,
        actor_name="escalation_agent",
        action="call.transferred_to_human",
        resource_type="call",
        resource_id=call_sid or "unknown",
    )
    await db.commit()
    return f"Call escalation registered for {call_sid or 'active session'}: {reason}"


async def search_knowledge_base_tool(
    db: AsyncSession, query: str, tenant_id: str = DEFAULT_TENANT_ID
) -> str:
    """RAG Tool: Search uploaded PDFs, FAQs, and store policies with source citations."""
    result = await rag_service.search_knowledge(db, tenant_id=tenant_id, query=query, top_k=3)
    hits = result.get("hits", [])
    if not hits:
        return "No matching policy document found in the Knowledge Base."
    formatted = [
        f"[Source: {h['title']} ({h['doc_type']})]: {h['snippet']}"
        for h in hits
    ]
    return " | ".join(formatted)
