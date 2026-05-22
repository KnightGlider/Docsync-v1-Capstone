"""Tests for patch_many bulk update helpers — P2."""
from __future__ import annotations

from datetime import date

import pytest

from src.domain.models import (
    ActionCreate,
    ActionPatch,
    DefectCreate,
    DefectPatch,
    ProjectCreate,
    RfiCreate,
    RfiPatch,
)
from src.services import action_service, audit_service, defect_service, project_service, rfi_service


@pytest.fixture
def proj(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="PatchManyTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return project.project_id


def test_patch_many_rfis_status(proj):
    r1 = rfi_service.create(proj, RfiCreate(title="RFI 1", raised_by="Bob", raised_date=date.today()), actor="t")
    r2 = rfi_service.create(proj, RfiCreate(title="RFI 2", raised_by="Bob", raised_date=date.today()), actor="t")
    count = rfi_service.patch_many(proj, [r1, r2], RfiPatch(status="In Progress"), actor="t")
    assert count == 2
    rows = rfi_service.list(proj)
    assert all(r["status"] == "In Progress" for r in rows)


def test_patch_many_rfis_empty_list_is_noop(proj):
    count = rfi_service.patch_many(proj, [], RfiPatch(status="In Progress"), actor="t")
    assert count == 0


def test_patch_many_defects_status(proj):
    d1 = defect_service.create(proj, DefectCreate(description="D1", severity="High", raised_date=date.today()), actor="t")
    d2 = defect_service.create(proj, DefectCreate(description="D2", severity="Low", raised_date=date.today()), actor="t")
    count = defect_service.patch_many(proj, [d1, d2], DefectPatch(status="In Progress"), actor="t")
    assert count == 2
    rows = defect_service.list(proj)
    assert all(r["status"] == "In Progress" for r in rows)


def test_patch_many_actions_status(proj):
    a1 = action_service.create(proj, ActionCreate(title="A1", priority="High"), actor="t")
    a2 = action_service.create(proj, ActionCreate(title="A2", priority="Low"), actor="t")
    count = action_service.patch_many(proj, [a1, a2], ActionPatch(status="Done"), actor="t")
    assert count == 2
    rows = action_service.list(proj)
    assert all(r["status"] == "Done" for r in rows)


def test_patch_many_emits_one_audit_event(proj):
    a1 = action_service.create(proj, ActionCreate(title="A1", priority="High"), actor="t")
    a2 = action_service.create(proj, ActionCreate(title="A2", priority="High"), actor="t")
    action_service.patch_many(proj, [a1, a2], ActionPatch(status="Done"), actor="t")
    events = audit_service.list_events(proj, event_types=["action_patch_many"])
    assert len(events) == 1
    assert events[0].payload["count"] == 2
