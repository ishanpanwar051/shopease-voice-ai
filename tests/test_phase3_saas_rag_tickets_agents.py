"""Phase 3 SaaS tests: RAG Knowledge Base, Support Tickets, Agent Config & 5 AI Scenarios."""

import pytest
from app.agents.graph import VoiceAgentOrchestrator
from app.db.database import get_session_factory


async def _signup_headers(client, slug: str, username: str) -> dict[str, str]:
    res = await client.post(
        "/auth/signup",
        json={
            "business_name": f"{slug.title()} Co",
            "tenant_slug": slug,
            "full_name": f"{username} Admin",
            "username": username,
            "email": f"{username}@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.asyncio
async def test_phase3_rag_upload_tickets_and_agent_config(client):
    """Test Knowledge Base ingestion/search, Support Tickets CRUD, Agent Config, and isolation."""
    hdr_a = await _signup_headers(client, "rag-store-a", "rag_owner_a")
    hdr_b = await _signup_headers(client, "rag-store-b", "rag_owner_b")

    # 1. Ingest Knowledge Base text + file upload
    kb_res = await client.post(
        "/api/knowledge",
        headers=hdr_a,
        json={
            "title": "Lithium Battery Warranty Guide",
            "doc_type": "warranty",
            "content_text": "All lithium batteries include 18 months replacement warranty for thermal faults.",
        },
    )
    assert kb_res.status_code == 201, kb_res.text

    upload_res = await client.post(
        "/api/knowledge/upload",
        headers=hdr_a,
        data={"title": "Courier Return Handbook", "doc_type": "shipping"},
        files={"file": ("handbook.txt", b"Doorstep pickup completes within 48 hours of return approval.", "text/plain")},
    )
    assert upload_res.status_code == 201, upload_res.text

    search_a = await client.post(
        "/api/knowledge/search",
        headers=hdr_a,
        json={"query": "replacement warranty thermal faults", "top_k": 2},
    )
    assert search_a.status_code == 200
    assert len(search_a.json()["hits"]) >= 1
    assert "Lithium Battery Warranty Guide" in search_a.json()["hits"][0]["title"]

    # Tenant B cannot retrieve Tenant A KB docs
    search_b = await client.post(
        "/api/knowledge/search",
        headers=hdr_b,
        json={"query": "lithium battery replacement warranty"},
    )
    assert search_b.status_code == 200
    assert search_b.json()["hits"] == []

    # 2. Support Ticket flow
    cust = (
        await client.post(
            "/api/customers",
            headers=hdr_a,
            json={"name": "Rohan Das", "phone": "+919800001111"},
        )
    ).json()
    tkt = await client.post(
        "/api/tickets",
        headers=hdr_a,
        json={
            "customer_id": cust["id"],
            "subject": "Courier hasn't scanned parcel",
            "category": "delivery_delay",
            "priority": "high",
            "message": "Customer called regarding delay.",
        },
    )
    assert tkt.status_code == 201, tkt.text
    tid = tkt.json()["id"]

    msg_res = await client.post(
        f"/api/tickets/{tid}/messages",
        headers=hdr_a,
        json={"message": "Escalated to courier hub manager.", "is_internal_note": True},
    )
    assert msg_res.status_code == 201

    patch_res = await client.patch(
        f"/api/tickets/{tid}",
        headers=hdr_a,
        json={"status": "in_progress"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "in_progress"

    # Cross-tenant ticket denied
    assert (await client.get(f"/api/tickets/{tid}", headers=hdr_b)).status_code == 404

    # 3. Agent Config GET/PUT
    cfg_get = await client.get("/api/settings/agent", headers=hdr_a)
    assert cfg_get.status_code == 200
    payload = cfg_get.json()
    payload["agent_name"] = "Riya AI"
    cfg_put = await client.put("/api/settings/agent", headers=hdr_a, json=payload)
    assert cfg_put.status_code == 200
    assert cfg_put.json()["agent_name"] == "Riya AI"


@pytest.mark.asyncio
async def test_phase3_seven_agents_and_five_scenarios():
    """Verify Scenarios 1-5 execute real tools cleanly across the 7 LangGraph agents."""
    orchestrator = VoiceAgentOrchestrator()
    factory = get_session_factory()

    async with factory() as db:
        # Scenario 1a: Expedited delivery unavailable for ORD-1002 -> honest refusal
        s1_unavail = await orchestrator.process_turn(
            db,
            call_sid="SCEN-1A",
            caller_phone="+919811223344",
            user_message="Can you deliver my order ORD-1002 in 3 days with expedited delivery?",
            language="en-IN",
        )
        assert s1_unavail.agent_name == "delivery_agent"
        assert "not available" in s1_unavail.reply_text.lower() or "unavailable" in s1_unavail.reply_text.lower()

        # Scenario 1b: Expedited delivery confirmed for ORD-1001
        s1_avail = await orchestrator.process_turn(
            db,
            call_sid="SCEN-1B",
            caller_phone="+919876543210",
            user_message="My order ORD-1001 is expected later. Can you expedite delivery?",
            language="en-IN",
        )
        assert s1_avail.agent_name == "delivery_agent"
        assert "confirmed" in s1_avail.reply_text.lower()

        # Scenario 2: Current shipment location for ORD-1001 (location + timestamp, not live GPS)
        s2 = await orchestrator.process_turn(
            db,
            call_sid="SCEN-2",
            caller_phone="+919876543210",
            user_message="Where is my product right now for ORD-1001 tracking?",
            language="en-IN",
        )
        assert s2.agent_name == "delivery_agent"
        assert "BD-99881122" in s2.reply_text
        assert "Delhi NCR Sortation Hub" in s2.reply_text

        # Scenario 3: Product quality evidence with ratings & reviews
        s3 = await orchestrator.process_turn(
            db,
            call_sid="SCEN-3",
            caller_phone="+919876543210",
            user_message="Is SonicPods wireless earbuds good quality? What do reviews say?",
            language="en-IN",
        )
        assert s3.agent_name == "product_info"
        assert "review" in s3.reply_text.lower()

        # Scenario 4: Return request workflow on delivered ORD-1003
        s4 = await orchestrator.process_turn(
            db,
            call_sid="SCEN-4",
            caller_phone="+919900112233",
            user_message="I want to return my product ORD-1003 because cable is damaged.",
            language="en-IN",
        )
        assert s4.agent_name == "refund_agent"
        assert "approved" in s4.reply_text.lower()

        # Scenario 5: Delivery delay auto-opens support ticket
        s5 = await orchestrator.process_turn(
            db,
            call_sid="SCEN-5",
            caller_phone="+919876543210",
            user_message="My order ORD-1001 has not arrived yet and is delayed.",
            language="en-IN",
        )
        assert s5.agent_name == "delivery_agent"
        assert any("TKT-" in t for t in s5.tool_results)


@pytest.mark.asyncio
async def test_phase4c_hybrid_bm25_rrf_rerank_and_multilingual_rag(client):
    """Verify Phase 4C hybrid BM25+RRF+rerank, bilingual Hindi/Hinglish recall, UUIDv5 Qdrant IDs, mocked Gemini embed, and delete cleanup."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, patch

    from app.config import get_settings
    from app.services import rag_service

    hdr = await _signup_headers(client, "rag-phase4c-store", "rag_4c_owner")

    # 1. Ingest diverse policy documents including exact SKU / SLA facts
    await client.post(
        "/api/knowledge",
        headers=hdr,
        json={
            "title": "Return and Refund Policy",
            "doc_type": "policy",
            "content_text": (
                "Customers can return eligible items within 7 days of delivery. "
                "Refund money is credited within 5 business days after quality check."
            ),
        },
    )
    await client.post(
        "/api/knowledge",
        headers=hdr,
        json={
            "title": "Courier Delay and Tracking FAQ",
            "doc_type": "shipping",
            "content_text": (
                "Courier dispatch happens within 24 hours. If shipment tracking shows delay "
                "exceeding 48 hours due to weather, a priority ticket is escalated automatically."
            ),
        },
    )
    warranty_doc = await client.post(
        "/api/knowledge",
        headers=hdr,
        json={
            "title": "SonicPods Replacement Warranty",
            "doc_type": "warranty",
            "content_text": (
                "Model SKU-7749 SonicPods carry a 12 month brand replacement warranty for hardware defects."
            ),
        },
    )
    assert warranty_doc.status_code == 201
    warranty_id = warranty_doc.json()["id"]

    # 2. Hinglish query should rank Return and Refund Policy #1 via bilingual concept tokens
    hinglish_res = await client.post(
        "/api/knowledge/search",
        headers=hdr,
        json={"query": "paise wapas kitne din me aate hai", "top_k": 3},
    )
    assert hinglish_res.status_code == 200
    h_data = hinglish_res.json()
    assert h_data["backend"] == "hybrid-bm25-rrf-rerank"
    assert h_data["reranked"] is True
    assert h_data["hits"]
    assert "Refund" in h_data["hits"][0]["title"]
    assert "bm25_score" in h_data["hits"][0] and "rerank_score" in h_data["hits"][0]

    # 3. Devanagari Hindi query should match Courier Delay FAQ via Unicode + bilingual tokens
    hindi_res = await client.post(
        "/api/knowledge/search",
        headers=hdr,
        json={"query": "डिलीवरी में देरी क्यों है", "top_k": 3},
    )
    assert hindi_res.status_code == 200
    hi_hits = hindi_res.json()["hits"]
    assert hi_hits
    assert "Courier" in hi_hits[0]["title"] or "Delay" in hi_hits[0]["title"]

    # 4. Exact SKU rerank test should boost SonicPods Warranty #1
    sku_res = await client.post(
        "/api/knowledge/search",
        headers=hdr,
        json={"query": "SKU-7749 hardware warranty", "top_k": 3},
    )
    assert sku_res.status_code == 200
    assert sku_res.json()["hits"][0]["doc_id"] == warranty_id

    # 5. Deterministic UUIDv5 prevents >1000-chunk Qdrant ID collisions
    id_a = rag_service._point_uuid("tenant-x", 1, 1005)
    id_b = rag_service._point_uuid("tenant-x", 2, 5)
    assert id_a != id_b and id_a == rag_service._point_uuid("tenant-x", 1, 1005)

    # 6. Mock Gemini text-embedding-004 adapter path
    settings = get_settings()
    orig_key = settings.gemini_api_key
    settings.gemini_api_key = "fake-gemini-key"
    try:
        mock_resp = SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"embeddings": [{"values": [0.5, 0.25, 0.1]}, {"values": [0.4, 0.2, 0.1]}]},
        )
        with patch("app.services.rag_service.httpx.AsyncClient.post", AsyncMock(return_value=mock_resp)):
            vecs, provider = await rag_service.embed_texts(["refund policy", "paise wapas"])
        assert provider.startswith("gemini:")
        assert len(vecs) == 2 and len(vecs[0]) == 3
    finally:
        settings.gemini_api_key = orig_key

    # 7. Deleting KB doc invokes vector cleanup cleanly
    with patch("app.services.rag_service.delete_knowledge_vectors", AsyncMock(return_value=True)) as del_mock:
        del_res = await client.delete(f"/api/knowledge/{warranty_id}", headers=hdr)
    assert del_res.status_code == 200
    del_mock.assert_awaited_once()

