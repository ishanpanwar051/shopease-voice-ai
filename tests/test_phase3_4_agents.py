"""Tests for Phase 3 (LLM integration) and Phase 4 (6-agent LangGraph system)."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
import pytest

from app.agents.graph import VoiceAgentOrchestrator
from app.db.database import get_session_factory
from app.services.llm_service import LLMService


@pytest.mark.asyncio
async def test_phase3_llm_fallback_and_mocked_gemini():
    llm = LLMService()
    res_fallback = await llm.generate_reply("Be helpful", [{"role": "user", "content": "Hi"}])
    assert res_fallback.used_fallback is True

    llm.settings.llm_provider = "gemini"
    llm.settings.gemini_api_key = "fake-gemini-key"
    mock_resp = AsyncMock()
    mock_resp.raise_for_status = lambda: None
    mock_resp.json = lambda: {
        "candidates": [{"content": {"parts": [{"text": "Namaste! How can I help?"}]}}]
    }
    with patch("app.services.llm_service.httpx.AsyncClient.post", return_value=mock_resp):
        res_live = await llm.generate_reply("Be helpful", [{"role": "user", "content": "Hi"}])
    assert res_live.used_fallback is False
    assert "Namaste" in res_live.text


@pytest.mark.asyncio
async def test_phase4_all_six_agents_and_workflows():
    orchestrator = VoiceAgentOrchestrator()
    factory = get_session_factory()
    future_date = (datetime.now(timezone.utc) + timedelta(days=5)).strftime("%Y-%m-%d")

    async with factory() as db:
        # 1. Order Management Agent: reschedule delivery
        t1 = await orchestrator.process_turn(
            db,
            call_sid="CA_AGENTS_1",
            caller_phone="+919876543210",
            user_message=f"Please reschedule my order ORD-1001 to {future_date} evening",
            language="en-IN",
        )
        assert t1.agent_name == "order_management"
        assert future_date in t1.reply_text

        # 2a. Refund Agent (HITL pending approval for Rs. 3499 > 2000)
        t2 = await orchestrator.process_turn(
            db,
            call_sid="CA_AGENTS_1",
            caller_phone="+919811223344",
            user_message="I want a refund for order ORD-1002 because screen has a scratch",
            language="en-IN",
        )
        assert t2.agent_name == "refund_agent"
        assert t2.requires_human_approval is True
        assert "supervisor" in t2.reply_text.lower()

        # 2b. Refund Agent (auto-approved Rs. 1299 <= 2000)
        t2b = await orchestrator.process_turn(
            db,
            call_sid="CA_AGENTS_2",
            caller_phone="+919900112233",
            user_message="I want money back refund for ORD-1003",
            language="en-IN",
        )
        assert t2b.agent_name == "refund_agent"
        assert t2b.requires_human_approval is False
        assert "approved" in t2b.reply_text.lower()

        # 3. Product Information Agent
        t3 = await orchestrator.process_turn(
            db,
            call_sid="CA_AGENTS_1",
            caller_phone="+919876543210",
            user_message="What is the price and stock of SonicPods earbuds?",
            language="en-IN",
        )
        assert t3.agent_name == "product_info"
        assert "SonicPods" in t3.reply_text

        # 4. Customer Support Agent (Hindi support)
        t4 = await orchestrator.process_turn(
            db,
            call_sid="CA_AGENTS_HI",
            caller_phone="+919876543210",
            user_message="Namaste madad chahiye",
            language="hi-IN",
        )
        assert t4.agent_name == "customer_support"
        assert any("\u0900" <= ch <= "\u097f" for ch in t4.reply_text)

        # 5. Human Handoff Agent
        t5 = await orchestrator.process_turn(
            db,
            call_sid="CA_AGENTS_1",
            caller_phone="+919876543210",
            user_message="Transfer me to a human agent right now",
            language="en-IN",
        )
        assert t5.agent_name == "human_handoff"
        assert t5.handoff_required is True

        # Shared conversation state persisted across turns
        cached = await orchestrator.state_store.get_json("call_state:CA_AGENTS_1")
        assert cached is not None
        assert len(cached["history"]) >= 4


@pytest.mark.asyncio
async def test_phase4_error_recovery_escalates_to_human_handoff():
    orchestrator = VoiceAgentOrchestrator()
    factory = get_session_factory()
    async with factory() as db:
        with patch(
            "app.agents.tools.lookup_order_tool",
            side_effect=RuntimeError("Simulated DB connection glitch"),
        ):
            turn = await orchestrator.process_turn(
                db,
                call_sid="CA_ERR_REC",
                caller_phone="+919876543210",
                user_message="Check order ORD-1001 status",
                language="en-IN",
            )
    assert turn.agent_name == "human_handoff"
    assert turn.handoff_required is True
