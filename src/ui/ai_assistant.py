"""Local AI Assistant page.

Project health cockpit powered by optional local Gemma 3 via Ollama. Outputs are
draft-only and recorded as lightweight ``ai_assist`` audit events.
"""

from __future__ import annotations

import json
from html import escape

import streamlit as st

from src import config
from src.services import ai_workflow_service
from src.ui import _ai
from src.ui._components import navigate_with_prefill, status_badge

# Ollama models the user can pick from a dropdown — add more as needed
_KNOWN_MODELS = [
    "gemma3:1b",
    "gemma3:4b",
    "gemma3:12b",
    "gemma3:27b",
    "gemma4:e4b",
    "llama3.2:3b",
    "llama3.2:1b",
    "mistral:7b",
    "phi3:mini",
    "Custom…",
]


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
          <div class="ds-page-head-body">
            <div class="ds-page-icon">
                <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                    <circle cx="12" cy="12" r="3"/>
                    <circle cx="12" cy="4" r="1.4"/>
                    <circle cx="12" cy="20" r="1.4"/>
                    <circle cx="4" cy="12" r="1.4"/>
                    <circle cx="20" cy="12" r="1.4"/>
                    <circle cx="6.3" cy="6.3" r="1.4"/>
                    <circle cx="17.7" cy="17.7" r="1.4"/>
                    <circle cx="17.7" cy="6.3" r="1.4"/>
                    <circle cx="6.3" cy="17.7" r="1.4"/>
                    <path d="M12 9V5.4M12 15v3.6M9 12H5.4M15 12h3.6M9.8 9.8L7.4 7.4M14.2 14.2l2.4 2.4M14.2 9.8l2.4-2.4M9.8 14.2l-2.4 2.4" opacity="0.4"/>
                </svg>
            </div>
            <div>
              <div class="ds-page-kicker">Local AI Assistant</div>
              <h1>Draft-only project intelligence cockpit</h1>
              <div class="ds-page-copy">
                Review live project context, check local Ollama readiness, and
                generate a one-screen project-health draft without sending data
                to a cloud service.
              </div>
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


def _render_model_selector() -> None:
    """In-app AI model switcher — persists across restarts via user_settings.json."""
    current = config.settings.local_ai_model
    with st.expander(f"⚙️ AI model settings — current: **{current}**", expanded=False):
        st.caption(
            "Choose the Ollama model DocSync HVAC sends prompts to. "
            "Your choice is saved and will be remembered next time you open the app."
        )

        # Work out which selectbox entry to pre-select
        default_idx = _KNOWN_MODELS.index(current) if current in _KNOWN_MODELS else len(_KNOWN_MODELS) - 1
        selected = st.selectbox(
            "Model",
            options=_KNOWN_MODELS,
            index=default_idx,
            key="ai_model_select",
            help="Pick a model you've already pulled with `ollama pull <model>`.",
        )

        custom_model = ""
        if selected == "Custom…":
            custom_model = st.text_input(
                "Custom model name",
                value=current if current not in _KNOWN_MODELS else "",
                placeholder="e.g. llama3.1:8b",
                key="ai_model_custom",
            )

        new_model = custom_model.strip() if selected == "Custom…" else selected

        col_save, col_info = st.columns([1, 3])
        if col_save.button("Save model", key="ai_model_save", type="primary", disabled=not new_model):
            config.save_user_pref("LOCAL_AI_MODEL", new_model)
            st.success(f"Model set to **{new_model}**. All AI features will now use this model.")
            st.rerun()

        col_info.markdown(
            "| VRAM | Recommended model |\n"
            "|------|-------------------|\n"
            "| 14+ GB | `gemma3:27b` |\n"
            "| 10–13 GB | `gemma3:12b` |\n"
            "| 5–9 GB | `gemma3:4b` |\n"
            "| < 5 GB | `gemma3:1b` |",
        )
        st.caption("Run `ollama list` in a terminal to see models you have downloaded.")


def _render_backend_badge() -> None:
    backend = config.settings.ai_backend
    if backend == "anthropic":
        label, kind = "Anthropic Claude", "success"
    elif backend == "gemini":
        label, kind = "Google Gemini", "info"
    else:
        label, kind = "Local Ollama", "muted"
    st.markdown("**Active AI backend:**&nbsp;", unsafe_allow_html=True)
    status_badge(label, kind)


_QUICK_PROMPTS = [
    ("📋 Project health", "Summarise the overall health of this project, noting any overdue items or risks."),
    ("⚠ Open issues", "List all open RFIs, defects, and actions with their priorities and due dates."),
    ("📅 What's overdue?", "What items are overdue or past their due date across RFIs, defects, and actions?"),
]


def _push_history(prompt: str) -> None:
    history: list[str] = st.session_state.setdefault("pkc_history", [])
    if prompt in history:
        history.remove(prompt)
    history.insert(0, prompt)
    del history[5:]


def render() -> None:
    _render_page_header()

    project_id = _require_project()
    if project_id is None:
        return

    _render_backend_badge()
    _render_model_selector()
    st.markdown("")

    # Prompt history — recent questions sent to Project Knowledge Chat
    history: list[str] = st.session_state.get("pkc_history", [])
    if history:
        with st.expander(f"Recent prompts ({len(history)})"):
            for h_prompt in history:
                if st.button(h_prompt[:70], key=f"pkc_hist_{hash(h_prompt)}", use_container_width=True):
                    _push_history(h_prompt)
                    navigate_with_prefill("Project Knowledge Chat", "pkc_prefill", {"question": h_prompt})

    # Quick-prompt shortcuts → open Project Knowledge Chat with question pre-filled
    st.markdown("**Quick prompts** — open Project Knowledge Chat with a suggested question:")
    qp_cols = st.columns(len(_QUICK_PROMPTS))
    for i, (label, prompt) in enumerate(_QUICK_PROMPTS):
        if qp_cols[i].button(label, key=f"ai_quick_{i}", use_container_width=True):
            _push_history(prompt)
            navigate_with_prefill("Project Knowledge Chat", "pkc_prefill", {"question": prompt})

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
            with st.expander("🔍 What I'll send to the AI", expanded=False):
                st.json({
                    "open_rfis": snapshot["rfis"].get("open_count", "?"),
                    "overdue_rfis": snapshot["rfis"].get("overdue_count", "?"),
                    "open_defects": snapshot["defects"].get("open_count", "?"),
                    "high_critical_defects": snapshot["defects"].get("high_or_critical_open_count", "?"),
                    "register_docs": snapshot["register"].get("count", "?"),
                    "recent_audit_events": snapshot["audit"].get("recent_event_count", "?"),
                    "ai_note": "Context is summarised before sending — raw file contents are not transmitted.",
                })
                st.caption(
                    "This compact summary (not raw file contents) is sent to the AI model."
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
        with st.expander("Copy project context JSON"):
            st.code(json.dumps(snapshot, indent=2, default=str), language="json")
