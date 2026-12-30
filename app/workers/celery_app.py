"""Celery application with dedicated queues, exponential backoff, timeouts & DLQ routing."""

from celery import Celery
from app.config import get_settings


def get_broker_kind(broker_url: str = "") -> str:
    """Identify configured Celery message broker protocol (rabbitmq, redis, or custom)."""
    target = (broker_url or get_settings().celery_broker_url or get_settings().redis_url or "").strip().lower()
    if target.startswith(("amqp://", "amqps://")):
        return "rabbitmq"
    if target.startswith(("redis://", "rediss://")):
        return "redis"
    return "custom"


def create_celery_app(broker_override: str | None = None) -> Celery:
    """Create Celery app backed by RabbitMQ (AMQP) or Redis with durable ACK and queue routing."""
    settings = get_settings()
    broker = (
        broker_override
        or settings.celery_broker_url
        or settings.redis_url
        or "redis://localhost:6379/0"
    ).strip()
    is_amqp = broker.lower().startswith(("amqp://", "amqps://"))
    backend = (
        settings.celery_result_backend.strip()
        or (settings.redis_url.strip() if is_amqp and settings.redis_url.strip() else broker)
    )
    app = Celery("shopease_workers", broker=broker, backend=backend)
    conf: dict[str, object] = {
        "task_serializer": "json",
        "accept_content": ["json"],
        "result_serializer": "json",
        "timezone": "Asia/Kolkata",
        "enable_utc": True,
        "broker_connection_retry_on_startup": False,
        "task_acks_late": True,
        "task_reject_on_worker_lost": True,
        "worker_prefetch_multiplier": 1,
        "task_time_limit": 120,
        "task_soft_time_limit": 90,
        "task_default_queue": "shopease_default",
        "task_routes": {
            "shopease.dispatch_followup_call": {"queue": "ai_followups"},
            "shopease.ingest_knowledge_async": {"queue": "knowledge_embeddings"},
            "shopease.summarize_call_async": {"queue": "ai_summaries"},
            "shopease.handle_dead_letter": {"queue": "dead_letter_queue"},
        },
    }
    if is_amqp:
        conf["broker_transport_options"] = {"confirm_publish": True}
    app.conf.update(**conf)
    return app


celery_app = create_celery_app()
