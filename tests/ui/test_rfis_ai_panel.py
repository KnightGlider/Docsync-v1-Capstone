"""Streamlit smoke tests for RFI AI affordances."""

from __future__ import annotations

from dataclasses import replace

from streamlit.testing.v1 import AppTest

from src import config
from src.domain.models import ProjectCreate
from src.services import project_service


def _render_rfis_for_test(project_id: str) -> None:
    import streamlit as st

    from src.ui import rfis

    st.session_state["sel_project_id"] = project_id
    rfis.render()


def test_rfis_ai_panel_renders_when_ollama_unavailable(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """Smoke-test the RFI draft panel without saving an RFI or using Ollama."""
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="RfiUiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_rfis_for_test,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert any("AI: RFI draft" in node.value for node in app.markdown)
    assert any("Local AI is disabled" in node.value for node in app.warning)
    assert any("No RFIs in this view." in node.value for node in app.caption)
