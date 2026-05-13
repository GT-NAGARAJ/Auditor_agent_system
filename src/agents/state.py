"""Shared audit state — the single source of truth across all agents."""

from __future__ import annotations
from typing import Annotated, Literal, Optional
from typing_extensions import TypedDict
from langgraph.graph.message import add_messages
from langchain_core.messages import BaseMessage


class AuditState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]

    phase: Literal["planning", "greeting", "interviewing", "closing", "complete"]

    # Plan
    audit_plan: list[dict]
    current_group_idx: int
    current_control_idx: int

    # Tracking
    covered_controls: dict[str, dict]
    open_controls: list[str]
    current_control_id: Optional[str]
    follow_up_depth: int  # kept as safety net only

    # Structured evidence for current control (written by interviewer, read by assessor)
    current_evidence: dict  # {"claims": [], "specifics": [], "evidence_offered": [], "gaps": [], "tool_results": []}

    # Findings
    gaps: list[str]

    # Context
    company_context: str
    controls_json: str

    # Output
    report_markdown: str

    # Routing
    next_action: str
    intent_reasoning: str
