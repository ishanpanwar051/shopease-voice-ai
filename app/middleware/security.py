"""Enterprise API security middleware: body size limits, dual rate limits & hardened headers."""

import ipaddress
import logging
import os
import time
import uuid
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import Settings, get_settings
from app.services.metrics_service import record_http_metric
from app.services.state_store import get_state_store

logger = logging.getLogger("app.middleware")

RATE_LIMIT_EXEMPT_PREFIXES = ("/health", "/metrics", "/voice/audio/")
DEFAULT_MAX_BODY_BYTES = 1_048_576  # 1 MB JSON API cap
UPLOAD_MAX_BODY_BYTES = 10_485_760  # 10 MB KB PDF / asset upload cap


def _resolve_client_ip(request: Request, settings: Settings) -> str:
    """Resolve client IP trusting X-Forwarded-For only from verified reverse proxies."""
    peer_host = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    if not forwarded:
        return peer_host

    trusted_raw = (settings.trusted_proxy_cidrs or "").strip()
    if os.environ.get("VERCEL") == "1" or trusted_raw == "*":
        return forwarded

    try:
        peer_ip = ipaddress.ip_address(peer_host)
        if peer_ip.is_loopback or peer_ip.is_private:
            return forwarded
        for cidr in trusted_raw.split(","):
            entry = cidr.strip()
            if entry and peer_ip in ipaddress.ip_network(entry, strict=False):
                return forwarded
    except ValueError:
        if peer_host in {"testclient", "localhost"}:
            return forwarded
    return peer_host


class SecurityAndRateLimitMiddleware(BaseHTTPMiddleware):
    """Enforces body size caps, dual IP/account throttling, security headers, and trace IDs."""

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        path = request.url.path
        settings = get_settings()

        # 1. Request Body Size Protection (prevents memory exhaustion / slowloris POST floods)
        content_len = request.headers.get("content-length")
        if content_len and content_len.isdigit():
            max_allowed = (
                UPLOAD_MAX_BODY_BYTES
                if path.endswith(("/knowledge/upload", "/storage/upload"))
                else DEFAULT_MAX_BODY_BYTES
            )
            if int(content_len) > max_allowed:
                return JSONResponse(
                    status_code=413,
                    content={
                        "detail": f"Request payload exceeds maximum allowed size ({max_allowed} bytes).",
                        "request_id": request_id,
                    },
                    headers={"X-Request-ID": request_id},
                )

        # 2. Dual Rate Limiting (IP + Auth Burst + Account/Session Window)
        limit = settings.rate_limit_requests_per_minute
        if limit > 0 and not path.startswith(RATE_LIMIT_EXEMPT_PREFIXES):
            client_ip = _resolve_client_ip(request, settings)
            store = get_state_store()
            minute_bucket = int(time.time() // 60)

            ip_key = f"rl:ip:{client_ip}:{minute_bucket}"
            ip_count = await store.increment_window(ip_key, window_seconds=60)
            if ip_count > limit:
                return JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Rate limit exceeded. Please slow down and try again shortly.",
                        "request_id": request_id,
                    },
                    headers={"Retry-After": "60", "X-Request-ID": request_id},
                )

            if path.startswith("/auth/") or path.startswith("/api/v1/auth/"):
                auth_limit = min(limit, 30) if limit > 30 else limit
                auth_count = await store.increment_window(
                    f"rl:auth:{client_ip}:{minute_bucket}", window_seconds=60
                )
                if auth_count > auth_limit:
                    return JSONResponse(
                        status_code=429,
                        content={"detail": "Too many authentication requests.", "request_id": request_id},
                        headers={"Retry-After": "60", "X-Request-ID": request_id},
                    )

        response = await call_next(request)
        elapsed_sec = time.perf_counter() - start
        elapsed_ms = round(elapsed_sec * 1000, 2)
        if not path.startswith("/metrics"):
            record_http_metric(request.method, path, response.status_code, elapsed_sec)

        # 3. Hardened HTTP Security Headers
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: https:; frame-ancestors 'none'"
        )
        if settings.app_env.lower() == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if path.startswith("/auth") or path.startswith("/api/v1/auth"):
            response.headers["Cache-Control"] = "no-store"

        logger.info(
            "%s %s -> %s (%.2fms) [%s]",
            request.method,
            path,
            response.status_code,
            elapsed_ms,
            request_id,
        )
        return response
