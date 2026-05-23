"""RFI service — FR-13 (P1 HVAC track).

Surface (API §7):
    create(project_id, req: RfiCreate, actor) -> str
    patch(project_id, rfi_id, patch: RfiPatch, actor) -> None
    list(project_id, only_overdue=False) -> list[dict]

Response attachments are intentionally not persisted here: FR-13.3 mentions a
response PDF, but API §6 and the `rfis` table do not define an attachment
field. The UI can still close RFIs; binding a response document is flagged in
the build log for supervisor confirmation rather than inventing schema drift.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from src.domain.enums import EventType, RfiStatus
from src.domain.errors import NotFoundError, ValidationError
from src.domain.ids import new_id
from src.domain.models import RfiCreate, RfiPatch
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    documents_get,
    projects_get,
    rfi_get,
    rfi_insert,
    rfi_list,
    rfi_update,
)
from src.persistence.schema import rfis
from src.services import audit_service

log = get_logger(__name__)

_CLOSED_STATUSES = {RfiStatus.ANSWERED.value, RfiStatus.CLOSED.value}


def _today() -> date:
    return datetime.now(UTC).date()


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


def _validate_create(req: RfiCreate) -> None:
    if not req.title or not req.title.strip():
        raise ValidationError("title must not be blank.", {"field": "title"})


def _validate_related_drawing(conn, project_id: str, document_id: str | None) -> None:
    if not document_id:
        return
    row = documents_get(conn, document_id)
    if row is None or row["project_id"] != project_id:
        raise NotFoundError(
            f"Document {document_id!r} not found in project.",
            {"field": "related_drawing_id"},
        )


def _is_overdue(row: dict[str, Any], today: date) -> bool:
    due_raw = row.get("response_due_date")
    if not due_raw or row.get("status") in _CLOSED_STATUSES:
        return False
    return date.fromisoformat(due_raw) < today


def _patch_fields(patch: RfiPatch, existing: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    if patch.status is not None:
        fields["status"] = patch.status
    if patch.closed_date is not None:
        fields["closed_date"] = patch.closed_date.isoformat()
    if patch.closed_by is not None:
        closed_by = _clean_optional(patch.closed_by)
        if closed_by is None:
            raise ValidationError(
                "closed_by must not be blank.", {"field": "closed_by"}
            )
        fields["closed_by"] = closed_by

    if not fields:
        raise ValidationError(
            "Patch must set at least one field.", {"field": "patch"}
        )

    target_status = fields.get("status", existing["status"])
    is_closing = target_status == RfiStatus.CLOSED.value
    has_closed_date = "closed_date" in fields or existing.get("closed_date")
    has_closed_by = "closed_by" in fields or existing.get("closed_by")
    if is_closing and (not has_closed_date or not has_closed_by):
        raise ValidationError(
            "Closing an RFI requires closed_date and closed_by.",
            {"fields": ["closed_date", "closed_by"]},
        )
    if not is_closing and ("closed_date" in fields or "closed_by" in fields):
        raise ValidationError(
            "closed_date and closed_by can only be set when status is Closed.",
            {"field": "status"},
        )
    return fields


def create(
    project_id: str,
    req: RfiCreate,
    actor: str = "local_user",
) -> str:
    """Create one Open RFI and return its id."""
    _validate_create(req)
    correlation_id = new_correlation_id()
    rfi_id = new_id("rfi")
    row = {
        "rfi_id": rfi_id,
        "project_id": project_id,
        "number": _clean_optional(req.number),
        "title": req.title.strip(),
        "raised_date": req.raised_date.isoformat(),
        "raised_by": _clean_optional(req.raised_by),
        "query_text": _clean_optional(req.query_text),
        "related_drawing_id": _clean_optional(req.related_drawing_id),
        "related_equipment_tag": _clean_optional(req.related_equipment_tag),
        "status": RfiStatus.OPEN.value,
        "response_due_date": (
            req.response_due_date.isoformat() if req.response_due_date else None
        ),
        "closed_date": None,
        "closed_by": None,
    }

    with get_conn() as conn:
        _require_project(conn, project_id)
        _validate_related_drawing(conn, project_id, row["related_drawing_id"])
        rfi_insert(conn, row)
        audit_service.record(
            event_type=EventType.RFI_CREATE.value,
            project_id=project_id,
            actor=actor,
            payload={
                "rfi_id": rfi_id,
                "number": row["number"],
                "title": row["title"],
                "status": row["status"],
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    log.info(
        "rfi_create",
        extra={"correlation_id": correlation_id, "project_id": project_id},
    )
    return rfi_id


def patch(
    project_id: str,
    rfi_id: str,
    patch: RfiPatch,
    actor: str = "local_user",
) -> None:
    """Patch status / closure metadata for an RFI."""
    correlation_id = new_correlation_id()
    with get_conn() as conn:
        _require_project(conn, project_id)
        existing = rfi_get(conn, rfi_id)
        if existing is None or existing["project_id"] != project_id:
            raise NotFoundError(
                f"RFI {rfi_id!r} not found.", {"field": "rfi_id"}
            )
        fields = _patch_fields(patch, existing)
        rfi_update(conn, rfi_id, fields)
        audit_service.record(
            event_type=EventType.RFI_PATCH.value,
            project_id=project_id,
            actor=actor,
            payload={
                "rfi_id": rfi_id,
                "changes": [*fields.keys()],
                "previous_status": existing["status"],
                "new_status": fields.get("status", existing["status"]),
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    log.info(
        "rfi_patch",
        extra={"correlation_id": correlation_id, "project_id": project_id},
    )


def patch_many(
    project_id: str,
    rfi_ids: list[str],
    patch: RfiPatch,
    actor: str = "local_user",
) -> int:
    """Bulk-patch a list of RFIs. One audit event. Returns count."""
    if not rfi_ids:
        return 0
    correlation_id = new_correlation_id()
    fields: dict = {}
    if patch.status is not None:
        fields["status"] = patch.status
    if patch.closed_date is not None:
        fields["closed_date"] = patch.closed_date.isoformat()
    if patch.closed_by is not None:
        fields["closed_by"] = patch.closed_by
    if not fields:
        return 0
    with get_conn() as conn:
        conn.execute(
            rfis.update()
            .where(rfis.c.rfi_id.in_(rfi_ids), rfis.c.project_id == project_id)
            .values(**fields)
        )
        audit_service.record(
            event_type="rfi_patch_many",
            project_id=project_id,
            actor=actor,
            payload={"count": len(rfi_ids), "changes": [*fields.keys()]},
            correlation_id=correlation_id,
            conn=conn,
        )
    return len(rfi_ids)


def list(project_id: str, only_overdue: bool = False) -> list[dict]:  # noqa: A001
    """Return RFIs for a project, optionally filtered to overdue rows."""
    today = _today()
    with get_conn() as conn:
        _require_project(conn, project_id)
        rows = rfi_list(conn, project_id)
    out: list[dict] = []
    for row in rows:
        row["is_overdue"] = _is_overdue(row, today)
        if only_overdue and not row["is_overdue"]:
            continue
        out.append(row)
    return out
