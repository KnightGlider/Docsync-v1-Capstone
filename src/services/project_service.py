"""Project service — implements FR-1.

Signatures per API Contract §7:
  create_project(req: ProjectCreate, actor: str = "local_user") -> ProjectRead
  get_project(project_id: str) -> ProjectRead
  list_projects() -> list[ProjectRead]

Every state-changing branch writes an audit event (Playbook rule 7).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.domain.enums import EventType
from src.domain.errors import DuplicateNameError, NotFoundError
from src.domain.ids import new_id
from src.domain.models import ProjectCreate, ProjectRead
from src.domain.validators import validate_base_path, validate_project_name
from src.infrastructure.file_store import ensure_dir, project_dir
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    projects_get,
    projects_get_by_name,
    projects_insert,
    projects_list,
)
from src.services import audit_service

log = get_logger(__name__)


def _now_iso_utc() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _to_read(row: dict[str, Any]) -> ProjectRead:
    return ProjectRead(
        project_id=row["project_id"],
        name=row["name"],
        base_path=row["base_path"],
        client=row.get("client"),
        head_contractor=row.get("head_contractor"),
        package_code=row.get("package_code"),
        created_at=_parse_iso(row["created_at"]),
        updated_at=_parse_iso(row["updated_at"]),
    )


def _parse_iso(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def create_project(req: ProjectCreate, actor: str = "local_user") -> ProjectRead:
    """FR-1.1, FR-1.4, FR-1.5. Writes an audit event `project_create`."""
    correlation_id = new_correlation_id()
    name = validate_project_name(req.name)
    validate_base_path(req.base_path)
    now = _now_iso_utc()
    project_id = new_id("proj")
    row = {
        "project_id": project_id,
        "name": name,
        "base_path": req.base_path,
        "client": req.client,
        "head_contractor": req.head_contractor,
        "package_code": req.package_code,
        "created_at": now,
        "updated_at": now,
    }
    try:
        with get_conn() as conn:
            if projects_get_by_name(conn, name) is not None:
                raise DuplicateNameError(
                    f'A project named "{name}" already exists.',
                    {"field": "name"},
                )
            projects_insert(conn, row)
            audit_service.record(
                event_type=EventType.PROJECT_CREATE.value,
                project_id=project_id,
                actor=actor,
                payload={"name": name, "base_path": req.base_path},
                correlation_id=correlation_id,
                conn=conn,
            )
            ensure_dir(project_dir(project_id))
    except DuplicateNameError:
        raise
    except Exception:
        log.exception(
            "create_project failed",
            extra={"correlation_id": correlation_id, "project_name": name},
        )
        raise
    log.info(
        "project_create",
        extra={"correlation_id": correlation_id, "project_id": project_id},
    )
    return _to_read(row)


def get_project(project_id: str) -> ProjectRead:
    with get_conn() as conn:
        row = projects_get(conn, project_id)
    if row is None:
        raise NotFoundError(
            f"Project {project_id!r} not found.", {"field": "project_id"}
        )
    return _to_read(row)


def list_projects() -> list[ProjectRead]:
    """FR-1.2 — all projects, ordered by name ascending."""
    with get_conn() as conn:
        rows = projects_list(conn)
    return [_to_read(r) for r in rows]
