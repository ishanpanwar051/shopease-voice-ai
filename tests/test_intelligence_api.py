"""Phase 7 API integration tests: RBAC, tenant isolation & end-to-end Intelligence endpoints."""

import pytest


@pytest.mark.asyncio
async def test_intelligence_endpoints_rbac_and_isolation(client, admin_headers):
    # Unauthenticated blocked
    assert (await client.get("/api/v1/intelligence/overview")).status_code == 401

    # Merchant signup (business_owner, NOT super_admin)
    signup = await client.post(
        "/auth/signup",
        json={
            "business_name": "Intel Merchant Store",
            "full_name": "Intel Owner",
            "email": "intel_owner@example.com",
            "username": "intel_owner",
            "password": "StrongPassword!123",
        },
    )
    assert signup.status_code == 201
    merchant_headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}
    client.cookies.clear()

    # Merchant can view overview & run sentiment, but cannot promote/retrain/drift-check
    ov = await client.get("/api/v1/intelligence/overview", headers=merchant_headers)
    assert ov.status_code == 200
    assert ov.json()["is_platform_admin"] is False

    # Critical priority accepted on /api/v1/tickets (without breaking urgent)
    cust = await client.post(
        "/api/v1/customers",
        headers=merchant_headers,
        json={"name": "Meera Test", "phone": "+919800001122"},
    )
    assert cust.status_code == 201
    tkt = await client.post(
        "/api/v1/tickets",
        headers=merchant_headers,
        json={
            "customer_id": cust.json()["id"],
            "subject": "Double payment charged",
            "priority": "critical",
            "message": "Money deducted twice, urgent help needed!",
        },
    )
    assert tkt.status_code == 201

    # Cross-tenant customer insights blocked (tenant 1 cannot read merchant's customer ID from admin header)
    admin_cross = await client.get(
        f"/api/v1/intelligence/customers/{cust.json()['id']}/insights",
        headers=admin_headers,
    )
    assert admin_cross.status_code == 404

    # Merchant forbidden from super_admin MLOps actions
    assert (
        await client.post("/api/v1/intelligence/models/1/promote", headers=merchant_headers, json={})
    ).status_code == 403
    assert (
        await client.post("/api/v1/intelligence/retrain/churn", headers=merchant_headers)
    ).status_code == 403
    assert (
        await client.post("/api/v1/intelligence/drift/check", headers=merchant_headers, json={"simulate_shift": True})
    ).status_code == 403

    # Sentiment analyze logs cleanly
    sent = await client.post(
        "/api/v1/intelligence/sentiment/analyze",
        headers=merchant_headers,
        json={"text": "Waiting 5 days for my order, nobody is helping me."},
    )
    assert sent.status_code == 200
    assert sent.json()["sentiment"] in {"positive", "neutral", "negative"}

    # Admin can run RAG evaluation & drift check
    rag_res = await client.post("/api/v1/intelligence/rag/evaluate", headers=admin_headers)
    assert rag_res.status_code == 200
    assert rag_res.json()["runs_recorded"] == 4
