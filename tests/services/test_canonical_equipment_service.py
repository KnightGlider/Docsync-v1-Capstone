"""Tests for canonical_equipment_service — Equipment Truth Hub.

Coverage targets:
  * scan_conflicts — detects and persists new conflicts; idempotent on re-scan
  * scan_conflicts — emits EQUIPMENT_CONFLICT_SCAN audit event
  * get_open_conflicts — read-only, returns open rows only
  * set_canonical_value — creates new row, resolves open conflict atomically
  * set_canonical_value — upserts (updates) when row already exists
  * set_canonical_value — emits EQUIPMENT_CANONICAL_SET audit event
  * get_canonical_values — returns all rows joined with doc info
  * get_canonical_value — returns single row or None
  * dismiss_conflict — marks dismissed, emits audit event
  * dismiss_conflict — raises NotFoundError for unknown conflict_id
"""

from __future__ import annotations

import pytest

from src.domain.models import DocumentSeriesCreate, ProjectCreate
from src.services import (
    audit_service,
    canonical_equipment_service,
    project_service,
    register_service,
)

# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------

_SCHEDULE_BYTES = b"AHU-L03-01 supply air 1200 L/s"
_DRAWING_BYTES = b"AHU-L03-01 supply air 1450 L/s"


def _upload_and_seed(project_id: str, filename: str, content: bytes, tag: str, value: str) -> str:
    """Upload a doc, save a manual equipment fact, return document_id."""
    doc = register_service.upload_documents(project_id, [(filename, content)])[0]
    register_service.save_equipment_facts_for_document(
        project_id,
        doc.document_id,
        [
            {
                "equipment_tag": tag,
                "equipment_type": "AHU",
                "attribute": "airflow",
                "value": value,
                "unit": "L/S",
                "evidence": f"seeded for {filename}",
            }
        ],
    )
    return doc.document_id


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    proj = project_service.create_project(
        ProjectCreate(name="CanonicalTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return proj.project_id


@pytest.fixture
def conflicting_project(project_id: str) -> str:
    """Project with two documents giving different airflows for AHU-L03-01."""
    _upload_and_seed(
        project_id,
        "L3-HVAC-AHU-Schedule-RevA.txt",
        _SCHEDULE_BYTES,
        "AHU-L03-01",
        "1200",
    )
    _upload_and_seed(
        project_id,
        "L3-HVAC-GA-Drawing-RevB.txt",
        _DRAWING_BYTES,
        "AHU-L03-01",
        "1450",
    )
    return project_id


# ---------------------------------------------------------------------------
# scan_conflicts
# ---------------------------------------------------------------------------


def test_scan_conflicts_detects_and_persists(conflicting_project):
    pid = conflicting_project
    open_records = canonical_equipment_service.scan_conflicts(pid, actor="test_actor")

    assert len(open_records) >= 1
    conflict = next(
        (r for r in open_records if r.equipment_tag == "AHU-L03-01" and r.attribute == "airflow"),
        None,
    )
    assert conflict is not None
    assert conflict.status == "open"
    assert conflict.project_id == pid


def test_scan_conflicts_is_idempotent(conflicting_project):
    """Second scan must not create duplicate rows."""
    pid = conflicting_project
    first = canonical_equipment_service.scan_conflicts(pid, actor="test_actor")
    second = canonical_equipment_service.scan_conflicts(pid, actor="test_actor")

    # Same count — no duplicates written
    assert len(first) == len(second)

    # IDs are the same
    first_ids = {r.conflict_id for r in first}
    second_ids = {r.conflict_id for r in second}
    assert first_ids == second_ids


def test_scan_conflicts_emits_audit_event(conflicting_project):
    pid = conflicting_project
    canonical_equipment_service.scan_conflicts(pid, actor="test_actor")

    events = audit_service.list_events(project_id=pid)
    scan_events = [e for e in events if e.event_type == "equipment_conflict_scan"]
    assert len(scan_events) >= 1
    assert scan_events[0].payload["conflicts_found"] >= 1


def test_scan_conflicts_no_conflict_for_matching_docs(project_id):
    """When both documents agree on value, no conflict record is created."""
    _upload_and_seed(project_id, "DocA.txt", b"AHU-01 1200 L/s", "AHU-01", "1200")
    _upload_and_seed(project_id, "DocB.txt", b"AHU-01 1200 L/s", "AHU-01", "1200")

    open_records = canonical_equipment_service.scan_conflicts(project_id, actor="test_actor")
    ahu_conflicts = [
        r for r in open_records if r.equipment_tag == "AHU-01" and r.attribute == "airflow"
    ]
    assert ahu_conflicts == []


# ---------------------------------------------------------------------------
# get_open_conflicts
# ---------------------------------------------------------------------------


def test_get_open_conflicts_returns_only_open(conflicting_project):
    pid = conflicting_project
    canonical_equipment_service.scan_conflicts(pid, actor="test_actor")
    open_records = canonical_equipment_service.get_open_conflicts(pid)

    assert all(r.status == "open" for r in open_records)
    assert any(r.equipment_tag == "AHU-L03-01" for r in open_records)


def test_get_open_conflicts_empty_when_no_scan(project_id):
    """No scan run yet — get_open_conflicts returns empty list."""
    assert canonical_equipment_service.get_open_conflicts(project_id) == []


# ---------------------------------------------------------------------------
# set_canonical_value — create path
# ---------------------------------------------------------------------------


def test_set_canonical_creates_row(project_id):
    result = canonical_equipment_service.set_canonical_value(
        project_id,
        equipment_tag="AHU-L03-01",
        attribute="airflow",
        value="1450",
        unit="L/S",
        actor="test_actor",
    )

    assert result.equipment_tag == "AHU-L03-01"
    assert result.attribute == "airflow"
    assert result.value == "1450"
    assert result.unit == "L/S"
    assert result.set_by == "test_actor"


def test_set_canonical_normalises_tag_case(project_id):
    result = canonical_equipment_service.set_canonical_value(
        project_id,
        equipment_tag="ahu-l03-01",
        attribute="airflow",
        value="1450",
        actor="test_actor",
    )
    assert result.equipment_tag == "AHU-L03-01"


def test_set_canonical_resolves_open_conflict_atomically(conflicting_project):
    """set_canonical_value resolves an open conflict in the same DB transaction."""
    pid = conflicting_project
    # Scan to create the conflict record
    canonical_equipment_service.scan_conflicts(pid, actor="test_actor")
    open_before = canonical_equipment_service.get_open_conflicts(pid)
    assert any(r.equipment_tag == "AHU-L03-01" for r in open_before)

    # Set canonical — should resolve the conflict
    result = canonical_equipment_service.set_canonical_value(
        pid,
        equipment_tag="AHU-L03-01",
        attribute="airflow",
        value="1450",
        unit="L/S",
        source_note="Drawing RevB is latest",
        actor="test_actor",
    )

    assert result.conflict_id is not None

    open_after = canonical_equipment_service.get_open_conflicts(pid)
    ahu_still_open = [
        r for r in open_after if r.equipment_tag == "AHU-L03-01" and r.attribute == "airflow"
    ]
    assert ahu_still_open == [], "Conflict should be resolved, not still open"


def test_set_canonical_emits_audit_event(project_id):
    canonical_equipment_service.set_canonical_value(
        project_id,
        equipment_tag="FCU-01",
        attribute="airflow",
        value="220",
        unit="L/S",
        actor="test_actor",
    )

    events = audit_service.list_events(project_id=project_id)
    canon_events = [e for e in events if e.event_type == "equipment_canonical_set"]
    assert len(canon_events) == 1
    payload = canon_events[0].payload
    assert payload["equipment_tag"] == "FCU-01"
    assert payload["attribute"] == "airflow"
    assert payload["value"] == "220"


# ---------------------------------------------------------------------------
# set_canonical_value — upsert path
# ---------------------------------------------------------------------------


def test_set_canonical_upserts_on_second_call(project_id):
    canonical_equipment_service.set_canonical_value(
        project_id,
        equipment_tag="AHU-01",
        attribute="airflow",
        value="1200",
        actor="test_actor",
    )
    updated = canonical_equipment_service.set_canonical_value(
        project_id,
        equipment_tag="AHU-01",
        attribute="airflow",
        value="1450",
        unit="L/S",
        source_note="Corrected after site visit",
        actor="test_actor",
    )

    assert updated.value == "1450"
    assert updated.source_note == "Corrected after site visit"

    # Only one row in the DB
    all_canonical = canonical_equipment_service.get_canonical_values(project_id)
    ahu_rows = [r for r in all_canonical if r.equipment_tag == "AHU-01"]
    assert len(ahu_rows) == 1


# ---------------------------------------------------------------------------
# get_canonical_values
# ---------------------------------------------------------------------------


def test_get_canonical_values_returns_all(project_id):
    canonical_equipment_service.set_canonical_value(
        project_id, equipment_tag="AHU-01", attribute="airflow", value="1200", actor="test_actor"
    )
    canonical_equipment_service.set_canonical_value(
        project_id, equipment_tag="FCU-01", attribute="airflow", value="220", actor="test_actor"
    )

    all_vals = canonical_equipment_service.get_canonical_values(project_id)
    tags = {r.equipment_tag for r in all_vals}
    assert "AHU-01" in tags
    assert "FCU-01" in tags


def test_get_canonical_values_project_isolation(tmp_env, project_base_path):
    proj_a = project_service.create_project(
        ProjectCreate(name="CanonA", base_path=str(project_base_path)), actor="test_actor"
    )
    proj_b = project_service.create_project(
        ProjectCreate(name="CanonB", base_path=str(project_base_path)), actor="test_actor"
    )
    canonical_equipment_service.set_canonical_value(
        proj_a.project_id,
        equipment_tag="AHU-01",
        attribute="airflow",
        value="1200",
        actor="test_actor",
    )
    # Project B should have no canonical values
    assert canonical_equipment_service.get_canonical_values(proj_b.project_id) == []


# ---------------------------------------------------------------------------
# get_canonical_value (single)
# ---------------------------------------------------------------------------


def test_get_canonical_value_returns_row(project_id):
    canonical_equipment_service.set_canonical_value(
        project_id, equipment_tag="AHU-01", attribute="airflow", value="1200", actor="test_actor"
    )
    result = canonical_equipment_service.get_canonical_value(project_id, "AHU-01", "airflow")
    assert result is not None
    assert result.value == "1200"


def test_get_canonical_value_returns_none_when_missing(project_id):
    result = canonical_equipment_service.get_canonical_value(project_id, "FCU-99", "airflow")
    assert result is None


# ---------------------------------------------------------------------------
# dismiss_conflict
# ---------------------------------------------------------------------------


def test_dismiss_conflict_marks_dismissed(conflicting_project):
    pid = conflicting_project
    canonical_equipment_service.scan_conflicts(pid, actor="test_actor")
    open_records = canonical_equipment_service.get_open_conflicts(pid)
    target = next(r for r in open_records if r.equipment_tag == "AHU-L03-01")

    canonical_equipment_service.dismiss_conflict(
        target.conflict_id, note="Both values are acceptable", actor="test_actor"
    )

    open_after = canonical_equipment_service.get_open_conflicts(pid)
    still_open = [r for r in open_after if r.conflict_id == target.conflict_id]
    assert still_open == []


def test_dismiss_conflict_emits_audit_event(conflicting_project):
    pid = conflicting_project
    canonical_equipment_service.scan_conflicts(pid, actor="test_actor")
    open_records = canonical_equipment_service.get_open_conflicts(pid)
    target = open_records[0]

    canonical_equipment_service.dismiss_conflict(
        target.conflict_id, note="Accepted discrepancy", actor="test_actor"
    )

    events = audit_service.list_events(project_id=pid)
    dismiss_events = [
        e
        for e in events
        if e.event_type == "equipment_conflict_scan"
        and e.payload.get("action") == "dismiss"
    ]
    assert len(dismiss_events) == 1
    assert dismiss_events[0].payload["conflict_id"] == target.conflict_id


def test_dismiss_conflict_raises_not_found_for_unknown(project_id):
    from src.domain.errors import NotFoundError

    with pytest.raises(NotFoundError):
        canonical_equipment_service.dismiss_conflict(
            "ecr_nonexistent", note="nope", actor="test_actor"
        )
