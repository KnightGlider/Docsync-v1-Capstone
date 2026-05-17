"""Streamlit smoke tests for the Local AI Assistant cockpit page.

Mirrors the style of `test_home_ai_panel.py` and `test_audit_ai_panel.py`:
seed only what the page reads from session state, monkeypatch
`config.settings.local_ai_enabled=False`, and assert the cockpit renders
its status warning and the embedded `AI: project health summary` panel
without raising.
"""

from __future__ import annotations

from dataclasses import replace

from streamlit.testing.v1 import AppTest

from src import config
from src.domain.models import ProjectCreate
from src.services import project_service


def _render_ai_assistant_for_test(project_id: str) -> None:
    import streamlit as st

    from src.ui import ai_assistant

    st.session_state["sel_project_id"] = project_id
    ai_assistant.render()


def test_ai_assistant_cockpit_renders_when_ollama_unavailable(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """Smoke-test the Local AI Assistant page with Local AI disabled.

    Confirms:
      * the page header renders without raising
      * the cockpit-level Ollama status warning appears
      * the embedded `AI: project health summary` panel appears
      * the `Context cockpit` section header (and at least the Register
        expander) renders so reviewers see structured context
    """
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="AiAssistantUiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_ai_assistant_for_test,
        args=(project.project_id,),
        default_timeout=10,
    )
    app.run()

    assert not app.exception
    # Page header now rendered via st.markdown (ds-page-head).
    assert any("Local AI Assistant" in node.value for node in app.markdown)
    # Embedded draft panel title.
    assert any(
        "AI: project health summary" in node.value for node in app.markdown
    )
    # Cockpit-level status warning surfaces the disabled state.
    assert any("Local AI is disabled" in node.value for node in app.warning)
    # Context cockpit section + at least the Register expander render.
    assert any("Context cockpit" in node.value for node in app.markdown)
    assert any(node.label == "Register" for node in app.expander)


def test_ai_assistant_does_not_double_render_status_warning(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """The cockpit page renders the status block once at the top; the
    embedded panel must not re-render its own duplicate warning when
    Local AI is disabled. Locks in the `show_status=False` opt-out so a
    future refactor can't quietly bring back the duplicate.
    """
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(
            name="AiAssistantNoDouble", base_path=str(project_base_path)
        ),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_ai_assistant_for_test,
        args=(project.project_id,),
        default_timeout=10,
    )
    app.run()

    assert not app.exception
    disabled_warnings = [
        n for n in app.warning if "Local AI is disabled" in n.value
    ]
    assert len(disabled_warnings) == 1, (
        "AI Assistant cockpit should render exactly one Local-AI-disabled "
        f"warning; found {len(disabled_warnings)}."
    )
