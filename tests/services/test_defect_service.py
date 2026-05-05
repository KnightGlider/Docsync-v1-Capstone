"""Service tests for defect_service (FR-14)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from src.domain.errors import InvalidPathError, NotFoundError, ValidationError
from src.domain.models import DefectCreate, DefectPatch, ProjectCreate
from src.services import audit_service, defect_service, project_service


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="DefectTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return project.project_id


def _defect(
    description: str = "Condensate drain not insulated",
    severity: str = "High",
    photo_path: str | None = None,
) -> DefectCreate:
    return DefectCreate(
        location="Level 3 plantroom",
        equipment_tag="FCU-L03-12",
        description=description,
        severity=severity,
        raised_date=date(2026, 4, 2),
        target_close_date=date(2026, 4, 16),
        photo_path=photo_path,
    )


def test_create_persists_open_defect_and_audit(project_id):
    defect_id = defect_service.create(project_id, _defect(), actor="alice")

    rows = defect_service.list(project_id)
    assert len(rows) == 1
    assert rows[0]["defect_id"] == defect_id
    assert rows[0]["status"] == "Open"
    assert rows[0]["severity"] == "High"

    events = audit_service.list_events(project_id=project_id, limit=10)
    created = [e for e in events if e.event_type == "defect_create"]
    assert created
    assert created[0].actor == "alice"
    assert created[0].payload["defect_id"] == defect_id


def test_create_copies_photo_under_project_folder(tmp_env, project_id):
    source = Path(tmp_env["root"]) / "evidence.jpg"
    source.write_bytes(b"fake jpg bytes")

    defect_id = defect_service.create(project_id, _defect(photo_path=str(source)))
    row = defect_service.list(project_id)[0]

    stored = Path(row["photo_path"])
    assert stored.exists()
    assert stored.name == f"{defect_id}_evidence.jpg"
    assert "defect_photos" in stored.as_posix()
    assert stored.read_bytes() == b"fake jpg bytes"


def test_create_rejects_missing_photo(project_id):
    with pytest.raises(InvalidPathError):
        defect_service.create(project_id, _defect(photo_path="missing.jpg"))


def test_create_rejects_blank_description(project_id):
    with pytest.raises(ValidationError):
        defect_service.create(project_id, _defect(description="  "))


def test_create_unknown_project_raises(tmp_env):
    with pytest.raises(NotFoundError):
        defect_service.create("proj_missing", _defect())


def test_patch_status_and_audit(project_id):
    defect_id = defect_service.create(project_id, _defect())

    defect_service.patch(
        project_id,
        defect_id,
        DefectPatch(status="In Progress"),
        actor="bob",
    )

    row = defect_service.list(project_id)[0]
    assert row["status"] == "In Progress"

    events = audit_service.list_events(project_id=project_id, limit=10)
    patched = [e for e in events if e.event_type == "defect_patch"]
    assert patched
    assert patched[0].actor == "bob"
    assert patched[0].payload["changes"] == ["status"]


def test_patch_close_requires_closed_date(project_id):
    defect_id = defect_service.create(project_id, _defect())

    with pytest.raises(ValidationError):
        defect_service.patch(project_id, defect_id, DefectPatch(status="Closed"))


def test_patch_closes_defect_and_open_filter_excludes_it(project_id):
    defect_id = defect_service.create(project_id, _defect())

    defect_service.patch(
        project_id,
        defect_id,
        DefectPatch(
            status="Closed",
            closed_date=date(2026, 4, 10),
            resolution_notes="Lagging installed and photo evidence accepted.",
        ),
        actor="closer",
    )

    assert defect_service.list(project_id, status_filter="Open") == []
    row = defect_service.list(project_id, status_filter="Closed")[0]
    assert row["defect_id"] == defect_id
    assert row["closed_date"] == "2026-04-10"
    assert row["resolution_notes"].startswith("Lagging installed")


def test_patch_unknown_defect_raises(project_id):
    with pytest.raises(NotFoundError):
        defect_service.patch(
            project_id,
            "defect_missing",
            DefectPatch(status="In Progress"),
        )


def test_patch_without_fields_rejected(project_id):
    defect_id = defect_service.create(project_id, _defect())
    with pytest.raises(ValidationError):
        defect_service.patch(project_id, defect_id, DefectPatch())


def test_invalid_status_filter_rejected(project_id):
    with pytest.raises(ValidationError):
        defect_service.list(project_id, status_filter="Done")
