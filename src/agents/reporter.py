"""Reporter agent — generates the final audit report in Markdown and PDF."""

import json
from datetime import datetime
from langchain_core.messages import AIMessage, SystemMessage, HumanMessage

from src.utils.llm import get_llm
from src.utils.config import REPORTS_DIR
from src.utils.pdf_report import generate_pdf
from src.prompts.reporter import REPORTER_PROMPT
from src.agents.state import AuditState


def reporter_node(state: AuditState) -> dict:
    """Generate formal audit report from accumulated findings."""
    covered = state.get("covered_controls", {})
    audit_date = datetime.now().strftime("%Y-%m-%d")

    # Scale tokens based on findings count
    token_budget = min(4096 + len(covered) * 500, 8192)
    llm = get_llm(temperature=0.2, max_tokens=token_budget)

    conformities = sum(1 for f in covered.values() if f.get("status") == "conformity")
    observations = sum(1 for f in covered.values() if f.get("status") == "observation")
    non_conformities = sum(1 for f in covered.values() if f.get("status") == "non_conformity")

    response = llm.invoke([
        SystemMessage(content=REPORTER_PROMPT.format(
            audit_date=audit_date,
            controls_assessed=len(covered),
            findings_json=json.dumps(list(covered.values()), indent=2),
        )),
        HumanMessage(content="Generate the report."),
    ])

    report_md = response.content

    # Save markdown
    md_path = REPORTS_DIR / f"audit_report_{audit_date}.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(report_md, encoding="utf-8")

    # Generate PDF (best-effort)
    try:
        generate_pdf(report_md)
    except Exception:
        pass

    msg = (
        f"**Audit Report Generated**\n\n"
        f"- Controls Assessed: {len(covered)}\n"
        f"- Conformities: {conformities}\n"
        f"- Observations: {observations}\n"
        f"- Non-Conformities: {non_conformities}\n\n"
        f"The report is ready for download below."
    )

    return {
        "messages": [AIMessage(content=msg)],
        "report_markdown": report_md,
        "phase": "complete",
    }
