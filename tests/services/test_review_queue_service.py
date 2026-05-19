"""Service tests for review_queue_service (UX Phase 2)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from src.domain.models import ProjectCreate
from src.persistence.db import get_conn
from src.services import project_service, review_queue_service
from src.persistence.schema import (
    equipment_conflict_records,
    rfis,
    defects,
    action_items,
)
from sqlalchemy import text


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="ReviewQueueTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return project.project_id


def test_empty_project_returns_empty_list(project_id):
    items = review_queue_service.get_attention_items(project_id)
    assert items == []


def test_count_returns_zero_for_empty_project(project_id):
    count = review_queue_service.count_attention_items(project_id)
    assert count == 0


def test_open_conflict_appears(project_id):
    today = date.today().isoformat()
    with get_conn() as conn:
        conn.execute(
            equipment_conflict_records.insert().values(
                conflict_id="ecr_001",
                project_id=project_id,
                equipment_tag="AHU-L03-01",
                attribute="capacity_kw",
                detected_at=today,
                status="open",
                resolved_at=None,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert len(items) == 1
    assert items[0]["category"] == "Conflict"
    assert items[0]["severity"] == "high"
    assert items[0]["entity_id"] == "ecr_001"
    assert items[0]["jump_page"] == "Equipment Document Search"


def test_resolved_conflict_excluded(project_id):
    today = date.today().isoformat()
    with get_conn() as conn:
        conn.execute(
            equipment_conflict_records.insert().values(
                conflict_id="ecr_002",
                project_id=project_id,
                equipment_tag="AHU-L03-01",
                attribute="capacity_kw",
                detected_at=today,
                status="resolved",
                resolved_at=today,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert items == []


def test_overdue_rfi_appears(project_id):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with get_conn() as conn:
        conn.execute(
            rfis.insert().values(
                rfi_id="rfi_001",
                project_id=project_id,
                title="Clarify diffuser placement",
                raised_date=date.today().isoformat(),
                raised_by="Site Engineer",
                query_text="Need clarification",
                status="Open",
                response_due_date=yesterday,
                closed_date=None,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert len(items) == 1
    assert items[0]["category"] == "RFI"
    assert items[0]["severity"] == "high"
    assert items[0]["entity_id"] == "rfi_001"
    assert items[0]["jump_page"] == "RFIs"


def test_answered_rfi_excluded(project_id):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with get_conn() as conn:
        conn.execute(
            rfis.insert().values(
                rfi_id="rfi_002",
                project_id=project_id,
                title="Clarify diffuser placement",
                raised_date=date.today().isoformat(),
                raised_by="Site Engineer",
                query_text="Need clarification",
                status="Answered",
                response_due_date=yesterday,
                closed_date=None,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert items == []


def test_critical_defect_appears(project_id):
    with get_conn() as conn:
        conn.execute(
            defects.insert().values(
                defect_id="def_001",
                project_id=project_id,
                description="Critical safety issue detected",
                severity="Critical",
                raised_date=date.today().isoformat(),
                status="Open",
                closed_date=None,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert len(items) == 1
    assert items[0]["category"] == "Defect"
    assert items[0]["severity"] == "critical"
    assert items[0]["entity_id"] == "def_001"
    assert items[0]["jump_page"] == "Defects"


def test_high_defect_appears(project_id):
    with get_conn() as conn:
        conn.execute(
            defects.insert().values(
                defect_id="def_002",
                project_id=project_id,
                description="High priority defect",
                severity="High",
                raised_date=date.today().isoformat(),
                status="Open",
                closed_date=None,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert len(items) == 1
    assert items[0]["category"] == "Defect"
    assert items[0]["severity"] == "high"


def test_medium_defect_excluded(project_id):
    with get_conn() as conn:
        conn.execute(
            defects.insert().values(
                defect_id="def_003",
                project_id=project_id,
                description="Medium priority defect",
                severity="Medium",
                raised_date=date.today().isoformat(),
                status="Open",
                closed_date=None,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert items == []


def test_resolved_defect_excluded(project_id):
    today = date.today().isoformat()
    with get_conn() as conn:
        conn.execute(
            defects.insert().values(
                defect_id="def_004",
                project_id=project_id,
                description="Resolved defect",
                severity="Critical",
                raised_date=today,
                status="Closed",
                closed_date=today,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert items == []


def test_past_due_action_appears(project_id):
    """Past-due Medium-priority action surfaces with 'medium' severity.
    High-priority actions now surface as 'high' (regardless of due date)
    so this test uses Medium priority to cover the past-due-only path.
    """
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with get_conn() as conn:
        conn.execute(
            action_items.insert().values(
                action_id="act_001",
                project_id=project_id,
                title="Review HVAC schedule",
                priority="Medium",
                status="Open",
                due_date=yesterday,
                created_at=date.today().isoformat(),
                updated_at=date.today().isoformat(),
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert len(items) == 1
    assert items[0]["category"] == "Action"
    assert items[0]["severity"] == "medium"
    assert items[0]["entity_id"] == "act_001"
    assert items[0]["jump_page"] == "Action Register"


def test_high_priority_action_appears_without_due_date(project_id):
    """High-priority open action surfaces even without a due date."""
    today = date.today().isoformat()
    with get_conn() as conn:
        conn.execute(
            action_items.insert().values(
                action_id="act_high_noduedate",
                project_id=project_id,
                title="Critical HVAC repair",
                priority="High",
                status="Open",
                due_date=None,
                created_at=today,
                updated_at=today,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert len(items) == 1
    assert items[0]["category"] == "Action"
    assert items[0]["severity"] == "high"
    assert items[0]["entity_id"] == "act_high_noduedate"


def test_critical_priority_action_surfaces_as_critical(project_id):
    """Critical-priority open action gets 'critical' severity in the queue."""
    today = date.today().isoformat()
    with get_conn() as conn:
        conn.execute(
            action_items.insert().values(
                action_id="act_critical",
                project_id=project_id,
                title="Emergency shutdown check",
                priority="Critical",
                status="Open",
                due_date=None,
                created_at=today,
                updated_at=today,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert len(items) == 1
    assert items[0]["category"] == "Action"
    assert items[0]["severity"] == "critical"
    assert items[0]["entity_id"] == "act_critical"


def test_done_action_excluded(project_id):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with get_conn() as conn:
        conn.execute(
            action_items.insert().values(
                action_id="act_002",
                project_id=project_id,
                title="Review HVAC schedule",
                priority="High",
                status="Done",
                due_date=yesterday,
                created_at=date.today().isoformat(),
                updated_at=date.today().isoformat(),
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert items == []


def test_cancelled_action_excluded(project_id):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with get_conn() as conn:
        conn.execute(
            action_items.insert().values(
                action_id="act_003",
                project_id=project_id,
                title="Review HVAC schedule",
                priority="High",
                status="Cancelled",
                due_date=yesterday,
                created_at=date.today().isoformat(),
                updated_at=date.today().isoformat(),
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert items == []


def test_severity_sort_order(project_id):
    today = date.today().isoformat()
    yesterday = (date.today() - timedelta(days=1)).isoformat()

    with get_conn() as conn:
        # Add a medium action
        conn.execute(
            action_items.insert().values(
                action_id="act_medium",
                project_id=project_id,
                title="Medium action",
                priority="Medium",
                status="Open",
                due_date=yesterday,
                created_at=today,
                updated_at=today,
            )
        )
        # Add a critical defect
        conn.execute(
            defects.insert().values(
                defect_id="def_critical",
                project_id=project_id,
                description="Critical defect",
                severity="Critical",
                raised_date=today,
                status="Open",
                closed_date=None,
            )
        )
        # Add a high-severity conflict
        conn.execute(
            equipment_conflict_records.insert().values(
                conflict_id="ecr_high",
                project_id=project_id,
                equipment_tag="AHU-L03",
                attribute="capacity_kw",
                detected_at=today,
                status="open",
                resolved_at=None,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert len(items) == 3

    # Verify sort order: critical first, then high, then medium
    assert items[0]["severity"] == "critical"
    assert items[1]["severity"] == "high"
    assert items[2]["severity"] == "medium"


def test_count_matches_list_length(project_id):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    today = date.today().isoformat()

    with get_conn() as conn:
        conn.execute(
            rfis.insert().values(
                rfi_id="rfi_count_test",
                project_id=project_id,
                title="Test RFI",
                raised_date=today,
                raised_by="Test",
                query_text="Test",
                status="Open",
                response_due_date=yesterday,
                closed_date=None,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    count = review_queue_service.count_attention_items(project_id)

    assert count == len(items)
    assert count == 1


def test_jump_page_is_set(project_id):
    today = date.today().isoformat()
    yesterday = (date.today() - timedelta(days=1)).isoformat()

    with get_conn() as conn:
        # Add one of each category
        conn.execute(
            equipment_conflict_records.insert().values(
                conflict_id="ecr_test",
                project_id=project_id,
                equipment_tag="AHU-L03",
                attribute="capacity_kw",
                detected_at=today,
                status="open",
                resolved_at=None,
            )
        )
        conn.execute(
            rfis.insert().values(
                rfi_id="rfi_test",
                project_id=project_id,
                title="Test",
                raised_date=today,
                query_text="Test",
                status="Open",
                response_due_date=yesterday,
                closed_date=None,
            )
        )
        conn.execute(
            defects.insert().values(
                defect_id="def_test",
                project_id=project_id,
                description="Test",
                severity="Critical",
                raised_date=today,
                status="Open",
                closed_date=None,
            )
        )
        conn.execute(
            action_items.insert().values(
                action_id="act_test",
                project_id=project_id,
                title="Test",
                priority="High",
                status="Open",
                due_date=yesterday,
                created_at=today,
                updated_at=today,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    assert len(items) == 4

    pages = [item["jump_page"] for item in items]
    assert "Equipment Document Search" in pages
    assert "RFIs" in pages
    assert "Defects" in pages
    assert "Action Register" in pages

    for item in items:
        assert item["jump_page"], f"Item {item} has no jump_page"
        assert isinstance(item["jump_page"], str)
        assert len(item["jump_page"]) > 0
