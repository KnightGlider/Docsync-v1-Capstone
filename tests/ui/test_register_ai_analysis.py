"""Streamlit smoke tests for Register document-analysis AI affordances."""

from __future__ import annotations

from dataclasses import replace

from streamlit.testing.v1 import AppTest

from src import config
from src.domain.models import ProjectCreate
from src.services import project_service, register_service


def _render_register_for_test(project_id: str, document_id: str) -> None:
    import streamlit as st

    from src.ui import register

    st.session_state["sel_project_id"] = project_id
    st.session_state["reg_selected_doc"] = document_id
    st.session_state[f"ai_doc_analyse_open_{document_id}"] = True
    register.render()


def test_register_document_analysis_panel_renders_when_ollama_unavailable(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """Smoke-test the per-document Stage 2 AI panel without running Gemma."""
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="RegisterAiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )
    document = register_service.upload_documents(
        project.project_id,
        [("L3-HVAC-Scope-RevA.txt", b"AHU access clearance to be confirmed.")],
        actor="test_actor",
    )[0]

    app = AppTest.from_function(
        _render_register_for_test,
        args=(project.project_id, document.document_id),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert any(
        "Uses the registered file text" in node.value for node in app.caption
    )
    assert any("Local AI is disabled" in node.value for node in app.warning)
    assert any("No gap/risk JSON draft yet." in node.value for node in app.caption)
