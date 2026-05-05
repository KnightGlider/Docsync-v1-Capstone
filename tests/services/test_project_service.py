"""Service-layer tests for project_service.

Covers SRS FR-1.1, FR-1.4, FR-1.5 and Playbook rule 7 (audit event on writes).
Acceptance tests AT-1 (persist across sessions — via list_projects) and AT-9
(duplicate name → EC-DUPLICATE_NAME) are exercised here end-to-end.
"""

from __future__ import annotations

import pytest

from src.domain.errors import DuplicateNameError, InvalidPathError, NotFoundError
from src.domain.models import ProjectCreate
from src.persistence.db import get_conn
from src.services import audit_service, project_service

# ---------- FR-1.1 happy path ---------------------------------------------


def test_create_project_persists_row_and_returns_dto(tmp_env, project_base_path):
    req = ProjectCreate(
        name="Demo HVAC",
        base_path=str(project_base_path),
        client="Acme Commercial",
        head_contractor="BuildCo",
        package_code="MECH-01",
    )

    read = project_service.create_project(req, actor="test_actor")

    assert read.project_id.startswith("proj_")
    assert read.name == "Demo HVAC"
    assert read.base_path == str(project_base_path)
    assert read.client == "Acme Commercial"

    listed = project_service.list_projects()
    assert any(p.project_id == read.project_id for p in listed)

    fetched = project_service.get_project(read.project_id)
    assert fetched.project_id == read.project_id


# ---------- FR-9.1 audit event on create ----------------------------------


def test_create_project_writes_one_audit_event(tmp_env, project_base_path):
    req = ProjectCreate(name="Demo HVAC", base_path=str(project_base_path))
    read = project_service.create_project(req)

    events = audit_service.list_events(project_id=read.project_id)
    assert len(events) == 1
    evt = events[0]
    assert evt.event_type == "project_create"
    assert evt.actor == "local_user"
    assert evt.payload.get("name") == "Demo HVAC"
    assert evt.correlation_id  # non-empty


# ---------- FR-1.5 / AT-9 duplicate name ----------------------------------


def test_duplicate_project_name_raises_duplicate_name_error(tmp_env, project_base_path):
    req = ProjectCreate(name="Demo HVAC", base_path=str(project_base_path))
    project_service.create_project(req)

    with pytest.raises(DuplicateNameError) as excinfo:
        project_service.create_project(req)

    assert excinfo.value.code == "EC-DUPLICATE_NAME"
    assert "Demo HVAC" in excinfo.value.message

    # FR-11.3 — no second row, no extra audit event
    listed = project_service.list_projects()
    assert sum(1 for p in listed if p.name == "Demo HVAC") == 1
    assert len(audit_service.list_events()) == 1


# ---------- FR-1.4 invalid base_path --------------------------------------


def test_invalid_base_path_raises_invalid_path(tmp_env, tmp_path):
    bad = tmp_path / "does" / "not" / "exist"
    req = ProjectCreate(name="Ghost Project", base_path=str(bad))

    with pytest.raises(InvalidPathError) as excinfo:
        project_service.create_project(req)

    assert excinfo.value.code == "EC-INVALID_PATH"
    # FR-11.3 — no row written, no audit event
    assert project_service.list_projects() == []
    assert audit_service.list_events() == []


def test_base_path_is_a_file_not_a_dir_raises_invalid_path(tmp_env, tmp_path):
    file_path = tmp_path / "a_file.txt"
    file_path.write_text("hello")
    req = ProjectCreate(name="File Project", base_path=str(file_path))

    with pytest.raises(InvalidPathError):
        project_service.create_project(req)


# ---------- get_project not-found -----------------------------------------


def test_get_project_missing_raises_not_found(tmp_env):
    with pytest.raises(NotFoundError):
        project_service.get_project("proj_does_not_exist")


# ---------- AT-1 persistence across "sessions" ----------------------------


def test_projects_persist_across_engine_reset(tmp_env, project_base_path):
    from src.persistence.db import reset_engine

    req = ProjectCreate(name="Persistent Project", base_path=str(project_base_path))
    created = project_service.create_project(req)

    # Simulate app restart: dispose engine; do not wipe the tmp db file.
    reset_engine()

    listed = project_service.list_projects()
    assert any(p.project_id == created.project_id for p in listed)


# ---------- FR-9 audit row shares the transaction -------------------------


def test_duplicate_name_rollback_leaves_zero_audit_events(tmp_env, project_base_path):
    """If the duplicate check fires, no audit row should be committed either."""
    req = ProjectCreate(name="Txn Project", base_path=str(project_base_path))
    project_service.create_project(req)

    with pytest.raises(DuplicateNameError):
        project_service.create_project(req)

    # Only the first successful create wrote an audit event.
    events = audit_service.list_events()
    assert len(events) == 1


def test_create_project_unexpected_failure_preserves_original_exception(
    tmp_env, project_base_path, monkeypatch
):
    def fail_lookup(_conn, _name):
        raise RuntimeError("db lookup failed")

    monkeypatch.setattr(project_service, "projects_get_by_name", fail_lookup)
    req = ProjectCreate(name="Logging Failure", base_path=str(project_base_path))

    with pytest.raises(RuntimeError, match="db lookup failed"):
        project_service.create_project(req)


# ---------- raw DB smoke: FK enforcement on ----------------------------------


def test_foreign_keys_are_on(tmp_env):
    with get_conn() as conn:
        row = conn.exec_driver_sql("PRAGMA foreign_keys").first()
    assert row is not None and row[0] == 1
