"""Streamlit smoke tests for Action Register form regressions."""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from src.domain.models import ActionCreate, ProjectCreate
from src.services import action_service, project_service


def _render_actions_for_test(project_id: str) -> None:
    import streamlit as st

    from src.ui import actions

    st.session_state["sel_project_id"] = project_id
    actions.render()


def test_action_detail_save_without_due_guard_preserves_null_due_date(
    tmp_env, project_base_path
):
    project = project_service.create_project(
        ProjectCreate(name="ActionUiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )
    action_id = action_service.create(
        project.project_id,
        ActionCreate(
            title="Review revised AHU schedule",
            description="Check whether the revision affects procurement.",
            trade="Mechanical",
            priority="Medium",
            status="Open",
            due_date=None,
        ),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_actions_for_test,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()
    assert not app.exception

    save_buttons = [
        button for button in app.button if button.label == "Save changes"
    ]
    assert save_buttons
    save_buttons[0].click().run()

    row = action_service.get(project.project_id, action_id)
    assert row is not None
    assert row["due_date"] is None
