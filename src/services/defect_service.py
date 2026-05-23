"""Defect / punch-list service — FR-14 (P1 HVAC track).

Surface (API §7):
    create(project_id, req: DefectCreate, actor) -> str
    patch(project_id, defect_id, patch: DefectPatch, actor) -> None
    list(project_id, status_filter=None) -> list[dict]

Photos are copied into `data/projects/{project_id}/defect_photos/` and the
stored row points at that managed copy, preserving the source image as-is.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from src.domain.enums import DefectStatus, EventType
from src.domain.errors import InvalidPathError, NotFoundError, ValidationError
from src.domain.ids import new_id
from src.domain.models import DefectCreate, DefectPatch
from src.infrastructure.file_store import (
    copy_file_atomic,
    project_dir,
)
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    defect_get,
    defect_insert,
    defect_list,
    defect_update,
    projects_get,
)
from src.persistence.schema import defects
from src.services import audit_service

log = get_logger(__name__)


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _require_project(conn, project_id: str) -> None:
    if projects_get(conn, project_id) is None:
        raise NotFoundError(
            f"Project {project_id!r} not found.", {"field": "project_id"}
        )


def _validate_create(req: DefectCreate) -> None:
    if not req.description or not req.description.strip():
        raise ValidationError(
            "description must not be blank.", {"field": "description"}
        )


def _plan_photo_copy(
    project_id: str, defect_id: str, photo_path: str | None
) -> tuple[Path, Path] | None:
    """Validate the source photo and resolve its managed-tree destination.

    Returns (source, dest) so the caller can run the copy AFTER its DB
    transaction commits (B5 — see AUDIT_AND_REMEDIATION.md). Returns None
    when no photo was supplied.
    """
    cleaned = _clean_optional(photo_path)
    if cleaned is None:
        return None
    source = Path(cleaned)
    if not source.is_file():
        raise InvalidPathError(
            f"Photo path {cleaned!r} does not exist.", {"field": "photo_path"}
        )
    dest = project_dir(project_id) / "defect_photos" / f"{defect_id}_{source.name}"
    return source, dest


def _patch_fields(patch: DefectPatch, existing: dict[str, Any]) -> dict[str, Any]:
    """Build the update dict from explicitly-set fields.

    Uses Pydantic ``model_fields_set`` so an explicit ``None`` clears a
    nullable field (e.g. resolution_notes), while omitting a field leaves
    the existing value unchanged. Mirrors the pattern used in action_service.
    """
    fields: dict[str, Any] = {}
    set_fields = patch.model_fields_set
    if "status" in set_fields and patch.status is not None:
        fields["status"] = patch.status
    if "closed_date" in set_fields:
        fields["closed_date"] = patch.closed_date.isoformat() if patch.closed_date else None
    if "resolution_notes" in set_fields:
        fields["resolution_notes"] = _clean_optional(patch.resolution_notes)

    if not fields:
        raise ValidationError(
            "Patch must set at least one field.", {"field": "patch"}
        )

    target_status = fields.get("status", existing["status"])
    is_closing = target_status == DefectStatus.CLOSED.value
    has_closed_date = "closed_date" in fields or existing.get("closed_date")
    if is_closing and not has_closed_date:
        raise ValidationError(
            "Closing a defect requires closed_date.", {"field": "closed_date"}
        )
    if not is_closing and "closed_date" in fields:
        raise ValidationError(
            "closed_date can only be set when status is Closed.",
            {"field": "status"},
        )
    return fields


def _validate_status_filter(status_filter: str | None) -> str | None:
    cleaned = _clean_optional(status_filter)
    if cleaned is None:
        return None
    allowed = {s.value for s in DefectStatus}
    if cleaned not in allowed:
        raise ValidationError(
            f"Unsupported status_filter {cleaned!r}.",
            {"field": "status_filter", "allowed": sorted(allowed)},
        )
    return cleaned


def create(
    project_id: str,
    req: DefectCreate,
    actor: str = "local_user",
) -> str:
    """Create one Open defect and return its id."""
    _validate_create(req)
    correlation_id = new_correlation_id()
    defect_id = new_id("defect")

    # B5 FIX: validate the source photo and compute the managed-tree
    # destination BEFORE opening the transaction. The actual copy happens
    # AFTER the DB+audit commit so a rolled-back insert never leaves an
    # orphan photo on disk.
    copy_plan = _plan_photo_copy(project_id, defect_id, req.photo_path)
    stored_photo = copy_plan[1].as_posix() if copy_plan else None

    with get_conn() as conn:
        _require_project(conn, project_id)
        row = {
            "defect_id": defect_id,
            "project_id": project_id,
            "location": _clean_optional(req.location),
            "equipment_tag": _clean_optional(req.equipment_tag),
            "description": req.description.strip(),
            "severity": req.severity,
            "raised_date": req.raised_date.isoformat(),
            "target_close_date": (
                req.target_close_date.isoformat()
                if req.target_close_date
                else None
            ),
            "status": DefectStatus.OPEN.value,
            "photo_path": stored_photo,
            "closed_date": None,
            "resolution_notes": None,
        }
        defect_insert(conn, row)
        audit_service.record(
            event_type=EventType.DEFECT_CREATE.value,
            project_id=project_id,
            actor=actor,
            payload={
                "defect_id": defect_id,
                "severity": row["severity"],
                "status": row["status"],
                "equipment_tag": row["equipment_tag"],
                "has_photo": stored_photo is not None,
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    # Transaction committed — copy the photo into the managed tree atomically.
    if copy_plan is not None:
        copy_file_atomic(copy_plan[0], copy_plan[1])

    # Auto-sync to timeline when a close date is set (fire-and-forget)
    if req.target_close_date:
        try:
            from src.services import timeline_service as _tl_svc
            _tl_svc.sync_defect_to_timeline(
                project_id,
                defect_id=defect_id,
                description=req.description.strip(),
                severity=req.severity,
                raised_date=req.raised_date.isoformat(),
                target_close_date=req.target_close_date.isoformat(),
                location=req.location,
                equipment_tag=req.equipment_tag,
                actor=actor,
            )
        except Exception:
            log.warning(
                "defect_timeline_sync_failed",
                extra={"defect_id": defect_id, "project_id": project_id},
            )

    log.info(
        "defect_create",
        extra={"correlation_id": correlation_id, "project_id": project_id},
    )
    return defect_id


def patch(
    project_id: str,
    defect_id: str,
    patch: DefectPatch,
    actor: str = "local_user",
) -> None:
    """Patch status / closure metadata for a defect."""
    correlation_id = new_correlation_id()
    with get_conn() as conn:
        _require_project(conn, project_id)
        existing = defect_get(conn, defect_id)
        if existing is None or existing["project_id"] != project_id:
            raise NotFoundError(
                f"Defect {defect_id!r} not found.", {"field": "defect_id"}
            )
        fields = _patch_fields(patch, existing)
        defect_update(conn, defect_id, fields)
        audit_service.record(
            event_type=EventType.DEFECT_PATCH.value,
            project_id=project_id,
            actor=actor,
            payload={
                "defect_id": defect_id,
                "changes": [*fields.keys()],
                "previous_status": existing["status"],
                "new_status": fields.get("status", existing["status"]),
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    log.info(
        "defect_patch",
        extra={"correlation_id": correlation_id, "project_id": project_id},
    )


def patch_many(
    project_id: str,
    defect_ids: list[str],
    patch: DefectPatch,
    actor: str = "local_user",
) -> int:
    """Bulk-patch a list of defects. One audit event. Returns count."""
    if not defect_ids:
        return 0
    correlation_id = new_correlation_id()
    fields: dict = {}
    if patch.status is not None:
        fields["status"] = patch.status
    if patch.closed_date is not None:
        fields["closed_date"] = patch.closed_date.isoformat()
    if patch.resolution_notes is not None:
        fields["resolution_notes"] = patch.resolution_notes
    if not fields:
        return 0
    with get_conn() as conn:
        conn.execute(
            defects.update()
            .where(defects.c.defect_id.in_(defect_ids), defects.c.project_id == project_id)
            .values(**fields)
        )
        audit_service.record(
            event_type="defect_patch_many",
            project_id=project_id,
            actor=actor,
            payload={"count": len(defect_ids), "changes": [*fields.keys()]},
            correlation_id=correlation_id,
            conn=conn,
        )
    return len(defect_ids)


def list(project_id: str, status_filter: str | None = None) -> list[dict]:  # noqa: A001
    """Return defects for a project, optionally filtered by status."""
    status = _validate_status_filter(status_filter)
    with get_conn() as conn:
        _require_project(conn, project_id)
        return defect_list(conn, project_id, status)
