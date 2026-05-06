"""Streamlit smoke tests for Tag Reconciliation AI affordances."""

from __future__ import annotations

from dataclasses import replace

from streamlit.testing.v1 import AppTest

from src import config
from src.domain.models import ProjectCreate
from src.services import project_service


def _render_tags_for_test(project_id: str) -> None:
    import streamlit as st

    from src.ui import tags

    st.session_state["sel_project_id"] = project_id
    st.session_state["tag_approved_ids"] = {"map_ui_smoke": True}
    st.session_state[f"tag_last_result_{project_id}"] = {
        "run_id": "tag_ui_smoke",
        "summary": {
            "source_a_count": 2,
            "source_b_count": 2,
            "source_c_count": 1,
            "missing_count": 1,
            "duplicate_count": 0,
            "suggested_mapping_count": 1,
        },
        "suggestions": [
            {
                "mapping_id": "map_ui_smoke",
                "from": "AHU-L03-O1",
                "to": "AHU-L03-01",
                "rule_applied": "similarity",
                "confidence": 0.94,
                "sources_present": {"a": True, "b": True, "c": False},
            }
        ],
    }
    tags.render()


def test_tags_ai_panel_renders_when_ollama_unavailable(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """Smoke-test the Tag AI draft panel without requiring CSV uploads."""
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="TagsUiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_tags_for_test,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert any("AI: mismatch explainer" in node.value for node in app.markdown)
    assert any("Local AI is disabled" in node.value for node in app.warning)
    assert any("A=2" in node.value and "Suggestions=1" in node.value for node in app.caption)
