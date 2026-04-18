"""Shared UI widgets. Imported by every page.

Per Architecture §7.7 and UI/UX §4 — keep these presentational only. No service
calls that mutate state; no direct DB or file I/O.
"""

from __future__ import annotations

import streamlit as st

from src import config
from src.services import project_service

_BADGE_COLORS = {
    "info": ("#D5E2EF", "#1C3C62"),
    "success": ("#E3F0E4", "#2E7D32"),
    "warning": ("#FBEFD9", "#9B5B00"),
    "critical": ("#F7D9D4", "#8B271B"),
    "muted": ("#EEF0F3", "#556677"),
}


def status_badge(label: str, kind: str = "info") -> None:
    bg, fg = _BADGE_COLORS.get(kind, _BADGE_COLORS["info"])
    st.markdown(
        f"<span style='display:inline-block;padding:2px 10px;border-radius:12px;"
        f"background:{bg};color:{fg};font-size:12px;font-weight:600;"
        f"letter-spacing:0.2px'>{label}</span>",
        unsafe_allow_html=True,
    )


def confirm_dialog(action_label: str, warn: str, key_prefix: str) -> bool:
    """Two-step confirm, per UI/UX §4.2."""
    col1, col2 = st.columns([2, 3])
    intent_key = f"{key_prefix}_intent"
    confirm_key = f"{key_prefix}_confirm"
    if st.session_state.get(intent_key):
        col1.warning(warn)
        return col2.button(f"✅ Confirm {action_label}", key=confirm_key, type="primary")
    if col1.button(action_label, key=f"{key_prefix}_intent_btn"):
        st.session_state[intent_key] = True
        st.rerun()
    return False


def render_sidebar() -> None:
    """Persistent sidebar: wordmark + project selector + footer.

    Writes `st.session_state['sel_project_id']`. Never authoritative; the DB is.
    """
    with st.sidebar:
        st.markdown(
            "<h2 style='color:#1C3C62;margin-bottom:0'>DocSync Scheduler</h2>"
            "<div style='color:#556677;font-size:12px'>v0.1 — local MVP</div>",
            unsafe_allow_html=True,
        )
        st.divider()

        projects = project_service.list_projects()
        st.caption("Project")
        if not projects:
            st.info("No projects yet. Create one on Home.")
            st.session_state["sel_project_id"] = None
        else:
            labels = {p.project_id: p.name for p in projects}
            current = st.session_state.get("sel_project_id")
            if current not in labels:
                current = projects[0].project_id
            chosen = st.selectbox(
                "Select project",
                options=list(labels.keys()),
                index=list(labels.keys()).index(current),
                format_func=lambda k: labels[k],
                label_visibility="collapsed",
                key="sidebar_project_select",
            )
            st.session_state["sel_project_id"] = chosen

        st.divider()
        st.caption("Environment")
        st.write(f"`{config.settings.app_env}`")
        st.caption("Actor")
        st.write(f"`{config.settings.default_actor}`")
