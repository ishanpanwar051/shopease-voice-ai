"""Prometheus metrics registry and real-time infrastructure telemetry helpers."""

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

HTTP_REQUESTS_TOTAL = Counter(
    "shopease_http_requests_total",
    "Total HTTP requests processed",
    ["method", "route_group", "status_code"],
)

HTTP_REQUEST_LATENCY = Histogram(
    "shopease_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["route_group"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

LLM_REQUESTS_TOTAL = Counter(
    "shopease_llm_requests_total",
    "LLM provider invocations and outcomes",
    ["provider", "outcome"],
)

LLM_TOKENS_TOTAL = Counter(
    "shopease_llm_tokens_total",
    "Cumulative LLM tokens consumed across tenants",
    ["provider"],
)

VOICE_FAILURES_TOTAL = Counter(
    "shopease_voice_failures_total",
    "Speech-to-text, TTS, or Twilio transfer errors",
    ["component"],
)

ACTIVE_VOICE_CALLS = Gauge(
    "shopease_active_voice_calls",
    "Estimated active voice sessions on this worker",
)


def _route_group(path: str) -> str:
    if path.startswith(("/auth", "/api/v1/auth")):
        return "auth"
    if path.startswith("/voice"):
        return "voice"
    if path.startswith(("/api/v1", "/api")):
        return "api"
    return "public"


def record_http_metric(method: str, path: str, status_code: int, duration_seconds: float) -> None:
    """Record HTTP counter & latency histogram sample."""
    grp = _route_group(path)
    HTTP_REQUESTS_TOTAL.labels(method=method.upper(), route_group=grp, status_code=str(status_code)).inc()
    HTTP_REQUEST_LATENCY.labels(route_group=grp).observe(max(0.0, duration_seconds))


def record_llm_metric(provider: str, ok: bool, tokens_used: int = 0) -> None:
    """Record LLM request status & token count."""
    LLM_REQUESTS_TOTAL.labels(provider=provider, outcome="success" if ok else "failure").inc()
    if tokens_used > 0:
        LLM_TOKENS_TOTAL.labels(provider=provider).inc(tokens_used)


def record_voice_failure(component: str) -> None:
    """Increment failure counter for stt, tts, or handoff."""
    VOICE_FAILURES_TOTAL.labels(component=component).inc()


def render_prometheus_metrics() -> tuple[bytes, str]:
    """Return Prometheus text payload and MIME type."""
    return generate_latest(), CONTENT_TYPE_LATEST


def get_runtime_snapshot() -> dict[str, object]:
    """Return lightweight in-process HTTP/LLM/Voice counters for the internal Infra Dashboard."""
    total_reqs = 0.0
    total_errors = 0.0
    for sample in HTTP_REQUESTS_TOTAL.collect()[0].samples:
        if sample.name == "shopease_http_requests_total":
            total_reqs += float(sample.value)
            if str(sample.labels.get("status_code", "")).startswith("5"):
                total_errors += float(sample.value)

    total_tokens = sum(
        float(s.value)
        for s in LLM_TOKENS_TOTAL.collect()[0].samples
        if s.name == "shopease_llm_tokens_total"
    )
    llm_failures = sum(
        float(s.value)
        for s in LLM_REQUESTS_TOTAL.collect()[0].samples
        if s.name == "shopease_llm_requests_total" and s.labels.get("outcome") == "failure"
    )
    voice_failures = sum(
        float(s.value)
        for s in VOICE_FAILURES_TOTAL.collect()[0].samples
        if s.name == "shopease_voice_failures_total"
    )

    return {
        "http_requests_total": int(total_reqs),
        "http_5xx_errors_total": int(total_errors),
        "http_error_rate_pct": round((total_errors / total_reqs) * 100.0, 2) if total_reqs else 0.0,
        "llm_tokens_total": int(total_tokens),
        "llm_failures_total": int(llm_failures),
        "voice_failures_total": int(voice_failures),
    }
