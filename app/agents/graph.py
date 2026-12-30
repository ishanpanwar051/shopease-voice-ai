"""LangGraph 7-Agent orchestration workflow for ShopEase Voice & Support SaaS."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import re
import time
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.state import AgentState
from app.agents import tools as agent_tools
from app.config import get_settings
from app.db.models import DEFAULT_TENANT_ID, AgentConfiguration
from app.services import business_service
from app.services.llm_service import LLMService
from app.services.state_store import ConversationStateStore, get_state_store

logger = logging.getLogger(__name__)

_ORD_RE = re.compile(r"\bORD-[A-Z0-9]{3,12}\b", re.IGNORECASE)
_TRK_RE = re.compile(r"\bTRK-[A-Z0-9-]{3,20}\b", re.IGNORECASE)


@dataclass
class AgentTurnResult:
    """Result returned after executing one multi-agent conversational turn."""

    reply_text: str
    agent_name: str
    intent: str
    language: str
    requires_human_approval: bool
    handoff_required: bool
    handoff_reason: str
    tool_results: list[str]
    confidence: float = 1.0
    verified: bool = True
    latency_ms: float = 0.0
    tokens_used: int = 0


def _format_voice_prompt(agent_role: str, language: str, agent_display_name: str = "ShopEase AI") -> str:
    now_ist = datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime(
        "%A, %d %B %Y, %I:%M %p IST"
    )
    lang_instruction = (
        "Respond naturally in warm conversational Hindi/Hinglish: write Hindi words in clean Devanagari script "
        "(like नमस्ते, अभी, आपका, बिल्कुल) mixed naturally with everyday English words (like order, delivery, refund, time) "
        "so phone voice synthesis pronounces every word clearly."
        if language.startswith("hi")
        else "Respond naturally in warm, polite, conversational Indian English."
    )
    return (
        f"You are {agent_display_name} ({agent_role}) speaking on a live support session. "
        f"Current live date and time: {now_ist}. {lang_instruction} "
        "Speak clearly in 1-3 concise sentences with NO markdown, bullets, or asterisks. "
        "Strict accuracy rules: Rely ONLY on verified backend tool results for order status, payment, courier tracking "
        "(explain the recorded location and timestamp accurately—never call it live GPS), expedited delivery availability "
        "(never promise faster delivery unless confirmed by backend tool), product quality (cite verified ratings/reviews "
        "and never claim condition of a single unopened item without evidence), and Knowledge Base sources."
    )


def build_voice_agent_graph(db: AsyncSession, llm: LLMService):
    """Build and compile the 7-agent LangGraph StateGraph + Response Verifier bound to the active DB session."""

    async def supervisor_node(state: AgentState) -> AgentState:
        """Agent 1 (Supervisor): Classifies caller intent, confidence, context carry-forward, and entities."""
        if state.get("error_count", 0) >= 2:
            return {
                "current_agent": "supervisor",
                "intent": "human_handoff",
                "intent_confidence": 1.0,
                "handoff_reason": "Repeated errors triggered automatic escalation.",
            }

        msg = state.get("user_message", "")
        extracted = await llm.classify_intent(
            msg,
            state.get("history", []),
            provider_override=state.get("llm_provider_override", ""),
            model_override=state.get("llm_model_override", ""),
        )
        conf = float(extracted.get("confidence", 0.75))
        streak = 0 if conf >= 0.45 else int(state.get("low_confidence_streak", 0)) + 1

        if streak >= 2 and extracted["intent"] == "customer_support":
            return {
                "current_agent": "supervisor",
                "intent": "human_handoff",
                "intent_confidence": conf,
                "low_confidence_streak": streak,
                "handoff_reason": "Repeated low-confidence intent classification triggered human escalation.",
            }

        order_no = str(extracted.get("order_number") or "")
        msg_lower = msg.lower()
        contextual_order_intents = {"order_management", "delivery_tracking", "refund"}
        follow_up_cues = ("it", "this", "that", "same", "reschedule", "cancel", "expedite", "refund", "isko", "ise", "uska", "wahi")
        if not order_no and state.get("last_order_number") and extracted["intent"] in contextual_order_intents:
            if any(re.search(rf"\b{cue}\b", msg_lower) for cue in follow_up_cues):
                order_no = str(state["last_order_number"])

        return {
            "current_agent": "supervisor",
            "intent": str(extracted["intent"]),
            "intent_confidence": conf,
            "low_confidence_streak": streak,
            "extracted_order_number": order_no,
            "extracted_tracking_number": str(extracted.get("tracking_number", "")),
            "extracted_date": str(extracted.get("delivery_date", "")),
            "extracted_slot": str(extracted.get("delivery_slot", "")),
            "extracted_query": str(extracted.get("product_query", "")),
            "extracted_reason": str(extracted.get("refund_reason", "")),
        }

    async def order_management_node(state: AgentState) -> AgentState:
        """Agent 2 (Order Agent): Order status, payment check, rescheduling, cancellation."""
        try:
            msg = state.get("user_message", "")
            msg_lower = msg.lower()
            order_no = state.get("extracted_order_number", "")
            new_date = state.get("extracted_date", "")
            new_slot = state.get("extracted_slot", "")
            lang = state.get("language", "en-IN")
            tid = state.get("tenant_id", DEFAULT_TENANT_ID)

            if not order_no:
                tool_out = await agent_tools.lookup_customer_orders_tool(
                    db, state.get("caller_phone", ""), tenant_id=tid
                )
            elif any(w in msg_lower for w in ("cancel", "radd", "रद्द")):
                tool_out = await agent_tools.cancel_order_tool(db, order_no, msg, tenant_id=tid)
            elif new_date or any(
                w in msg_lower for w in ("reschedule", "change delivery", "shift", "date", "slot", "badal")
            ):
                if new_date:
                    tool_out = await agent_tools.reschedule_delivery_tool(
                        db, order_no, new_date, new_slot or None, tenant_id=tid
                    )
                else:
                    order_info = await agent_tools.lookup_order_tool(db, order_no, tenant_id=tid)
                    tool_out = f"{order_info} Ask caller to specify preferred YYYY-MM-DD date and time slot."
            else:
                tool_out = await agent_tools.lookup_order_tool(db, order_no, tenant_id=tid)

            ctx_note = f"\nCustomer context: {state.get('customer_context')}" if state.get("customer_context") else ""
            llm_res = await llm.generate_reply(
                _format_voice_prompt("Order Management Specialist", lang, state.get("agent_display_name", "ShopEase AI")),
                state.get("history", [])
                + [{"role": "user", "content": f"Customer said: {msg}{ctx_note}\nBackend tool result: {tool_out}"}],
                provider_override=state.get("llm_provider_override", ""),
                model_override=state.get("llm_model_override", ""),
            )
            final_text = (
                f"जी बिल्कुल! आपके ऑर्डर की जानकारी: {tool_out}" if lang.startswith("hi") else tool_out
            ) if (llm_res.used_fallback or not llm_res.text) else llm_res.text
            return {
                "current_agent": "order_management",
                "tool_results": [tool_out],
                "final_response": final_text,
            }
        except Exception as exc:
            logger.exception("Order Management agent error: %s", exc)
            return {
                "current_agent": "order_management",
                "error_count": state.get("error_count", 0) + 1,
                "handoff_reason": f"Order agent failure: {exc}",
            }

    async def delivery_agent_node(state: AgentState) -> AgentState:
        """Agent 3 (Delivery Agent): Tracks shipments, delays, and verified expedited options."""
        try:
            msg = state.get("user_message", "")
            msg_lower = msg.lower()
            order_no = state.get("extracted_order_number", "")
            trk_no = state.get("extracted_tracking_number", "")
            lang = state.get("language", "en-IN")
            tid = state.get("tenant_id", DEFAULT_TENANT_ID)
            results: list[str] = []

            target = order_no or trk_no
            if not target:
                orders_summary = await agent_tools.lookup_customer_orders_tool(
                    db, state.get("caller_phone", ""), tenant_id=tid
                )
                results.append(orders_summary)
                tool_out = f"{orders_summary} Ask caller to confirm which order or tracking ID to check."
            elif any(w in msg_lower for w in ("expedite", "faster", "urgent", "3 day", "early", "jaldi")):
                avail, opt_msg = await agent_tools.check_delivery_options(db, target, tenant_id=tid)
                results.append(opt_msg)
                if avail:
                    ok, exp_msg = await agent_tools.request_expedited_delivery(db, target, tenant_id=tid)
                    results.append(exp_msg)
                    tool_out = f"{opt_msg} {exp_msg}" if ok else opt_msg
                else:
                    tool_out = opt_msg
            else:
                trk_msg, is_delayed, resolved_order = await agent_tools.track_shipment(db, target, tenant_id=tid)
                results.append(trk_msg)
                if is_delayed or any(w in msg_lower for w in ("not arrived", "delay", "late", "nahi aaya")):
                    tkt_msg = await agent_tools.create_support_ticket(
                        db,
                        customer_id_or_phone=state.get("caller_phone", ""),
                        issue=f"Delivery delay inquiry: {msg}",
                        category="delivery_delay",
                        priority="high" if is_delayed else "medium",
                        order_number=resolved_order or order_no,
                        call_sid=state.get("call_sid", ""),
                        tenant_id=tid,
                    )
                    results.append(tkt_msg)
                    tool_out = f"{trk_msg} {tkt_msg}"
                else:
                    tool_out = trk_msg

            ctx_note = f"\nCustomer context: {state.get('customer_context')}" if state.get("customer_context") else ""
            llm_res = await llm.generate_reply(
                _format_voice_prompt("Delivery & Shipment Tracking Specialist", lang, state.get("agent_display_name", "ShopEase AI")),
                state.get("history", [])
                + [{"role": "user", "content": f"Customer said: {msg}{ctx_note}\nBackend tool results: {tool_out}"}],
                provider_override=state.get("llm_provider_override", ""),
                model_override=state.get("llm_model_override", ""),
            )
            final_text = (
                f"डिलीवरी अपडेट: {tool_out}" if lang.startswith("hi") else tool_out
            ) if (llm_res.used_fallback or not llm_res.text) else llm_res.text
            return {
                "current_agent": "delivery_agent",
                "tool_results": results or [tool_out],
                "final_response": final_text,
            }
        except Exception as exc:
            logger.exception("Delivery agent error: %s", exc)
            return {
                "current_agent": "delivery_agent",
                "error_count": state.get("error_count", 0) + 1,
                "handoff_reason": f"Delivery agent failure: {exc}",
            }

    async def refund_agent_node(state: AgentState) -> AgentState:
        """Agent 4 (Return & Refund Agent): Validates return rules, initiates workflows & HITL."""
        try:
            msg = state.get("user_message", "")
            msg_lower = msg.lower()
            order_no = state.get("extracted_order_number", "")
            reason = state.get("extracted_reason", msg)
            lang = state.get("language", "en-IN")
            tid = state.get("tenant_id", DEFAULT_TENANT_ID)

            hitl = False
            if not order_no:
                orders_info = await agent_tools.lookup_customer_orders_tool(
                    db, state.get("caller_phone", ""), tenant_id=tid
                )
                tool_out = f"{orders_info} Please ask the customer which order number they want a return or refund for."
            elif "status" in msg_lower and "return" not in msg_lower:
                tool_out = await agent_tools.check_refund_status(db, order_no, tenant_id=tid)
            else:
                tool_out, hitl = await agent_tools.create_return_request(
                    db,
                    order_number=order_no,
                    reason=reason,
                    call_sid=state.get("call_sid", ""),
                    tenant_id=tid,
                )

            ctx_note = f"\nCustomer context: {state.get('customer_context')}" if state.get("customer_context") else ""
            llm_res = await llm.generate_reply(
                _format_voice_prompt("Return & Refund Specialist", lang, state.get("agent_display_name", "ShopEase AI")),
                state.get("history", [])
                + [{"role": "user", "content": f"Customer said: {msg}{ctx_note}\nBackend tool result: {tool_out}"}],
                provider_override=state.get("llm_provider_override", ""),
                model_override=state.get("llm_model_override", ""),
            )
            final_text = (
                f"रिफंड अपडेट: {tool_out}" if lang.startswith("hi") else tool_out
            ) if (llm_res.used_fallback or not llm_res.text) else llm_res.text
            return {
                "current_agent": "refund_agent",
                "tool_results": [tool_out],
                "requires_human_approval": hitl,
                "final_response": final_text,
            }
        except Exception as exc:
            logger.exception("Refund agent error: %s", exc)
            return {
                "current_agent": "refund_agent",
                "error_count": state.get("error_count", 0) + 1,
                "handoff_reason": f"Refund agent failure: {exc}",
            }

    async def product_info_node(state: AgentState) -> AgentState:
        """Agent 5 (Product Knowledge Agent): Dynamic tokenized catalog search, specs & reviews."""
        try:
            msg = state.get("user_message", "")
            query = state.get("extracted_query", "") or msg
            lang = state.get("language", "en-IN")
            tid = state.get("tenant_id", DEFAULT_TENANT_ID)

            tool_out = await agent_tools.search_products_tool(db, query, tenant_id=tid)

            ctx_note = f"\nCustomer context: {state.get('customer_context')}" if state.get("customer_context") else ""
            llm_res = await llm.generate_reply(
                _format_voice_prompt("Product Knowledge Specialist", lang, state.get("agent_display_name", "ShopEase AI")),
                state.get("history", [])
                + [{"role": "user", "content": f"Customer asked: {msg}{ctx_note}\nVerified catalog & reviews: {tool_out}"}],
                provider_override=state.get("llm_provider_override", ""),
                model_override=state.get("llm_model_override", ""),
            )
            final_text = (
                f"प्रोडक्ट की जानकारी: {tool_out}"
                if lang.startswith("hi")
                else f"Here is the verified product details and customer review evidence: {tool_out}"
            ) if (llm_res.used_fallback or not llm_res.text) else llm_res.text
            return {
                "current_agent": "product_info",
                "tool_results": [tool_out],
                "final_response": final_text,
            }
        except Exception as exc:
            logger.exception("Product Info agent error: %s", exc)
            return {
                "current_agent": "product_info",
                "error_count": state.get("error_count", 0) + 1,
                "handoff_reason": f"Product agent failure: {exc}",
            }

    async def customer_support_node(state: AgentState) -> AgentState:
        """Agent 6 (Customer Support Agent): RAG policy search, ticket logging & general assistance."""
        try:
            msg = state.get("user_message", "")
            msg_lower = msg.lower()
            lang = state.get("language", "en-IN")
            tid = state.get("tenant_id", DEFAULT_TENANT_ID)

            rag_context = await agent_tools.search_knowledge_base_tool(db, msg, tenant_id=tid)
            caller_info = state.get("customer_context") or await agent_tools.lookup_customer_orders_tool(
                db, state.get("caller_phone", ""), tenant_id=tid
            )
            results = [rag_context]

            if any(w in msg_lower for w in ("ticket", "complaint", "issue log", "darj")):
                ticket_msg = await agent_tools.create_support_ticket(
                    db,
                    customer_id_or_phone=state.get("caller_phone", ""),
                    issue=msg,
                    category="support_inquiry",
                    priority="medium",
                    order_number=state.get("extracted_order_number", ""),
                    call_sid=state.get("call_sid", ""),
                    tenant_id=tid,
                )
                results.append(ticket_msg)

            llm_res = await llm.generate_reply(
                _format_voice_prompt("AI Support Specialist", lang, state.get("agent_display_name", "ShopEase AI")),
                state.get("history", [])
                + [
                    {
                        "role": "user",
                        "content": (
                            f"Customer said: {msg}\n"
                            f"Knowledge Base RAG matches: {rag_context}\n"
                            f"Caller context: {caller_info}\n"
                            f"Action results: {' | '.join(results[1:])}"
                        ),
                    }
                ],
                provider_override=state.get("llm_provider_override", ""),
                model_override=state.get("llm_model_override", ""),
            )
            if llm_res.used_fallback or not llm_res.text:
                if lang.startswith("hi"):
                    final_text = (
                        "नमस्ते! मैं शॉप-ईज़ एआई सपोर्ट असिस्टेंट हूँ। मैं आपके ऑर्डर, डिलीवरी ट्रैकिंग, "
                        "रिफंड और पॉलिसी जानकारी में मदद कर सकता हूँ। कृपया बताएं मैं क्या मदद करूँ?"
                    )
                elif len(results) > 1 or ("Source:" in rag_context and "No matching" not in rag_context):
                    final_text = " ".join(results)
                else:
                    final_text = (
                        "Hello! I am the ShopEase AI support assistant. I can help you track shipments, "
                        "check orders, answer store policy questions, or review returns. How may I help today?"
                    )
            else:
                final_text = llm_res.text

            return {
                "current_agent": "customer_support",
                "tool_results": results,
                "final_response": final_text,
            }
        except Exception as exc:
            logger.exception("Customer Support agent error: %s", exc)
            return {
                "current_agent": "customer_support",
                "error_count": state.get("error_count", 0) + 1,
                "handoff_reason": f"Customer support error: {exc}",
            }

    async def verify_response_node(state: AgentState) -> AgentState:
        """Verification Guard: Ensures generated reply contains no ungrounded IDs or false promises."""
        reply = (state.get("final_response") or "").strip()
        tool_joined = " ".join(state.get("tool_results") or []).upper()
        user_upper = (state.get("user_message") or "").upper()
        grounded_haystack = f"{tool_joined} {user_upper} {(state.get('customer_context') or '').upper()}"

        if not reply:
            return {
                "verification_passed": False,
                "verification_notes": "Empty specialist response; fell back to tool summary.",
                "final_response": " ".join(state.get("tool_results") or []) or "How may I help you further today?",
            }

        # 1. Verify every ORD-/TRK- identifier cited in LLM response exists in grounded backend outputs
        cited_ids = {m.upper() for m in _ORD_RE.findall(reply) + _TRK_RE.findall(reply)}
        ungrounded = [cid for cid in cited_ids if cid not in grounded_haystack]
        if ungrounded:
            logger.warning("Response verification blocked hallucinated ID(s) %s", ungrounded)
            safe_fallback = " ".join(state.get("tool_results") or []) or reply
            return {
                "verification_passed": False,
                "verification_notes": f"Blocked ungrounded ID(s): {', '.join(ungrounded)}",
                "final_response": safe_fallback,
            }

        # 2. Prevent false expedited delivery confirmation when tool confirmed unavailable
        reply_lower = reply.lower()
        tool_lower = tool_joined.lower()
        if (
            ("not available" in tool_lower or "unavailable" in tool_lower)
            and any(p in reply_lower for p in ("expedited delivery is confirmed", "upgraded to expedited", "will arrive faster"))
        ):
            logger.warning("Response verification caught contradictory expedited promise.")
            return {
                "verification_passed": False,
                "verification_notes": "Blocked false expedited delivery promise contradicting tool evidence.",
                "final_response": " ".join(state.get("tool_results") or []) or reply,
            }

        return {
            "verification_passed": True,
            "verification_notes": "Verified against backend tool evidence.",
        }

    async def human_handoff_node(state: AgentState) -> AgentState:
        """Agent 7 (Escalation Agent): Marks call transfer and emits operator escalation summary."""
        lang = state.get("language", "en-IN")
        reason = state.get("handoff_reason", "") or "Customer requested or requires human specialist assistance."
        tid = state.get("tenant_id", DEFAULT_TENANT_ID)
        tool_note = await agent_tools.transfer_to_human(
            db, call_sid=state.get("call_sid", ""), reason=reason, tenant_id=tid
        )
        if lang.startswith("hi"):
            reply = (
                "मैं आपकी कॉल को अभी हमारे सीनियर ह्यूमन सपोर्ट एजेंट को ट्रांसफर कर रहा हूँ। "
                "कृपया लाइन पर बने रहें।"
            )
        else:
            reply = (
                "I am transferring your call to a senior human support specialist along with your conversation details. "
                "Please stay on the line."
            )
        return {
            "current_agent": "human_handoff",
            "handoff_required": True,
            "handoff_reason": reason,
            "tool_results": [tool_note],
            "verification_passed": True,
            "final_response": reply,
        }

    def _route_from_supervisor(state: AgentState) -> str:
        mapping = {
            "order_management": "order_management",
            "delivery_tracking": "delivery_agent",
            "refund": "refund_agent",
            "product_info": "product_info",
            "customer_support": "customer_support",
            "human_handoff": "human_handoff",
        }
        return mapping.get(state.get("intent", "customer_support"), "customer_support")

    def _route_after_specialist(state: AgentState) -> str:
        if state.get("error_count", 0) > 0 and not state.get("final_response"):
            return "human_handoff"
        return "verify_response"

    graph = StateGraph(AgentState)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("order_management", order_management_node)
    graph.add_node("delivery_agent", delivery_agent_node)
    graph.add_node("refund_agent", refund_agent_node)
    graph.add_node("product_info", product_info_node)
    graph.add_node("customer_support", customer_support_node)
    graph.add_node("verify_response", verify_response_node)
    graph.add_node("human_handoff", human_handoff_node)

    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        _route_from_supervisor,
        {
            "order_management": "order_management",
            "delivery_agent": "delivery_agent",
            "refund_agent": "refund_agent",
            "product_info": "product_info",
            "customer_support": "customer_support",
            "human_handoff": "human_handoff",
        },
    )
    for specialist in (
        "order_management",
        "delivery_agent",
        "refund_agent",
        "product_info",
        "customer_support",
    ):
        graph.add_conditional_edges(
            specialist,
            _route_after_specialist,
            {"human_handoff": "human_handoff", "verify_response": "verify_response"},
        )
    graph.add_edge("verify_response", END)
    graph.add_edge("human_handoff", END)

    return graph.compile()


class VoiceAgentOrchestrator:
    """Runs one conversational turn with customer context, tenant config, and Redis-backed history."""

    def __init__(
        self,
        llm_service: LLMService | None = None,
        state_store: ConversationStateStore | None = None,
    ) -> None:
        self.llm = llm_service or LLMService()
        self.state_store = state_store or get_state_store()

    async def process_turn(
        self,
        db: AsyncSession,
        call_sid: str,
        caller_phone: str,
        user_message: str,
        language: str = "en-IN",
        tenant_id: str = DEFAULT_TENANT_ID,
    ) -> AgentTurnResult:
        """Load context + tenant config, enforce quota, run 7-agent workflow + verification, and save state."""
        t_started = time.perf_counter()
        cfg = get_settings()
        minute_bucket = int(time.time() // 60)
        ai_hits = await self.state_store.increment_window(
            f"ai_rl:{tenant_id}:{minute_bucket}", window_seconds=60
        )
        day_key = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        token_rec = await self.state_store.get_json(f"ai_tokens:{tenant_id}:{day_key}") or {"total": 0}
        if ai_hits > cfg.tenant_ai_rpm_limit or int(token_rec.get("total", 0)) >= cfg.tenant_daily_token_budget:
            handoff_msg = (
                "क्षमा करें, अभी हमारे एआई सिस्टम पर अधिक लोड है। मैं आपको हमारे सपोर्ट स्पेशलिस्ट से जोड़ रहा हूँ।"
                if language.startswith("hi")
                else "Our AI assistant is currently at tenant capacity. Let me connect you with a human support specialist right away."
            )
            return AgentTurnResult(
                reply_text=handoff_msg,
                agent_name="human_handoff",
                intent="human_handoff",
                language=language,
                requires_human_approval=False,
                handoff_required=True,
                handoff_reason="Tenant AI quota or daily token budget reached.",
                tool_results=[],
                confidence=1.0,
                verified=True,
            )

        agent_cfg = await db.scalar(
            select(AgentConfiguration).where(AgentConfiguration.tenant_id == tenant_id)
        )
        llm_provider_ov = agent_cfg.llm_provider if agent_cfg else ""
        llm_model_ov = agent_cfg.llm_model if agent_cfg else ""
        agent_display_name = agent_cfg.agent_name if agent_cfg else "ShopEase AI"

        state_key = f"call_state:{call_sid}"
        cached = await self.state_store.get_json(state_key) or {
            "history": [],
            "silence_count": 0,
            "last_order_number": "",
            "low_confidence_streak": 0,
        }
        history: list[dict[str, str]] = list(cached.get("history", []))

        # Preload lightweight customer context (verified CRM + orders summary) once or per turn
        customer_context = ""
        if caller_phone and caller_phone != "unknown":
            orders_summary = await agent_tools.get_customer_orders(db, caller_phone, tenant_id=tenant_id)
            if "not found" not in orders_summary.lower():
                customer_context = orders_summary

        compiled = build_voice_agent_graph(db=db, llm=self.llm)
        result_state = await compiled.ainvoke(
            {
                "call_sid": call_sid,
                "tenant_id": tenant_id,
                "caller_phone": caller_phone,
                "user_message": user_message,
                "language": language,
                "history": history,
                "customer_context": customer_context,
                "last_order_number": str(cached.get("last_order_number", "")),
                "low_confidence_streak": int(cached.get("low_confidence_streak", 0)),
                "llm_provider_override": llm_provider_ov,
                "llm_model_override": llm_model_ov,
                "agent_display_name": agent_display_name,
                "error_count": 0,
                "requires_human_approval": False,
                "handoff_required": False,
                "handoff_reason": "",
                "verification_passed": True,
                "tool_results": [],
            }
        )

        reply = result_state.get("final_response", "Thank you for contacting ShopEase support.")
        updated_history = (
            history
            + [
                {"role": "user", "content": user_message},
                {"role": "assistant", "content": reply},
            ]
        )[-12:]

        est_tokens = max(50, (len(user_message) + len(reply)) // 3)
        token_rec["total"] = int(token_rec.get("total", 0)) + est_tokens
        await self.state_store.set_json(f"ai_tokens:{tenant_id}:{day_key}", token_rec, ttl_seconds=86400)
        await business_service.record_usage(db, tenant_id=tenant_id, metric_name="llm_tokens", quantity=float(est_tokens))
        await db.commit()

        active_ord = str(result_state.get("extracted_order_number") or cached.get("last_order_number") or "")
        cached["history"] = updated_history
        cached["silence_count"] = 0
        cached["last_order_number"] = active_ord
        cached["low_confidence_streak"] = int(result_state.get("low_confidence_streak", 0))
        cached["last_agent"] = result_state.get("current_agent", "customer_support")
        await self.state_store.set_json(state_key, cached, ttl_seconds=3600)

        latency_ms = round((time.perf_counter() - t_started) * 1000.0, 2)
        return AgentTurnResult(
            reply_text=reply,
            agent_name=result_state.get("current_agent", "customer_support"),
            intent=result_state.get("intent", "customer_support"),
            language=language,
            requires_human_approval=bool(result_state.get("requires_human_approval", False)),
            handoff_required=bool(result_state.get("handoff_required", False)),
            handoff_reason=result_state.get("handoff_reason", ""),
            tool_results=list(result_state.get("tool_results", [])),
            confidence=float(result_state.get("intent_confidence", 1.0)),
            verified=bool(result_state.get("verification_passed", True)),
            latency_ms=latency_ms,
            tokens_used=est_tokens,
        )
