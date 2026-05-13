"""
LangGraph workflow — orchestrator-driven multi-agent audit system.

Architecture:
  START → planner → greeter → END (wait for user)

  On each user message:
  orchestrator → conditional edge based on structured output:
    "continue" → interviewer → END
    "assess"   → assess_control → (interviewer | closing)
    "status"   → status → END
    "close"    → closing → reporter → END
"""

from langgraph.graph import StateGraph, END, START

from src.agents.state import AuditState
from src.agents.planner import planner_node
from src.agents.interviewer import interviewer_node, greeter_node, assess_control_node
from src.agents.orchestrator import orchestrator_node, status_node, closing_node
from src.agents.reporter import reporter_node


def _route_after_orchestrator(state: AuditState) -> str:
    """Route based on orchestrator's structured decision."""
    action = state.get("next_action", "continue")
    if action == "continue":
        return "interviewer"
    elif action == "status":
        return "status"
    elif action == "close":
        return "closing"
    return "interviewer"


def _route_after_assess(state: AuditState) -> str:
    """After assessment, either continue to next control or close."""
    if state.get("phase") == "closing":
        return "closing"
    # If all controls done
    if state.get("current_control_id") is None:
        return "closing"
    return "interviewer"


def build_graph():
    """Compile the orchestrator-driven audit workflow."""
    g = StateGraph(AuditState)

    # Nodes
    g.add_node("planner", planner_node)
    g.add_node("greeter", greeter_node)
    g.add_node("orchestrator", orchestrator_node)
    g.add_node("interviewer", interviewer_node)
    g.add_node("assess_control", assess_control_node)
    g.add_node("status", status_node)
    g.add_node("closing", closing_node)
    g.add_node("reporter", reporter_node)

    # Initial flow: START → planner → greeter → END
    g.add_edge(START, "planner")
    g.add_edge("planner", "greeter")
    g.add_edge("greeter", END)

    # Orchestrator routes to: interviewer, status, or closing
    g.add_conditional_edges("orchestrator", _route_after_orchestrator, {
        "interviewer": "interviewer",
        "status": "status",
        "closing": "closing",
    })

    # After interviewer responds, wait for next user message
    g.add_edge("interviewer", END)

    # After status, wait for next user message
    g.add_edge("status", END)

    # After assessment, either continue or close
    g.add_conditional_edges("assess_control", _route_after_assess, {
        "interviewer": "interviewer",
        "closing": "closing",
    })

    # Closing always leads to reporter
    g.add_edge("closing", "reporter")

    # Reporter ends the session
    g.add_edge("reporter", END)

    return g.compile()


def initial_state(company_context: str = "") -> AuditState:
    """Fresh state for a new audit session."""
    return {
        "messages": [], "phase": "planning", "audit_plan": [],
        "current_group_idx": 0, "current_control_idx": 0,
        "covered_controls": {}, "open_controls": [],
        "current_control_id": None, "follow_up_depth": 0,
        "current_evidence": {"claims": [], "specifics": [], "evidence_offered": [], "gaps": [], "tool_results": []},
        "gaps": [], "company_context": company_context, "controls_json": "",
        "report_markdown": "", "next_action": "continue", "intent_reasoning": "",
    }
