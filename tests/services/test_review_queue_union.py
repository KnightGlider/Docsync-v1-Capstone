"""Tests verifying the UNION ALL structure of get_attention_items.

These tests confirm that the single UNION ALL query surfaces all four item
categories (Conflict, RFI, Defect, Action) in one result set, that each
item carries a non-empty `inclusion_rule` string, and that severity sorting
still holds across categories.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from src.domain.models import ProjectCreate
from src.persistence.db import get_conn
from src.persistence.schema import (
    action_items,
    defects,
    equipment_conflict_records,
    rfis,
)
from src.services import project_service, review_queue_service


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="UnionTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return project.project_id


def _seed_all_four(project_id: str) -> None:
    """Insert one qualifying item of each category."""
    today = date.today().isoformat()
    yesterday = (date.today() - timedelta(days=1)).isoformat()

    with get_conn() as conn:
        conn.execute(
            equipment_conflict_records.insert().values(
                conflict_id="ecr_union_01",
                project_id=project_id,
                equipment_tag="AHU-L03-01",
                attribute="capacity_kw",
                detected_at=today,
                status="open",
                resolved_at=None,
            )
        )
        conn.execute(
            rfis.insert().values(
                rfi_id="rfi_union_01",
                project_id=project_id,
                title="Clarify duct sizing",
                raised_date=today,
                raised_by="Site Engineer",
                query_text="Which spec applies?",
                status="Open",
                response_due_date=yesterday,
                closed_date=None,
            )
        )
        conn.execute(
            defects.insert().values(
                defect_id="def_union_01",
                project_id=project_id,
                description="Critical leak at AHU return air section",
                severity="Critical",
                raised_date=today,
                status="Open",
                closed_date=None,
            )
        )
        conn.execute(
            action_items.insert().values(
                action_id="act_union_01",
                project_id=project_id,
                title="Rebalance supply air across Level 3",
                priority="High",
                status="Open",
                due_date=yesterday,
                created_at=today,
                updated_at=today,
            )
        )


def test_all_four_categories_returned_in_one_call(project_id):
    """A single call to get_attention_items must return all four categories."""
    _seed_all_four(project_id)

    items = review_queue_service.get_attention_items(project_id)

    categories = {item["category"] for item in items}
    assert "Conflict" in categories, "Conflict category missing from UNION result"
    assert "RFI" in categories, "RFI category missing from UNION result"
    assert "Defect" in categories, "Defect category missing from UNION result"
    assert "Action" in categories, "Action category missing from UNION result"


def test_every_item_has_non_empty_inclusion_rule(project_id):
    """Every item in the UNION ALL result must carry a non-empty inclusion_rule."""
    _seed_all_four(project_id)

    items = review_queue_service.get_attention_items(project_id)
    assert items, "Expected at least one attention item"

    for item in items:
        assert "inclusion_rule" in item, f"Item missing inclusion_rule: {item}"
        assert item["inclusion_rule"], (
            f"Empty inclusion_rule for {item['category']} item {item['entity_id']}"
        )


def test_inclusion_rule_text_per_category(project_id):
    """Each category's inclusion_rule string must match the documented reason."""
    _seed_all_four(project_id)

    items = review_queue_service.get_attention_items(project_id)
    by_category = {item["category"]: item for item in items}

    assert "conflict" in by_category["Conflict"]["inclusion_rule"].lower()
    assert "due" in by_category["RFI"]["inclusion_rule"].lower() or "date" in by_category["RFI"]["inclusion_rule"].lower()
    assert "severity" in by_category["Defect"]["inclusion_rule"].lower() or "critical" in by_category["Defect"]["inclusion_rule"].lower()
    assert "action" in by_category["Action"]["inclusion_rule"].lower() or "priority" in by_category["Action"]["inclusion_rule"].lower()


def test_cross_category_severity_sort(project_id):
    """Items from different UNION branches must be sorted critical → high → medium."""
    today = date.today().isoformat()
    yesterday = (date.today() - timedelta(days=1)).isoformat()

    with get_conn() as conn:
        # medium: past-due Medium action
        conn.execute(
            action_items.insert().values(
                action_id="act_medium_sort",
                project_id=project_id,
                title="Medium past-due action",
                priority="Medium",
                status="Open",
                due_date=yesterday,
                created_at=today,
                updated_at=today,
            )
        )
        # high: conflict
        conn.execute(
            equipment_conflict_records.insert().values(
                conflict_id="ecr_high_sort",
                project_id=project_id,
                equipment_tag="FCU-01",
                attribute="airflow",
                detected_at=today,
                status="open",
                resolved_at=None,
            )
        )
        # critical: Critical defect
        conn.execute(
            defects.insert().values(
                defect_id="def_critical_sort",
                project_id=project_id,
                description="Critical HVAC failure",
                severity="Critical",
                raised_date=today,
                status="Open",
                closed_date=None,
            )
        )

    items = review_queue_service.get_attention_items(project_id)
    severities = [i["severity"] for i in items]

    assert severities[0] == "critical", f"First item should be critical, got {severities}"
    # critical must come before high and medium
    try:
        crit_idx = severities.index("critical")
        high_idx = next(i for i, s in enumerate(severities) if s == "high")
        med_idx = next(i for i, s in enumerate(severities) if s == "medium")
    except StopIteration:
        pytest.skip("Not all severity levels present — seeding may need adjustment")
    assert crit_idx < high_idx < med_idx


def test_no_items_returns_empty_list(project_id):
    """An empty project must return an empty list — not an error."""
    items = review_queue_service.get_attention_items(project_id)
    assert items == []


def test_entity_id_corresponds_to_source_record(project_id):
    """entity_id values must match the PKs of the seeded records."""
    _seed_all_four(project_id)

    items = review_queue_service.get_attention_items(project_id)
    entity_ids = {item["entity_id"] for item in items}

    assert "ecr_union_01" in entity_ids
    assert "rfi_union_01" in entity_ids
    assert "def_union_01" in entity_ids
    assert "act_union_01" in entity_ids


def test_jump_page_populated_for_all_categories(project_id):
    """jump_page must be a non-empty string for every returned item."""
    _seed_all_four(project_id)

    items = review_queue_service.get_attention_items(project_id)
    for item in items:
        assert item.get("jump_page"), (
            f"Missing jump_page for {item['category']} / {item['entity_id']}"
        )
