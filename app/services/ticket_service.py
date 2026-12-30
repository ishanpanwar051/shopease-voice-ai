"""Tenant-isolated Support Ticket & Escalation workflow service."""

import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Customer, Notification, Order, SupportTicket, TicketMessage
from app.services import business_service


async def list_tickets(
    db: AsyncSession,
    tenant_id: str,
    status: str = "",
    priority: str = "",
) -> list[dict[str, object]]:
    """List tenant-scoped support tickets newest first."""
    stmt = (
        select(SupportTicket, Customer)
        .join(Customer, SupportTicket.customer_id == Customer.id)
        .where(SupportTicket.tenant_id == tenant_id)
    )
    if status.strip():
        stmt = stmt.where(SupportTicket.status == status.strip())
    if priority.strip():
        stmt = stmt.where(SupportTicket.priority == priority.strip())

    res = await db.execute(stmt.order_by(SupportTicket.created_at.desc(), SupportTicket.id.desc()))
    return [
        {
            "id": t.id,
            "ticket_number": t.ticket_number,
            "customer_id": t.customer_id,
            "customer_name": cust.name,
            "customer_phone": cust.phone,
            "subject": t.subject,
            "category": t.category,
            "priority": t.priority,
            "status": t.status,
            "assigned_to_user_id": t.assigned_to_user_id,
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        }
        for t, cust in res.all()
    ]


async def create_ticket(
    db: AsyncSession,
    tenant_id: str,
    customer_id: int,
    subject: str,
    category: str = "general",
    priority: str = "medium",
    order_number: str = "",
    call_id: int | None = None,
    initial_message: str = "",
    sender_type: str = "ai",
    sender_name: str = "ShopEase AI",
) -> tuple[bool, str, SupportTicket | None]:
    """Create a tenant-scoped SupportTicket with initial conversation note and alert."""
    customer = await db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.tenant_id == tenant_id)
    )
    if customer is None:
        return False, "Customer not found in this workspace.", None

    order_id: int | None = None
    if order_number.strip():
        order = await business_service.get_order_by_number(db, order_number, tenant_id=tenant_id)
        if order is not None:
            order_id = order.id

    ticket_num = f"TKT-{uuid.uuid4().hex[:6].upper()}"
    ticket = SupportTicket(
        tenant_id=tenant_id,
        ticket_number=ticket_num,
        customer_id=customer.id,
        order_id=order_id,
        call_id=call_id,
        subject=subject.strip()[:200],
        category=category.strip() or "general",
        priority=priority.strip() or "medium",
        status="open",
    )
    db.add(ticket)
    await db.flush()

    if initial_message.strip():
        db.add(
            TicketMessage(
                tenant_id=tenant_id,
                ticket_id=ticket.id,
                sender_type=sender_type,
                sender_name=sender_name,
                message=initial_message.strip(),
                is_internal_note=False,
            )
        )

    if ticket.priority in {"high", "urgent", "critical"}:
        label = "Critical priority ticket" if ticket.priority == "critical" else "High-priority ticket"
        db.add(
            Notification(
                tenant_id=tenant_id,
                title=f"{label} {ticket.ticket_number}",
                message=f"{customer.name}: {ticket.subject}",
            )
        )

    await business_service.record_audit_log(
        db,
        tenant_id=tenant_id,
        actor_name=sender_name,
        action="ticket.created",
        resource_type="support_ticket",
        resource_id=ticket.ticket_number,
    )
    await business_service.record_usage(db, tenant_id=tenant_id, metric_name="tickets_created", quantity=1.0)
    await db.commit()
    await db.refresh(ticket)
    return True, f"Support ticket {ticket.ticket_number} created ({ticket.priority} priority).", ticket


async def get_ticket_detail(
    db: AsyncSession, tenant_id: str, ticket_id: int
) -> dict[str, object] | None:
    """Return full tenant-scoped SupportTicket and conversation timeline."""
    res = await db.execute(
        select(SupportTicket)
        .options(selectinload(SupportTicket.messages))
        .where(SupportTicket.id == ticket_id, SupportTicket.tenant_id == tenant_id)
    )
    ticket = res.scalar_one_or_none()
    if ticket is None:
        return None

    cust = await db.scalar(
        select(Customer).where(Customer.id == ticket.customer_id, Customer.tenant_id == tenant_id)
    )
    order = (
        await db.scalar(select(Order).where(Order.id == ticket.order_id, Order.tenant_id == tenant_id))
        if ticket.order_id
        else None
    )
    return {
        "id": ticket.id,
        "ticket_number": ticket.ticket_number,
        "subject": ticket.subject,
        "category": ticket.category,
        "priority": ticket.priority,
        "status": ticket.status,
        "assigned_to_user_id": ticket.assigned_to_user_id,
        "order_number": order.order_number if order else "",
        "customer": {
            "id": cust.id,
            "name": cust.name,
            "phone": cust.phone,
            "email": cust.email,
        }
        if cust
        else None,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
        "messages": [
            {
                "id": m.id,
                "sender_type": m.sender_type,
                "sender_name": m.sender_name,
                "message": m.message,
                "is_internal_note": m.is_internal_note,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in ticket.messages
        ],
    }


async def add_ticket_message(
    db: AsyncSession,
    tenant_id: str,
    ticket_id: int,
    message: str,
    sender_type: str = "agent",
    sender_name: str = "Support Agent",
    is_internal_note: bool = False,
) -> tuple[bool, str, TicketMessage | None]:
    """Append a reply or internal note to a tenant support ticket."""
    ticket = await db.scalar(
        select(SupportTicket).where(SupportTicket.id == ticket_id, SupportTicket.tenant_id == tenant_id)
    )
    if ticket is None:
        return False, "Ticket not found.", None

    entry = TicketMessage(
        tenant_id=tenant_id,
        ticket_id=ticket.id,
        sender_type=sender_type,
        sender_name=sender_name,
        message=message.strip(),
        is_internal_note=is_internal_note,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return True, "Message appended.", entry


async def update_ticket(
    db: AsyncSession,
    tenant_id: str,
    ticket_id: int,
    status: str | None = None,
    priority: str | None = None,
    assigned_to_user_id: str | None = None,
    actor_name: str = "system",
) -> tuple[bool, str, SupportTicket | None]:
    """Update ticket status, priority, or assignee strictly within tenant."""
    ticket = await db.scalar(
        select(SupportTicket).where(SupportTicket.id == ticket_id, SupportTicket.tenant_id == tenant_id)
    )
    if ticket is None:
        return False, "Ticket not found.", None

    if status:
        ticket.status = status.strip()
    if priority:
        ticket.priority = priority.strip()
    if assigned_to_user_id is not None:
        ticket.assigned_to_user_id = assigned_to_user_id or None

    await business_service.record_audit_log(
        db,
        tenant_id=tenant_id,
        actor_name=actor_name,
        action="ticket.updated",
        resource_type="support_ticket",
        resource_id=ticket.ticket_number,
    )
    await db.commit()
    await db.refresh(ticket)
    return True, f"Ticket {ticket.ticket_number} updated.", ticket
