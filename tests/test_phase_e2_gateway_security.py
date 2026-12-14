"""Phase E2 Tests: API Gateway Versioning, Security Headers, Body Caps, SSRF & PII Masking."""

import pytest
from app.utils.security_filters import mask_pii_text, validate_safe_external_url


def test_e2_pii_log_masking_and_ssrf_protection():
    """Verify PII/token redaction and SSRF blocking for localhost/metadata/private IPs."""
    raw = "Caller +919876543210 (rahul.sharma@example.com) auth=Bearer eyJhbGciOiJIUzI1NiJ9"
    masked = mask_pii_text(raw)
    assert "9876543210" not in masked
    assert "rahul.sharma@example.com" not in masked
    assert "eyJhbGciOiJIUzI1NiJ9" not in masked
    assert "[REDACTED]" in masked

    assert validate_safe_external_url("https://hooks.shopease-partner.com/events") == "https://hooks.shopease-partner.com/events"

    for dangerous in (
        "http://hooks.example.com/non-tls",
        "https://localhost/admin",
        "https://127.0.0.1:8000/secret",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.5/internal",
        "https://192.168.1.1/router",
    ):
        with pytest.raises(ValueError):
            validate_safe_external_url(dangerous)


@pytest.mark.asyncio
async def test_e2_versioning_headers_probes_ssrf_api_and_payload_limit(client, admin_headers):
    """Verify /api/v1 routes, readiness probes, CSP/Permissions headers, 413 guard, and SSRF API."""
    live = await client.get("/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "alive"

    ready = await client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "connected"
    assert ready.headers.get("Content-Security-Policy")
    assert ready.headers.get("Permissions-Policy")

    # Versioned /api/v1/customers and /api/v1/auth/me respond cleanly
    assert (await client.get("/api/v1/auth/me", headers=admin_headers)).status_code == 200
    assert (await client.get("/api/v1/customers", headers=admin_headers)).status_code == 200

    # SSRF validation endpoint rejects AWS metadata endpoint & accepts public HTTPS
    bad_hook = await client.post(
        "/api/v1/integrations/validate-url",
        headers=admin_headers,
        json={"url": "https://169.254.169.254/latest/meta-data/"},
    )
    assert bad_hook.status_code == 400

    ok_hook = await client.post(
        "/api/v1/integrations/validate-url",
        headers=admin_headers,
        json={"url": "https://webhooks.merchant-demo.com/order-events"},
    )
    assert ok_hook.status_code == 200

    # Oversized Content-Length (> 1MB JSON limit) rejected with 413 Payload Too Large
    huge = await client.post(
        "/api/v1/customers",
        headers={**admin_headers, "Content-Length": "2500000"},
        content=b"{}",
    )
    assert huge.status_code == 413
