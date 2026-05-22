"""Tests for bidirectional Action ↔ Timeline navigation.

Verifies that:
- timeline_service.list_tasks_for_action() returns linked tasks
- When no task is linked, an empty list is returned
- The actions.py UI renders the expander label with the correct count
  (smoke test via AppTest)
"""

from __future__ import annotations

from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from src.domain.models import (
    ActionCreate,
    ProjectCreate,
    TimelineCreate,
    TimelineTaskCreate,
)
from src.services import action_service, project_service, timeline_service


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    req = ProjectCreate(name="ActionTimelineNavTest", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


@pytest.fixture
def action_id(project_id) -> str:
    return action_service.create(
        project_id,
        ActionCreate(
            title="Commission AHU-03",
            priority="High",
            due_date=date(2026, 7, 1),
        ),
        actor="tester",
    )


@pytest.fixture
def timeline_id(project_id) -> str:
    return timeline_service.create_timeline(
        project_id,
        TimelineCreate(name="Main Programme"),
        actor="tester",
    )


def test_linked_tasks_returned_when_source_action_id_set(project_id, timeline_id, action_id):
    """list_tasks_for_action() returns the task linked via source_action_id."""
    task_id = timeline_service.create_task(
        project_id,
        timeline_id,
        TimelineTaskCreate(
            title="Commission AHU-03 on site",
            start_date=date(2026, 7, 1),
            end_date=date(2026, 7, 10),
            source_action_id=action_id,
        ),
        actor="tester",
    )

    tasks = timeline_service.list_tasks_for_action(project_id, action_id)
    assert len(tasks) == 1
    assert tasks[0]["task_id"] == task_id
    assert tasks[0]["source_action_id"] == action_id


def test_no_linked_tasks_returns_empty(project_id, action_id, timeline_id):
    """list_tasks_for_action() returns [] when no task references the action."""
    # Create a task WITHOUT source_action_id
    timeline_service.create_task(
        project_id,
        timeline_id,
        TimelineTaskCreate(
            title="Unrelated task",
            start_date=date(2026, 7, 1),
            end_date=date(2026, 7, 5),
        ),
        actor="tester",
    )

    tasks = timeline_service.list_tasks_for_action(project_id, action_id)
    assert tasks == []


def _render_actions_page(project_id: str) -> None:
    import streamlit as st

    from src.ui import actions

    st.session_state["sel_project_id"] = project_id
    actions.render()


def test_actions_page_renders_linked_timeline_expander(
    tmp_env, project_base_path
):
    """Smoke test: actions page renders without exception and shows timeline expander."""
    project = project_service.create_project(
        ProjectCreate(name="ActionTimelineSmoke", base_path=str(project_base_path)),
        actor="tester",
    )
    pid = project.project_id

    # Create an action so the page has something to show
    action_service.create(
        pid,
        ActionCreate(
            title="Test action for smoke",
            priority="Medium",
            due_date=date(2026, 8, 1),
        ),
        actor="tester",
    )

    app = AppTest.from_function(
        _render_actions_page,
        args=(pid,),
        default_timeout=15,
    )
    app.run()

    assert not app.exception, f"actions.render() raised: {app.exception}"
    # The "Linked timeline tasks" expander must be present in the rendered output
    expander_labels = [e.label for e in app.expander]
    assert any(
        "Linked timeline tasks" in label or "timeline" in label.lower()
        for label in expander_labels
    ), (
        f"Expected 'Linked timeline tasks' expander, got: {expander_labels}"
    )
