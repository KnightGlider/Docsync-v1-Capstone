"""Streamlit smoke tests for Defects AI affordances."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from streamlit.testing.v1 import AppTest

from src import config
from src.domain.models import DefectCreate, ProjectCreate
from src.services import defect_service, project_service


def _render_defects_for_test(project_id: str) -> None:
    import streamlit as st

    from src.ui import defects

    st.session_state["sel_project_id"] = project_id
    defects.render()


def test_defects_ai_panel_renders_when_ollama_unavailable(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """Smoke-test the Defects AI draft panel without closing a defect."""
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="DefectsUiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )
    defect_service.create(
        project.project_id,
        DefectCreate(
            location="Level 3 plantroom",
            equipment_tag="FCU-L03-12",
            description="Condensate drain not insulated.",
            severity="High",
            raised_date=date(2026, 4, 2),
            target_close_date=date(2026, 4, 16),
        ),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_defects_for_test,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert any("AI: resolution notes draft" in node.value for node in app.markdown)
    assert any("Local AI is disabled" in node.value for node in app.warning)
    assert any("1 defect(s)" in node.value for node in app.markdown)
