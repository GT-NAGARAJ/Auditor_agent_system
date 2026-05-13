"""
Orchestrator — LLM-powered routing with structured output.

This replaces the old rule-based supervisor. The orchestrator sees the full audit context
and makes intelligent routing decisions using structured output (Pydantic model).
It decides: should we continue probing, assess this control, show status, or close?
"""

from pydantic import BaseModel, Field
from typing import Literal
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

from src.utils.llm import get_llm
from src.prompts.supervisor import STATUS_PROMPT, CLOSING_PROMPT
from src.agents.state import AuditState


# --- Structured output model for routing decisions ---

class RoutingDecision(BaseModel):
    """The orchestrator's decision about what to do next."""
    action: Literal["continue", "status", "close"] = Field(
        description="What should happen next in the audit flow"
    )
    reasoning: str = Field(
        description="Brief explanation of why this action was chosen"
    )


# --- Orchestrator prompt ---

ORCHESTRATOR_PROMPT = """<role>
You are the orchestrator for an ISO 27001 audit system.
Your job: decide what happens next based on the user's message and audit state.
</role>

<state>
Phase: {phase}
Current control: {current_control_id} — {current_control_title}
Controls covered: {covered_count} / {total_count}
Gaps: {gaps_count}
</state>

<decision_guide>
You have exactly 3 options:

"continue" — The interviewer should handle this message.
  Use when: user gave an audit answer, user was vague, user said yes/sure, or any normal conversation.
  This is the DEFAULT. Choose this unless status or close clearly applies.

"status" — The user wants a progress update.
  Use when: user asks where we are, how far along, what's been covered, progress.

"close" — The user wants to end the audit.
  Use when: user wants to wrap up, finish, stop, get the report, generate PDF, done.
  ANY intent to terminate the session.
</decision_guide>

<rules>
- Default to "continue" unless the user clearly wants status or close.
- Short messages (< 5 words) that aren't audit answers: check for close/status intent.
- Long messages with audit content: ALWAYS "continue".
- When in doubt: "continue".
</rules>"""


# --- Helper functions ---

def _current_control(state):
    try:
        group = state["audit_plan"][state["current_group_idx"]]
        return group["controls"][state["current_control_idx"]]
    except (IndexError, KeyError):
        return {"id": "unknown", "title": "Unknown", "description": ""}


def _covered_summary(state):
    if not state["covered_controls"]:
        return "None yet."
    return "\n".join(
        f"- {cid} ({f.get('control_title', cid)}): {f.get('status', 'assessed')}"
        for cid, f in state["covered_controls"].items()
    )


# --- Main orchestrator node ---

def orchestrator_node(state: AuditState) -> dict:
    """LLM-powered routing decision using structured output.

    This is the brain of the system — it sees full context and decides
    what happens next. Uses Pydantic structured output for reliable parsing.
    """
    messages = state.get("messages", [])
    if not messages:
        return {"next_action": "continue", "intent_reasoning": "No messages yet"}

    # If already in closing phase, stay there
    if state.get("phase") == "closing":
        return {"next_action": "close", "intent_reasoning": "Already in closing phase"}

    last_msg = messages[-1]
    user_text = last_msg.content if hasattr(last_msg, "content") else ""

    ctrl = _current_control(state)

    # Use structured output LLM
    llm = get_llm(temperature=0.0, max_tokens=200)
    structured_llm = llm.with_structured_output(RoutingDecision)

    prompt = ORCHESTRATOR_PROMPT.format(
        phase=state.get("phase", "interviewing"),
        current_control_id=ctrl.get("id", ""),
        current_control_title=ctrl.get("title", ""),
        covered_count=len(state.get("covered_controls", {})),
        total_count=len(state.get("open_controls", [])),
        gaps_count=len(state.get("gaps", [])),
    )

    try:
        decision = structured_llm.invoke([
            SystemMessage(content=prompt),
            HumanMessage(content=f"User said: \"{user_text}\"\n\nWhat is the next action?"),
        ])
        action = decision.action
        reasoning = decision.reasoning
    except Exception:
        # Fallback if structured output fails
        action, reasoning = "continue", "Structured output failed (fallback)"

    # Set phase to closing if action is close
    updates = {"next_action": action, "intent_reasoning": reasoning}
    if action == "close":
        updates["phase"] = "closing"

    return updates


# --- Status and Closing nodes (unchanged logic, better context) ---

def status_node(state: AuditState) -> dict:
    """Provide mid-audit progress report."""
    llm = get_llm(temperature=0.3)
    ctrl = _current_control(state)
    open_ctrls = state.get("open_controls", [])
    covered_ids = set(state.get("covered_controls", {}).keys())
    remaining = [c for c in open_ctrls if c not in covered_ids]

    response = llm.invoke([
        SystemMessage(content=STATUS_PROMPT.format(
            total_controls=len(open_ctrls),
            controls_covered_count=len(covered_ids),
            current_control_id=ctrl.get("id", ""),
            current_control_title=ctrl.get("title", ""),
            gaps_count=len(state.get("gaps", [])),
            covered_summary=_covered_summary(state),
            remaining_controls=", ".join(remaining[:10]) + ("..." if len(remaining) > 10 else ""),
        )),
        HumanMessage(content="Status update."),
    ])

    return {"messages": [AIMessage(content=response.content)], "next_action": "continue"}


def closing_node(state: AuditState) -> dict:
    """Summarize findings and transition to report generation."""
    llm = get_llm(temperature=0.3)
    covered = state.get("covered_controls", {})
    gaps = state.get("gaps", [])

    conformities = sum(1 for f in covered.values() if f.get("status") == "conformity")
    observations = sum(1 for f in covered.values() if f.get("status") == "observation")
    non_conformities = sum(1 for f in covered.values() if f.get("status") == "non_conformity")

    response = llm.invoke([
        SystemMessage(content=CLOSING_PROMPT.format(
            controls_covered=len(covered),
            conformities=conformities,
            observations=observations,
            non_conformities=non_conformities,
            gaps_str="\n".join(f"- {g}" for g in gaps) if gaps else "None.",
            covered_summary=_covered_summary(state),
        )),
        HumanMessage(content="Close the audit."),
    ])

    return {"messages": [AIMessage(content=response.content)], "phase": "closing"}
