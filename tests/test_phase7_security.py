"""Tests for Phase 7 (Security headers, Input validation, Rate limiting, Twilio signature)."""

import pytest
from twilio.request_validator import RequestValidator

from app.config import get_settings


@pytest.mark.asyncio
async def test_phase7_input_validation_and_security_headers(client, admin_headers):
    bad_phone = await client.post(
        "/voice/outgoing",
        headers=admin_headers,
        json={"to_number": "not-a-phone"},
    )
    assert bad_phone.status_code == 422

    bad_date = await client.patch(
        "/api/orders/ORD-1001/delivery",
        headers=admin_headers,
        json={"delivery_date": "12-09-2026"},
    )
    assert bad_date.status_code == 422

    health = await client.get("/health")
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert health.headers.get("X-Request-ID")


@pytest.mark.asyncio
async def test_phase7_rate_limiting_enforced(client):
    settings = get_settings()
    original_rpm = settings.rate_limit_requests_per_minute
    settings.rate_limit_requests_per_minute = 3
    try:
        for _ in range(3):
            ok_resp = await client.get("/")
            assert ok_resp.status_code == 200
        limited = await client.get("/")
        assert limited.status_code == 429
        assert "Retry-After" in limited.headers
    finally:
        settings.rate_limit_requests_per_minute = original_rpm


@pytest.mark.asyncio
async def test_phase7_twilio_signature_validation(client):
    settings = get_settings()
    settings.twilio_validate_signature = True
    settings.twilio_auth_token = "test_twilio_secret_token"
    settings.public_base_url = "https://test.local"

    try:
        # Missing signature -> rejected 403
        no_sig = await client.post("/voice/menu", data={"CallSid": "CA_SIG", "Digits": "1"})
        assert no_sig.status_code == 403

        # Valid Twilio signature -> accepted 200
        params = {"CallSid": "CA_SIG", "Digits": "1"}
        signature = RequestValidator("test_twilio_secret_token").compute_signature(
            "https://test.local/voice/menu", params
        )
        valid_sig = await client.post(
            "/voice/menu",
            data=params,
            headers={"X-Twilio-Signature": signature},
        )
        assert valid_sig.status_code == 200
    finally:
        settings.twilio_validate_signature = False
        settings.twilio_auth_token = ""
        settings.public_base_url = ""
