"""Tests for Phase 5 (Auth, PostgreSQL/SQLite persistence, Business APIs, Analytics)."""

from datetime import datetime, timedelta, timezone
import pytest


@pytest.mark.asyncio
async def test_phase5_auth_protection(client, admin_headers):
    unauth = await client.get("/api/analytics")
    assert unauth.status_code == 401

    bad_login = await client.post("/auth/login", json={"username": "testadmin", "password": "wrong"})
    assert bad_login.status_code == 401

    me = await client.get("/auth/me", headers=admin_headers)
    assert me.status_code == 200
    assert me.json()["username"] == "testadmin"


@pytest.mark.asyncio
async def test_phase5_orders_and_hitl_refund_workflow(client, admin_headers):
    orders_resp = await client.get("/api/orders", headers=admin_headers)
    assert orders_resp.status_code == 200
    assert any(o["order_number"] == "ORD-1001" for o in orders_resp.json())

    new_date = (datetime.now(timezone.utc) + timedelta(days=4)).strftime("%Y-%m-%d")
    resched = await client.patch(
        "/api/orders/ORD-1001/delivery",
        headers=admin_headers,
        json={"delivery_date": new_date, "delivery_slot": "06:00 PM - 09:00 PM"},
    )
    assert resched.status_code == 200
    assert resched.json()["delivery_date"] == new_date

    # Create HITL pending refund via simulator turn on ORD-1002
    sim = await client.post(
        "/api/simulator/turn",
        headers=admin_headers,
        json={"caller_phone": "+919811223344", "message": "Request refund for ORD-1002"},
    )
    assert sim.status_code == 200
    assert sim.json()["requires_human_approval"] is True

    refunds = (await client.get("/api/refunds", headers=admin_headers)).json()
    assert len(refunds) == 1
    assert refunds[0]["status"] == "pending_approval"

    # Admin approves pending refund
    review = await client.post(
        f"/api/refunds/{refunds[0]['id']}/review",
        headers=admin_headers,
        json={"decision": "approved", "note": "Verified return pickup"},
    )
    assert review.status_code == 200
    assert review.json()["status"] == "approved"
    assert review.json()["reviewed_by"] == "testadmin"


@pytest.mark.asyncio
async def test_phase5_calls_transcripts_and_analytics_metrics(client, admin_headers):
    # Simulate an AI-resolved call and a handoff call
    sim1 = await client.post(
        "/api/simulator/turn",
        headers=admin_headers,
        json={"call_sid": "CA_MET_1", "caller_phone": "+919876543210", "message": "Track order ORD-1001"},
    )
    assert sim1.status_code == 200

    sim2 = await client.post(
        "/api/simulator/turn",
        headers=admin_headers,
        json={"call_sid": "CA_MET_2", "caller_phone": "+919876543210", "message": "Transfer me to human agent"},
    )
    assert sim2.status_code == 200

    # Simulate Twilio status callback updating call duration
    status_cb = await client.post(
        "/voice/status",
        data={"CallSid": "CA_MET_1", "CallStatus": "completed", "CallDuration": "95"},
    )
    assert status_cb.status_code == 200

    detail = await client.get("/api/calls/CA_MET_1", headers=admin_headers)
    assert detail.status_code == 200
    assert len(detail.json()["transcripts"]) == 2

    analytics = (await client.get("/api/analytics", headers=admin_headers)).json()
    assert analytics["total_calls"] == 2
    assert analytics["human_handoff_count"] == 1
    assert analytics["ai_resolution_rate"] == 50.0


@pytest.mark.asyncio
async def test_phase1_saas_signup_and_strict_tenant_isolation(client, admin_headers):
    signup = await client.post(
        "/auth/signup",
        json={
            "business_name": "Acme Gadgets India",
            "full_name": "Karan Mehta",
            "email": "karan@acmegadgets.in",
            "username": "karan_acme",
            "password": "StrongPassword123",
        },
    )
    assert signup.status_code == 201
    body = signup.json()
    assert body["role"] in {"owner", "business_owner"}
    assert body["tenant_name"] == "Acme Gadgets India"

    acme_headers = {"Authorization": f"Bearer {body['access_token']}"}
    acme_orders = (await client.get("/api/orders", headers=acme_headers)).json()
    demo_orders = (await client.get("/api/orders", headers=admin_headers)).json()
    assert acme_orders == []
    assert len(demo_orders) >= 3

    acme_analytics = (await client.get("/api/analytics", headers=acme_headers)).json()
    assert acme_analytics["total_customers"] == 0
    assert acme_analytics["total_orders"] == 0
