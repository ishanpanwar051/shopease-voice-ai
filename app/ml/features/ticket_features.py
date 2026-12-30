"""Shared ticket priority feature schema & context extraction."""

from __future__ import annotations

TICKET_TEXT_COL = "message_text"
TICKET_NUM_COLS = [
    "sentiment_score",
    "delivery_delay_days",
    "previous_complaints",
    "order_value",
    "customer_order_count",
]
TICKET_CAT_COLS = ["order_status", "refund_status", "language"]
TICKET_VALID_ORDER_STATUSES = ("processing", "in_transit", "delayed", "delivered", "cancelled")
TICKET_VALID_REFUND_STATUSES = ("none", "pending_approval", "approved", "rejected", "stuck")


def normalize_order_status(raw: str) -> str:
    key = (raw or "").strip().lower()
    if key in TICKET_VALID_ORDER_STATUSES:
        return key
    if key in {"canceled"}:
        return "cancelled"
    if key in {"shipped", "out_for_delivery"}:
        return "in_transit"
    return "processing"


def normalize_refund_status(raw: str) -> str:
    key = (raw or "").strip().lower()
    if key in TICKET_VALID_REFUND_STATUSES:
        return key
    if key in {"requested", "pending", "pending_review"}:
        return "pending_approval"
    if key in {"processed", "refunded"}:
        return "approved"
    return "none"
