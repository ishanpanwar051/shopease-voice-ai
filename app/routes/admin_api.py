"""Tenant-isolated Admin, Analytics, CRM, Orders, Refunds & Simulator APIs."""

import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.graph import VoiceAgentOrchestrator
from app.db.database import get_db, get_read_db
from app.db.models import CallRecord, RefundTransaction
from app.services import business_service
from app.services.auth_service import TenantContext, get_current_tenant_context, get_read_tenant_context, require_permissions
from app.services.llm_service import LLMService
from app.services.stt_service import detect_language_hint

router = APIRouter(tags=["Admin & Business APIs"])


class DeliveryRescheduleRequest(BaseModel):
    """Payload to update order delivery date and time slot."""

    delivery_date: str = Field(..., pattern=r"^20\d{2}-\d{2}-\d{2}$")
    delivery_slot: str | None = Field(default=None, max_length=64)


class CancelOrderRequest(BaseModel):
    """Payload to cancel an active order."""

    reason: str = Field(default="Cancelled via Admin Dashboard", max_length=255)


class RefundReviewRequest(BaseModel):
    """Human-in-the-loop approval decision payload."""

    decision: str = Field(..., pattern=r"^(approved|rejected)$")
    note: str = Field(default="", max_length=255)


class SimulatorTurnRequest(BaseModel):
    """Payload to run a multi-agent conversation turn from the Admin Dashboard."""

    call_sid: str = Field(default="")
    caller_phone: str = Field(default="+919876543210", pattern=r"^\+[1-9]\d{6,14}$")
    message: str = Field(..., min_length=1, max_length=1000)


@router.get("/analytics")
async def get_analytics(
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Return tenant-scoped dashboard KPIs plus breakdown charts data."""
    summary = await business_service.get_analytics_summary(db, tenant_id=ctx.tenant_id)

    calls_result = await db.execute(
        select(CallRecord)
        .where(CallRecord.tenant_id == ctx.tenant_id)
        .order_by(CallRecord.started_at.desc())
        .limit(50)
    )
    recent_calls = list(calls_result.scalars().all())

    status_counts: dict[str, int] = {}
    language_counts: dict[str, int] = {}
    daily_counts: dict[str, dict[str, int | str]] = {}
    for call in recent_calls:
        status_counts[call.status] = status_counts.get(call.status, 0) + 1
        language_counts[call.language] = language_counts.get(call.language, 0) + 1
        if call.started_at:
            day_key = call.started_at.strftime("%Y-%m-%d")
            bucket = daily_counts.setdefault(day_key, {"date": day_key, "inbound": 0, "outbound": 0, "total": 0})
            bucket["total"] = int(bucket["total"]) + 1
            if call.direction == "outbound":
                bucket["outbound"] = int(bucket["outbound"]) + 1
            else:
                bucket["inbound"] = int(bucket["inbound"]) + 1

    from app.config import get_settings

    cfg = get_settings()
    voice_mode = (
        "live"
        if cfg.has_twilio_credentials() and cfg.has_llm_credentials()
        else "demo"
    )
    return {
        **summary,
        "tenant_name": ctx.tenant.name,
        "voice_mode": voice_mode,
        "status_breakdown": [{"name": k, "value": v} for k, v in status_counts.items()],
        "language_breakdown": [{"name": k, "value": v} for k, v in language_counts.items()],
        "daily_volume": sorted(daily_counts.values(), key=lambda x: str(x["date"])),
        "recent_activity": [
            {
                "call_sid": c.call_sid,
                "direction": c.direction,
                "status": c.status,
                "summary": c.summary or f"{c.direction.title()} call ({c.from_number})",
                "started_at": c.started_at.isoformat() if c.started_at else None,
            }
            for c in recent_calls[:6]
        ],
    }


@router.get("/calls")
async def list_calls(
    limit: int = Query(default=50, ge=1, le=200),
    direction: str | None = Query(default=None),
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    """List tenant-scoped recorded phone calls."""
    stmt = (
        select(CallRecord)
        .where(CallRecord.tenant_id == ctx.tenant_id)
        .order_by(CallRecord.started_at.desc())
        .limit(limit)
    )
    if direction in {"inbound", "outbound"}:
        stmt = stmt.where(CallRecord.direction == direction)

    result = await db.execute(stmt)
    calls = list(result.scalars().all())
    return [
        {
            "id": c.id,
            "call_sid": c.call_sid,
            "direction": c.direction,
            "from_number": c.from_number,
            "to_number": c.to_number,
            "status": c.status,
            "duration_seconds": c.duration_seconds,
            "resolved_by_ai": c.resolved_by_ai,
            "handoff_required": c.handoff_required,
            "handoff_reason": c.handoff_reason,
            "language": c.language,
            "summary": c.summary,
            "started_at": c.started_at.isoformat() if c.started_at else None,
            "ended_at": c.ended_at.isoformat() if c.ended_at else None,
        }
        for c in calls
    ]


@router.get("/calls/{call_sid}")
async def get_call_detail(
    call_sid: str,
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Retrieve one tenant-scoped call with its full turn-by-turn transcript."""
    result = await db.execute(
        select(CallRecord)
        .options(selectinload(CallRecord.transcripts))
        .where(CallRecord.call_sid == call_sid, CallRecord.tenant_id == ctx.tenant_id)
    )
    call = result.scalar_one_or_none()
    if call is None:
        raise HTTPException(status_code=404, detail="Call record not found.")

    return {
        "call_sid": call.call_sid,
        "direction": call.direction,
        "from_number": call.from_number,
        "to_number": call.to_number,
        "status": call.status,
        "duration_seconds": call.duration_seconds,
        "resolved_by_ai": call.resolved_by_ai,
        "handoff_required": call.handoff_required,
        "handoff_reason": call.handoff_reason,
        "language": call.language,
        "summary": call.summary,
        "started_at": call.started_at.isoformat() if call.started_at else None,
        "transcripts": [
            {
                "id": t.id,
                "speaker": t.speaker,
                "agent_name": t.agent_name,
                "text": t.text,
                "language": t.language,
                "confidence": t.confidence,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in call.transcripts
        ],
    }


@router.patch("/orders/{order_number}/delivery")
async def update_order_delivery(
    order_number: str,
    payload: DeliveryRescheduleRequest,
    ctx: TenantContext = Depends(require_permissions("orders:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Reschedule delivery date/slot for a tenant order."""
    ok, msg, order = await business_service.reschedule_order_delivery(
        db, order_number, payload.delivery_date, payload.delivery_slot, tenant_id=ctx.tenant_id
    )
    if not ok or order is None:
        raise HTTPException(status_code=400, detail=msg)
    return {
        "message": msg,
        "order_number": order.order_number,
        "delivery_date": order.delivery_date,
        "delivery_slot": order.delivery_slot,
    }


@router.post("/orders/{order_number}/cancel")
async def cancel_order_endpoint(
    order_number: str,
    payload: CancelOrderRequest,
    ctx: TenantContext = Depends(require_permissions("orders:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Cancel an active tenant order."""
    ok, msg, order = await business_service.cancel_order(
        db, order_number, payload.reason, tenant_id=ctx.tenant_id
    )
    if not ok or order is None:
        raise HTTPException(status_code=400, detail=msg)
    return {"message": msg, "order_number": order.order_number, "status": order.status}


@router.get("/refunds")
async def list_refunds(
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    """List tenant-scoped refund transactions including HITL pending approvals."""
    result = await db.execute(
        select(RefundTransaction)
        .options(selectinload(RefundTransaction.order), selectinload(RefundTransaction.customer))
        .where(RefundTransaction.tenant_id == ctx.tenant_id)
        .order_by(RefundTransaction.created_at.desc())
    )
    refunds = list(result.scalars().all())
    return [
        {
            "id": r.id,
            "order_number": r.order.order_number if r.order else "",
            "customer_name": r.customer.name if r.customer else "",
            "customer_phone": r.customer.phone if r.customer else "",
            "call_sid": r.call_sid,
            "amount": r.amount,
            "reason": r.reason,
            "status": r.status,
            "requires_human_approval": r.requires_human_approval,
            "reviewed_by": r.reviewed_by,
            "reviewer_note": r.reviewer_note,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in refunds
    ]


@router.post("/refunds/{refund_id}/review")
async def review_refund(
    refund_id: int,
    payload: RefundReviewRequest,
    ctx: TenantContext = Depends(require_permissions("refunds:approve")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Approve or reject a pending refund request (Human-in-the-Loop approval)."""
    ok, msg, refund = await business_service.review_refund_request(
        db,
        refund_id=refund_id,
        decision=payload.decision,
        reviewer=ctx.user.username,
        note=payload.note,
        tenant_id=ctx.tenant_id,
    )
    if not ok or refund is None:
        raise HTTPException(status_code=400, detail=msg)
    return {
        "message": msg,
        "refund_id": refund.id,
        "status": refund.status,
        "reviewed_by": refund.reviewed_by,
    }


@router.post("/simulator/turn")
async def simulate_voice_turn(
    payload: SimulatorTurnRequest,
    ctx: TenantContext = Depends(require_permissions("voice:outbound")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Execute a live multi-agent conversation turn scoped to the active tenant."""
    call_sid = payload.call_sid.strip() or f"SIM-{uuid.uuid4().hex[:10].upper()}"
    lang = detect_language_hint(payload.message)
    call_record = await business_service.get_or_create_call_record(
        db,
        call_sid=call_sid,
        direction="inbound",
        from_number=payload.caller_phone,
        to_number="SHOPEASE-AI-SIM",
        tenant_id=ctx.tenant_id,
    )
    await business_service.append_transcript(
        db,
        call_id=call_record.id,
        speaker="customer",
        text=payload.message,
        language=lang,
        tenant_id=ctx.tenant_id,
    )

    orchestrator = VoiceAgentOrchestrator()
    turn = await orchestrator.process_turn(
        db=db,
        call_sid=call_sid,
        caller_phone=payload.caller_phone,
        user_message=payload.message,
        language=lang,
        tenant_id=ctx.tenant_id,
    )
    await business_service.append_transcript(
        db,
        call_id=call_record.id,
        speaker="ai",
        agent_name=turn.agent_name,
        text=turn.reply_text,
        language=turn.language,
        confidence=turn.confidence,
        tenant_id=ctx.tenant_id,
        latency_ms=turn.latency_ms,
    )
    await business_service.record_turn_metering(
        db,
        call_sid=call_sid,
        tenant_id=ctx.tenant_id,
        latency_ms=turn.latency_ms,
        llm_tokens=turn.tokens_used,
        tts_chars=len(turn.reply_text),
    )

    llm = LLMService()
    summary = await llm.summarize_call(
        [f"Customer: {payload.message}", f"AI ({turn.agent_name}): {turn.reply_text}"]
    )
    await business_service.finalize_call_record(
        db,
        call_sid=call_sid,
        status="transferred" if turn.handoff_required else "completed",
        duration_seconds=max(call_record.duration_seconds, 35),
        handoff_required=turn.handoff_required,
        handoff_reason=turn.handoff_reason,
        summary=summary,
    )

    return {
        "call_sid": call_sid,
        "agent": turn.agent_name,
        "intent": turn.intent,
        "language": turn.language,
        "reply": turn.reply_text,
        "requires_human_approval": turn.requires_human_approval,
        "handoff_required": turn.handoff_required,
        "handoff_reason": turn.handoff_reason,
        "tool_results": turn.tool_results,
        "confidence": round(turn.confidence, 2),
        "latency_ms": turn.latency_ms,
    }
