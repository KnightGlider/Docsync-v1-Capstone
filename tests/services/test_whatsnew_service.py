"""Service tests for whatsnew_service (T1 what's-new bell)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from src.domain.models import ProjectCreate, RfiCreate
from src.services import project_service, rfi_service, whatsnew_service


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="WhatsnewTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return project.project_id


def _rfi(
    title: str = "Clarify diffuser setout",
    due: date | None = None,
    tag: str | None = "AHU-L03-01",
) -> RfiCreate:
    return RfiCreate(
        number="RFI-001",
        title=title,
        raised_date=date(2026, 4, 1),
        raised_by="Site engineer",
        query_text="Please confirm diffuser position against reflected ceiling plan.",
        related_equipment_tag=tag,
        response_due_date=due,
    )


def test_empty_project_returns_empty_or_valid_buckets(project_id):
    """Call get_whats_new on a fresh project, assert the return value is valid."""
    result = whatsnew_service.get_whats_new(project_id, "2026-01-01T00:00:00Z")
    assert isinstance(result, dict)
    # All values should be lists
    for bucket_label, items in result.items():
        assert isinstance(bucket_label, str)
        assert isinstance(items, list)
        for item in items:
            assert isinstance(item, dict)


def test_mark_seen_upserts(project_id):
    """Call mark_seen twice, assert last_seen returns a non-None value and second call doesn't fail."""
    # First mark_seen
    whatsnew_service.mark_seen(project_id, actor="alice")
    first = whatsnew_service.last_seen(project_id, actor="alice")
    assert first is not None

    # Second mark_seen (should upsert without error)
    whatsnew_service.mark_seen(project_id, actor="alice")
    second = whatsnew_service.last_seen(project_id, actor="alice")
    assert second is not None
    # Second should be >= first (same actor, second call is more recent or same second)
    assert second >= first


def test_last_seen_returns_none_for_new_actor(project_id):
    """On a fresh project, assert last_seen returns None for an actor that hasn't been seen."""
    result = whatsnew_service.last_seen(project_id, actor="never_seen")
    assert result is None


def test_buckets_contain_new_rfi(project_id):
    """Create an RFI after a since timestamp, call get_whats_new, assert some bucket contains an item."""
    # Record time BEFORE creating RFI, with a small buffer to ensure it's strictly in the past
    since = (datetime.now(UTC) - timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Create an RFI
    rfi_service.create(project_id, _rfi(due=date(2026, 4, 8)), "bob")

    # Get what's new since that cutoff
    result = whatsnew_service.get_whats_new(project_id, since)

    # Should have at least one bucket with items
    assert len(result) > 0
    # Should have a "New RFIs" bucket with at least one item
    assert "New RFIs" in result
    assert len(result["New RFIs"]) >= 1


def test_buckets_respect_since_cutoff(project_id):
    """Use a since timestamp that is in the FUTURE, create an RFI, assert the result is empty."""
    # Use a timestamp 60 seconds in the future as the cutoff
    future = (datetime.now(UTC) + timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Create an RFI (this happens before the future cutoff)
    rfi_service.create(project_id, _rfi(due=date(2026, 4, 8)), "charlie")

    # Get what's new since that future cutoff
    result = whatsnew_service.get_whats_new(project_id, future)

    # Should be completely empty because all events are in the past
    assert result == {}
