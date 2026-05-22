"""Service tests for saved_views_service (P1 filter persistence)."""

from __future__ import annotations

import pytest

from src.domain.models import ProjectCreate, SavedView
from src.services import project_service, saved_views_service


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="SavedViewsTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return project.project_id


def test_save_and_list(project_id: str) -> None:
    """Save one view and list it; assert SavedView type with correct fields."""
    filters = {"status": "open", "priority": "high"}
    view = saved_views_service.save_view(
        project_id=project_id,
        page_key="rfis",
        label="Open High-Priority RFIs",
        filters=filters,
        actor="test_actor",
    )
    assert isinstance(view, SavedView)
    assert view.view_id.startswith("sv")
    assert view.project_id == project_id
    assert view.page_key == "rfis"
    assert view.label == "Open High-Priority RFIs"
    assert view.filters == filters
    assert view.created_by == "test_actor"
    assert view.created_at  # Non-empty ISO string

    # List and verify
    views = saved_views_service.list_views(project_id, "rfis")
    assert len(views) == 1
    assert views[0].view_id == view.view_id


def test_list_empty(project_id: str) -> None:
    """List views for page with no saved views; assert empty list."""
    views = saved_views_service.list_views(project_id, "defects")
    assert views == []


def test_list_scoped_to_page(project_id: str) -> None:
    """Save view for 'rfis' and 'defects'; assert each page returns 1 and 'actions' returns 0."""
    saved_views_service.save_view(
        project_id=project_id,
        page_key="rfis",
        label="RFI View 1",
        filters={"status": "open"},
        actor="test_actor",
    )
    saved_views_service.save_view(
        project_id=project_id,
        page_key="defects",
        label="Defect View 1",
        filters={"severity": "high"},
        actor="test_actor",
    )
    assert len(saved_views_service.list_views(project_id, "rfis")) == 1
    assert len(saved_views_service.list_views(project_id, "defects")) == 1
    assert len(saved_views_service.list_views(project_id, "actions")) == 0


def test_delete_view(project_id: str) -> None:
    """Save then delete; assert empty."""
    view = saved_views_service.save_view(
        project_id=project_id,
        page_key="rfis",
        label="To Delete",
        filters={"status": "closed"},
        actor="test_actor",
    )
    assert len(saved_views_service.list_views(project_id, "rfis")) == 1

    saved_views_service.delete_view(view.view_id)
    assert len(saved_views_service.list_views(project_id, "rfis")) == 0


def test_cap_at_10_views(project_id: str) -> None:
    """Save 10 views; assert the 11th raises ValueError containing '10'."""
    for i in range(10):
        saved_views_service.save_view(
            project_id=project_id,
            page_key="rfis",
            label=f"View {i+1}",
            filters={"index": i},
            actor="test_actor",
        )

    with pytest.raises(ValueError) as exc_info:
        saved_views_service.save_view(
            project_id=project_id,
            page_key="rfis",
            label="View 11",
            filters={"index": 10},
            actor="test_actor",
        )
    assert "10" in str(exc_info.value)


def test_filters_roundtrip_complex(project_id: str) -> None:
    """Save a dict with lists and nested values; assert filters comes back equal."""
    complex_filters = {
        "statuses": ["open", "pending"],
        "priority_range": {"min": 2, "max": 5},
        "nested": {
            "deep": {
                "value": "test",
                "list": [1, 2, 3],
            }
        },
        "empty_list": [],
        "null_value": None,
    }
    view = saved_views_service.save_view(
        project_id=project_id,
        page_key="rfis",
        label="Complex Filters",
        filters=complex_filters,
        actor="test_actor",
    )
    assert view.filters == complex_filters

    # Verify it survives a list/reload cycle
    listed = saved_views_service.list_views(project_id, "rfis")
    assert len(listed) == 1
    assert listed[0].filters == complex_filters
