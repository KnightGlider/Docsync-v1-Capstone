"""Sidebar-bottom page-aware AI chat panel.

Renders as the last element inside render_sidebar(). Reads current page context
from st.session_state and pre-populates the question input. Streams answers
through project_knowledge_service.
"""

from __future__ import annotations

import streamlit as st

from src.infrastructure.logging_utils import get_logger
from src.ui._ai import _cached_ai_status

log = get_logger(__name__)

_MAX_HISTORY = 6  # keep last 3 Q&A pairs in sidebar (UI space constraint)


def _history_key(project_id: str) -> str:
    """Return a project-scoped session state key for chat history."""
    return f"bubble_history_{project_id}"


def _build_page_context() -> str:
    """Return a one-line context string for the current page + selected entity."""
    page = st.session_state.get("nav", "Home / Dashboard")
    parts = [f"Page: {page}"]

    # Entity hints — populated by navigate_with_prefill or direct selection
    if doc_id := st.session_state.get("sel_document_id"):
        title = st.session_state.get("sel_document_title", doc_id)
        parts.append(f"Document: {title}")
    if tag := st.session_state.get("sel_tag"):
        parts.append(f"Tag: {tag}")
    if rfi_id := st.session_state.get("sel_rfi_id"):
        parts.append(f"RFI: {rfi_id}")
    if defect_id := st.session_state.get("sel_defect_id"):
        parts.append(f"Defect: {defect_id}")
    if action_id := st.session_state.get("sel_action_id"):
        parts.append(f"Action: {action_id}")

    return " | ".join(parts)


def render_chat_bubble(project_id: str | None) -> None:
    """Render the sidebar-bottom chat panel. Call once per page from render_sidebar()."""
    if not project_id:
        return  # no project selected → nothing to ask about

    ai_status = _cached_ai_status()

    with st.sidebar:
        st.divider()
        st.markdown("**Ask the AI**")

        if not ai_status.available:
            st.caption(ai_status.message)
            return

        page_context = _build_page_context()
        st.caption(f"Context: {page_context}")

        history: list[dict] = st.session_state.get(_history_key(project_id), [])

        # Show recent history (capped)
        for entry in history[-_MAX_HISTORY:]:
            prefix = "**You:** " if entry["role"] == "user" else "**AI:** "
            st.markdown(prefix + entry["text"])

        with st.form(key="bubble_form", clear_on_submit=True):
            question = st.text_input(
                "Question",
                placeholder="Ask about this page…",
                label_visibility="collapsed",
            )
            submitted = st.form_submit_button("Ask", use_container_width=True)

        if submitted and question.strip():
            # Append user message
            history.append({"role": "user", "text": question.strip()})
            st.session_state[_history_key(project_id)] = history

            with st.spinner("Thinking…"):
                try:
                    from src.services import project_knowledge_service

                    result = project_knowledge_service.answer_question(
                        project_id=project_id,
                        question=question.strip(),
                    )
                    answer_text = result.answer
                except Exception as exc:
                    log.warning("chat_bubble answer failed: %s", exc)
                    answer_text = "Could not retrieve an answer. Check Ollama is running."

            history.append({"role": "ai", "text": answer_text})
            # Trim to max history
            st.session_state[_history_key(project_id)] = history[-_MAX_HISTORY:]
            st.rerun()

        if history and st.sidebar.button("Clear chat", key="bubble_clear", use_container_width=False):
            st.session_state[_history_key(project_id)] = []
            st.rerun()
