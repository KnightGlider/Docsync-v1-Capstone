"""Streamlit smoke tests for Equipment Document Search."""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from src.domain.models import ProjectCreate
from src.services import project_service, register_service


def _render_page(project_id: str) -> None:
    import streamlit as st

    from src.ui import equipment_documents

    st.session_state["sel_project_id"] = project_id
    equipment_documents.render()


def test_equipment_document_search_renders_indexed_conflict(
    tmp_env,
    project_base_path,
):
    project = project_service.create_project(
        ProjectCreate(name="EquipDocSearch", base_path=str(project_base_path)),
        actor="test_actor",
    )
    register_service.upload_documents(
        project.project_id,
        [
            ("L3-HVAC-AHU-Schedule-RevA.txt", b"AHU-01 supply air 300 L/s"),
            ("L3-HVAC-AHU-Schematic-RevA.txt", b"AHU-01 supply air 350 L/s"),
        ],
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_page,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert any("Equipment Document Search" in node.value for node in app.markdown)
    assert any("Corroboration flags" in node.value for node in app.markdown)
    assert any("do not corroborate" in node.value for node in app.markdown)
