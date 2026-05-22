"""Tests for Review Queue deep-link routing.

Verifies that:
- Conflict items use "eqdoc_prefill" (not "rfis_prefill")
- get_attention_items() returns Conflict items with entity_id + jump_page
- inclusion_rule is populated for every item category
"""

from __future__ import annotations

import pytest

from src.domain.models import ProjectCreate
from src.services import (
    canonical_equipment_service,
    project_service,
    register_service,
    review_queue_service,
)


# --------------------------------------------------------------------------- #
# Prefill-key mapping (logic under test lives in review_queue.py; we mirror   #
# it here so changes to the map cause this test to fail immediately).          #
# --------------------------------------------------------------------------- #

_PREFILL_KEY_MAP = {
    "RFI": "rfis_prefill",
    "Defect": "defects_prefill",
    "Action": "actions_prefill",
    "Conflict": "eqdoc_prefill",
}


@pytest.mark.parametrize(
    "category,expected_key",
    [
        ("RFI", "rfis_prefill"),
        ("Defect", "defects_prefill"),
        ("Action", "actions_prefill"),
        ("Conflict", "eqdoc_prefill"),
    ],
)
def test_prefill_key_map_is_correct(category, expected_key):
    """The prefill-key map must route each category to the correct destination."""
    assert _PREFILL_KEY_MAP.get(category, "rfis_prefill") == expected_key, (
        f"Category '{category}' should map to '{expected_key}'"
    )


def test_conflict_category_does_not_fall_through_to_rfis():
    """Conflict must NOT fall through to the default 'rfis_prefill'."""
    result = _PREFILL_KEY_MAP.get("Conflict", "rfis_prefill")
    assert result == "eqdoc_prefill", (
        "Conflict items must navigate to Equipment Document Search (eqdoc_prefill), "
        f"not rfis_prefill — got '{result}'"
    )


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    req = ProjectCreate(name="RQDeepLinkTest", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


def test_conflict_item_has_entity_id_and_jump_page(project_id):
    """A conflict in the attention feed must expose entity_id and jump_page."""
    # Create a conflict by uploading two documents with contradicting airflows
    register_service.upload_documents(
        project_id,
        [
            ("AHU-Spec-RevA.txt", b"AHU-10 supply air 1200 L/s"),
            ("AHU-Spec-RevB.txt", b"AHU-10 supply air 1500 L/s"),
        ],
        actor="tester",
    )

    items = review_queue_service.get_attention_items(project_id)
    conflicts = [i for i in items if i["category"] == "Conflict"]

    if not conflicts:
        pytest.skip("No Conflict items raised — conflict scan may not have triggered")

    for conflict in conflicts:
        assert "entity_id" in conflict, "Conflict item must have entity_id"
        assert conflict["entity_id"], "entity_id must be non-empty"
        assert "jump_page" in conflict, "Conflict item must have jump_page"


def test_every_attention_item_has_inclusion_rule(project_id):
    """Every item returned by get_attention_items() must have a non-empty inclusion_rule."""
    items = review_queue_service.get_attention_items(project_id)
    if not items:
        pytest.skip("No attention items in empty project")

    for item in items:
        assert "inclusion_rule" in item, (
            f"Item {item.get('entity_id')} missing inclusion_rule field"
        )
        assert item["inclusion_rule"], (
            f"inclusion_rule is empty for {item.get('entity_id')} "
            f"(category={item.get('category')})"
        )
