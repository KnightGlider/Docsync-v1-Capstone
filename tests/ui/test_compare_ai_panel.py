"""Streamlit smoke tests for Revision Compare AI affordances."""

from __future__ import annotations

from dataclasses import replace

from streamlit.testing.v1 import AppTest

from src import config
from src.domain.models import ProjectCreate
from src.services import project_service


def _render_compare_for_test(project_id: str) -> None:
    import streamlit as st

    from src.ui import compare

    st.session_state["sel_project_id"] = project_id
    st.session_state["cmp_last_left_label"] = "Rev B - uploaded 01/04/2026"
    st.session_state["cmp_last_right_label"] = "Rev C - uploaded 08/04/2026"
    st.session_state[f"cmp_last_result_{project_id}"] = {
        "compare_id": "cmp_ui_smoke",
        "summary": {
            "metadata_changes": [
                {"field": "revision", "before": "B", "after": "C"},
                {
                    "field": "status",
                    "before": "For Review",
                    "after": "For Construction",
                },
            ],
            "text_diff_status": "completed",
            "text_diff_reason": None,
            "likely_changed_sections": 2,
        },
        "report_path": None,
    }
    compare.render()


def test_compare_ai_panel_renders_when_ollama_unavailable(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """Smoke-test the Compare AI draft panel without requiring PDFs or Ollama."""
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="CompareUiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_compare_for_test,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert any("AI: change summary" in node.value for node in app.markdown)
    assert any(
        "AI: schedule impact predictor" in node.value for node in app.markdown
    )
    assert any("Local AI is disabled" in node.value for node in app.warning)
    assert any("Compare id:" in node.value for node in app.caption)
