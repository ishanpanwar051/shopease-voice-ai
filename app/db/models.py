"""Full 22-table multi-tenant SQLAlchemy 2.0 ORM schema for ShopEase SaaS."""

from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base

DEFAULT_TENANT_ID = "tenant-shopease-demo"


def _utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


def _new_uuid() -> str:
    """Generate a compact UUID4 string."""
    return str(uuid.uuid4())


class Tenant(Base):
    """Multi-tenant e-commerce business workspace."""

    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    plan: Mapped[str] = mapped_column(String(32), default="starter")
    status: Mapped[str] = mapped_column(String(32), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class User(Base):
    """Authenticated platform user (owner, admin, or support agent)."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), default="")
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="org_admin")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=True)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret: Mapped[str] = mapped_column(String(64), default="")
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    oauth_provider: Mapped[str] = mapped_column(String(32), default="")
    oauth_subject: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class UserSession(Base):
    """Server-side active device session supporting revocation and logout-all."""

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    device_label: Mapped[str] = mapped_column(String(160), default="Web Browser")
    ip_address: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(255), default="")
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RefreshTokenRecord(Base):
    """Hashed rotating refresh tokens with family-wide reuse theft revocation."""

    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    session_id: Mapped[str] = mapped_column(ForeignKey("user_sessions.id"), index=True, nullable=False)
    family_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    is_used: Mapped[bool] = mapped_column(Boolean, default=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuthActionToken(Base):
    """Short-lived hashed one-time tokens for email verification & password resets."""

    __tablename__ = "auth_action_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    purpose: Mapped[str] = mapped_column(String(32), index=True, nullable=False)  # verify_email | reset_password
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class LoginAttempt(Base):
    """Login audit history and suspicious IP/device tracking."""

    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    login_identifier: Mapped[str] = mapped_column(String(160), default="")
    ip_address: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(255), default="")
    success: Mapped[bool] = mapped_column(Boolean, default=False)
    suspicious: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class WebAuthnPasskey(Base):
    """Registered WebAuthn/FIDO2 passkey public credential per user."""

    __tablename__ = "webauthn_passkeys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    credential_id: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    public_key_b64: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str] = mapped_column(String(120), default="Security Key")
    sign_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class TenantMember(Base):
    """Membership linking a User to a Tenant with role & handoff availability."""

    __tablename__ = "tenant_members"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", name="uq_tenant_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="agent")  # owner | admin | agent
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    tenant: Mapped["Tenant"] = relationship()
    user: Mapped["User"] = relationship()


class Customer(Base):
    """Tenant-scoped CRM customer profile."""

    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("tenant_id", "phone", name="uq_tenant_customer_phone"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    external_customer_id: Mapped[str] = mapped_column(String(64), default="")
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(160), default="")
    preferred_language: Mapped[str] = mapped_column(String(16), default="en-IN")
    marketing_opt_out: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    orders: Mapped[list["Order"]] = relationship(back_populates="customer", cascade="all, delete-orphan")
    refund_requests: Mapped[list["RefundTransaction"]] = relationship(back_populates="customer")


class Product(Base):
    """Tenant-scoped e-commerce store product."""

    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("tenant_id", "sku", name="uq_tenant_product_sku"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    sku: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    stock_qty: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str] = mapped_column(Text, default="")
    specifications_json: Mapped[str] = mapped_column(Text, default="{}")
    return_window_days: Mapped[int] = mapped_column(Integer, default=7)
    warranty_info: Mapped[str] = mapped_column(String(200), default="1 Year Manufacturer Warranty")
    avg_rating: Mapped[float] = mapped_column(Float, default=0.0)
    review_count: Mapped[int] = mapped_column(Integer, default=0)

    reviews: Mapped[list["ProductReview"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )


class ProductReview(Base):
    """Verified customer product review and quality feedback."""

    __tablename__ = "product_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True, nullable=False)
    customer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(160), default="")
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    reported_issue: Mapped[str] = mapped_column(String(200), default="")
    verified_purchase: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    product: Mapped["Product"] = relationship(back_populates="reviews")


class Order(Base):
    """Tenant-scoped customer order."""

    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "order_number", name="uq_tenant_order_number"),
        Index("ix_orders_tenant_status_created", "tenant_id", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    order_number: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="processing", index=True)
    payment_status: Mapped[str] = mapped_column(String(32), default="paid")
    total_amount: Mapped[float] = mapped_column(Float, nullable=False)
    items_summary: Mapped[str] = mapped_column(String(300), nullable=False)
    delivery_date: Mapped[str] = mapped_column(String(32), default="")
    delivery_slot: Mapped[str] = mapped_column(String(64), default="10:00 AM - 02:00 PM")
    shipping_address: Mapped[str] = mapped_column(String(300), default="")
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    customer: Mapped["Customer"] = relationship(back_populates="orders")
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    shipment: Mapped["Shipment | None"] = relationship(back_populates="order", uselist=False)
    refund_requests: Mapped[list["RefundTransaction"]] = relationship(back_populates="order")


class OrderItem(Base):
    """Line item belonging to an Order."""

    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True, nullable=False)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    product_name: Mapped[str] = mapped_column(String(160), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)

    order: Mapped["Order"] = relationship(back_populates="items")


class Shipment(Base):
    """Courier shipment tracking, delay detection, and expedited delivery confirmation."""

    __tablename__ = "shipments"
    __table_args__ = (UniqueConstraint("tenant_id", "tracking_number", name="uq_tenant_tracking_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True, index=True, nullable=False)
    tracking_number: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    courier_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="in_transit", index=True)
    current_location: Mapped[str] = mapped_column(String(160), default="")
    last_location_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    estimated_delivery_date: Mapped[str] = mapped_column(String(32), default="")
    is_delayed: Mapped[bool] = mapped_column(Boolean, default=False)
    delay_reason: Mapped[str] = mapped_column(String(255), default="")
    expedited_available: Mapped[bool] = mapped_column(Boolean, default=False)
    expedited_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    expedited_fee: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)

    order: Mapped["Order"] = relationship(back_populates="shipment")


class CallRecord(Base):
    """Tenant-scoped phone or LiveKit voice call record."""

    __tablename__ = "calls"
    __table_args__ = (
        Index("ix_calls_tenant_started", "tenant_id", "started_at"),
        Index("ix_calls_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    call_sid: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    direction: Mapped[str] = mapped_column(String(16), default="inbound", index=True)
    call_purpose: Mapped[str] = mapped_column(String(48), default="support")
    from_number: Mapped[str] = mapped_column(String(32), default="")
    to_number: Mapped[str] = mapped_column(String(32), default="")
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="in_progress", index=True)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    ai_turns: Mapped[int] = mapped_column(Integer, default=0)
    avg_latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    resolved_by_ai: Mapped[bool] = mapped_column(Boolean, default=True)
    handoff_required: Mapped[bool] = mapped_column(Boolean, default=False)
    handoff_reason: Mapped[str] = mapped_column(String(255), default="")
    assigned_agent_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    language: Mapped[str] = mapped_column(String(16), default="en-IN")
    recording_consent: Mapped[bool] = mapped_column(Boolean, default=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    transcripts: Mapped[list["CallTranscript"]] = relationship(
        back_populates="call",
        cascade="all, delete-orphan",
        order_by="CallTranscript.id",
    )
    structured_summary: Mapped["CallSummary | None"] = relationship(
        back_populates="call", uselist=False, cascade="all, delete-orphan"
    )


class CallTranscript(Base):
    """Individual utterance inside a voice call."""

    __tablename__ = "call_transcripts"
    __table_args__ = (Index("ix_transcripts_tenant_call_created", "tenant_id", "call_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id"), index=True, nullable=False)
    speaker: Mapped[str] = mapped_column(String(16), nullable=False)
    agent_name: Mapped[str] = mapped_column(String(64), default="supervisor")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="en-IN")
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    call: Mapped["CallRecord"] = relationship(back_populates="transcripts")


class CallSummary(Base):
    """Structured AI post-call analytics summary (sentiment, CSAT, intent)."""

    __tablename__ = "call_summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id"), unique=True, index=True, nullable=False)
    summary_text: Mapped[str] = mapped_column(Text, default="")
    primary_intent: Mapped[str] = mapped_column(String(64), default="customer_support", index=True)
    sentiment: Mapped[str] = mapped_column(String(24), default="neutral")  # positive | neutral | negative
    csat_score: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1..5
    resolution_outcome: Mapped[str] = mapped_column(String(32), default="resolved")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    call: Mapped["CallRecord"] = relationship(back_populates="structured_summary")


class SupportTicket(Base):
    """Customer support ticket created by AI or support staff."""

    __tablename__ = "support_tickets"
    __table_args__ = (
        Index("ix_tickets_tenant_status_priority", "tenant_id", "status", "priority"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    ticket_number: Mapped[str] = mapped_column(String(40), unique=True, index=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True, nullable=False)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), nullable=True)
    call_id: Mapped[int | None] = mapped_column(ForeignKey("calls.id"), nullable=True)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="general")
    priority: Mapped[str] = mapped_column(String(24), default="medium")  # low | medium | high | urgent
    status: Mapped[str] = mapped_column(String(32), default="open", index=True)
    assigned_to_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)

    messages: Mapped[list["TicketMessage"]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan", order_by="TicketMessage.id"
    )


class TicketMessage(Base):
    """Message or internal note inside a SupportTicket."""

    __tablename__ = "ticket_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    ticket_id: Mapped[int] = mapped_column(ForeignKey("support_tickets.id"), index=True, nullable=False)
    sender_type: Mapped[str] = mapped_column(String(24), default="agent")  # customer | ai | agent
    sender_name: Mapped[str] = mapped_column(String(120), default="ShopEase AI")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_internal_note: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    ticket: Mapped["SupportTicket"] = relationship(back_populates="messages")


class ReturnRequest(Base):
    """Product return workflow request."""

    __tablename__ = "return_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True, nullable=False)
    call_sid: Mapped[str] = mapped_column(String(64), default="")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    eligibility_checked: Mapped[bool] = mapped_column(Boolean, default=True)
    eligibility_note: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(32), default="requested", index=True)
    reviewed_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)


class RefundTransaction(Base):
    """Authorized refund transaction with human-in-the-loop approval support."""

    __tablename__ = "refund_transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    return_request_id: Mapped[int | None] = mapped_column(ForeignKey("return_requests.id"), nullable=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True, nullable=False)
    call_sid: Mapped[str] = mapped_column(String(64), default="")
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending_approval", index=True)
    requires_human_approval: Mapped[bool] = mapped_column(Boolean, default=True)
    reviewed_by: Mapped[str] = mapped_column(String(64), default="")
    reviewer_note: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)

    order: Mapped["Order"] = relationship(back_populates="refund_requests")
    customer: Mapped["Customer"] = relationship(back_populates="refund_requests")


class KnowledgeDocument(Base):
    """Uploaded business policy, FAQ, manual, or PDF document indexed for RAG."""

    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(48), default="faq")  # policy | manual | faq | warranty
    filename: Mapped[str] = mapped_column(String(200), default="")
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, default=1)
    vector_indexed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class AgentConfiguration(Base):
    """Per-tenant AI voice agent settings, compliance hours, and voice profile."""

    __tablename__ = "agent_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), unique=True, index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    business_name: Mapped[str] = mapped_column(String(160), default="ShopEase Store")
    agent_name: Mapped[str] = mapped_column(String(80), default="ShopEase AI")
    greeting_en: Mapped[str] = mapped_column(
        Text, default="Namaste! You are speaking with the ShopEase AI assistant. How can I help you today?"
    )
    greeting_hi: Mapped[str] = mapped_column(
        Text, default="नमस्ते! मैं शॉप-ईज़ से आपका एआई असिस्टेंट बोल रहा हूँ। बताइए, आज मैं आपकी क्या मदद कर सकता हूँ?"
    )
    voice_provider: Mapped[str] = mapped_column(String(32), default="elevenlabs")
    voice_id: Mapped[str] = mapped_column(String(64), default="EXAVITQu4vr4xnSDxMaL")
    llm_provider: Mapped[str] = mapped_column(String(32), default="gemini")
    llm_model: Mapped[str] = mapped_column(String(64), default="gemini-3.1-flash-lite")
    supported_languages: Mapped[str] = mapped_column(String(64), default="en-IN,hi-IN")
    calling_hours_start: Mapped[str] = mapped_column(String(8), default="09:00")
    calling_hours_end: Mapped[str] = mapped_column(String(8), default="21:00")
    timezone: Mapped[str] = mapped_column(String(48), default="Asia/Kolkata")
    inbound_phone_number: Mapped[str] = mapped_column(String(32), default="", index=True)
    require_recording_consent: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)


class Notification(Base):
    """Tenant notification center alerts (escalations, refund approvals, delay alerts)."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    channel: Mapped[str] = mapped_column(String(32), default="in_app")
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class AuditLog(Base):
    """Security & compliance audit trail per tenant."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(120), default="system")
    action: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), default="")
    resource_id: Mapped[str] = mapped_column(String(64), default="")
    details_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class Subscription(Base):
    """Tenant SaaS billing subscription plan."""

    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), unique=True, index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    plan_name: Mapped[str] = mapped_column(String(32), default="starter")  # starter | growth | enterprise
    status: Mapped[str] = mapped_column(String(32), default="active")
    monthly_call_limit: Mapped[int] = mapped_column(Integer, default=500)
    monthly_ticket_limit: Mapped[int] = mapped_column(Integer, default=1000)
    renews_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class UsageRecord(Base):
    """Metered SaaS usage events per tenant and month."""

    __tablename__ = "usage_records"
    __table_args__ = (Index("ix_usage_tenant_period_metric", "tenant_id", "period_ym", "metric_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    metric_name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    quantity: Mapped[float] = mapped_column(Float, default=1.0)
    period_ym: Mapped[str] = mapped_column(String(7), index=True, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class MLDatasetVersion(Base):
    """Versioned dataset provenance & SHA-256 manifest for reproducible ML training."""

    __tablename__ = "ml_dataset_versions"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_ml_dataset_name_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    source_type: Mapped[str] = mapped_column(String(48), default="synthetic_experimental")
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    sha256_hash: Mapped[str] = mapped_column(String(64), default="")
    file_path: Mapped[str] = mapped_column(String(255), default="")
    schema_json: Mapped[str] = mapped_column(Text, default="{}")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class MLModelRegistry(Base):
    """Tracked ML model registry with explicit human approval gate before production promotion."""

    __tablename__ = "ml_model_registry"
    __table_args__ = (
        Index("ix_ml_model_task_status", "task_name", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_name: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(48), nullable=False)
    mlflow_run_id: Mapped[str] = mapped_column(String(64), default="")
    artifact_path: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(32), default="candidate", index=True)
    dataset_version_id: Mapped[int | None] = mapped_column(ForeignKey("ml_dataset_versions.id"), nullable=True)
    dataset_source: Mapped[str] = mapped_column(String(48), default="synthetic_experimental")
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    feature_schema_json: Mapped[str] = mapped_column(Text, default="{}")
    is_experimental: Mapped[bool] = mapped_column(Boolean, default=True)
    approved_by: Mapped[str] = mapped_column(String(120), default="")
    approval_note: Mapped[str] = mapped_column(String(255), default="")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class ChurnPrediction(Base):
    """Tenant-isolated customer churn probability, SHAP explanation & retention recommendation."""

    __tablename__ = "churn_predictions"
    __table_args__ = (
        Index("ix_churn_tenant_customer_time", "tenant_id", "customer_id", "predicted_at"),
        Index("ix_churn_tenant_risk", "tenant_id", "risk_category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True, nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), default="")
    dataset_source: Mapped[str] = mapped_column(String(48), default="synthetic_experimental")
    churn_probability: Mapped[float] = mapped_column(Float, nullable=False)
    risk_category: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    top_reasons_json: Mapped[str] = mapped_column(Text, default="[]")
    recommended_action: Mapped[str] = mapped_column(Text, default="")
    feature_snapshot_json: Mapped[str] = mapped_column(Text, default="{}")
    predicted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, index=True)


class SentimentPrediction(Base):
    """Tenant-isolated multilingual sentiment, emotion & urgency prediction log."""

    __tablename__ = "sentiment_predictions"
    __table_args__ = (
        Index("ix_sentiment_tenant_created", "tenant_id", "created_at"),
        Index("ix_sentiment_tenant_label", "tenant_id", "sentiment"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    source_type: Mapped[str] = mapped_column(String(32), default="manual")
    source_id: Mapped[str] = mapped_column(String(64), default="")
    text_preview: Mapped[str] = mapped_column(String(300), default="")
    language: Mapped[str] = mapped_column(String(16), default="en-IN")
    sentiment: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    emotion: Mapped[str] = mapped_column(String(24), default="neutral")
    urgency: Mapped[str] = mapped_column(String(16), default="low")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    model_version: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, index=True)


class TicketPriorityPrediction(Base):
    """Tenant-isolated ML ticket priority suggestion & explainability log."""

    __tablename__ = "ticket_priority_predictions"
    __table_args__ = (
        Index("ix_tkt_prio_tenant_created", "tenant_id", "created_at"),
        Index("ix_tkt_prio_tenant_class", "tenant_id", "predicted_priority"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), index=True, nullable=False, default=DEFAULT_TENANT_ID
    )
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("support_tickets.id"), nullable=True, index=True)
    predicted_priority: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    probabilities_json: Mapped[str] = mapped_column(Text, default="{}")
    top_features_json: Mapped[str] = mapped_column(Text, default="[]")
    escalate_recommended: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    model_version: Mapped[str] = mapped_column(String(64), default="")
    dataset_source: Mapped[str] = mapped_column(String(48), default="synthetic_experimental")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, index=True)


class MLDriftReport(Base):
    """Data drift monitoring snapshot (PSI / KS-test / Evidently)."""

    __tablename__ = "ml_drift_reports"
    __table_args__ = (Index("ix_drift_task_created", "task_name", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_name: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    reference_dataset_version: Mapped[str] = mapped_column(String(64), default="")
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    overall_drift_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    drift_share: Mapped[float] = mapped_column(Float, default=0.0)
    feature_drifts_json: Mapped[str] = mapped_column(Text, default="{}")
    report_engine: Mapped[str] = mapped_column(String(32), default="psi_ks")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, index=True)


class RAGEvalRun(Base):
    """Historical RAG evaluation metrics comparing retrieval configs & versions."""

    __tablename__ = "rag_eval_runs"
    __table_args__ = (Index("ix_rag_eval_config_created", "config_name", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_name: Mapped[str] = mapped_column(String(120), nullable=False)
    config_name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(64), default="rag_eval_v2")
    num_cases: Mapped[int] = mapped_column(Integer, default=0)
    precision_at_k: Mapped[float] = mapped_column(Float, default=0.0)
    recall_at_k: Mapped[float] = mapped_column(Float, default=0.0)
    mrr: Mapped[float] = mapped_column(Float, default=0.0)
    ndcg_at_k: Mapped[float] = mapped_column(Float, default=0.0)
    context_precision: Mapped[float] = mapped_column(Float, default=0.0)
    context_recall: Mapped[float] = mapped_column(Float, default=0.0)
    faithfulness: Mapped[float] = mapped_column(Float, default=0.0)
    answer_relevancy: Mapped[float] = mapped_column(Float, default=0.0)
    hallucination_risk_rate: Mapped[float] = mapped_column(Float, default=0.0)
    failures_json: Mapped[str] = mapped_column(Text, default="[]")
    per_case_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, index=True)


# Compatibility aliases for existing Phase 1-7 imports
AdminUser = User
RefundRequest = RefundTransaction
Call = CallRecord
