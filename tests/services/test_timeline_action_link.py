"""Tests for source_action_id FK on timeline_tasks."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select, text

from src.domain.models import (
    ActionCreate,
    ProjectCreate,
    TimelineCreate,
    TimelineTaskCreate,
)
from src.persistence.db import get_engine
from src.persistence.schema import timeline_tasks
from src.services import action_service, project_service, timeline_service


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    req = ProjectCreate(name="TimelineActionLinkTest", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


@pytest.fixture
def timeline_id(project_id) -> str:
    return timeline_service.create_timeline(
        project_id,
        TimelineCreate(name="Integration Timeline"),
        actor="tester",
    )


@pytest.fixture
def action_id(project_id) -> str:
    return action_service.create(
        project_id,
        ActionCreate(
            title="Follow up AHU-01 commissioning",
            priority="High",
            due_date=date(2026, 6, 30),
        ),
        actor="tester",
    )


def test_create_task_with_source_action_id(project_id, timeline_id, action_id):
    task_id = timeline_service.create_task(
        project_id,
        timeline_id,
        TimelineTaskCreate(
            title="Commission AHU-01",
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 15),
            source_action_id=action_id,
        ),
        actor="tester",
    )
    assert task_id.startswith("tt")

    tasks = timeline_service.list_tasks_for_action(project_id, action_id)
    assert len(tasks) == 1
    assert tasks[0]["task_id"] == task_id
    assert tasks[0]["source_action_id"] == action_id


def test_list_tasks_for_action_returns_empty_when_none_linked(
    project_id, timeline_id, action_id
):
    # Create a task without linking it to the action
    timeline_service.create_task(
        project_id,
        timeline_id,
        TimelineTaskCreate(
            title="Unrelated task",
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 5),
        ),
        actor="tester",
    )

    tasks = timeline_service.list_tasks_for_action(project_id, action_id)
    assert tasks == []


def test_delete_action_sets_source_action_id_null(project_id, timeline_id, action_id):
    """ON DELETE SET NULL — deleting the action row must null out source_action_id."""
    task_id = timeline_service.create_task(
        project_id,
        timeline_id,
        TimelineTaskCreate(
            title="Dependent task",
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 10),
            source_action_id=action_id,
        ),
        actor="tester",
    )

    # action_service has no delete() yet — delete directly via SQL to test the FK
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM action_items WHERE action_id = :aid"),
            {"aid": action_id},
        )

    with engine.connect() as conn:
        row = conn.execute(
            select(timeline_tasks).where(timeline_tasks.c.task_id == task_id)
        ).fetchone()

    assert row is not None, "Task must survive the action deletion"
    assert row._mapping["source_action_id"] is None, (
        "source_action_id must be NULL after the linked action is deleted"
    )
