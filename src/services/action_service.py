"""Action Register service — Stage 1 of the Gemma feature brief.

This module is the bridge between document control and scheduling. The
``tasks_from_change`` AI workflow proposes draft action items; the user
reviews them in the Compare page or Action Register page and saves them
via these service functions. AI never calls ``create``/``create_many``
directly — only the existing UI buttons do — preserving the draft-only
contract recorded in CLAUDE.md.

Surface:
    create(project_id, req: ActionCreate, actor) -> str
    create_many(project_id, items: list[ActionCreate], actor) -> list[str]
    patch(project_id, action_id, req: ActionPatch, actor) -> None
    list(project_id, *, status_filter=None, trade_filter=None,
         priority_filter=None, assignee_filter=None,
         source_compare_id=None) -> list[dict]
    get(project_id, action_id) -> dict | None
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.domain.enums import ActionPriority, ActionStatus, EventType
from src.domain.errors import NotFoundError, ValidationError
from src.domain.ids import new_id
from src.domain.models import ActionCreate, ActionPatch
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    action_get,
    action_insert,
    action_list,
    action_update,
    compare_runs_get,
    documents_get,
    projects_get,
)
from src.persistence.schema import action_items
from src.services import audit_service

log = get_logger(__name__)

_ALLOWED_PRIORITIES = {p.value for p in ActionPriority}
_ALLOWED_STATUSES = {s.value for s in ActionStatus}


# --- helpers --------------------------------------------------------------


def _now_iso_utc() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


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


def _validate_source_compare(conn, project_id: str, compare_id: str | None) -> None:
    if not compare_id:
        return
    row = compare_runs_get(conn, compare_id)
    if row is None or row["project_id"] != project_id:
        raise NotFoundError(
            f"Compare run {compare_id!r} not found in project.",
            {"field": "source_compare_id"},
        )


def _validate_source_document(
    conn, project_id: str, document_id: str | None
) -> None:
    if not document_id:
        return
    row = documents_get(conn, document_id)
    if row is None or row["project_id"] != project_id:
        raise NotFoundError(
            f"Document {document_id!r} not found in project.",
            {"field": "source_document_id"},
        )


def _validate_create(req: ActionCreate) -> None:
    if not req.title or not req.title.strip():
        raise ValidationError("title must not be blank.", {"field": "title"})
    if req.priority not in _ALLOWED_PRIORITIES:
        raise ValidationError(
            f"priority must be one of {sorted(_ALLOWED_PRIORITIES)}.",
            {"field": "priority"},
        )
    if req.status not in _ALLOWED_STATUSES:
        raise ValidationError(
            f"status must be one of {sorted(_ALLOWED_STATUSES)}.",
            {"field": "status"},
        )


def _to_row(req: ActionCreate, project_id: str) -> dict[str, Any]:
    now = _now_iso_utc()
    return {
        "action_id": new_id("action"),
        "project_id": project_id,
        "source_compare_id": _clean_optional(req.source_compare_id),
        "source_document_id": _clean_optional(req.source_document_id),
        "title": req.title.strip(),
        "description": _clean_optional(req.description),
        "trade": _clean_optional(req.trade),
        "priority": req.priority,
        "status": req.status,
        "assignee": _clean_optional(req.assignee),
        "due_date": req.due_date.isoformat() if req.due_date else None,
        "notes": _clean_optional(req.notes),
        "created_at": now,
        "updated_at": now,
    }


def _patch_fields(req: ActionPatch) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    supplied = req.model_fields_set
    if "title" in supplied:
        if req.title is None:
            raise ValidationError("title must not be blank.", {"field": "title"})
        cleaned = req.title.strip()
        if not cleaned:
            raise ValidationError("title must not be blank.", {"field": "title"})
        fields["title"] = cleaned
    if "description" in supplied:
        fields["description"] = _clean_optional(req.description)
    if "trade" in supplied:
        fields["trade"] = _clean_optional(req.trade)
    if "priority" in supplied:
        if req.priority is None:
            raise ValidationError(
                "priority must not be blank.", {"field": "priority"}
            )
        if req.priority not in _ALLOWED_PRIORITIES:
            raise ValidationError(
                f"priority must be one of {sorted(_ALLOWED_PRIORITIES)}.",
                {"field": "priority"},
            )
        fields["priority"] = req.priority
    if "status" in supplied:
        if req.status is None:
            raise ValidationError("status must not be blank.", {"field": "status"})
        if req.status not in _ALLOWED_STATUSES:
            raise ValidationError(
                f"status must be one of {sorted(_ALLOWED_STATUSES)}.",
                {"field": "status"},
            )
        fields["status"] = req.status
    if "assignee" in supplied:
        fields["assignee"] = _clean_optional(req.assignee)
    if "due_date" in supplied:
        fields["due_date"] = req.due_date.isoformat() if req.due_date else None
    if "notes" in supplied:
        fields["notes"] = _clean_optional(req.notes)

    if not fields:
        raise ValidationError(
            "Patch must set at least one field.", {"field": "patch"}
        )
    fields["updated_at"] = _now_iso_utc()
    return fields


# --- public API ------------------------------------------------------------


def create(
    project_id: str,
    req: ActionCreate,
    actor: str = "local_user",
) -> str:
    """Create one action item and return its id.

    Validates the optional ``source_compare_id`` / ``source_document_id``
    references against the project so AI-drafted batches can't accidentally
    bind to data from another project.
    """
    _validate_create(req)
    correlation_id = new_correlation_id()
    row = _to_row(req, project_id)

    with get_conn() as conn:
        _require_project(conn, project_id)
        _validate_source_compare(conn, project_id, row["source_compare_id"])
        _validate_source_document(conn, project_id, row["source_document_id"])
        action_insert(conn, row)
        audit_service.record(
            event_type=EventType.ACTION_CREATE.value,
            project_id=project_id,
            actor=actor,
            payload={
                "action_id": row["action_id"],
                "title": row["title"],
                "priority": row["priority"],
                "status": row["status"],
                "trade": row["trade"],
                "source_compare_id": row["source_compare_id"],
                "source_document_id": row["source_document_id"],
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    log.info(
        "action_create",
        extra={"correlation_id": correlation_id, "project_id": project_id},
    )
    return row["action_id"]


def create_many(
    project_id: str,
    items: list[ActionCreate],
    actor: str = "local_user",
) -> list[str]:
    """Batch-save the user-approved subset of an AI-drafted action list.

    All inserts share one transaction and a single correlation id so the
    audit trail records the batch as a unit. If any item fails validation
    or a referenced compare/document is missing, the whole batch rolls
    back — matching the draft-only contract: nothing was saved.

    Each item still emits its own ``action_create`` audit row (one per
    item) so the history is grain-of-action consistent with the single
    ``create()`` path.
    """
    if not items:
        raise ValidationError(
            "items must not be empty.", {"field": "items"}
        )
    for item in items:
        _validate_create(item)

    correlation_id = new_correlation_id()
    rows = [_to_row(item, project_id) for item in items]
    action_ids: list[str] = []

    with get_conn() as conn:
        _require_project(conn, project_id)
        # Validate every source reference up front so a single bad row
        # rejects the whole batch before any insert.
        for row in rows:
            _validate_source_compare(conn, project_id, row["source_compare_id"])
            _validate_source_document(conn, project_id, row["source_document_id"])
        for row in rows:
            action_insert(conn, row)
            action_ids.append(row["action_id"])
            audit_service.record(
                event_type=EventType.ACTION_CREATE.value,
                project_id=project_id,
                actor=actor,
                payload={
                    "action_id": row["action_id"],
                    "title": row["title"],
                    "priority": row["priority"],
                    "status": row["status"],
                    "trade": row["trade"],
                    "source_compare_id": row["source_compare_id"],
                    "source_document_id": row["source_document_id"],
                    "batch_size": len(rows),
                },
                correlation_id=correlation_id,
                conn=conn,
            )

    log.info(
        "action_create_many",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "batch_size": len(rows),
        },
    )
    return action_ids


def patch(
    project_id: str,
    action_id: str,
    req: ActionPatch,
    actor: str = "local_user",
) -> None:
    """Update mutable fields on an action item."""
    correlation_id = new_correlation_id()
    fields = _patch_fields(req)

    with get_conn() as conn:
        _require_project(conn, project_id)
        existing = action_get(conn, action_id)
        if existing is None or existing["project_id"] != project_id:
            raise NotFoundError(
                f"Action {action_id!r} not found.", {"field": "action_id"}
            )
        action_update(conn, action_id, fields)
        audit_service.record(
            event_type=EventType.ACTION_PATCH.value,
            project_id=project_id,
            actor=actor,
            payload={
                "action_id": action_id,
                "changes": [k for k in fields if k != "updated_at"],
                "previous_status": existing["status"],
                "new_status": fields.get("status", existing["status"]),
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    log.info(
        "action_patch",
        extra={"correlation_id": correlation_id, "project_id": project_id},
    )


def patch_many(
    project_id: str,
    action_ids: list[str],
    req: ActionPatch,
    actor: str = "local_user",
) -> int:
    """Bulk-patch a list of action items. One audit event. Returns count."""
    if not action_ids:
        return 0
    correlation_id = new_correlation_id()
    fields = _patch_fields(req)
    if not fields:
        return 0
    with get_conn() as conn:
        conn.execute(
            action_items.update()
            .where(action_items.c.action_id.in_(action_ids), action_items.c.project_id == project_id)
            .values(**fields)
        )
        audit_service.record(
            event_type="action_patch_many",
            project_id=project_id,
            actor=actor,
            payload={"count": len(action_ids), "changes": [*fields.keys()]},
            correlation_id=correlation_id,
            conn=conn,
        )
    return len(action_ids)


def list(  # noqa: A001 — service surface mirrors rfi_service.list / defect_service.list
    project_id: str,
    *,
    status_filter: str | None = None,
    trade_filter: str | None = None,
    priority_filter: str | None = None,
    assignee_filter: str | None = None,
    source_compare_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return action items for a project, with optional filters."""
    with get_conn() as conn:
        _require_project(conn, project_id)
        return action_list(
            conn,
            project_id,
            status_filter=status_filter,
            trade_filter=trade_filter,
            priority_filter=priority_filter,
            assignee_filter=assignee_filter,
            source_compare_id=source_compare_id,
        )


def get(project_id: str, action_id: str) -> dict[str, Any] | None:
    """Return a single action row scoped to the project, or None if missing."""
    with get_conn() as conn:
        _require_project(conn, project_id)
        row = action_get(conn, action_id)
    if row is None or row["project_id"] != project_id:
        return None
    return row
