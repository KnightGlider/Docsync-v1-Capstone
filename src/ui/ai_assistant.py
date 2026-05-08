"""Local AI Assistant page.

Project health cockpit powered by optional local Gemma 3 via Ollama. Outputs are
draft-only and recorded as lightweight ``ai_assist`` audit events.
"""

from __future__ import annotations

import json
from html import escape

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


def _render_page_header() -> None:
    st.markdown(
        """
        <div class="ds-page-head">
          <div>
            <div class="ds-page-kicker">Local AI Assistant</div>
            <h1>Draft-only project intelligence cockpit</h1>
            <div class="ds-page-copy">
              Review live project context, check local Ollama readiness, and
              generate a one-screen project-health draft without sending data
              to a cloud service.
            </div>
          </div>
          <div class="ds-page-meta">
            <strong>Local only</strong><br/>
            Prompts run through the configured Ollama model and record only
            lightweight audit metadata.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_panel_title(title: str, detail: str) -> None:
    st.markdown(
        f"""
        <div class="ds-ai-title-row">
          <div>
            <h3>{escape(title)}</h3>
            <span>{escape(detail)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_context_summary(snapshot: dict) -> None:
    register = snapshot["register"]
    rfis = snapshot["rfis"]
    defects = snapshot["defects"]
    audit = snapshot["audit"]
    stats = [
        ("Register", str(register["count"]), "documents", False),
        ("RFIs", str(rfis["open_count"]), f"{rfis['overdue_count']} overdue", rfis["overdue_count"] > 0),
        (
            "Defects",
            str(defects["open_count"]),
            f"{defects['high_or_critical_open_count']} high/critical",
            defects["high_or_critical_open_count"] > 0,
        ),
        ("Audit", str(audit["recent_event_count"]), "recent events", False),
    ]
    html = ["<div class='ds-ai-summary'>"]
    for label, value, detail, is_risk in stats:
        tone = " risk" if is_risk else ""
        html.append(
            f"<div class='ds-ai-stat{tone}'>"
            f"<span>{escape(label)}</span>"
            f"<strong>{escape(value)}</strong>"
            f"<em>{escape(detail)}</em>"
            "</div>"
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def _metric_row(snapshot: dict) -> None:
    register = snapshot["register"]
    rfis = snapshot["rfis"]
    defects = snapshot["defects"]
    audit = snapshot["audit"]
    col_a, col_b, col_c, col_d = st.columns(4)
    col_a.metric("Docs", register["count"])
    col_b.metric("RFIs", rfis["open_count"], f"{rfis['overdue_count']} due")
    col_c.metric(
        "Defects",
        defects["open_count"],
        f"{defects['high_or_critical_open_count']} high",
    )
    col_d.metric("Audit", audit["recent_event_count"])


def _section(title: str, data: dict) -> None:
    with st.expander(title, expanded=False):
        st.code(json.dumps(data, indent=2, default=str), language="json")


def render() -> None:
    st.header("Local AI Assistant")
    _render_page_header()

    project_id = _require_project()
    if project_id is None:
        return

    snapshot = _cached_snapshot(project_id)
    with st.container(border=True):
        _render_panel_title(
            "Ollama status",
            "Readiness check for the local model before any draft generation.",
        )
        _ai.render_ai_status(compact=False)

    _render_context_summary(snapshot)

    left, right = st.columns([1.25, 1])
    with left:
        with st.container(border=True):
            _render_panel_title(
                "AI project health",
                "A structured draft for stand-up notes and weekly status checks.",
            )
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
    with right:
        with st.container(border=True):
            _render_panel_title(
                "Context inventory",
                "What the assistant can inspect for this project snapshot.",
            )
            _metric_row(snapshot)

    st.markdown("### Context cockpit")
    with st.container(border=True):
        _render_panel_title(
            "Structured context",
            "Expandable JSON mirrors exactly what is supplied to the health draft.",
        )
        _section("Register", snapshot["register"])
        _section("Equipment", snapshot["equipment"])
        _section("Tags", snapshot["tags"])
        _section("Procurement", snapshot["procurement"])
        _section("RFIs", snapshot["rfis"])
        _section("Defects", snapshot["defects"])
        _section("Commissioning", snapshot["commissioning"])
        _section("Audit", snapshot["audit"])
