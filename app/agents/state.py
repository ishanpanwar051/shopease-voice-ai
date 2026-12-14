"""Shared state definition for the 7-agent LangGraph voice and support system."""

from typing import TypedDict


class AgentState(TypedDict, total=False):
    """Shared state passed between Supervisor and 6 specialist agents."""

    call_sid: str
    tenant_id: str
    caller_phone: str
    user_message: str
    language: str
    history: list[dict[str, str]]
    intent: str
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
    error_count: int
    final_response: str
