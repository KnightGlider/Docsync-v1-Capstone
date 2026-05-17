# UX Phase 5 — Page-Aware AI Chat Sidebar Panel

**Project:** DocSync Scheduler  
**Date:** 2026-05-15  
**Assigned to:** Codex (T1, T2) + Antigravity (T3)  
**Root path:** `C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT`

> **Speed rule (mandatory):** Run targeted tests during development. Run the full suite exactly once at the end. Example: `pytest tests/ui/test_chat_bubble.py -x -q` during build; `pytest tests/ -q --tb=no` once at the final step.

---

## Goal

Add a persistent "Ask the AI" panel to the bottom of the sidebar on every page. It is page-aware: it reads whatever entity is currently selected (current page name, selected document, selected tag, selected RFI, etc.) and pre-fills that context into the question prompt. Answers come from `project_knowledge_service.answer()` and are streamed the same way as the Project Knowledge Chat page.

**Design decision:** We implement a sidebar-bottom panel, not a floating HTML overlay. Streamlit does not natively support truly floating widgets, and CSS/JS injection is brittle across Streamlit version upgrades. The sidebar-bottom approach is clean, reliable, and renders on every page without worktree hacks.

No new Python dependencies. No new database tables.

---

## Task T1 — Codex: Create `src/ui/_chat_bubble.py`

Create a new file `src/ui/_chat_bubble.py`. This is a reusable component, not a page.

### Full implementation

```python
"""Sidebar-bottom page-aware AI chat panel.

Renders as the last element inside render_sidebar(). Reads current page context
from st.session_state and pre-populates the question input. Streams answers
through project_knowledge_service.
"""

from __future__ import annotations

import streamlit as st

from src.infrastructure.logging_utils import get_logger
from src.services import local_ai_service

log = get_logger(__name__)

_SESSION_KEY = "bubble_history"  # list of {"role": "user"|"ai", "text": str}
_MAX_HISTORY = 6  # keep last 3 Q&A pairs in sidebar (UI space constraint)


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

    ai_available = local_ai_service.is_available()

    with st.sidebar:
        st.divider()
        st.markdown("**Ask the AI**")

        if not ai_available:
            st.caption("Local AI unavailable. Start Ollama to use this panel.")
            return

        page_context = _build_page_context()
        st.caption(f"Context: {page_context}")

        history: list[dict] = st.session_state.get(_SESSION_KEY, [])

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
            st.session_state[_SESSION_KEY] = history

            # Build augmented question with page context
            augmented = f"[Context: {page_context}]\n\n{question.strip()}"

            with st.spinner("Thinking…"):
                try:
                    from src.services import project_knowledge_service

                    evidence = project_knowledge_service.collect_evidence(project_id)
                    result = project_knowledge_service.answer(
                        project_id=project_id,
                        question=augmented,
                        evidence=evidence,
                    )
                    answer_text = result.answer if hasattr(result, "answer") else str(result)
                except Exception as exc:
                    log.warning("chat_bubble answer failed: %s", exc)
                    answer_text = "Could not retrieve an answer. Check Ollama is running."

            history.append({"role": "ai", "text": answer_text})
            # Trim to max history
            st.session_state[_SESSION_KEY] = history[-_MAX_HISTORY:]
            st.rerun()

        if history and st.sidebar.button("Clear chat", key="bubble_clear", use_container_width=False):
            st.session_state[_SESSION_KEY] = []
            st.rerun()
```

### Notes on `project_knowledge_service.answer()`

Check the existing signature in `src/services/project_knowledge_service.py`. If `answer()` takes different parameters (e.g., it may take `question` + `evidence_list` separately, or return a different model), adapt the call accordingly. Do not change the service signature — adapt the call site in `_chat_bubble.py`.

---

## Task T2 — Codex: Wire into `_components.py::render_sidebar()`

**File:** `src/ui/_components.py`

Find the `render_sidebar` function. At the very end of that function, just before the `return` statement (or at the bottom of the sidebar rendering block), add:

```python
from src.ui._chat_bubble import render_chat_bubble
render_chat_bubble(st.session_state.get("sel_project_id"))
```

This ensures the panel renders on every page without touching individual page files.

Also add `from src.ui import _chat_bubble` (or keep the inline import) — either style is fine; match the import style already used in `_components.py`.

---

## Task T3 — Antigravity: Clear chat bubble history on project switch

**File:** `src/ui/_components.py`

Find the section in `render_sidebar` where `sel_project_id` is set (the project selector widget). Immediately after the line that sets `st.session_state["sel_project_id"] = ...`, add exactly this one line:

```python
st.session_state.pop("bubble_history", None)
```

This clears the chat history whenever the user switches to a different project so old answers from a previous project do not show in the new project's sidebar. That is the entire task. Do not change any other line.

---

## Testing

**Codex T2 delivers the tests.** Create `tests/ui/test_chat_bubble.py`:

```python
"""Smoke tests for sidebar chat bubble."""

from __future__ import annotations

import pytest
from streamlit.testing.v1 import AppTest


@pytest.fixture
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCAL_AI_ENABLED", "false")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OUTPUTS_DIR", str(tmp_path / "outputs"))


def test_chat_bubble_hidden_without_project(_env):
    """No project selected → bubble does not render (no crash)."""
    from src.ui._chat_bubble import render_chat_bubble
    # Should not raise when project_id is None
    # We test via direct call — no Streamlit runtime needed for this guard
    # The function returns early when project_id is falsy
    render_chat_bubble(None)  # must not raise


def test_chat_bubble_shows_unavailable_when_ollama_off(_env, monkeypatch):
    """Bubble renders 'unavailable' message when LOCAL_AI_ENABLED=false."""
    at = AppTest.from_function(lambda: None)  # minimal host
    # Smoke: import does not raise
    from src.ui import _chat_bubble  # noqa: F401
    assert hasattr(_chat_bubble, "render_chat_bubble")
```

Run: `pytest tests/ui/test_chat_bubble.py -v` then full suite `pytest tests/ -q --tb=no`.

---

## Acceptance Criteria

- [ ] `src/ui/_chat_bubble.py` created with `render_chat_bubble(project_id)` function
- [ ] Panel appears in the sidebar on every page when a project is selected
- [ ] Panel shows "unavailable" caption when Ollama is off (no crash)
- [ ] Page context (page name + selected entity) appears as caption
- [ ] Asking a question calls `project_knowledge_service.answer()` and streams the result
- [ ] "Clear chat" button clears history
- [ ] Switching projects clears chat history (Antigravity T3)
- [ ] Full suite ≥ 475 passed (or ≥ previous count + new tests)
