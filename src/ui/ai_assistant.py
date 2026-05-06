"""Local AI Assistant page.

Project health cockpit powered by optional local Gemma 3 via Ollama. Outputs are
draft-only and recorded as lightweight ``ai_assist`` audit events.
"""

from __future__ import annotations

import json

import streamlit as st

from src.services import ai_workflow_service
from src.ui import _ai


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


@st.cache_data(ttl=30)
def _cached_snapshot(project_id: str) -> dict:
    return ai_workflow_service.build_project_snapshot(project_id)


def _metric_row(snapshot: dict) -> None:
    register = snapshot["register"]
    rfis = snapshot["rfis"]
    defects = snapshot["defects"]
    audit = snapshot["audit"]
    col_a, col_b, col_c, col_d = st.columns(4)
    col_a.metric("Register docs", register["count"])
    col_b.metric("Open RFIs", rfis["open_count"], f"{rfis['overdue_count']} overdue")
    col_c.metric(
        "Open defects",
        defects["open_count"],
        f"{defects['high_or_critical_open_count']} high/critical",
    )
    col_d.metric("Recent audit", audit["recent_event_count"])


def _section(title: str, data: dict) -> None:
    with st.expander(title, expanded=False):
        st.code(json.dumps(data, indent=2, default=str), language="json")


def render() -> None:
    st.header("Local AI Assistant")
    st.caption("Gemma 3 via Ollama, embedded as draft-only project support.")

    project_id = _require_project()
    if project_id is None:
        return

    snapshot = _cached_snapshot(project_id)
    _ai.render_ai_status(compact=False)
    st.divider()

    _metric_row(snapshot)
    st.divider()

    _ai.render_ai_draft(
        project_id=project_id,
        task=ai_workflow_service.AiWorkflowTask.PROJECT_HEALTH_SUMMARY,
        context=snapshot,
        key="ai_project_health",
        title="AI: project health summary",
        output_label="Editable project health draft",
        helper_text=(
            "Walks the live project snapshot below and produces a one-screen "
            "status summary suitable for a stand-up note or weekly update."
        ),
        height=300,
        # The cockpit already renders a full Ollama status block above; skip
        # the panel-level status check so the warning + setup expander aren't
        # shown twice when Local AI is disabled.
        show_status=False,
    )

    st.markdown("### Context cockpit")
    _section("Register", snapshot["register"])
    _section("Equipment", snapshot["equipment"])
    _section("Tags", snapshot["tags"])
    _section("Procurement", snapshot["procurement"])
    _section("RFIs", snapshot["rfis"])
    _section("Defects", snapshot["defects"])
    _section("Commissioning", snapshot["commissioning"])
    _section("Audit", snapshot["audit"])
