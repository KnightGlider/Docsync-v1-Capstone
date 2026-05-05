"""Service tests for rfi_service (FR-13)."""

from __future__ import annotations

from datetime import date

import pytest

from src.domain.errors import NotFoundError, ValidationError
from src.domain.models import ProjectCreate, RfiCreate, RfiPatch
from src.services import audit_service, project_service, rfi_service


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="RfiTest", base_path=str(project_base_path)),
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


def test_create_persists_open_rfi_and_audit(project_id):
    rfi_id = rfi_service.create(project_id, _rfi(due=date(2026, 4, 8)), "alice")

    rows = rfi_service.list(project_id)
    assert len(rows) == 1
    assert rows[0]["rfi_id"] == rfi_id
    assert rows[0]["status"] == "Open"
    assert rows[0]["title"] == "Clarify diffuser setout"

    events = audit_service.list_events(project_id=project_id, limit=10)
    created = [e for e in events if e.event_type == "rfi_create"]
    assert created
    assert created[0].actor == "alice"
    assert created[0].payload["rfi_id"] == rfi_id


def test_create_rejects_blank_title(project_id):
    with pytest.raises(ValidationError):
        rfi_service.create(project_id, _rfi(title="   "))


def test_create_unknown_project_raises(tmp_env):
    with pytest.raises(NotFoundError):
        rfi_service.create("proj_missing", _rfi())


def test_patch_updates_status_and_emits_audit(project_id):
    rfi_id = rfi_service.create(project_id, _rfi())

    rfi_service.patch(
        project_id,
        rfi_id,
        RfiPatch(status="In Progress"),
        actor="bob",
    )

    row = rfi_service.list(project_id)[0]
    assert row["status"] == "In Progress"

    events = audit_service.list_events(project_id=project_id, limit=10)
    patched = [e for e in events if e.event_type == "rfi_patch"]
    assert patched
    assert patched[0].actor == "bob"
    assert patched[0].payload["changes"] == ["status"]


def test_patch_close_requires_closure_fields(project_id):
    rfi_id = rfi_service.create(project_id, _rfi())

    with pytest.raises(ValidationError):
        rfi_service.patch(project_id, rfi_id, RfiPatch(status="Closed"))


def test_patch_closes_rfi(project_id):
    rfi_id = rfi_service.create(project_id, _rfi(due=date(2026, 4, 1)))

    rfi_service.patch(
        project_id,
        rfi_id,
        RfiPatch(
            status="Closed",
            closed_date=date(2026, 4, 9),
            closed_by="Site engineer",
        ),
        actor="closer",
    )

    row = rfi_service.list(project_id)[0]
    assert row["status"] == "Closed"
    assert row["closed_date"] == "2026-04-09"
    assert row["closed_by"] == "Site engineer"
    assert row["is_overdue"] is False


def test_patch_unknown_rfi_raises(project_id):
    with pytest.raises(NotFoundError):
        rfi_service.patch(
            project_id,
            "rfi_missing",
            RfiPatch(status="In Progress"),
        )


def test_patch_without_fields_rejected(project_id):
    rfi_id = rfi_service.create(project_id, _rfi())
    with pytest.raises(ValidationError):
        rfi_service.patch(project_id, rfi_id, RfiPatch())


def test_only_overdue_includes_open_and_in_progress(monkeypatch, project_id):
    monkeypatch.setattr(rfi_service, "_today", lambda: date(2026, 4, 10))
    open_id = rfi_service.create(project_id, _rfi("Open old", date(2026, 4, 8)))
    progress_id = rfi_service.create(
        project_id, _rfi("Progress old", date(2026, 4, 8))
    )
    answered_id = rfi_service.create(
        project_id, _rfi("Answered old", date(2026, 4, 8))
    )
    future_id = rfi_service.create(
        project_id, _rfi("Open future", date(2026, 4, 20))
    )

    rfi_service.patch(project_id, progress_id, RfiPatch(status="In Progress"))
    rfi_service.patch(project_id, answered_id, RfiPatch(status="Answered"))

    overdue_ids = {row["rfi_id"] for row in rfi_service.list(project_id, True)}
    assert overdue_ids == {open_id, progress_id}
    assert future_id not in overdue_ids
