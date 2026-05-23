"""Tests for equipment_notes_service: add, list, delete, audit, project isolation."""
from __future__ import annotations
import pytest
from src.domain.models import ProjectCreate
from src.services import equipment_notes_service, project_service, audit_service


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    req = ProjectCreate(name="NotesSvcTest", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


@pytest.fixture
def other_project_id(tmp_env, project_base_path) -> str:
    req = ProjectCreate(name="NotesSvcOther", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


def test_add_note_returns_note_id(project_id):
    nid = equipment_notes_service.add_note(project_id, "AHU-01", "Test note", actor="tester")
    assert nid.startswith("note_")


def test_list_notes_returns_added_note(project_id):
    equipment_notes_service.add_note(project_id, "AHU-01", "First note", actor="tester")
    equipment_notes_service.add_note(project_id, "AHU-01", "Second note", actor="tester")
    notes = equipment_notes_service.list_notes(project_id, "AHU-01")
    assert len(notes) == 2
    assert notes[0]["note_text"] == "First note"
    assert notes[1]["note_text"] == "Second note"


def test_list_notes_empty_for_unknown_tag(project_id):
    notes = equipment_notes_service.list_notes(project_id, "FCU-99")
    assert notes == []


def test_delete_note_removes_it(project_id):
    nid = equipment_notes_service.add_note(project_id, "AHU-01", "To delete", actor="tester")
    equipment_notes_service.delete_note(project_id, nid, actor="tester")
    notes = equipment_notes_service.list_notes(project_id, "AHU-01")
    assert all(n["note_id"] != nid for n in notes)


def test_add_note_emits_audit_event(project_id):
    equipment_notes_service.add_note(project_id, "AHU-01", "Auditable note", actor="tester")
    events = audit_service.list_events(project_id, limit=10)
    assert any(e.event_type == "equipment_note_add" for e in events)


def test_delete_note_emits_audit_event(project_id):
    nid = equipment_notes_service.add_note(project_id, "AHU-01", "Delete me", actor="tester")
    equipment_notes_service.delete_note(project_id, nid, actor="tester")
    events = audit_service.list_events(project_id, limit=10)
    assert any(e.event_type == "equipment_note_delete" for e in events)


def test_notes_are_isolated_by_project(project_id, other_project_id):
    equipment_notes_service.add_note(project_id, "AHU-01", "Project A note", actor="tester")
    notes_b = equipment_notes_service.list_notes(other_project_id, "AHU-01")
    assert notes_b == []
