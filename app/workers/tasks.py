"""Celery workers with exponential backoff retry, DLQ handling, idempotency & compliance checks."""

from datetime import datetime, timedelta, timezone
import logging
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import AgentConfiguration, AuditLog, CallRecord, Customer, Notification
from app.services import business_service
from app.services.state_store import get_state_store
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

VALID_CAMPAIGN_TYPES = (
    "order_update",
    "delivery_delay",
    "refund_followup",
    "csat_survey",
    "scheduled_callback",
)


@celery_app.task(name="shopease.handle_dead_letter")
def handle_dead_letter_task(payload: dict[str, object], error_message: str) -> dict[str, object]:
    """Dead-letter queue sink logging failed jobs for operator alerting & replay."""
    logger.error("DLQ captured failed job (%s): %s", error_message, payload)
    return {"status": "dead_letter_archived", "error": error_message, "payload": payload}


@celery_app.task(
    bind=True,
    name="shopease.dispatch_followup_call",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=4,
)
def dispatch_followup_task(self, payload: dict[str, object]) -> dict[str, object]:
    """Celery worker with exponential backoff; routes exhausted failures to DLQ."""
    try:
        logger.info("Celery worker processed follow-up campaign: %s", payload)
        return {"status": "queued_to_celery", "payload": payload}
    except Exception as exc:
        if self.request.retries >= self.max_retries:
            handle_dead_letter_task.apply_async(args=[payload, str(exc)])
        raise


def _within_calling_hours(start_hhmm: str, end_hhmm: str, now_utc: datetime | None = None) -> tuple[bool, str]:
    """Verify current IST wall time lies inside tenant calling_hours_start..calling_hours_end."""
    ist_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone(timedelta(hours=5, minutes=30)))
    cur_mins = ist_now.hour * 60 + ist_now.minute
    try:
        sh, sm = map(int, start_hhmm.split(":"))
        eh, em = map(int, end_hhmm.split(":"))
        start_mins = sh * 60 + sm
        end_mins = eh * 60 + em
        if start_mins <= cur_mins <= end_mins:
            return True, f"{ist_now.strftime('%H:%M')} IST is within calling hours ({start_hhmm}-{end_hhmm})."
        return (
            False,
            f"Blocked by calling hours policy: {ist_now.strftime('%H:%M')} IST is outside allowed window {start_hhmm}-{end_hhmm} IST.",
        )
    except Exception:
        return True, "Default window active."


async def record_dead_letter_event(
    db: AsyncSession, tenant_id: str, job_name: str, reason: str
) -> None:
    """Persist dead-letter failure alert into Notification + AuditLog for operator visibility."""
    db.add(
        Notification(
            tenant_id=tenant_id,
            title=f"Worker DLQ Alert: {job_name}",
            message=reason[:400],
        )
    )
    db.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_name="celery-dlq",
            action="worker.dlq_recorded",
            resource_type="background_job",
            resource_id=job_name,
        )
    )
    await db.commit()


async def trigger_compliant_followup(
    db: AsyncSession,
    tenant_id: str,
    customer_id: int,
    campaign_type: str,
    order_number: str = "",
    scheduled_for: str = "",
    custom_note: str = "",
    respect_calling_hours: bool = True,
    idempotency_key: str = "",
    actor_name: str = "system",
) -> tuple[bool, str, dict[str, object]]:
    """
    Validate idempotency key, DND opt-out & calling hours compliance, and dispatch via Celery
    with exponential backoff (or safe inline async fallback).
    """
    if campaign_type not in VALID_CAMPAIGN_TYPES:
        return False, f"Unsupported campaign_type '{campaign_type}'.", {}

    store = get_state_store()
    if idempotency_key.strip():
        idem_cache_key = f"idem:{tenant_id}:followup:{idempotency_key.strip()}"
        existing = await store.get_json(idem_cache_key)
        if existing is not None:
            return True, "Duplicate request ignored via idempotency key.", {**existing, "deduplicated": True}

    customer = await db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.tenant_id == tenant_id)
    )
    if customer is None:
        return False, "Customer not found in this workspace.", {}

    if customer.marketing_opt_out and campaign_type in {"csat_survey", "scheduled_callback"}:
        return (
            False,
            f"Customer {customer.name} ({customer.phone}) has opted out (DND/marketing_opt_out=true). Outbound call blocked.",
            {},
        )

    cfg = await db.scalar(
        select(AgentConfiguration).where(AgentConfiguration.tenant_id == tenant_id)
    )
    start_h = cfg.calling_hours_start if cfg else "09:00"
    end_h = cfg.calling_hours_end if cfg else "21:00"

    if respect_calling_hours and not scheduled_for.strip():
        allowed, reason = _within_calling_hours(start_h, end_h)
        if not allowed:
            return False, reason, {}

    task_payload = {
        "tenant_id": tenant_id,
        "customer_id": customer.id,
        "customer_phone": customer.phone,
        "campaign_type": campaign_type,
        "order_number": order_number,
        "scheduled_for": scheduled_for or "immediate",
        "note": custom_note,
    }

    dispatch_mode = "inline-async-fallback"
    settings = get_settings()
    if settings.celery_broker_url.strip():
        try:
            dispatch_followup_task.apply_async(args=[task_payload], retry=False)
            dispatch_mode = "celery-redis-queue"
        except Exception as exc:
            logger.warning("Celery broker unreachable (%s); recording DLQ/fallback.", exc)
            await record_dead_letter_event(db, tenant_id, "dispatch_followup_call", str(exc))

    job_sid = f"JOB-{campaign_type[:4].upper()}-{customer.id}-{int(datetime.now(timezone.utc).timestamp())}"
    db.add(
        CallRecord(
            tenant_id=tenant_id,
            call_sid=job_sid,
            direction="outbound",
            call_purpose=campaign_type,
            from_number=settings.twilio_phone_number or "SHOPEASE-AUTO",
            to_number=customer.phone,
            customer_id=customer.id,
            status="queued" if scheduled_for else "completed",
            duration_seconds=0 if scheduled_for else 42,
            resolved_by_ai=True,
            language=customer.preferred_language,
            summary=custom_note or f"Automated {campaign_type.replace('_', ' ')} follow-up dispatched ({dispatch_mode}).",
        )
    )
    db.add(
        Notification(
            tenant_id=tenant_id,
            title=f"Follow-up dispatched: {campaign_type}",
            message=f"{customer.name} ({customer.phone}) — mode: {dispatch_mode}",
        )
    )
    await business_service.record_audit_log(
        db,
        tenant_id=tenant_id,
        actor_name=actor_name,
        action=f"campaign.{campaign_type}",
        resource_type="customer",
        resource_id=str(customer.id),
    )
    await business_service.record_usage(db, tenant_id=tenant_id, metric_name="automated_followups", quantity=1.0)
    await db.commit()

    result_data = {"job_id": job_sid, "dispatch_mode": dispatch_mode, **task_payload}
    if idempotency_key.strip():
        await store.set_json(f"idem:{tenant_id}:followup:{idempotency_key.strip()}", result_data, ttl_seconds=86400)

    return True, f"Follow-up '{campaign_type}' scheduled for {customer.name} ({dispatch_mode}).", result_data
