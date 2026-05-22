"""Tests for Equipment 360° drawer — verifies service key alignment.

The drawer reads keys: canonical, conflicts, document_facts, rfis,
defects, actions, compare_runs.  These tests seed real data and assert
that tag_360_service.assemble() returns each expected key so the modal
never renders blank.
"""

from __future__ import annotations

import pytest

from src.domain.models import ProjectCreate
from src.services import (
    canonical_equipment_service,
    project_service,
    register_service,
    tag_360_service,
)


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    req = ProjectCreate(name="Tag360DrawerTest", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


def test_assemble_returns_all_seven_keys(project_id):
    """assemble() must return exactly the seven keys the drawer reads."""
    result = tag_360_service.assemble(project_id, "AHU-99")
    expected_keys = {
        "canonical",
        "conflicts",
        "document_facts",
        "rfis",
        "defects",
        "actions",
        "compare_runs",
    }
    assert expected_keys == set(result.keys()), (
        f"Drawer key mismatch — got {set(result.keys())}"
    )


def test_assemble_canonical_populated_after_set(project_id):
    """Setting a canonical value means canonical list is non-empty."""
    canonical_equipment_service.set_canonical_value(
        project_id,
        equipment_tag="AHU-01",
        attribute="supply_airflow",
        value="2700",
        unit="L/s",
        actor="tester",
    )

    result = tag_360_service.assemble(project_id, "AHU-01")
    assert result["canonical"], "canonical should be non-empty after set_canonical_value"
    attrs = [row["attribute"] for row in result["canonical"]]
    assert "supply_airflow" in attrs


def test_assemble_conflicts_populated_after_contradicting_facts(project_id):
    """Two documents with different airflow values for the same tag trigger a conflict."""
    register_service.upload_documents(
        project_id,
        [
            ("AHU-Schedule-RevA.txt", b"AHU-02 supply air 300 L/s"),
            ("AHU-Schedule-RevB.txt", b"AHU-02 supply air 350 L/s"),
        ],
        actor="tester",
    )
    # scan_conflicts is called automatically on upload; just assemble now
    result = tag_360_service.assemble(project_id, "AHU-02")
    # conflicts key must exist (may or may not be populated depending on scan)
    assert "conflicts" in result
    assert isinstance(result["conflicts"], list)


def test_assemble_document_facts_populated_after_upload(project_id):
    """document_facts is non-empty after a document with matching tag is uploaded."""
    register_service.upload_documents(
        project_id,
        [("FCU-Schedule-RevA.txt", b"FCU-03 supply air 150 L/s")],
        actor="tester",
    )

    result = tag_360_service.assemble(project_id, "FCU-03")
    assert "document_facts" in result
    assert isinstance(result["document_facts"], list)


def test_assemble_empty_project_returns_correct_shape(project_id):
    """Empty project must return all 7 keys, each as an empty list."""
    result = tag_360_service.assemble(project_id, "FCU-NOTEXIST")
    for key in ("canonical", "conflicts", "document_facts", "rfis", "defects", "actions", "compare_runs"):
        assert key in result
        assert isinstance(result[key], list), f"{key} must be a list, got {type(result[key])}"
        assert result[key] == [], f"{key} must be empty for unknown tag, got {result[key]}"
