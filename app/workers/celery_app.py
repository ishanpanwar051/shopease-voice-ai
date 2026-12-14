"""Celery application with dedicated queues, exponential backoff, timeouts & DLQ routing."""

from celery import Celery
from app.config import get_settings


def create_celery_app() -> Celery:
    """Create Celery app backed by CELERY_BROKER_URL / REDIS_URL."""
    settings = get_settings()
    broker = (settings.celery_broker_url or settings.redis_url or "redis://localhost:6379/0").strip()
    app = Celery("shopease_workers", broker=broker, backend=broker)
    app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="Asia/Kolkata",
        enable_utc=True,
        broker_connection_retry_on_startup=False,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        task_time_limit=120,
        task_soft_time_limit=90,
        task_routes={
            "shopease.dispatch_followup_call": {"queue": "ai_followups"},
            "shopease.ingest_knowledge_async": {"queue": "knowledge_embeddings"},
            "shopease.handle_dead_letter": {"queue": "dead_letter_queue"},
        },
    )
    return app


celery_app = create_celery_app()
