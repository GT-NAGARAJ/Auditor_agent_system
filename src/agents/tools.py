"""Tools available to the interviewer agent during the audit conversation."""

from langchain_core.tools import tool

from src.utils.config import DATA_DIR


@tool
def lookup_control(control_id: str) -> str:
    """Look up the full description and requirements of an ISO 27001 Annex A control by its ID.
    Use this when you need to understand what a specific control requires before asking about it."""
    import json
    data = json.loads((DATA_DIR / "iso27001_annex_a.json").read_text(encoding="utf-8"))
    for theme in data["themes"]:
        for ctrl in theme["controls"]:
            if ctrl["id"] == control_id:
                return f"Control {ctrl['id']}: {ctrl['title']}\nTheme: {theme['name']}\nRequirement: {ctrl['description']}"
    return f"Control {control_id} not found."


@tool
def check_audit_progress(dummy: str = "") -> str:
    """Check how many controls have been covered, what gaps exist, and what's remaining.
    Use this to decide whether to continue probing or move to the next control."""
    # This gets injected with real state at runtime
    return "Use the state context provided in your system prompt for progress info."


@tool
def assess_evidence(control_id: str, evidence_description: str) -> str:
    """Evaluate whether the evidence described by the auditee is sufficient for the given control.
    Use this after the auditee describes what documentation or artifacts they can provide.
    Returns: sufficient, partial, or insufficient with reasoning."""
    from src.utils.llm import get_llm
    from langchain_core.messages import SystemMessage, HumanMessage

    llm = get_llm(temperature=0.1)
    response = llm.invoke([
        SystemMessage(content=f"""Evaluate this evidence for ISO 27001 control {control_id}.
Is it: sufficient (proves control operates), partial (some gaps), or insufficient (major gaps)?

Evidence described: {evidence_description}

Respond in 2 sentences: [sufficient/partial/insufficient] — [reason]."""),
        HumanMessage(content="Assess."),
    ])
    return response.content


@tool
def flag_evasion(response_text: str) -> str:
    """Analyze whether the auditee's response is evasive or lacks specifics.
    Use this when you suspect the auditee is being vague but aren't sure.
    Returns: evasive (with reason) or substantive."""
    vague_patterns = [
        "we have a process", "it's handled", "the team takes care",
        "yes we do that", "it's in place", "we're compliant",
    ]
    text_lower = response_text.lower()

    if any(p in text_lower for p in vague_patterns):
        return "EVASIVE — Response matches known vague patterns. Push back for specifics: who, when, how, what tool."

    # Check for lack of specifics
    has_names = any(c.isupper() for c in response_text[1:])  # proper nouns
    has_dates = any(c.isdigit() for c in response_text)
    has_tools = any(w in text_lower for w in ["okta", "aws", "jira", "confluence", "github", "slack"])

    if not has_names and not has_dates and not has_tools and len(response_text) < 200:
        return "LIKELY EVASIVE — No specifics found (no names, dates, or tools mentioned). Ask for concrete details."

    return "SUBSTANTIVE — Response contains specifics. Proceed with evidence request or move on."


AUDIT_TOOLS = [lookup_control, assess_evidence, flag_evasion, check_audit_progress]
