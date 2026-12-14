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
