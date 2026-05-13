"""
Interviewer agent — ReAct agent with evidence accumulation.

Pattern: The interviewer extracts structured evidence from each exchange
and accumulates it in state. The assessor reads this clean structured data
instead of parsing raw conversation text.
"""

import json
from pydantic import BaseModel, Field
from typing import Literal
from langchain_core.messages import AIMessage, SystemMessage, HumanMessage, ToolMessage

from src.utils.llm import get_llm
from src.utils.config import MAX_FOLLOW_UPS, HISTORY_WINDOW
from src.prompts.interviewer import INTERVIEWER_SYSTEM
from src.prompts.assessor import ASSESSOR_PROMPT
from src.agents.state import AuditState
from src.agents.tools import AUDIT_TOOLS


# --- Structured models ---

class EvidenceExtraction(BaseModel):
    """What the interviewer extracts from the auditee's response."""
    claims: list[str] = Field(description="What the auditee says is implemented (e.g., 'draft policy exists', 'Okta MFA enforced')")
    specifics: list[str] = Field(description="Concrete details: names, dates, tools, frequencies (e.g., 'reviewed March 2026', 'Adlin manages offboarding')")
    evidence_offered: list[str] = Field(description="Documents or artifacts the auditee can provide (e.g., 'draft policy v0.9', 'Okta admin console screenshot')")
    gaps_identified: list[str] = Field(description="Weaknesses or missing elements identified (e.g., 'no automated enforcement', 'no verification process')")
    control_complete: bool = Field(description="True if enough info gathered: claims + specifics + (evidence OR confirmed gap)")
    completeness_reason: str = Field(description="Why complete or not")


# --- Helpers ---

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


def _empty_evidence():
    return {"claims": [], "specifics": [], "evidence_offered": [], "gaps": [], "tool_results": []}


# --- Main interviewer node ---

def interviewer_node(state: AuditState) -> dict:
    """ReAct interviewer with evidence accumulation.

    On each turn:
    1. Calls tools if needed (ReAct)
    2. Generates auditor response
    3. Extracts structured evidence from the exchange
    4. Decides if control is complete
    """
    llm = get_llm(temperature=0.4)
    llm_with_tools = llm.bind_tools(AUDIT_TOOLS)
    ctrl = _current_control(state)
    depth = state.get("follow_up_depth", 0)

    system = INTERVIEWER_SYSTEM.format(
        company_context=state.get("company_context", ""),
        current_control_id=ctrl["id"],
        current_control_title=ctrl["title"],
        current_control_description=ctrl["description"],
        follow_up_depth=depth,
        max_follow_ups=MAX_FOLLOW_UPS,
        controls_covered_count=len(state.get("covered_controls", {})),
        total_controls=len(state.get("open_controls", [])),
        gaps_count=len(state.get("gaps", [])),
        covered_summary=_covered_summary(state),
    )

    messages = [SystemMessage(content=system)]
    history = state.get("messages", [])
    messages.extend(history[-HISTORY_WINDOW:] if len(history) > HISTORY_WINDOW else history)

    # Track tool usage
    tools_used = []

    # Step 1: ReAct loop
    response = llm_with_tools.invoke(messages)

    if response.tool_calls:
        messages.append(response)
        for tool_call in response.tool_calls:
            tool_result = _execute_tool(tool_call)
            tools_used.append({"name": tool_call["name"], "args": tool_call["args"], "result": tool_result[:200]})
            messages.append(ToolMessage(content=tool_result, tool_call_id=tool_call["id"]))
        response = llm_with_tools.invoke(messages)

        if response.tool_calls:
            messages.append(response)
            for tool_call in response.tool_calls:
                tool_result = _execute_tool(tool_call)
                tools_used.append({"name": tool_call["name"], "args": tool_call["args"], "result": tool_result[:200]})
                messages.append(ToolMessage(content=tool_result, tool_call_id=tool_call["id"]))
            response = llm.invoke(messages)

    auditor_text = response.content if isinstance(response.content, str) else str(response.content)

    # Step 2: Extract structured evidence from this exchange
    control_complete = False
    evidence_level = "none"
    completeness_reason = "Opening question"
    current_evidence = dict(state.get("current_evidence", _empty_evidence()))

    if depth >= 1:
        # Get the user's last message (what they just said)
        user_msgs = [m for m in history if hasattr(m, "type") and m.type == "human"]
        last_user_text = user_msgs[-1].content if user_msgs else ""

        extract_llm = get_llm(temperature=0.0, max_tokens=500)
        structured_llm = extract_llm.with_structured_output(EvidenceExtraction)

        try:
            extraction = structured_llm.invoke([
                SystemMessage(content=f"""Extract structured evidence from this audit exchange.

Control: {ctrl['id']} — {ctrl['title']}
Requirement: {ctrl['description']}

Auditee said: "{last_user_text}"
Auditor responded: "{auditor_text}"

Extract what was learned. Be specific. Only include what was actually stated."""),
                HumanMessage(content="Extract evidence."),
            ])

            # Accumulate into current_evidence
            current_evidence["claims"].extend(extraction.claims)
            current_evidence["specifics"].extend(extraction.specifics)
            current_evidence["evidence_offered"].extend(extraction.evidence_offered)
            current_evidence["gaps"].extend(extraction.gaps_identified)

            # Add tool results if any
            for t in tools_used:
                current_evidence["tool_results"].append(f"{t['name']}: {t['result'][:100]}")

            control_complete = extraction.control_complete
            completeness_reason = extraction.completeness_reason

            # Determine evidence level
            has_claims = len(current_evidence["claims"]) > 0
            has_specifics = len(current_evidence["specifics"]) > 0
            has_evidence = len(current_evidence["evidence_offered"]) > 0 or len(current_evidence["gaps"]) > 0

            if has_claims and has_specifics and has_evidence:
                evidence_level = "sufficient"
            elif has_claims and (has_specifics or has_evidence):
                evidence_level = "partial"
            else:
                evidence_level = "none"

        except Exception:
            control_complete = (depth + 1) >= MAX_FOLLOW_UPS

    # Hard limit safety net
    if (depth + 1) >= MAX_FOLLOW_UPS:
        control_complete = True
        completeness_reason = "Hard depth limit reached"

    return {
        "messages": [AIMessage(content=auditor_text)],
        "follow_up_depth": depth + 1,
        "current_evidence": current_evidence,
        "phase": "interviewing",
        "_tools_used": tools_used,
        "_control_complete": control_complete,
        "_evidence_level": evidence_level,
        "_completeness_reason": completeness_reason,
    }


def _execute_tool(tool_call):
    tool_map = {t.name: t for t in AUDIT_TOOLS}
    tool_name = tool_call["name"]
    tool_args = tool_call["args"]
    if tool_name in tool_map:
        try:
            return str(tool_map[tool_name].invoke(tool_args))
        except Exception as e:
            return f"Tool error: {e}"
    return f"Unknown tool: {tool_name}"


# --- Greeter ---

def greeter_node(state: AuditState) -> dict:
    llm = get_llm(temperature=0.3)
    ctrl = _current_control(state)
    total = len(state.get("open_controls", []))
    themes = ", ".join(g["theme"] for g in state.get("audit_plan", []))

    prompt = f"""You are a senior ISO 27001:2022 Lead Auditor starting an audit session.
Auditee: Nurul Hafiza, CISO of Meridian Pay Sdn. Bhd. (Malaysian fintech, e-wallet + payment gateway).

Your opening must:
1. Introduce yourself (1-2 sentences)
2. State scope: e-wallet platform, merchant gateway, corporate IT
3. Mention ~{total} controls across: {themes}
4. Ask ONE question about: {ctrl['id']} - {ctrl['title']}

Rules: Under 120 words. ONE simple question at the end. No compound questions."""

    response = llm.invoke([SystemMessage(content=prompt), HumanMessage(content="Begin.")])

    return {
        "messages": [AIMessage(content=response.content)],
        "phase": "interviewing",
        "follow_up_depth": 0,
        "current_evidence": _empty_evidence(),
    }


# --- Assessor (reads from structured evidence) ---

def assess_control_node(state: AuditState) -> dict:
    """Evaluate control using accumulated structured evidence — not raw conversation."""
    llm = get_llm(temperature=0.1)
    ctrl = _current_control(state)
    evidence = state.get("current_evidence", _empty_evidence())

    # Build structured input for the assessor
    # Include the interviewer's last message (may contain stated finding)
    last_ai_msgs = [m for m in state.get("messages", []) if hasattr(m, "type") and m.type == "ai"]
    auditor_last_statement = last_ai_msgs[-1].content if last_ai_msgs else ""

    evidence_summary = f"""Control: {ctrl['id']} — {ctrl['title']}
Requirement: {ctrl['description']}

=== AUDITOR'S LAST STATEMENT ===
{auditor_last_statement}

=== ACCUMULATED EVIDENCE ===

Claims (what auditee says is implemented):
{chr(10).join(f'- {c}' for c in evidence.get('claims', [])) or '- None'}

Specifics (names, dates, tools, frequencies):
{chr(10).join(f'- {s}' for s in evidence.get('specifics', [])) or '- None'}

Evidence offered (documents, artifacts, screenshots):
{chr(10).join(f'- {e}' for e in evidence.get('evidence_offered', [])) or '- None'}

Gaps identified (weaknesses, missing elements):
{chr(10).join(f'- {g}' for g in evidence.get('gaps', [])) or '- None'}

Tool assessments:
{chr(10).join(f'- {t}' for t in evidence.get('tool_results', [])) or '- None'}
"""

    prompt = f"""{ASSESSOR_PROMPT.format(
        control_id=ctrl['id'],
        control_title=ctrl['title'],
        control_description=ctrl['description'],
        conversation_excerpt=evidence_summary,
    )}"""

    response = llm.invoke([SystemMessage(content=prompt), HumanMessage(content="Assess based on the structured evidence above.")])

    try:
        content = response.content
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0]
        elif "```" in content:
            content = content.split("```")[1].split("```")[0]
        assessment = json.loads(content.strip())
    except (json.JSONDecodeError, IndexError):
        assessment = {"status": "observation", "finding_summary": "Incomplete assessment.",
                      "evasion_detected": False, "evidence_gaps": []}

    finding = {
        "control_id": ctrl["id"],
        "control_title": ctrl["title"],
        "status": assessment.get("status", "observation"),
        "finding_summary": assessment.get("finding_summary", ""),
        "evasion_detected": assessment.get("evasion_detected", False),
        "evidence_gaps": assessment.get("evidence_gaps", []),
    }

    covered = dict(state.get("covered_controls", {}))
    covered[ctrl["id"]] = finding

    gaps = list(state.get("gaps", []))
    if assessment.get("status") == "non_conformity":
        gaps.append(f"{ctrl['id']}: {ctrl['title']}")

    # Advance to next control
    gi, ci = state["current_group_idx"], state["current_control_idx"]
    plan = state["audit_plan"]
    ci += 1
    if ci >= len(plan[gi]["controls"]):
        gi += 1
        ci = 0

    if gi >= len(plan):
        return {"covered_controls": covered, "gaps": gaps, "current_group_idx": gi,
                "current_control_idx": ci, "current_control_id": None,
                "follow_up_depth": 0, "current_evidence": _empty_evidence(),
                "phase": "closing"}

    next_ctrl = plan[gi]["controls"][ci]

    if state.get("phase") == "closing":
        return {"covered_controls": covered, "gaps": gaps, "current_group_idx": gi,
                "current_control_idx": ci, "current_control_id": next_ctrl["id"],
                "follow_up_depth": 0, "current_evidence": _empty_evidence(),
                "phase": "closing"}

    return {"covered_controls": covered, "gaps": gaps, "current_group_idx": gi,
            "current_control_idx": ci, "current_control_id": next_ctrl["id"],
            "follow_up_depth": 0, "current_evidence": _empty_evidence()}
