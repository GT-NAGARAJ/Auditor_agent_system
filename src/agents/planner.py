"""Planner agent — selects and sequences controls for the audit session."""

import json
from langchain_core.messages import AIMessage, SystemMessage, HumanMessage

from src.utils.llm import get_llm
from src.utils.config import DATA_DIR
from src.prompts.planner import PLANNER_SYSTEM, PLANNER_USER
from src.agents.state import AuditState


def _load_company_context():
    return (DATA_DIR / "company_context.txt").read_text(encoding="utf-8")


def _load_controls():
    return (DATA_DIR / "iso27001_annex_a.json").read_text(encoding="utf-8")


def planner_node(state: AuditState) -> dict:
    """Analyze company profile and select high-priority controls."""
    llm = get_llm(temperature=0.2)

    # Use custom context if provided (from PDF upload), otherwise load default
    company_ctx = state.get("company_context") or _load_company_context()
    controls_json = _load_controls()

    response = llm.invoke([
        SystemMessage(content=PLANNER_SYSTEM),
        HumanMessage(content=PLANNER_USER.format(
            company_context=company_ctx, controls_json=controls_json
        )),
    ])

    # Parse plan from LLM
    try:
        content = response.content
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0]
        elif "```" in content:
            content = content.split("```")[1].split("```")[0]
        plan = json.loads(content.strip()).get("audit_plan", [])
    except (json.JSONDecodeError, IndexError, KeyError):
        plan = _fallback_plan()

    # Build control ID list
    open_controls = []
    for group in plan:
        for ctrl in group.get("controls", []):
            open_controls.append(ctrl["id"])

    first_control = open_controls[0] if open_controls else None

    return {
        "audit_plan": plan,
        "open_controls": open_controls,
        "current_group_idx": 0,
        "current_control_idx": 0,
        "current_control_id": first_control,
        "follow_up_depth": 0,
        "covered_controls": {},
        "gaps": [],
        "company_context": company_ctx,
        "controls_json": controls_json,
        "phase": "greeting",
    }


def _fallback_plan():
    """Hardcoded plan if LLM fails to produce valid JSON."""
    return [
        {"theme": "Data Protection & Privacy", "theme_id": "data_protection", "priority": 1,
         "controls": [
             {"id": "A.5.12", "title": "Classification of information", "description": "Information shall be classified according to security needs.", "theme": "data_protection"},
             {"id": "A.5.34", "title": "Privacy and protection of PII", "description": "Meet requirements for preservation of privacy and PII protection.", "theme": "data_protection"},
             {"id": "A.8.11", "title": "Data masking", "description": "Data masking shall be used per access control policy.", "theme": "data_protection"},
             {"id": "A.8.12", "title": "Data leakage prevention", "description": "DLP measures shall be applied to sensitive systems.", "theme": "data_protection"},
         ]},
        {"theme": "Access Control & Identity", "theme_id": "access_control", "priority": 1,
         "controls": [
             {"id": "A.5.15", "title": "Access control", "description": "Rules to control access to information assets.", "theme": "access_control"},
             {"id": "A.5.16", "title": "Identity management", "description": "Full lifecycle of identities shall be managed.", "theme": "access_control"},
             {"id": "A.8.2", "title": "Privileged access rights", "description": "Privileged access shall be restricted and managed.", "theme": "access_control"},
             {"id": "A.8.5", "title": "Secure authentication", "description": "Secure authentication technologies shall be implemented.", "theme": "access_control"},
         ]},
        {"theme": "Incident Response & Monitoring", "theme_id": "incident", "priority": 1,
         "controls": [
             {"id": "A.5.24", "title": "Incident management planning", "description": "Plan and prepare for managing security incidents.", "theme": "incident"},
             {"id": "A.5.26", "title": "Response to incidents", "description": "Respond per documented procedures.", "theme": "incident"},
             {"id": "A.8.15", "title": "Logging", "description": "Logs shall be produced, stored, protected and analysed.", "theme": "incident"},
             {"id": "A.8.16", "title": "Monitoring activities", "description": "Monitor for anomalous behaviour.", "theme": "incident"},
         ]},
        {"theme": "Business Continuity & Risk", "theme_id": "continuity", "priority": 2,
         "controls": [
             {"id": "A.5.29", "title": "Security during disruption", "description": "Maintain security during disruption.", "theme": "continuity"},
             {"id": "A.5.30", "title": "ICT readiness for business continuity", "description": "ICT readiness shall be planned and tested.", "theme": "continuity"},
             {"id": "A.8.13", "title": "Information backup", "description": "Backups shall be maintained and tested.", "theme": "continuity"},
         ]},
        {"theme": "Third-Party & Cloud Security", "theme_id": "supplier", "priority": 2,
         "controls": [
             {"id": "A.5.19", "title": "Supplier relationships", "description": "Manage security risks with suppliers.", "theme": "supplier"},
             {"id": "A.5.23", "title": "Cloud services", "description": "Manage cloud service security requirements.", "theme": "supplier"},
             {"id": "A.8.25", "title": "Secure development life cycle", "description": "Rules for secure development shall be applied.", "theme": "supplier"},
         ]},
    ]
