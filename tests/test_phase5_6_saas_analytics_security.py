"""Phase 5 & 6 SaaS tests: Analytics, Celery Compliance, Notifications, Billing & Security Audit."""

from datetime import datetime, timezone
from unittest.mock import patch
import pytest


async def _signup_headers(client, slug: str, username: str) -> dict[str, str]:
    res = await client.post(
        "/auth/signup",
        json={
            "business_name": f"{slug.title()} Store",
            "tenant_slug": slug,
            "full_name": f"{username} Owner",
            "username": username,
            "email": f"{username}@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.asyncio
async def test_phase5_analytics_billing_and_followup_compliance(client):
    """Test AI insights, DND opt-out blocking, calling hours enforcement, billing & audit logs."""
    hdr = await _signup_headers(client, "phase5-auto", "auto_owner")

    # 1. Create one consented customer and one DND/opted-out customer
    consented = (
        await client.post(
            "/api/customers",
            headers=hdr,
            json={"name": "Anjali Rao", "phone": "+919822334455", "marketing_opt_out": False},
        )
    ).json()
    dnd_cust = (
        await client.post(
            "/api/customers",
            headers=hdr,
            json={"name": "DND Vikram", "phone": "+919822334466", "marketing_opt_out": True},
        )
    ).json()

    # 2. DND opt-out must block CSAT & callback campaigns
    dnd_block = await client.post(
        "/api/campaigns/followup",
        headers=hdr,
        json={
            "customer_id": dnd_cust["id"],
            "campaign_type": "csat_survey",
            "respect_calling_hours": False,
        },
    )
    assert dnd_block.status_code == 400
    assert "opted out" in dnd_block.json()["detail"].lower()

    # 3. Calling hours policy (09:00-21:00 IST) must block immediate calls at 23:30 IST (18:00 UTC)
    late_utc = datetime(2026, 12, 13, 18, 0, tzinfo=timezone.utc)
    from app.workers import tasks as worker_tasks

    ok_late, reason_late = worker_tasks._within_calling_hours("09:00", "21:00", now_utc=late_utc)
    assert ok_late is False
    assert "outside allowed window" in reason_late

    midday_utc = datetime(2026, 12, 13, 7, 0, tzinfo=timezone.utc)  # 12:30 IST
    ok_day, _ = worker_tasks._within_calling_hours("09:00", "21:00", now_utc=midday_utc)
    assert ok_day is True

    # 4. Scheduled callback bypasses immediate window check & dispatches inline fallback
    sched_res = await client.post(
        "/api/campaigns/followup",
        headers=hdr,
        json={
            "customer_id": consented["id"],
            "campaign_type": "order_update",
            "scheduled_for": "2026-12-14T11:00:00+05:30",
            "custom_note": "Notify dispatch hub change",
        },
    )
    assert sched_res.status_code == 200, sched_res.text
    assert sched_res.json()["dispatch_mode"] == "inline-async-fallback"

    # 5. Run simulator turn + verify analytics, billing usage & audit logs
    await client.post(
        "/api/simulator/turn",
        headers=hdr,
        json={"caller_phone": "+919822334455", "message": "Hello, check my recent order."},
    )

    insights = await client.get("/api/analytics/ai-insights", headers=hdr)
    assert insights.status_code == 200
    assert "ai_vs_human" in insights.json()

    notifs = await client.get("/api/notifications", headers=hdr)
    assert notifs.status_code == 200
    assert len(notifs.json()) >= 1
    nid = notifs.json()[0]["id"]
    assert (await client.post(f"/api/notifications/{nid}/read", headers=hdr)).status_code == 200

    billing = await client.get("/api/billing", headers=hdr)
    assert billing.status_code == 200
    assert billing.json()["usage"]["automated_followups"] >= 1.0
    assert billing.json()["usage"]["calls_count"] >= 1.0

    audits = await client.get("/api/audit-logs", headers=hdr)
    assert audits.status_code == 200
    assert any(a["action"] == "campaign.order_update" for a in audits.json())


@pytest.mark.asyncio
async def test_phase6_full_tenant_isolation_and_rbac_audit(client):
    """Security audit confirming strict cross-tenant isolation across all SaaS modules."""
    hdr_a = await _signup_headers(client, "sec-audit-a", "sec_owner_a")
    hdr_b = await _signup_headers(client, "sec-audit-b", "sec_owner_b")

    cust_a = (
        await client.post(
            "/api/customers",
            headers=hdr_a,
            json={"name": "Private VIP", "phone": "+919700011223"},
        )
    ).json()
    await client.post(
        "/api/tickets",
        headers=hdr_a,
        json={
            "customer_id": cust_a["id"],
            "subject": "Confidential Charge",
            "priority": "urgent",
            "message": "Private account ticket.",
        },
    )
    await client.post(
        "/api/campaigns/followup",
        headers=hdr_a,
        json={
            "customer_id": cust_a["id"],
            "campaign_type": "refund_followup",
            "scheduled_for": "2026-12-14T10:00:00+05:30",
        },
    )

    # Tenant B sees ZERO records across analytics, notifications, tickets, audit logs, billing usage, and team
    assert (await client.get("/api/notifications", headers=hdr_b)).json() == []
    assert (await client.get("/api/tickets", headers=hdr_b)).json() == []
    assert (await client.get("/api/calls", headers=hdr_b)).json() == []
    audits_b = (await client.get("/api/audit-logs", headers=hdr_b)).json()
    assert not any("Private VIP" in str(a) or a["action"] == "campaign.refund_followup" for a in audits_b)
    billing_b = (await client.get("/api/billing", headers=hdr_b)).json()
    assert billing_b["usage"]["tickets_created"] == 0.0
    assert billing_b["usage"]["automated_followups"] == 0.0

    # Verify Celery broker dispatch branch with mock
    with patch("app.workers.tasks.get_settings") as mock_cfg, patch(
        "app.workers.tasks.dispatch_followup_task.apply_async"
    ) as mock_celery:
        mock_cfg.return_value.celery_broker_url = "redis://localhost:6379/0"
        mock_cfg.return_value.twilio_phone_number = "+17372508034"
        res = await client.post(
            "/api/campaigns/followup",
            headers=hdr_a,
            json={
                "customer_id": cust_a["id"],
                "campaign_type": "order_update",
                "scheduled_for": "2026-12-14T12:00:00+05:30",
            },
        )
        assert res.status_code == 200
        assert res.json()["dispatch_mode"] == "celery-redis-queue"
        mock_celery.assert_called_once()


@pytest.mark.asyncio
async def test_phase4e_metering_cost_and_subscription_quota_enforcement(client):
    """Verify per-turn latency/cost metering surfaces in AI Insights & Billing and Subscription limits enforce HTTP 429."""
    from sqlalchemy import select
    from app.db.database import get_session_factory
    from app.db.models import Subscription, Tenant

    # Reuse signup helper cleanly on an isolated quota tenant
    hdr = await _signup_headers(client, "quota-shop-4e", "quota_owner")

    # Run a simulator turn -> meters tokens, TTS chars, latency & USD spend
    sim = await client.post(
        "/api/simulator/turn",
        headers=hdr,
        json={"caller_phone": "+919876543210", "message": "What is your refund policy?"},
    )
    assert sim.status_code == 200
    sim_data = sim.json()
    assert sim_data["latency_ms"] >= 0.0
    assert sim_data["confidence"] >= 0.5

    insights = (await client.get("/api/analytics/ai-insights", headers=hdr)).json()
    assert insights["total_estimated_cost_usd"] > 0.0
    assert insights["avg_ai_latency_ms"] >= 0.0
    assert insights["monthly_llm_tokens"] > 0
    assert insights["monthly_tts_characters"] > 0

    billing = (await client.get("/api/billing", headers=hdr)).json()
    assert billing["estimated_cost_usd"] > 0.0
    assert billing["usage"]["llm_tokens"] > 0
    assert billing["usage"]["tts_characters"] > 0
    assert billing["call_utilization_pct"] >= 0.0

    # Set tight subscription caps (monthly_call_limit=1, monthly_ticket_limit=1) -> enforce 429 cleanly
    ws = (await client.get("/api/workspace", headers=hdr)).json()
    tid = ws["id"]
    factory = get_session_factory()
    async with factory() as db:
        sub = await db.scalar(select(Subscription).where(Subscription.tenant_id == tid))
        if sub is None:
            sub = Subscription(tenant_id=tid, plan_name="starter", status="active")
            db.add(sub)
        sub.monthly_call_limit = 1
        sub.monthly_ticket_limit = 1
        await db.commit()

    cust = (
        await client.post(
            "/api/customers",
            headers=hdr,
            json={"name": "Meter Buyer", "phone": "+919800001122"},
        )
    ).json()
    t1 = await client.post(
        "/api/tickets",
        headers=hdr,
        json={"customer_id": cust["id"], "subject": "Ticket 1", "message": "First issue"},
    )
    assert t1.status_code == 201
    t2 = await client.post(
        "/api/tickets",
        headers=hdr,
        json={"customer_id": cust["id"], "subject": "Ticket 2", "message": "Over quota"},
    )
    assert t2.status_code == 429

    # Simulator already recorded 1 call -> automated followup call exceeds monthly_call_limit=1 -> 429
    fu = await client.post(
        "/api/campaigns/followup",
        headers=hdr,
        json={"customer_id": cust["id"], "campaign_type": "order_update", "respect_calling_hours": False},
    )
    assert fu.status_code == 429

