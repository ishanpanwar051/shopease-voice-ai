"""Multi-tenant demo store seed data (ShopEase Demo Store workspace)."""

import json
import logging
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import (
    DEFAULT_TENANT_ID,
    AgentConfiguration,
    CallRecord,
    CallSummary,
    CallTranscript,
    Customer,
    KnowledgeDocument,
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
    Tenant,
    TenantMember,
    TicketMessage,
    UsageRecord,
    User,
)
from app.services.auth_service import hash_password

logger = logging.getLogger(__name__)


async def seed_initial_data(db: AsyncSession) -> None:
    """
    Populate the default ShopEase Demo Store tenant, admin user (from .env),
    products with verified reviews, customers, orders, shipments, and KB policies
    when the workspace does not yet exist.
    """
    settings = get_settings()

    # 1. Ensure default demo tenant exists
    tenant = await db.scalar(select(Tenant).where(Tenant.id == DEFAULT_TENANT_ID))
    if tenant is None:
        tenant = Tenant(
            id=DEFAULT_TENANT_ID,
            name="ShopEase Demo Store",
            slug="shopease-demo",
            plan="growth",
            status="active",
        )
        db.add(tenant)
        await db.flush()
        db.add(AgentConfiguration(tenant_id=tenant.id, business_name=tenant.name))
        db.add(
            Subscription(
                tenant_id=tenant.id,
                plan_name="growth",
                monthly_call_limit=2500,
                monthly_ticket_limit=5000,
            )
        )

    # 2. Seed default Platform Admin / workspace operator user if configured in .env
    if settings.admin_default_username.strip() and settings.admin_default_password.strip():
        uname = settings.admin_default_username.strip()
        user = await db.scalar(select(User).where(User.username == uname))
        if user is None:
            user = User(
                username=uname,
                email=f"{uname}@shopease.local",
                full_name="ShopEase Platform Admin",
                hashed_password=hash_password(settings.admin_default_password.strip()),
                role="super_admin",
                is_active=True,
            )
            db.add(user)
            await db.flush()
            db.add(
                TenantMember(
                    tenant_id=tenant.id,
                    user_id=user.id,
                    role="super_admin",
                    is_available=True,
                )
            )
            logger.info("Seeded default platform admin user '%s' for ShopEase Demo Store.", uname)
        elif user.role == "owner":
            user.role = "super_admin"
            tm = await db.scalar(
                select(TenantMember).where(
                    TenantMember.tenant_id == tenant.id, TenantMember.user_id == user.id
                )
            )
            if tm is not None and tm.role == "owner":
                tm.role = "super_admin"

    # 3. Seed products + verified reviews if demo catalog is empty
    product_count = await db.scalar(
        select(func.count(Product.id)).where(Product.tenant_id == tenant.id)
    )
    if not product_count:
        sonic = Product(
            tenant_id=tenant.id,
            sku="SHP-AUD-101",
            name="ShopEase SonicPods Pro ANC Earbuds",
            category="Audio",
            price=2499.0,
            stock_qty=42,
            description="Active noise cancellation wireless earbuds with 36-hour battery backup and USB-C fast charging.",
            specifications_json=json.dumps({"bluetooth": "5.3", "battery": "36 hrs", "water_resistance": "IPX5"}),
            return_window_days=7,
            warranty_info="1 Year Replacement Warranty",
            avg_rating=4.5,
            review_count=2,
        )
        watch = Product(
            tenant_id=tenant.id,
            sku="SHP-WTC-202",
            name="PulseFit AMOLED Smartwatch",
            category="Wearables",
            price=3499.0,
            stock_qty=18,
            description="1.43-inch AMOLED display, Bluetooth calling, SpO2 tracking, IP68 water resistance.",
            specifications_json=json.dumps({"display": "1.43 AMOLED", "battery": "7 days", "rating": "IP68"}),
            return_window_days=7,
            warranty_info="1 Year Manufacturer Warranty",
            avg_rating=4.0,
            review_count=2,
        )
        kbd = Product(
            tenant_id=tenant.id,
            sku="SHP-KBD-303",
            name="AeroType Mechanical Wireless Keyboard",
            category="Accessories",
            price=1799.0,
            stock_qty=25,
            description="Compact 75% hot-swappable tactile keyboard supporting Windows and Mac dual connectivity.",
            specifications_json=json.dumps({"layout": "75%", "connectivity": "2.4GHz + Bluetooth + USB-C"}),
            return_window_days=10,
            warranty_info="1 Year Carry-in Warranty",
            avg_rating=4.8,
            review_count=1,
        )
        chg = Product(
            tenant_id=tenant.id,
            sku="SHP-CHG-404",
            name="VoltBoost 65W GaN Fast Charger",
            category="Power",
            price=1299.0,
            stock_qty=60,
            description="Dual USB-C + USB-A 65W GaN adapter suitable for laptops, tablets, and smartphones.",
            specifications_json=json.dumps({"output": "65W PD 3.0", "ports": "2x USB-C, 1x USB-A"}),
            return_window_days=7,
            warranty_info="6 Months Warranty",
            avg_rating=4.6,
            review_count=1,
        )
        db.add_all([sonic, watch, kbd, chg])
        await db.flush()

        db.add_all(
            [
                ProductReview(
                    tenant_id=tenant.id,
                    product_id=sonic.id,
                    customer_name="Rohan M.",
                    rating=5,
                    title="Great ANC and battery life",
                    comment="Noise cancellation blocks metro noise well and battery easily lasts 4 days.",
                    verified_purchase=True,
                ),
                ProductReview(
                    tenant_id=tenant.id,
                    product_id=sonic.id,
                    customer_name="Neha K.",
                    rating=4,
                    title="Good sound, mic is average outdoors",
                    comment="Audio clarity is crisp; mic struggles slightly in heavy wind.",
                    reported_issue="Mild mic pickup noise in windy outdoors",
                    verified_purchase=True,
                ),
                ProductReview(
                    tenant_id=tenant.id,
                    product_id=watch.id,
                    customer_name="Priya N.",
                    rating=5,
                    title="Bright AMOLED screen",
                    comment="Very readable in sunlight and calling audio is clear.",
                    verified_purchase=True,
                ),
                ProductReview(
                    tenant_id=tenant.id,
                    product_id=watch.id,
                    customer_name="Vikram S.",
                    rating=3,
                    title="Battery drops faster with always-on display",
                    comment="Lasts 3 days with AOD enabled instead of 7 days.",
                    reported_issue="Higher battery drain when Always-On Display is enabled",
                    verified_purchase=True,
                ),
                ProductReview(
                    tenant_id=tenant.id,
                    product_id=kbd.id,
                    customer_name="Ananya D.",
                    rating=5,
                    title="Smooth typing feel",
                    comment="Switches feel crisp and switching between laptop and Mac is instant.",
                    verified_purchase=True,
                ),
                ProductReview(
                    tenant_id=tenant.id,
                    product_id=chg.id,
                    customer_name="Amit V.",
                    rating=5,
                    title="Compact and fast",
                    comment="Charges my MacBook Air and phone together without heating much.",
                    verified_purchase=True,
                ),
            ]
        )

    # 4. Seed demo customers, orders, items & shipments
    customer_count = await db.scalar(
        select(func.count(Customer.id)).where(Customer.tenant_id == tenant.id)
    )
    if not customer_count:
        now = datetime.now(timezone.utc)
        rahul = Customer(
            tenant_id=tenant.id,
            external_customer_id="CUST-101",
            name="Rahul Sharma",
            phone="+919876543210",
            email="rahul.sharma@example.com",
            preferred_language="hi-IN",
        )
        priya = Customer(
            tenant_id=tenant.id,
            external_customer_id="CUST-102",
            name="Priya Nair",
            phone="+919811223344",
            email="priya.nair@example.com",
            preferred_language="en-IN",
        )
        amit = Customer(
            tenant_id=tenant.id,
            external_customer_id="CUST-103",
            name="Amit Verma",
            phone="+919900112233",
            email="amit.verma@example.com",
            preferred_language="hi-IN",
        )
        db.add_all([rahul, priya, amit])
        await db.flush()

        ord1 = Order(
            tenant_id=tenant.id,
            order_number="ORD-1001",
            customer_id=rahul.id,
            status="in_transit",
            payment_status="paid",
            total_amount=2499.0,
            items_summary="1x ShopEase SonicPods Pro ANC Earbuds",
            delivery_date=(now + timedelta(days=2)).strftime("%Y-%m-%d"),
            delivery_slot="10:00 AM - 02:00 PM",
            shipping_address="B-42, Sector 62, Noida, UP 201301",
        )
        ord2 = Order(
            tenant_id=tenant.id,
            order_number="ORD-1002",
            customer_id=priya.id,
            status="delivered",
            payment_status="paid",
            total_amount=3499.0,
            items_summary="1x PulseFit AMOLED Smartwatch",
            delivery_date=(now - timedelta(days=2)).strftime("%Y-%m-%d"),
            delivery_slot="02:00 PM - 06:00 PM",
            shipping_address="14, Indiranagar 100 Feet Rd, Bengaluru 560038",
            delivered_at=now - timedelta(days=2),
        )
        ord3 = Order(
            tenant_id=tenant.id,
            order_number="ORD-1003",
            customer_id=amit.id,
            status="delivered",
            payment_status="paid",
            total_amount=1299.0,
            items_summary="1x VoltBoost 65W GaN Fast Charger",
            delivery_date=(now - timedelta(days=3)).strftime("%Y-%m-%d"),
            delivery_slot="10:00 AM - 02:00 PM",
            shipping_address="208, Malviya Nagar, Jaipur 302017",
            delivered_at=now - timedelta(days=3),
        )
        db.add_all([ord1, ord2, ord3])
        await db.flush()

        db.add_all(
            [
                OrderItem(tenant_id=tenant.id, order_id=ord1.id, product_name="ShopEase SonicPods Pro ANC Earbuds", quantity=1, unit_price=2499.0),
                OrderItem(tenant_id=tenant.id, order_id=ord2.id, product_name="PulseFit AMOLED Smartwatch", quantity=1, unit_price=3499.0),
                OrderItem(tenant_id=tenant.id, order_id=ord3.id, product_name="VoltBoost 65W GaN Fast Charger", quantity=1, unit_price=1299.0),
            ]
        )

        db.add_all(
            [
                Shipment(
                    tenant_id=tenant.id,
                    order_id=ord1.id,
                    tracking_number="BD-99881122",
                    courier_name="BlueDart Express",
                    status="in_transit",
                    current_location="Delhi NCR Sortation Hub",
                    last_location_at=now - timedelta(hours=3),
                    estimated_delivery_date=(now + timedelta(days=2)).strftime("%Y-%m-%d"),
                    is_delayed=False,
                    expedited_available=True,
                    expedited_fee=99.0,
                ),
                Shipment(
                    tenant_id=tenant.id,
                    order_id=ord2.id,
                    tracking_number="DLV-55443322",
                    courier_name="Delhivery",
                    status="delivered",
                    current_location="Bengaluru Indiranagar Hub",
                    last_location_at=now - timedelta(days=2),
                    estimated_delivery_date=(now - timedelta(days=2)).strftime("%Y-%m-%d"),
                    is_delayed=False,
                    expedited_available=False,
                ),
                Shipment(
                    tenant_id=tenant.id,
                    order_id=ord3.id,
                    tracking_number="XB-77665544",
                    courier_name="XpressBees",
                    status="delivered",
                    current_location="Jaipur Malviya Nagar Center",
                    last_location_at=now - timedelta(days=3),
                    estimated_delivery_date=(now - timedelta(days=3)).strftime("%Y-%m-%d"),
                    is_delayed=False,
                    expedited_available=False,
                ),
            ]
        )

    # 5. Seed baseline store knowledge documents for RAG
    kb_count = await db.scalar(
        select(func.count(KnowledgeDocument.id)).where(KnowledgeDocument.tenant_id == tenant.id)
    )
    if not kb_count:
        db.add_all(
            [
                KnowledgeDocument(
                    tenant_id=tenant.id,
                    title="ShopEase Return & Refund Policy",
                    doc_type="policy",
                    filename="return_policy.md",
                    content_text=(
                        "ShopEase offers a 7-day return window from the delivery date for electronics and accessories "
                        "(10 days for keyboards). Items must be unused with original packaging. Refunds up to Rs. 2000 "
                        "are auto-approved after pickup verification; refunds above Rs. 2000 require supervisor approval "
                        "and reflect in 3 to 5 business days."
                    ),
                    chunk_count=1,
                    vector_indexed=True,
                ),
                KnowledgeDocument(
                    tenant_id=tenant.id,
                    title="ShopEase Shipping & Expedited Delivery Policy",
                    doc_type="policy",
                    filename="shipping_policy.md",
                    content_text=(
                        "Standard delivery takes 2 to 5 business days across India with selectable delivery slots: "
                        "09:00 AM - 12:00 PM, 10:00 AM - 02:00 PM, 02:00 PM - 06:00 PM, and 06:00 PM - 09:00 PM. "
                        "Expedited air upgrade is available only when the assigned courier hub marks expedited_available=true."
                    ),
                    chunk_count=1,
                    vector_indexed=True,
                ),
            ]
        )

    if settings.app_env.lower() not in ("test", "testing"):
        await _seed_demo_operations_if_empty(db, tenant)
        await _seed_7day_analytics_series(db, tenant)

    await db.commit()


async def _seed_demo_operations_if_empty(db: AsyncSession, tenant: Tenant) -> None:
    """Populate realistic sample calls, transcripts, tickets, returns & usage for non-test dev dashboards."""
    demo_call_count = await db.scalar(
        select(func.count(CallRecord.id)).where(
            CallRecord.tenant_id == tenant.id,
            CallRecord.call_sid.like("CA_DEMO_%"),
        )
    )
    if demo_call_count:
        return

    rahul = await db.scalar(
        select(Customer).where(Customer.tenant_id == tenant.id, Customer.external_customer_id == "CUST-101")
    )
    priya = await db.scalar(
        select(Customer).where(Customer.tenant_id == tenant.id, Customer.external_customer_id == "CUST-102")
    )
    amit = await db.scalar(
        select(Customer).where(Customer.tenant_id == tenant.id, Customer.external_customer_id == "CUST-103")
    )
    ord1 = await db.scalar(select(Order).where(Order.tenant_id == tenant.id, Order.order_number == "ORD-1001"))
    ord2 = await db.scalar(select(Order).where(Order.tenant_id == tenant.id, Order.order_number == "ORD-1002"))
    if not (rahul and priya and amit and ord1 and ord2):
        return

    now = datetime.now(timezone.utc)
    c1 = CallRecord(
        tenant_id=tenant.id,
        call_sid="CA_DEMO_1001",
        direction="inbound",
        call_purpose="order_support",
        from_number=rahul.phone,
        to_number="+14155550100",
        customer_id=rahul.id,
        status="completed",
        duration_seconds=84,
        resolved_by_ai=True,
        handoff_required=False,
        language="hi-IN",
        recording_consent=True,
        summary="Customer Rahul checked shipment location for ORD-1001; AI confirmed BlueDart Hub Delhi NCR.",
        started_at=now - timedelta(hours=5),
        ended_at=now - timedelta(hours=5) + timedelta(seconds=84),
    )
    c2 = CallRecord(
        tenant_id=tenant.id,
        call_sid="CA_DEMO_1002",
        direction="inbound",
        call_purpose="return_refund",
        from_number=priya.phone,
        to_number="+14155550100",
        customer_id=priya.id,
        status="transferred",
        duration_seconds=132,
        resolved_by_ai=False,
        handoff_required=True,
        handoff_reason="Refund Rs. 3499 exceeds Rs. 2000 auto-approval limit; awaiting manager approval.",
        language="en-IN",
        recording_consent=True,
        summary="Customer Priya requested return for PulseFit AMOLED Smartwatch (ORD-1002); queued for supervisor approval.",
        started_at=now - timedelta(hours=2),
        ended_at=now - timedelta(hours=2) + timedelta(seconds=132),
    )
    c3 = CallRecord(
        tenant_id=tenant.id,
        call_sid="CA_DEMO_1003",
        direction="outbound",
        call_purpose="satisfaction_followup",
        from_number="+14155550100",
        to_number=amit.phone,
        customer_id=amit.id,
        status="completed",
        duration_seconds=56,
        resolved_by_ai=True,
        handoff_required=False,
        language="hi-IN",
        recording_consent=True,
        summary="Outbound feedback call to Amit regarding VoltBoost 65W Charger (ORD-1003); confirmed smooth delivery.",
        started_at=now - timedelta(days=1, hours=3),
        ended_at=now - timedelta(days=1, hours=3) + timedelta(seconds=56),
    )
    db.add_all([c1, c2, c3])
    await db.flush()

    db.add_all(
        [
            CallTranscript(
                tenant_id=tenant.id,
                call_id=c1.id,
                speaker="customer",
                text="Namaste, mera order ORD-1001 abhi kahan pahuncha hai?",
                language="hi-IN",
                confidence=0.96,
            ),
            CallTranscript(
                tenant_id=tenant.id,
                call_id=c1.id,
                speaker="ai",
                agent_name="delivery_agent",
                text="नमस्ते Rahul ji! आपका order ORD-1001 अभी BlueDart Express के Delhi NCR Sortation Hub पर in transit है और estimated delivery 2 दिनों में है।",
                language="hi-IN",
                confidence=0.99,
            ),
            CallTranscript(
                tenant_id=tenant.id,
                call_id=c2.id,
                speaker="customer",
                text="Hi, I received my smartwatch ORD-1002 two days ago and there is a minor strap issue. I would like a refund.",
                language="en-IN",
                confidence=0.95,
            ),
            CallTranscript(
                tenant_id=tenant.id,
                call_id=c2.id,
                speaker="ai",
                agent_name="refund_agent",
                text="I checked ORD-1002 and confirmed it is within the 7-day return window. Because the Rs. 3499 refund exceeds our Rs. 2000 instant threshold, I have submitted it for quick supervisor approval.",
                language="en-IN",
                confidence=0.99,
            ),
            CallTranscript(
                tenant_id=tenant.id,
                call_id=c3.id,
                speaker="ai",
                agent_name="customer_support",
                text="नमस्ते Amit ji, ShopEase से बोल रही हूँ। आपका VoltBoost Charger deliver हो गया था — क्या सब ठीक काम कर रहा है?",
                language="hi-IN",
                confidence=0.99,
            ),
            CallTranscript(
                tenant_id=tenant.id,
                call_id=c3.id,
                speaker="customer",
                text="Haan bilkul badiya chal raha hai, thank you!",
                language="hi-IN",
                confidence=0.97,
            ),
        ]
    )

    db.add_all(
        [
            CallSummary(
                tenant_id=tenant.id,
                call_id=c1.id,
                summary_text=c1.summary,
                primary_intent="delivery_tracking",
                sentiment="positive",
                csat_score=4.8,
                resolution_outcome="ai_resolved",
            ),
            CallSummary(
                tenant_id=tenant.id,
                call_id=c2.id,
                summary_text=c2.summary,
                primary_intent="refund",
                sentiment="neutral",
                csat_score=4.2,
                resolution_outcome="human_escalated",
            ),
            CallSummary(
                tenant_id=tenant.id,
                call_id=c3.id,
                summary_text=c3.summary,
                primary_intent="customer_support",
                sentiment="positive",
                csat_score=4.9,
                resolution_outcome="ai_resolved",
            ),
        ]
    )

    t1 = SupportTicket(
        tenant_id=tenant.id,
        ticket_number="TKT-1001",
        customer_id=priya.id,
        order_id=ord2.id,
        call_id=c2.id,
        subject="Strap replacement / refund approval for ORD-1002",
        category="returns_refunds",
        priority="high",
        status="open",
    )
    t2 = SupportTicket(
        tenant_id=tenant.id,
        ticket_number="TKT-1002",
        customer_id=rahul.id,
        order_id=ord1.id,
        call_id=c1.id,
        subject="Morning slot delivery preference note for ORD-1001",
        category="delivery",
        priority="low",
        status="resolved",
    )
    db.add_all([t1, t2])
    await db.flush()

    db.add_all(
        [
            TicketMessage(
                tenant_id=tenant.id,
                ticket_id=t1.id,
                sender_type="customer",
                sender_name=priya.name,
                message="Requesting refund review for PulseFit AMOLED Smartwatch due to strap clasp defect.",
            ),
            TicketMessage(
                tenant_id=tenant.id,
                ticket_id=t2.id,
                sender_type="agent",
                sender_name="ShopEase AI Voice Agent",
                message="Confirmed 10:00 AM - 02:00 PM delivery slot with BlueDart Express.",
            ),
        ]
    )

    ret = ReturnRequest(
        tenant_id=tenant.id,
        order_id=ord2.id,
        customer_id=priya.id,
        call_sid=c2.call_sid,
        reason="Minor strap defect on PulseFit AMOLED Smartwatch",
        eligibility_checked=True,
        eligibility_note="Delivered 2 days ago — eligible within 7-day electronics return window.",
        status="pending_approval",
    )
    db.add(ret)
    await db.flush()

    db.add(
        RefundTransaction(
            tenant_id=tenant.id,
            return_request_id=ret.id,
            order_id=ord2.id,
            customer_id=priya.id,
            call_sid=c2.call_sid,
            amount=ord2.total_amount,
            reason="Minor strap defect — awaiting manager approval",
            status="pending_approval",
            requires_human_approval=True,
        )
    )

    db.add_all(
        [
            Notification(
                tenant_id=tenant.id,
                channel="dashboard",
                title="Refund Approval Needed",
                message="Order ORD-1002 (Rs. 3499) is waiting for manager review under Returns & Refunds.",
                is_read=False,
            ),
            Notification(
                tenant_id=tenant.id,
                channel="dashboard",
                title="Follow-Up Call Completed",
                message="Satisfaction check call to Amit Verma (ORD-1003) recorded 4.9/5 positive rating.",
                is_read=True,
            ),
        ]
    )

    ym = now.strftime("%Y-%m")
    db.add_all(
        [
            UsageRecord(tenant_id=tenant.id, metric_name="calls_count", quantity=3.0, period_ym=ym),
            UsageRecord(tenant_id=tenant.id, metric_name="tickets_created", quantity=2.0, period_ym=ym),
            UsageRecord(tenant_id=tenant.id, metric_name="automated_followups", quantity=1.0, period_ym=ym),
        ]
    )
    logger.info("Seeded realistic demo calls, tickets, and pending HITL refund for '%s'.", tenant.name)


async def _seed_7day_analytics_series(db: AsyncSession, tenant: Tenant) -> None:
    """Populate a smooth 7-day baseline call distribution for visual analytics charts."""
    exists = await db.scalar(
        select(CallRecord.id).where(
            CallRecord.tenant_id == tenant.id,
            CallRecord.call_sid == "CA_DEMO_1004",
        )
    )
    if exists:
        return

    custs = list(
        (
            await db.execute(
                select(Customer).where(Customer.tenant_id == tenant.id).order_by(Customer.id.asc())
            )
        ).scalars().all()
    )
    if not custs:
        return

    now = datetime.now(timezone.utc)
    # (sid, days_ago, direction, intent, lang, dur, escalated, csat, summary)
    samples = [
        ("CA_DEMO_1004", 6, "inbound", "order_management", "en-IN", 72, False, 4.7, "Confirmed estimated delivery window for ORD-1001."),
        ("CA_DEMO_1005", 6, "outbound", "order_update", "hi-IN", 58, False, 4.8, "Automated dispatch confirmation sent to Rahul Sharma."),
        ("CA_DEMO_1006", 5, "inbound", "product_info", "en-IN", 95, False, 4.9, "Shared SonicPods Pro battery specs, ratings, and 1-year warranty."),
        ("CA_DEMO_1007", 5, "inbound", "delivery_tracking", "hi-IN", 64, False, 4.6, "Provided BlueDart Hub scan location and timestamp."),
        ("CA_DEMO_1008", 5, "outbound", "csat_survey", "en-IN", 49, False, 5.0, "Post-delivery satisfaction check completed cleanly."),
        ("CA_DEMO_1009", 4, "inbound", "customer_support", "hi-IN", 79, False, 4.7, "Answered 7-day electronics return policy using Knowledge Base."),
        ("CA_DEMO_1010", 4, "outbound", "delivery_delay", "en-IN", 67, False, 4.5, "Proactive delivery update shared with customer."),
        ("CA_DEMO_1011", 3, "inbound", "order_management", "en-IN", 88, False, 4.8, "Updated preferred delivery slot to afternoon window."),
        ("CA_DEMO_1012", 3, "inbound", "product_info", "hi-IN", 91, False, 4.7, "Explained PulseFit AMOLED watch water resistance & reviews."),
        ("CA_DEMO_1013", 3, "inbound", "human_handoff", "en-IN", 118, True, 4.1, "Billing invoice correction escalated to live specialist."),
        ("CA_DEMO_1014", 2, "inbound", "delivery_tracking", "hi-IN", 69, False, 4.9, "Verified courier tracking and expedited option availability."),
    ]
    for idx, (sid, days_ago, direction, intent, lang, dur, esc, csat, summary) in enumerate(samples):
        cust = custs[idx % len(custs)]
        started = now - timedelta(days=days_ago, hours=1 + (idx % 4))
        c = CallRecord(
            tenant_id=tenant.id,
            call_sid=sid,
            direction=direction,
            call_purpose=intent,
            from_number=cust.phone if direction == "inbound" else "+14155550100",
            to_number="+14155550100" if direction == "inbound" else cust.phone,
            customer_id=cust.id,
            status="transferred" if esc else "completed",
            duration_seconds=dur,
            resolved_by_ai=not esc,
            handoff_required=esc,
            handoff_reason="Escalated for invoice billing review." if esc else "",
            language=lang,
            recording_consent=True,
            summary=summary,
            started_at=started,
            ended_at=started + timedelta(seconds=dur),
        )
        db.add(c)
        await db.flush()
        db.add_all(
            [
                CallTranscript(
                    tenant_id=tenant.id,
                    call_id=c.id,
                    speaker="customer",
                    text=f"Customer inquiry regarding {intent.replace('_', ' ')}.",
                    language=lang,
                    confidence=0.96,
                    created_at=started + timedelta(seconds=6),
                ),
                CallTranscript(
                    tenant_id=tenant.id,
                    call_id=c.id,
                    speaker="ai",
                    agent_name="human_handoff" if esc else intent,
                    text=summary,
                    language=lang,
                    confidence=0.99,
                    created_at=started + timedelta(seconds=14),
                ),
                CallSummary(
                    tenant_id=tenant.id,
                    call_id=c.id,
                    summary_text=summary,
                    primary_intent=intent,
                    sentiment="neutral" if esc else "positive",
                    csat_score=csat,
                    resolution_outcome="human_escalated" if esc else "ai_resolved",
                    created_at=started + timedelta(seconds=dur),
                ),
            ]
        )

    ym = now.strftime("%Y-%m")
    db.add(UsageRecord(tenant_id=tenant.id, metric_name="calls_count", quantity=float(len(samples)), period_ym=ym))
    logger.info("Seeded 7-day voice call history (%d additional calls) for '%s'.", len(samples), tenant.name)
