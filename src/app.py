"""
ISO 27001 Autonomous Compliance Auditor
Streamlit chat interface with live agent execution visibility.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st
from langchain_core.messages import HumanMessage, AIMessage

from src.agents.graph import build_graph, initial_state
from src.agents.orchestrator import orchestrator_node

st.set_page_config(page_title="ISO 27001 Auditor", page_icon="🔒", layout="wide")
st.title("🔒 ISO 27001 Autonomous Compliance Auditor")
st.caption("Meridian Pay Sdn. Bhd. — You are the auditee (CISO)")


# --- Session ---

def _init():
    if "state" not in st.session_state:
        st.session_state.state = None
        st.session_state.history = []
        st.session_state.started = False
        st.session_state.complete = False
        st.session_state.graph = build_graph()
        st.session_state.activity_log = []


def _extract_pdf_text(uploaded_file) -> str:
    import PyPDF2, io
    reader = PyPDF2.PdfReader(io.BytesIO(uploaded_file.read()))
    return "\n".join(p.extract_text() or "" for p in reader.pages).strip()


def _start_audit():
    custom_ctx = st.session_state.get("custom_company_context", "")
    result = st.session_state.graph.invoke(initial_state(company_context=custom_ctx))
    st.session_state.state = result
    total = len(result.get("open_controls", []))
    st.session_state.activity_log.append(f"📋 Planned {total} controls across {len(result.get('audit_plan', []))} themes")
    st.session_state.activity_log.append(f"🎙️ Started — first: {result.get('current_control_id', '')}")
    for msg in result.get("messages", []):
        if isinstance(msg, AIMessage):
            st.session_state.history.append({"role": "assistant", "content": msg.content,
                "trace": {"flow": "Planner → Greeter", "control": result.get("current_control_id", ""), "depth": 0}})
    st.session_state.started = True


def _process_with_status(user_input, status_box):
    """Process user message with live status updates shown in status_box."""
    s = st.session_state.state
    s["messages"] = list(s.get("messages", [])) + [HumanMessage(content=user_input)]

    def _log(msg):
        if status_box:
            status_box.write(msg)

    # Orchestrator decides routing (LLM-powered structured output)
    s.update(orchestrator_node(s))
    node = s.get("next_action", "continue")
    reasoning = s.get("intent_reasoning", "")
    _log(f"🧠 **Orchestrator** → `{node}` — _{reasoning}_")

    if node == "end":
        st.session_state.complete = True
        return

    if node == "continue":
        from src.agents.interviewer import interviewer_node
        ctrl = s.get("current_control_id", "")
        _log(f"🎯 **Interviewer** analyzing response for `{ctrl}`...")
        result = interviewer_node(s)
        tools_used = result.pop("_tools_used", [])
        control_complete = result.pop("_control_complete", False)
        evidence_level = result.pop("_evidence_level", "none")
        completeness_reason = result.pop("_completeness_reason", "")
        if tools_used:
            for t in tools_used:
                ti = {"lookup_control": "📖", "assess_evidence": "📊", "flag_evasion": "🚩", "check_audit_progress": "📍"}.get(t["name"], "🔧")
                _log(f"{ti} **Tool executing:** `{t['name']}`")
                _log(f"   → _{t['result'][:80]}_")
        else:
            _log("💬 Generating response (no tools needed)")
        _log(f"📊 Evidence: **{evidence_level}** — _{completeness_reason}_")
        s.update(result)
        depth = s.get("follow_up_depth", 0)
        act = f"🎯 {ctrl} (depth {depth}/3 | evidence: {evidence_level})"
        if tools_used:
            act += f" | 🔧 {', '.join(t['name'] for t in tools_used)}"
        st.session_state.activity_log.append(act)
        _add_response(result, f"Interviewer | {ctrl} | Depth {depth}/3 | Evidence: {evidence_level}", tools_used)

        # If interviewer says control is complete, trigger assessment
        if control_complete:
            _log(f"✅ Control complete — triggering assessment for `{ctrl}`")
            from src.agents.interviewer import assess_control_node
            assessed = s.get("current_control_id", "")
            assess_result = assess_control_node(s)
            s.update(assess_result)
            fs = ""
            if assess_result.get("covered_controls"):
                fs = list(assess_result["covered_controls"].values())[-1].get("status", "")
            si = {"conformity": "✅", "observation": "⚠️", "non_conformity": "❌"}.get(fs, "🔍")
            _log(f"{si} **Finding:** `{assessed}` → **{fs.upper()}**")
            st.session_state.activity_log.append(f"{si} {assessed} → {fs.upper()}")
            if s.get("phase") == "closing" or s.get("current_control_id") is None:
                _run_closing(s, f"Assessor | {assessed} → {fs}", status_box)
                return
            else:
                nc = s.get("current_control_id", "")
                _log(f"➡️ Next control: `{nc}`")
                st.session_state.activity_log.append(f"➡️ Next: {nc}")

    elif node == "status":
        from src.agents.orchestrator import status_node
        _log("📍 **Status Node** generating progress...")
        result = status_node(s)
        s.update(result)
        st.session_state.activity_log.append("📍 Status update")
        _add_response(result, f"Status | {len(s.get('covered_controls',{}))}/{len(s.get('open_controls',[]))}")
        st.session_state.state = s
        return

    elif node == "close":
        _log("🏁 **Closing** audit session...")
        st.session_state.activity_log.append("🏁 Closing triggered")
        _run_closing(s, "Closing", status_box)
        return

    st.session_state.state = s


def _run_closing(s, trace_prefix, status_box=None):
    from src.agents.orchestrator import closing_node
    from src.agents.reporter import reporter_node

    if status_box:
        status_box.write("📝 **Closing Node** summarizing findings...")
    result = closing_node(s)
    s.update(result)
    _add_response(result, f"{trace_prefix} | Closing")

    if status_box:
        status_box.write("📄 **Reporter** generating Markdown + PDF report...")
    st.session_state.activity_log.append("📄 Generating report...")
    report = reporter_node(s)
    s.update(report)
    _add_response(report, "Reporter | Report generated")
    st.session_state.activity_log.append("✅ Report ready")

    st.session_state.state = s
    st.session_state.complete = True


def _add_response(result, trace_info, tools_used=None):
    s = st.session_state.state
    for msg in result.get("messages", []):
        if isinstance(msg, AIMessage):
            st.session_state.history.append({
                "role": "assistant", "content": msg.content,
                "trace": {
                    "flow": trace_info,
                    "control": s.get("current_control_id", ""),
                    "depth": s.get("follow_up_depth", 0),
                    "covered": len(s.get("covered_controls", {})),
                    "total": len(s.get("open_controls", [])),
                    "tools": tools_used or [],
                },
            })


# --- UI ---

_init()

# Sidebar
with st.sidebar:
    st.header("📊 Audit Dashboard")
    if st.session_state.state:
        s = st.session_state.state
        cc = s.get("covered_controls", {})
        covered = len(cc)
        total = len(s.get("open_controls", []))
        remaining = total - covered

        conformities = sum(1 for f in cc.values() if f.get("status") == "conformity")
        observations = sum(1 for f in cc.values() if f.get("status") == "observation")
        non_conformities = sum(1 for f in cc.values() if f.get("status") == "non_conformity")

        st.progress(covered / total if total else 0, text=f"Progress: {covered}/{total} assessed")
        st.caption(f"📌 **{remaining} remaining**")

        st.divider()
        c1, c2, c3 = st.columns(3)
        c1.metric("✅", conformities)
        c2.metric("⚠️", observations)
        c3.metric("❌", non_conformities)

        st.divider()
        current = s.get("current_control_id") or "Done"
        depth = s.get("follow_up_depth", 0)
        st.markdown(f"**Now:** `{current}` | Depth: {'🟢' * depth}{'⚪' * (3 - depth)}")

        # Activity feed
        st.divider()
        st.subheader("🔄 Activity")
        for a in st.session_state.activity_log[-4:]:
            st.caption(a)

        # Findings
        if cc:
            st.divider()
            st.subheader("📋 Findings")
            for cid, f in cc.items():
                status = f.get("status", "")
                icon = {"conformity": "✅", "observation": "⚠️", "non_conformity": "❌"}.get(status, "🔍")
                sev = {"conformity": ":green[Low]", "observation": ":orange[Medium]", "non_conformity": ":red[High]"}.get(status, "—")
                st.markdown(f"{icon} **{cid}** | {sev}")
                if f.get("finding_summary"):
                    st.caption(f"_{f['finding_summary'][:100]}_")

        if s.get("gaps"):
            st.divider()
            st.subheader("🚨 Gaps")
            for g in s["gaps"]:
                st.error(g)
    else:
        st.info("Not started.")

    st.divider()
    if st.button("🔄 Reset"):
        for k in list(st.session_state.keys()):
            del st.session_state[k]
        st.rerun()

# Main
if not st.session_state.started:
    st.info("👋 Click below to begin. You'll play the CISO of the auditee organization.")
    st.subheader("📄 Company Background")
    st.caption("Default: Meridian Pay Sdn. Bhd. Upload a different PDF to audit another company.")

    uploaded_file = st.file_uploader("Upload company background PDF (optional)", type=["pdf"])
    if uploaded_file:
        try:
            extracted = _extract_pdf_text(uploaded_file)
            if extracted:
                st.session_state.custom_company_context = extracted
                st.success(f"✅ Loaded: {uploaded_file.name} ({len(extracted)} chars)")
                with st.expander("Preview"):
                    st.text(extracted[:2000])
            else:
                st.warning("No text extracted. Using default.")
                st.session_state.custom_company_context = ""
        except Exception as e:
            st.error(f"Error: {e}")
            st.session_state.custom_company_context = ""
    else:
        st.session_state.custom_company_context = ""
        st.caption("_Using default: Meridian Pay Sdn. Bhd._")

    st.divider()
    if st.button("🚀 Start Audit", type="primary"):
        with st.spinner("Planning audit scope..."):
            _start_audit()
        st.rerun()
else:
    # Status banner
    if st.session_state.state and not st.session_state.complete:
        s = st.session_state.state
        cols = st.columns([2, 2, 3])
        cols[0].caption(f"🎯 **Now:** `{s.get('current_control_id', '')}`")
        cols[1].caption(f"📊 **Done:** {len(s.get('covered_controls', {}))}/{len(s.get('open_controls', []))}")
        if st.session_state.activity_log:
            cols[2].caption(f"💬 {st.session_state.activity_log[-1][:60]}")
        st.divider()

    # Chat
    for msg in st.session_state.history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg["role"] == "assistant" and msg.get("trace"):
                t = msg["trace"]
                with st.expander("🧠 Agent State", expanded=False):
                    st.caption(f"**{t.get('flow', '')}** | Control: {t.get('control') or 'N/A'} | Depth: {t.get('depth', 0)}/3 | Covered: {t.get('covered', 0)}/{t.get('total', 0)}")
                    if t.get("tools"):
                        st.markdown("---")
                        st.caption("**🔧 Tools Used:**")
                        for tool in t["tools"]:
                            ti = {"lookup_control": "📖", "assess_evidence": "📊", "flag_evasion": "🚩", "check_audit_progress": "📍"}.get(tool.get("name", ""), "🔧")
                            st.caption(f"{ti} `{tool['name']}` → _{tool.get('result', '')[:100]}_")

    # Report
    if st.session_state.complete and st.session_state.state.get("report_markdown"):
        st.divider()
        st.subheader("📋 Audit Report")
        with st.expander("View Report", expanded=False):
            st.markdown(st.session_state.state["report_markdown"])
        c1, c2 = st.columns(2)
        with c1:
            st.download_button("📥 Markdown", st.session_state.state["report_markdown"], "audit_report.md", "text/markdown")
        with c2:
            from src.utils.pdf_report import generate_pdf
            try:
                pdf_path = generate_pdf(st.session_state.state["report_markdown"])
                st.download_button("📄 PDF", pdf_path.read_bytes(), "audit_report.pdf", "application/pdf")
            except Exception:
                st.warning("PDF unavailable.")

    # Input
    if not st.session_state.complete:
        if user_input := st.chat_input("Respond to the auditor..."):
            st.session_state.history.append({"role": "user", "content": user_input})
            with st.chat_message("user"):
                st.markdown(user_input)
            with st.chat_message("assistant"):
                with st.status("🤖 Agent working...", expanded=True) as live_status:
                    _process_with_status(user_input, live_status)
                    live_status.update(label="✅ Done", state="complete", expanded=False)
                if st.session_state.history and st.session_state.history[-1]["role"] == "assistant":
                    st.markdown(st.session_state.history[-1]["content"])
            st.rerun()
    else:
        st.success("✅ Audit complete. Report generated.")
