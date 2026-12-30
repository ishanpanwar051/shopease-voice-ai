"""Shared state definition for the 7-agent LangGraph voice and support system."""

from typing import TypedDict


class AgentState(TypedDict, total=False):
    """Shared state passed between Supervisor, Specialist Agents, and Response Verifier."""

    call_sid: str
    tenant_id: str
    caller_phone: str
    user_message: str
    language: str
    history: list[dict[str, str]]
    customer_context: str
    last_order_number: str
    llm_provider_override: str
    llm_model_override: str
    agent_display_name: str
    intent: str
    intent_confidence: float
    low_confidence_streak: int
    extracted_order_number: str
    extracted_tracking_number: str
    extracted_date: str
    extracted_slot: str
    extracted_query: str
    extracted_reason: str
    current_agent: str
    tool_results: list[str]
    requires_human_approval: bool
    handoff_required: bool
    handoff_reason: str
    verification_passed: bool
    verification_notes: str
    error_count: int
    final_response: str
