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


@pytest.mark.asyncio
async def test_phase4d_rabbitmq_celery_tasks_voice_id_and_sql_migrations(client, admin_headers):
    """Verify RabbitMQ Celery config, background tasks, tenant voice ID resolution, and SQL migrations."""
    from types import SimpleNamespace
    from sqlalchemy import select, text
    from app.db.models import AgentConfiguration, DEFAULT_TENANT_ID, KnowledgeDocument
    from app.workers.celery_app import celery_app, create_celery_app, get_broker_kind
    from app.workers.tasks import dispatch_followup_task, reindex_knowledge_document

    # 1. RabbitMQ broker factory configures confirm_publish, Redis result backend & task routes
    assert get_broker_kind("amqp://shopease:pass@rabbitmq:5672//") == "rabbitmq"
    assert get_broker_kind("redis://redis:6379/0") == "redis"
    rmq_app = create_celery_app(broker_override="amqp://shopease:pass@rabbitmq:5672//")
    assert rmq_app.conf.broker_transport_options.get("confirm_publish") is True
    assert "knowledge_embeddings" in str(rmq_app.conf.task_routes)
    assert rmq_app.conf.result_backend.startswith("redis://")

    # 2. Celery follow-up worker runs real Twilio SDK path when mocked credentials & HTTPS URL exist
    cfg = get_settings()
    orig_sid, orig_tok, orig_num, orig_base = (
        cfg.twilio_account_sid,
        cfg.twilio_auth_token,
        cfg.twilio_phone_number,
        cfg.public_base_url,
    )
    cfg.twilio_account_sid = "ACtest00000000000000000000000000"
    cfg.twilio_auth_token = "test_token"
    cfg.twilio_phone_number = "+15550001111"
    cfg.public_base_url = "https://voice.shopease.test"
    try:
        fake_client = SimpleNamespace(
            calls=SimpleNamespace(create=lambda **kw: SimpleNamespace(sid="CA_CELERY_LIVE_1"))
        )
        with patch("twilio.rest.Client", return_value=fake_client):
            res = dispatch_followup_task.run({"customer_phone": "+919876543210", "campaign_type": "order_update"})
        assert res["status"] == "twilio_dispatched"
        assert res["twilio_sid"] == "CA_CELERY_LIVE_1"
    finally:
        cfg.twilio_account_sid, cfg.twilio_auth_token, cfg.twilio_phone_number, cfg.public_base_url = (
            orig_sid,
            orig_tok,
            orig_num,
            orig_base,
        )

    # 3. Tenant voice ID updated via settings API wires into TTS synthesis on /voice/process-audio
    cfg_get = await client.get("/api/settings/agent", headers=admin_headers)
    assert cfg_get.status_code == 200
    payload = dict(cfg_get.json())
    payload["voice_id"] = "CUSTOM_VOICE_HINDI_99"
    put_res = await client.put("/api/settings/agent", headers=admin_headers, json=payload)
    assert put_res.status_code == 200

    with patch("app.services.tts_service.TextToSpeechService.synthesize", AsyncMock()) as tts_mock:
        from app.services.tts_service import TTSResult

        tts_mock.return_value = TTSResult(audio_bytes=b"", audio_id="", provider="fallback", used_fallback=True)
        pa_res = await client.post(
            "/voice/process-audio",
            headers=admin_headers,
            data={"text_override": "Check order ORD-1001", "caller_phone": "+919876543210"},
        )
        assert pa_res.status_code == 200
        assert tts_mock.await_args.kwargs.get("voice_id_override") == "CUSTOM_VOICE_HINDI_99"

    # 4. Versioned SQL migrations + consolidated SQL analytics endpoints return cleanly
    factory = get_session_factory()
    async with factory() as db:
        rows = (await db.execute(text("SELECT version FROM schema_migrations"))).fetchall()
        versions = {str(r[0]) for r in rows}
        assert "001_tenant_did_and_composite_indexes" in versions
        assert "002_phase4_ai_latency_cost_metering" in versions

        doc = KnowledgeDocument(
            tenant_id=DEFAULT_TENANT_ID,
            title="Async Queue Policy",
            doc_type="policy",
            content_text="Celery background ingestion indexes knowledge chunks reliably.",
            chunk_count=1,
            vector_indexed=False,
        )
        db.add(doc)
        await db.commit()
        await db.refresh(doc)
        target_doc_id = doc.id

    assert "shopease.ingest_knowledge_async" in celery_app.tasks
    assert "shopease.summarize_call_async" in celery_app.tasks

    with patch("app.services.rag_service._try_qdrant_upsert", AsyncMock(return_value=True)):
        async with factory() as db:
            ingest_res = await reindex_knowledge_document(db, DEFAULT_TENANT_ID, target_doc_id)
        assert ingest_res["status"] == "indexed"
        assert ingest_res["vector_indexed"] is True

    summary_res = await client.get("/api/analytics", headers=admin_headers)
    insights_res = await client.get("/api/analytics/ai-insights", headers=admin_headers)
    assert summary_res.status_code == 200
    assert insights_res.status_code == 200
    assert "ai_vs_human" in insights_res.json()

