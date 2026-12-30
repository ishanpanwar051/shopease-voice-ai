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


@pytest.mark.asyncio
async def test_phase4a_rbac_write_guards_and_multitenant_did_routing(client, admin_headers):
    """Verify read_only cannot mutate records, production Twilio flag works, and inbound DID routes per tenant."""
    # 1. Create a read_only user under owner workspace
    assert (
        await client.post(
            "/api/team",
            headers=admin_headers,
            json={
                "full_name": "Audit ReadOnly",
                "username": "audit_ro",
                "email": "audit.ro@example.com",
                "password": "Password123!",
                "role": "read_only",
            },
        )
    ).status_code == 201
    ro_tok = (
        await client.post("/auth/login", json={"username": "audit_ro", "password": "Password123!"})
    ).json()["access_token"]
    client.cookies.clear()
    ro_hdr = {"Authorization": f"Bearer {ro_tok}"}

    assert (await client.get("/api/orders", headers=ro_hdr)).status_code == 200
    for meth, url, body in (
        ("POST", "/api/customers", {"name": "Blocked", "phone": "+919001122334"}),
        ("POST", "/api/orders", {"customer_id": 1, "product_id": 1, "quantity": 1}),
        ("PATCH", "/api/orders/ORD-1001/delivery", {"delivery_date": "2026-12-30"}),
        ("POST", "/api/knowledge", {"title": "Bad", "doc_type": "policy", "content_text": "Unauthorized doc text"}),
        ("POST", "/api/tickets", {"customer_id": 1, "subject": "Blocked", "message": "Should fail"}),
        ("POST", "/api/campaigns/followup", {"customer_id": 1, "campaign_type": "order_update"}),
        ("POST", "/voice/outgoing", {"to_number": "+919876543210"}),
    ):
        resp = await client.request(meth, url, headers=ro_hdr, json=body)
        assert resp.status_code == 403, f"Expected 403 on {meth} {url}, got {resp.status_code}"

    # 2. Configure Tenant B inbound_phone_number and verify /voice/incoming routes to Tenant B
    t_b = await client.post(
        "/auth/signup",
        json={
            "business_name": "Custom Voice Brand",
            "full_name": "Brand Owner",
            "email": "brand@customvoice.example.com",
            "username": "brand_owner",
            "password": "Password123!",
        },
    )
    assert t_b.status_code == 201
    b_hdr = {"Authorization": f"Bearer {t_b.json()['access_token']}"}
    client.cookies.clear()

    assert (
        await client.put(
            "/api/settings/agent",
            headers=b_hdr,
            json={
                "business_name": "Custom Voice Brand",
                "agent_name": "Nova AI",
                "greeting_en": "Welcome to Custom Voice Brand!",
                "greeting_hi": "कस्टम ब्रांड में स्वागत है!",
                "inbound_phone_number": "+918800776655",
            },
        )
    ).status_code == 200

    inc = await client.post(
        "/voice/incoming",
        data={"CallSid": "CA_TENANT_B_1", "From": "+919911223344", "To": "+918800776655"},
    )
    assert inc.status_code == 200
    assert "Welcome to Custom Voice Brand!" in inc.text

    # Admin of default tenant must NOT see Tenant B's routed call; Tenant B MUST see it
    assert (await client.get("/api/calls/CA_TENANT_B_1", headers=admin_headers)).status_code == 404
    assert (await client.get("/api/calls/CA_TENANT_B_1", headers=b_hdr)).status_code == 200

    # 3. Auto-enforce Twilio signature in production when Twilio creds are present
    s = get_settings()
    orig_env, orig_sid, orig_tok, orig_num = s.app_env, s.twilio_account_sid, s.twilio_auth_token, s.twilio_phone_number
    try:
        s.app_env = "production"
        s.twilio_account_sid = "ACtest"
        s.twilio_auth_token = "toktest"
        s.twilio_phone_number = "+15550001111"
        assert s.should_validate_twilio_signature() is True
    finally:
        s.app_env, s.twilio_account_sid, s.twilio_auth_token, s.twilio_phone_number = orig_env, orig_sid, orig_tok, orig_num
