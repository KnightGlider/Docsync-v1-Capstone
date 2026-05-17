"""Streamlit smoke tests for Project Knowledge Chat."""

from __future__ import annotations

from dataclasses import replace

from streamlit.testing.v1 import AppTest

from src import config
from src.domain.models import ProjectCreate
from src.services import project_service


def _render_project_knowledge_for_test(project_id: str) -> None:
    import streamlit as st

    from src.ui import project_knowledge

    st.session_state["sel_project_id"] = project_id
    project_knowledge.render()


def test_project_knowledge_chat_renders_when_ollama_unavailable(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="KnowledgeUiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_project_knowledge_for_test,
        args=(project.project_id,),
        default_timeout=10,
    )
    app.run()

    assert not app.exception
    # Page header now rendered via st.markdown (ds-page-head).
    assert any("Project Knowledge Chat" in node.value for node in app.markdown)
    assert any("Local AI is disabled" in node.value for node in app.warning)
    assert any(
        "Ask a project question" == node.label for node in app.text_area
    )
    assert any(button.label == "Search" for button in app.button)
    assert any(button.label == "Ask AI" for button in app.button)
