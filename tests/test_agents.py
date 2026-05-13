"""Tests for core agent routing and data loading."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.agents.orchestrator import orchestrator_node, _current_control, _covered_summary
from src.agents.planner import _load_company_context, _load_controls
from src.agents.graph import initial_state
from langchain_core.messages import HumanMessage
import json


def _make_state(text, phase="interviewing", depth=1):
    return {
        "messages": [HumanMessage(content=text)],
        "phase": phase, "follow_up_depth": depth,
        "covered_controls": {}, "open_controls": ["A.5.12"],
        "current_control_id": "A.5.12", "current_group_idx": 0,
        "current_control_idx": 0, "gaps": [],
        "audit_plan": [{"theme": "Test", "controls": [{"id": "A.5.12", "title": "Classification", "description": "test"}]}],
        "next_action": "continue", "intent_reasoning": "",
        "company_context": "", "controls_json": "",
    }


def test_phase_closing_overrides():
    """If phase is already closing, orchestrator stays in closing."""
    s = _make_state("ok", phase="closing")
    result = orchestrator_node(s)
    assert result["next_action"] == "close"


def test_data_loading():
    ctx = _load_company_context()
    assert "Meridian Pay" in ctx
    controls = json.loads(_load_controls())
    assert sum(len(t["controls"]) for t in controls["themes"]) == 93


def test_initial_state():
    s = initial_state()
    assert s["phase"] == "planning"
    assert s["follow_up_depth"] == 0
    assert "messages" in s
    assert "next_action" in s


def test_initial_state_custom_context():
    s = initial_state(company_context="Custom company")
    assert s["company_context"] == "Custom company"


if __name__ == "__main__":
    test_phase_closing_overrides()
    test_data_loading()
    test_initial_state()
    test_initial_state_custom_context()
    print("All tests passed.")
