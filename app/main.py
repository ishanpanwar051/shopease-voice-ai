"""FastAPI application entry point for ShopEase AI Voice Calling Agent (Phases 1-7)."""

from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import get_settings
from app.db.database import close_db, get_engine, get_session_factory, init_db
from app.db.seed import seed_initial_data
from app.middleware.security import SecurityAndRateLimitMiddleware
from app.routes.admin_api import router as admin_router
from app.routes.analytics_automation_api import router as analytics_automation_router
from app.routes.auth import router as auth_router
from app.routes.commerce_api import router as commerce_router
from app.routes.intelligence_api import router as intelligence_router
from app.routes.ops_team_api import router as ops_team_router
from app.routes.support_ai_api import router as support_ai_router
from app.routes.voice import router as voice_router
from app.services.metrics_service import get_runtime_snapshot, render_prometheus_metrics
from app.services.state_store import get_state_store
from app.utils.security_filters import PIIMaskingFilter

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
for _handler in logging.getLogger().handlers:
    _handler.addFilter(PIIMaskingFilter())
# Prevent httpx from logging full request URLs containing query-parameter API keys
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database schema, seed demo e-commerce data, and clean up on shutdown."""
    await init_db()
    factory = get_session_factory()
    async with factory() as db:
        await seed_initial_data(db)
    yield
    await get_state_store().close()
    await close_db()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Production-oriented AI Autonomous Voice Calling & Customer Support System.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SecurityAndRateLimitMiddleware)

# Mount canonical versioned (/api/v1/*) and compatibility (/api/*, /auth/*) routes
app.include_router(auth_router)
app.include_router(auth_router, prefix="/api/v1")
for _api_router in (
    commerce_router,
    support_ai_router,
    ops_team_router,
    analytics_automation_router,
    intelligence_router,
    admin_router,
):
    app.include_router(_api_router, prefix="/api")
    app.include_router(_api_router, prefix="/api/v1")
app.include_router(voice_router)


@app.get("/")
async def root() -> dict[str, str]:
    """Basic root endpoint confirming service availability."""
    return {
        "service": settings.app_name,
        "status": "running",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health")
async def health_check() -> dict[str, object]:
    """Health check endpoint reporting non-secret configuration readiness."""
    cfg = get_settings()
    return {
        "status": "ok",
        "environment": cfg.app_env,
        "twilio_configured": cfg.has_twilio_credentials(),
        "stt_configured": cfg.has_stt_credentials(),
        "tts_configured": cfg.has_tts_credentials(),
        "llm_configured": cfg.has_llm_credentials(),
        "public_url_configured": bool(cfg.public_base_url.strip()),
        "state_backend": get_state_store().backend_name,
    }


@app.get("/health/live")
async def liveness_probe() -> dict[str, str]:
    """Lightweight liveness check confirming ASGI process responsiveness."""
    return {"status": "alive"}


@app.get("/health/ready")
async def readiness_probe():
    """Deep readiness probe checking SQL connectivity for ALB/Kubernetes target groups."""
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ready", "database": "connected", "state_backend": get_state_store().backend_name}
    except Exception as exc:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database_error": str(exc)},
        )


@app.get("/metrics")
async def prometheus_metrics() -> Response:
    """Prometheus exposition endpoint scraping HTTP, LLM token, and voice counters."""
    raw, media_type = render_prometheus_metrics()
    return Response(content=raw, media_type=media_type)


@app.get("/metrics/summary")
async def runtime_metrics_summary() -> dict[str, object]:
    """Structured JSON observability snapshot for health & runtime scripts."""
    cfg = get_settings()
    return {
        "service": cfg.app_name,
        "stt_provider": cfg.stt_provider,
        "llm_provider": cfg.llm_provider,
        "tts_provider": "elevenlabs" if cfg.has_tts_credentials() else "twilio-polly-fallback",
        "state_backend": get_state_store().backend_name,
        "rate_limit_rpm": cfg.rate_limit_requests_per_minute,
        **get_runtime_snapshot(),
    }
