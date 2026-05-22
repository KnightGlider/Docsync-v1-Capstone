"""Tests for persistent Review Queue dismiss/snooze functionality."""

from __future__ import annotations

import pytest

from src.domain.models import ProjectCreate
from src.services import project_service, review_queue_service


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    req = ProjectCreate(name="RQDismissTest", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


def test_dismiss_persists_and_is_retrievable(project_id):
    entity_id = "conflict_abc123"
    review_queue_service.dismiss_item(project_id, entity_id, reason="Already handled")

    hidden = review_queue_service.get_hidden_entity_ids(project_id)
    assert entity_id in hidden
    row = hidden[entity_id]
    assert row["action"] == "dismiss"
    assert row["reason"] == "Already handled"


def test_snooze_persists_with_future_date(project_id):
    entity_id = "rfi_xyz789"
    review_queue_service.snooze_item(project_id, entity_id, "2099-12-31")

    hidden = review_queue_service.get_hidden_entity_ids(project_id)
    assert entity_id in hidden
    row = hidden[entity_id]
    assert row["action"] == "snooze"
    assert row["snooze_until"] == "2099-12-31"


def test_expired_snooze_not_returned(project_id):
    """A snooze with a past date should not appear in get_hidden_entity_ids."""
    entity_id = "defect_expired"
    review_queue_service.snooze_item(project_id, entity_id, "2000-01-01")

    hidden = review_queue_service.get_hidden_entity_ids(project_id)
    assert entity_id not in hidden


def test_dismiss_is_idempotent(project_id):
    entity_id = "action_idempotent"
    review_queue_service.dismiss_item(project_id, entity_id, reason="First")
    review_queue_service.dismiss_item(project_id, entity_id, reason="Second")

    hidden = review_queue_service.get_hidden_entity_ids(project_id)
    assert entity_id in hidden
    # Should have exactly one entry (upsert, not duplicate)
    all_rows = [v for v in hidden.values() if v["entity_id"] == entity_id]
    assert len(all_rows) == 1


def test_dismiss_without_reason(project_id):
    entity_id = "conflict_noreason"
    review_queue_service.dismiss_item(project_id, entity_id)

    hidden = review_queue_service.get_hidden_entity_ids(project_id)
    assert entity_id in hidden
    assert hidden[entity_id]["reason"] is None


def test_multiple_entities_isolated(project_id):
    review_queue_service.dismiss_item(project_id, "entity_a")
    review_queue_service.snooze_item(project_id, "entity_b", "2099-01-01")

    hidden = review_queue_service.get_hidden_entity_ids(project_id)
    assert "entity_a" in hidden
    assert "entity_b" in hidden
    assert hidden["entity_a"]["action"] == "dismiss"
    assert hidden["entity_b"]["action"] == "snooze"


def test_different_projects_isolated(tmp_env, project_id, project_base_path):
    other_base = project_base_path.parent / "other_proj"
    other_base.mkdir(parents=True, exist_ok=True)
    other_id = project_service.create_project(
        ProjectCreate(name="OtherProject", base_path=str(other_base))
    ).project_id

    review_queue_service.dismiss_item(project_id, "entity_proj1")
    review_queue_service.dismiss_item(other_id, "entity_proj2")

    hidden1 = review_queue_service.get_hidden_entity_ids(project_id)
    hidden2 = review_queue_service.get_hidden_entity_ids(other_id)

    assert "entity_proj1" in hidden1
    assert "entity_proj2" not in hidden1
    assert "entity_proj2" in hidden2
    assert "entity_proj1" not in hidden2
