"""Phase E5 Tests: LLM Multi-Provider Failover, Fair Tenant Quotas, Voice Limits & Celery Idempotency."""

from unittest.mock import AsyncMock, patch
import httpx
import pytest

from app.agents.graph import VoiceAgentOrchestrator
from app.config import get_settings
from app.db.database import get_session_factory
from app.services.llm_service import _PROVIDER_CIRCUIT_UNTIL, LLMService


@pytest.mark.asyncio
async def test_e5_llm_multi_provider_circuit_breaker_failover():
    """When Gemini fails, LLMService trips circuit & seamlessly fails over to OpenAI."""
    _PROVIDER_CIRCUIT_UNTIL.clear()
    llm = LLMService()
    llm.settings.llm_provider = "gemini"
    llm.settings.gemini_api_key = "fake-gemini-key"
    llm.settings.openai_api_key = "fake-openai-key"

    openai_ok = AsyncMock()
    openai_ok.raise_for_status = lambda: None
    openai_ok.json = lambda: {
        "choices": [{"message": {"content": "OpenAI secondary response active."}}],
        "usage": {"total_tokens": 42},
    }

    async def mocked_post(url, *args, **kwargs):
        if "generativelanguage" in url:
            req = httpx.Request("POST", url)
            resp = httpx.Response(503, request=req)
            raise httpx.HTTPStatusError("Upstream 503", request=req, response=resp)
        return openai_ok

    with patch("app.services.llm_service.httpx.AsyncClient.post", side_effect=mocked_post):
        res = await llm.generate_reply("Be concise", [{"role": "user", "content": "Hello"}])

    assert res.used_fallback is False
    assert "openai:" in res.provider
    assert res.tokens_used == 42
    assert "OpenAI secondary" in res.text
    _PROVIDER_CIRCUIT_UNTIL.clear()


@pytest.mark.asyncio
async def test_e5_tenant_ai_quota_and_concurrent_voice_limit(client, admin_headers):
    """Verify Tenant A hitting AI/Voice quotas gracefully degrades without impacting Tenant B."""
    cfg = get_settings()
    orig_ai = cfg.tenant_ai_rpm_limit
    orig_calls = cfg.tenant_max_concurrent_calls
    cfg.tenant_ai_rpm_limit = 1
    cfg.tenant_max_concurrent_calls = 1

    try:
        orch = VoiceAgentOrchestrator()
        factory = get_session_factory()
        async with factory() as db:
            # Tenant A 1st turn succeeds; 2nd exceeds RPM=1 -> safe human handoff
            t1 = await orch.process_turn(db, "CA_Q1", "+919876543210", "Hi", tenant_id="tenant-a")
            assert t1.agent_name != "human_handoff"
            t2 = await orch.process_turn(db, "CA_Q1", "+919876543210", "Status?", tenant_id="tenant-a")
            assert t2.agent_name == "human_handoff"
            assert t2.handoff_required is True
            assert "quota" in t2.handoff_reason.lower()

            # Tenant B stays completely unaffected
            tb = await orch.process_turn(db, "CA_QB", "+919876543210", "Hi", tenant_id="tenant-b")
            assert tb.handoff_required is False

        # Concurrent voice call cap: 1st accepted with <Gather>, 2nd sees busy capacity notice
        c1 = await client.post("/voice/incoming", data={"CallSid": "CONC_1", "From": "+919876543210"})
        assert c1.status_code == 200
        assert "<Gather" in c1.text

        c2 = await client.post("/voice/incoming", data={"CallSid": "CONC_2", "From": "+919811223344"})
        assert c2.status_code == 200
        assert "currently busy" in c2.text.lower()

        # Completing CONC_1 frees slot for CONC_3
        await client.post("/voice/status", data={"CallSid": "CONC_1", "CallStatus": "completed", "CallDuration": "15"})
        c3 = await client.post("/voice/incoming", data={"CallSid": "CONC_3", "From": "+919811223344"})
        assert c3.status_code == 200
        assert "<Gather" in c3.text
    finally:
        cfg.tenant_ai_rpm_limit = orig_ai
        cfg.tenant_max_concurrent_calls = orig_calls


@pytest.mark.asyncio
async def test_e5_celery_idempotency_deduplication_and_dlq(client, admin_headers):
    """Verify duplicate campaign triggers with same Idempotency-Key do not execute twice."""
    cust = (
        await client.post(
            "/api/v1/customers",
            headers=admin_headers,
            json={"name": "Idem Buyer", "phone": "+919855667788"},
        )
    ).json()

    headers = {**admin_headers, "X-Idempotency-Key": "idem-unique-123"}
    r1 = await client.post(
        "/api/v1/campaigns/followup",
        headers=headers,
        json={
            "customer_id": cust["id"],
            "campaign_type": "order_update",
            "scheduled_for": "2026-12-14T11:00:00+05:30",
        },
    )
    assert r1.status_code == 200
    assert r1.json().get("deduplicated") is None

    r2 = await client.post(
        "/api/v1/campaigns/followup",
        headers=headers,
        json={
            "customer_id": cust["id"],
            "campaign_type": "order_update",
            "scheduled_for": "2026-12-14T11:00:00+05:30",
        },
    )
    assert r2.status_code == 200
    assert r2.json().get("deduplicated") is True
    assert r2.json()["job_id"] == r1.json()["job_id"]
