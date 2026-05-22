"""Project Timeline service — multi-team Gantt scheduling with checklists.

Provides named timelines per project (e.g. "Install Team", "Commissioning Team"),
tasks with start/end dates, status, priority, blocking notes, and per-task
checklist items. All writes emit audit events.

Surface:
    create_timeline(project_id, req, actor) -> str
    list_timelines(project_id) -> list[dict]
    get_timeline(project_id, timeline_id) -> dict
    delete_timeline(project_id, timeline_id, actor) -> None

    create_task(project_id, timeline_id, req, actor) -> str
    patch_task(project_id, task_id, patch, actor) -> None
    delete_task(project_id, task_id, actor) -> None
    list_tasks(project_id, *, timeline_id=None, ...) -> list[dict]
    get_task(project_id, task_id) -> dict

    add_checklist_item(project_id, task_id, label, actor) -> str
    toggle_checklist_item(project_id, item_id, checked, actor) -> None
    delete_checklist_item(project_id, item_id, actor) -> None
    list_checklist(project_id, task_id) -> list[dict]
    replace_checklist(project_id, task_id, items, actor) -> None
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.domain.enums import EventType
from src.domain.errors import NotFoundError, ValidationError
from src.domain.ids import new_id
from src.domain.models import ChecklistItemCreate, TimelineCreate, TimelineTaskCreate, TimelineTaskPatch
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    checklist_delete,
    checklist_delete_all,
    checklist_get,
    checklist_insert,
    checklist_list,
    checklist_update,
    projects_get,
    timeline_delete,
    timeline_get,
    timeline_insert,
    timeline_list,
    timeline_task_delete,
    timeline_task_get,
    timeline_task_insert,
    timeline_task_list,
    timeline_task_update,
)
from src.services import audit_service

log = get_logger(__name__)

_ALLOWED_TRADES = {
    "Mechanical", "Electrical", "Hydraulic", "Fire",
    "Controls/BMS", "Commissioning", "Procurement", "Other",
}


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _require_project(conn, project_id: str) -> None:
    if projects_get(conn, project_id) is None:
        raise NotFoundError(
            f"Project {project_id!r} not found.", {"field": "project_id"}
        )


def _require_timeline(conn, project_id: str, timeline_id: str) -> dict[str, Any]:
    row = timeline_get(conn, timeline_id)
    if row is None or row["project_id"] != project_id:
        raise NotFoundError(
            f"Timeline {timeline_id!r} not found in project.",
            {"field": "timeline_id"},
        )
    return row


def _require_task(conn, project_id: str, task_id: str) -> dict[str, Any]:
    row = timeline_task_get(conn, task_id)
    if row is None or row["project_id"] != project_id:
        raise NotFoundError(
            f"Task {task_id!r} not found in project.",
            {"field": "task_id"},
        )
    return row


def _require_checklist_item(conn, task_id: str, item_id: str) -> dict[str, Any]:
    row = checklist_get(conn, item_id)
    if row is None or row["task_id"] != task_id:
        raise NotFoundError(
            f"Checklist item {item_id!r} not found on task {task_id!r}.",
            {"field": "item_id"},
        )
    return row


# --- Timelines ---------------------------------------------------------------


def create_timeline(
    project_id: str,
    req: TimelineCreate,
    actor: str = "local_user",
) -> str:
    """Create a named timeline. Returns the new timeline_id."""
    if not req.name or not req.name.strip():
        raise ValidationError("Timeline name must not be blank.", {"field": "name"})
    timeline_id = new_id("tl")
    now = _now_iso()
    corr = new_correlation_id()
    with get_conn() as conn:
        _require_project(conn, project_id)
        timeline_insert(conn, {
            "timeline_id": timeline_id,
            "project_id": project_id,
            "name": req.name.strip(),
            "description": req.description,
            "colour": req.colour or "#4A90D9",
            "created_at": now,
            "updated_at": now,
        })
        audit_service.record(
            event_type=EventType.TIMELINE_CREATE,
            project_id=project_id,
            actor=actor,
            payload={"timeline_id": timeline_id, "name": req.name.strip()},
            correlation_id=corr,
            conn=conn,
        )
    log.info("timeline_create", extra={"timeline_id": timeline_id})
    return timeline_id


def list_timelines(project_id: str) -> list[dict[str, Any]]:
    with get_conn() as conn:
        return timeline_list(conn, project_id)


def get_timeline(project_id: str, timeline_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        return _require_timeline(conn, project_id, timeline_id)


def delete_timeline(
    project_id: str,
    timeline_id: str,
    actor: str = "local_user",
) -> None:
    """Delete a timeline and all its tasks (cascade via FK)."""
    corr = new_correlation_id()
    with get_conn() as conn:
        row = _require_timeline(conn, project_id, timeline_id)
        timeline_delete(conn, timeline_id)
        audit_service.record(
            event_type=EventType.TIMELINE_DELETE,
            project_id=project_id,
            actor=actor,
            payload={"timeline_id": timeline_id, "name": row["name"]},
            correlation_id=corr,
            conn=conn,
        )
    log.info("timeline_delete", extra={"timeline_id": timeline_id})


# --- Tasks -------------------------------------------------------------------


def create_task(
    project_id: str,
    timeline_id: str,
    req: TimelineTaskCreate,
    actor: str = "local_user",
) -> str:
    """Create a task on a timeline. Returns the new task_id."""
    if not req.title or not req.title.strip():
        raise ValidationError("Task title must not be blank.", {"field": "title"})
    if req.end_date < req.start_date:
        raise ValidationError(
            "end_date must be on or after start_date.",
            {"field": "end_date"},
        )
    task_id = new_id("tt")
    now = _now_iso()
    corr = new_correlation_id()
    trade = req.trade
    if trade and trade not in _ALLOWED_TRADES:
        trade = "Other"
    with get_conn() as conn:
        _require_project(conn, project_id)
        _require_timeline(conn, project_id, timeline_id)
        timeline_task_insert(conn, {
            "task_id": task_id,
            "timeline_id": timeline_id,
            "project_id": project_id,
            "title": req.title.strip(),
            "description": req.description,
            "trade": trade,
            "task_type": req.task_type,
            "start_date": req.start_date.isoformat(),
            "end_date": req.end_date.isoformat(),
            "status": req.status,
            "priority": req.priority,
            "location": req.location,
            "blocking_note": req.blocking_note,
            "expected_unblock_date": (
                req.expected_unblock_date.isoformat()
                if req.expected_unblock_date
                else None
            ),
            "sort_order": req.sort_order,
            "source_action_id": req.source_action_id or None,
            "created_at": now,
            "updated_at": now,
        })
        audit_service.record(
            event_type=EventType.TIMELINE_TASK_CREATE,
            project_id=project_id,
            actor=actor,
            payload={
                "task_id": task_id,
                "timeline_id": timeline_id,
                "title": req.title.strip(),
                "task_type": req.task_type,
            },
            correlation_id=corr,
            conn=conn,
        )
    log.info("timeline_task_create", extra={"task_id": task_id})
    return task_id


def list_tasks_for_action(project_id: str, action_id: str) -> list[dict]:
    """Return all timeline tasks linked to a specific action_id."""
    from src.persistence.schema import timeline_tasks as _tl_tasks
    from sqlalchemy import select as _sel
    with get_conn() as conn:
        rows = conn.execute(
            _sel(_tl_tasks).where(
                _tl_tasks.c.project_id == project_id,
                _tl_tasks.c.source_action_id == action_id,
            ).order_by(_tl_tasks.c.start_date)
        ).fetchall()
    return [dict(r._mapping) for r in rows]


def patch_task(
    project_id: str,
    task_id: str,
    patch: TimelineTaskPatch,
    actor: str = "local_user",
) -> None:
    """Update specified fields on a task (set-fields-only, never clears via None)."""
    corr = new_correlation_id()
    with get_conn() as conn:
        existing = _require_task(conn, project_id, task_id)
        fields: dict[str, Any] = {}
        set_fields = patch.model_fields_set
        if "title" in set_fields and patch.title is not None:
            fields["title"] = patch.title.strip()
        if "description" in set_fields:
            fields["description"] = patch.description
        if "trade" in set_fields:
            trade = patch.trade
            if trade and trade not in _ALLOWED_TRADES:
                trade = "Other"
            fields["trade"] = trade
        if "task_type" in set_fields and patch.task_type is not None:
            fields["task_type"] = patch.task_type
        if "start_date" in set_fields and patch.start_date is not None:
            fields["start_date"] = patch.start_date.isoformat()
        if "end_date" in set_fields and patch.end_date is not None:
            fields["end_date"] = patch.end_date.isoformat()
        if "status" in set_fields and patch.status is not None:
            fields["status"] = patch.status
        if "priority" in set_fields and patch.priority is not None:
            fields["priority"] = patch.priority
        if "location" in set_fields:
            fields["location"] = patch.location
        if "blocking_note" in set_fields:
            fields["blocking_note"] = patch.blocking_note
        if "expected_unblock_date" in set_fields:
            fields["expected_unblock_date"] = (
                patch.expected_unblock_date.isoformat()
                if patch.expected_unblock_date
                else None
            )
        if "sort_order" in set_fields and patch.sort_order is not None:
            fields["sort_order"] = patch.sort_order
        # Validate date range after patching
        new_start = fields.get("start_date", existing["start_date"])
        new_end = fields.get("end_date", existing["end_date"])
        if new_end < new_start:
            raise ValidationError(
                "end_date must be on or after start_date.", {"field": "end_date"}
            )
        if fields:
            fields["updated_at"] = _now_iso()
            timeline_task_update(conn, task_id, fields)
        audit_service.record(
            event_type=EventType.TIMELINE_TASK_PATCH,
            project_id=project_id,
            actor=actor,
            payload={"task_id": task_id, "fields": list(fields.keys())},
            correlation_id=corr,
            conn=conn,
        )
    log.info("timeline_task_patch", extra={"task_id": task_id})


def delete_task(
    project_id: str,
    task_id: str,
    actor: str = "local_user",
) -> None:
    corr = new_correlation_id()
    with get_conn() as conn:
        row = _require_task(conn, project_id, task_id)
        timeline_task_delete(conn, task_id)
        audit_service.record(
            event_type=EventType.TIMELINE_TASK_DELETE,
            project_id=project_id,
            actor=actor,
            payload={"task_id": task_id, "title": row["title"]},
            correlation_id=corr,
            conn=conn,
        )
    log.info("timeline_task_delete", extra={"task_id": task_id})


def list_tasks(
    project_id: str,
    *,
    timeline_id: str | None = None,
    status_filter: str | None = None,
    task_type_filter: str | None = None,
) -> list[dict[str, Any]]:
    with get_conn() as conn:
        return timeline_task_list(
            conn,
            project_id,
            timeline_id=timeline_id,
            status_filter=status_filter,
            task_type_filter=task_type_filter,
        )


def get_task(project_id: str, task_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        return _require_task(conn, project_id, task_id)


# --- Checklist ---------------------------------------------------------------


def add_checklist_item(
    project_id: str,
    task_id: str,
    label: str,
    actor: str = "local_user",
    sort_order: int = 0,
) -> str:
    """Append a single checklist item. Returns new item_id."""
    if not label or not label.strip():
        raise ValidationError("label must not be blank.", {"field": "label"})
    item_id = new_id("ci")
    now = _now_iso()
    corr = new_correlation_id()
    with get_conn() as conn:
        _require_task(conn, project_id, task_id)
        checklist_insert(conn, {
            "item_id": item_id,
            "task_id": task_id,
            "label": label.strip(),
            "checked": 0,
            "sort_order": sort_order,
            "checked_at": None,
            "created_at": now,
        })
        audit_service.record(
            event_type=EventType.TIMELINE_CHECKLIST_UPDATE,
            project_id=project_id,
            actor=actor,
            payload={"action": "add", "task_id": task_id, "item_id": item_id},
            correlation_id=corr,
            conn=conn,
        )
    return item_id


def toggle_checklist_item(
    project_id: str,
    item_id: str,
    checked: bool,
    actor: str = "local_user",
) -> None:
    """Toggle a checklist item's checked state."""
    now = _now_iso()
    corr = new_correlation_id()
    with get_conn() as conn:
        item = checklist_get(conn, item_id)
        if item is None:
            raise NotFoundError(f"Checklist item {item_id!r} not found.", {})
        # Verify the item belongs to this project via the task
        task = timeline_task_get(conn, item["task_id"])
        if task is None or task["project_id"] != project_id:
            raise NotFoundError(f"Checklist item {item_id!r} not found.", {})
        checklist_update(conn, item_id, {
            "checked": 1 if checked else 0,
            "checked_at": now if checked else None,
        })
        audit_service.record(
            event_type=EventType.TIMELINE_CHECKLIST_UPDATE,
            project_id=project_id,
            actor=actor,
            payload={
                "action": "toggle",
                "item_id": item_id,
                "checked": checked,
            },
            correlation_id=corr,
            conn=conn,
        )


def delete_checklist_item(
    project_id: str,
    item_id: str,
    actor: str = "local_user",
) -> None:
    corr = new_correlation_id()
    with get_conn() as conn:
        item = checklist_get(conn, item_id)
        if item is None:
            raise NotFoundError(f"Checklist item {item_id!r} not found.", {})
        task = timeline_task_get(conn, item["task_id"])
        if task is None or task["project_id"] != project_id:
            raise NotFoundError(f"Checklist item {item_id!r} not found.", {})
        checklist_delete(conn, item_id)
        audit_service.record(
            event_type=EventType.TIMELINE_CHECKLIST_UPDATE,
            project_id=project_id,
            actor=actor,
            payload={"action": "delete", "item_id": item_id},
            correlation_id=corr,
            conn=conn,
        )


def list_checklist(project_id: str, task_id: str) -> list[dict[str, Any]]:
    with get_conn() as conn:
        _require_task(conn, project_id, task_id)
        return checklist_list(conn, task_id)


def replace_checklist(
    project_id: str,
    task_id: str,
    items: list[str],
    actor: str = "local_user",
) -> None:
    """Replace all checklist items for a task with a new ordered list of labels.

    Preserves no checked state — intended for AI-generated checklists where
    the user has reviewed and is starting fresh.
    """
    corr = new_correlation_id()
    now = _now_iso()
    with get_conn() as conn:
        _require_task(conn, project_id, task_id)
        checklist_delete_all(conn, task_id)
        for idx, label in enumerate(items):
            label = label.strip()
            if not label:
                continue
            checklist_insert(conn, {
                "item_id": new_id("ci"),
                "task_id": task_id,
                "label": label,
                "checked": 0,
                "sort_order": idx,
                "checked_at": None,
                "created_at": now,
            })
        audit_service.record(
            event_type=EventType.TIMELINE_CHECKLIST_UPDATE,
            project_id=project_id,
            actor=actor,
            payload={"action": "replace", "task_id": task_id, "count": len(items)},
            correlation_id=corr,
            conn=conn,
        )
    log.info("timeline_checklist_replace", extra={"task_id": task_id})


# --- Bulk import from AI parse -----------------------------------------------


def bulk_import(
    project_id: str,
    import_data: dict[str, Any],
    actor: str = "local_user",
) -> dict[str, int]:
    """Create timelines and tasks from a parsed AI import payload.

    ``import_data`` must have the shape returned by
    :func:`~src.services.ai_workflow_service.parse_timeline_import`:
      timelines: list of dicts with keys name, description, tasks
      Each task: title, trade, task_type, start_date, end_date,
        status, priority, location, description, blocking_note,
        expected_unblock_date, checklist (list[str]).

    If a timeline with the same name already exists in this project the
    tasks are appended to it rather than creating a duplicate.

    Returns ``{"timelines_created": N, "tasks_created": M}``.
    """
    from datetime import date as _date

    raw_timelines = import_data.get("timelines") or []
    timelines_created = 0
    tasks_created = 0
    corr = new_correlation_id()
    now = _now_iso()

    with get_conn() as conn:
        _require_project(conn, project_id)

        # Build a name→id map of existing timelines for merge logic.
        existing = {row["name"].lower(): row["timeline_id"] for row in timeline_list(conn, project_id)}

        for tl_data in raw_timelines:
            tl_name = (tl_data.get("name") or "").strip()
            if not tl_name:
                continue

            # Merge into existing timeline if name matches (case-insensitive).
            if tl_name.lower() in existing:
                tl_id = existing[tl_name.lower()]
            else:
                tl_id = new_id("tl")
                timeline_insert(conn, {
                    "timeline_id": tl_id,
                    "project_id": project_id,
                    "name": tl_name,
                    "description": tl_data.get("description"),
                    "colour": _pick_colour(timelines_created),
                    "created_at": now,
                    "updated_at": now,
                })
                existing[tl_name.lower()] = tl_id
                timelines_created += 1

            for idx, t in enumerate(tl_data.get("tasks") or []):
                title = (t.get("title") or "").strip()
                if not title:
                    continue
                task_id = new_id("tt")
                task_row: dict[str, Any] = {
                    "task_id": task_id,
                    "timeline_id": tl_id,
                    "project_id": project_id,
                    "title": title,
                    "description": t.get("description"),
                    "trade": t.get("trade"),
                    "task_type": t.get("task_type") or "task",
                    "start_date": t["start_date"],
                    "end_date": t["end_date"],
                    "status": t.get("status") or "Not Started",
                    "priority": t.get("priority") or "Medium",
                    "location": t.get("location"),
                    "blocking_note": t.get("blocking_note"),
                    "expected_unblock_date": t.get("expected_unblock_date"),
                    "sort_order": idx,
                    "created_at": now,
                    "updated_at": now,
                }
                timeline_task_insert(conn, task_row)
                tasks_created += 1

                # Insert checklist items.
                for ci_idx, label in enumerate(t.get("checklist") or []):
                    label = label.strip()
                    if not label:
                        continue
                    checklist_insert(conn, {
                        "item_id": new_id("ci"),
                        "task_id": task_id,
                        "label": label,
                        "checked": 0,
                        "sort_order": ci_idx,
                        "checked_at": None,
                        "created_at": now,
                    })

        audit_service.record(
            event_type=EventType.TIMELINE_CREATE,
            project_id=project_id,
            actor=actor,
            payload={
                "action": "bulk_import",
                "timelines_created": timelines_created,
                "tasks_created": tasks_created,
            },
            correlation_id=corr,
            conn=conn,
        )

    log.info(
        "timeline_bulk_import",
        extra={"timelines_created": timelines_created, "tasks_created": tasks_created},
    )
    return {"timelines_created": timelines_created, "tasks_created": tasks_created}


def apply_checkin_sync(
    project_id: str,
    sync_data: dict[str, Any],
    actor: str = "local_user",
) -> dict[str, int]:
    """Apply a reviewed weekly check-in sync payload to the timeline.

    ``sync_data`` must have the shape returned by
    :func:`~src.services.ai_workflow_service.parse_timeline_sync`:
      mark_done:  list of task_id strings to mark as Done.
      new_tasks:  list of task dicts (same shape as parse_timeline_import tasks,
                  plus a ``timeline_name`` key).

    Always called after user review and explicit approval — AI never calls
    this directly.

    Returns ``{"marked_done": N, "tasks_created": M, "timelines_created": L}``.
    """
    mark_done: list[str] = sync_data.get("mark_done") or []
    new_tasks: list[dict[str, Any]] = sync_data.get("new_tasks") or []

    marked_done = 0
    tasks_created = 0
    timelines_created = 0
    corr = new_correlation_id()
    now = _now_iso()

    with get_conn() as conn:
        _require_project(conn, project_id)

        # --- Mark tasks as Done -----------------------------------------------
        for task_id in mark_done:
            row = timeline_task_get(conn, task_id)
            if row is None or row["project_id"] != project_id:
                log.warning(
                    "checkin_sync_skip_done",
                    extra={"task_id": task_id, "reason": "not found or wrong project"},
                )
                continue
            if row["status"] == "Done":
                continue  # already done — no-op
            timeline_task_update(conn, task_id, {"status": "Done", "updated_at": now})
            audit_service.record(
                event_type=EventType.TIMELINE_TASK_PATCH,
                project_id=project_id,
                actor=actor,
                payload={
                    "task_id": task_id,
                    "fields": ["status"],
                    "source": "weekly_checkin_sync",
                },
                correlation_id=corr,
                conn=conn,
            )
            marked_done += 1

        # --- Create new tasks -------------------------------------------------
        existing_tls = {
            row["name"].lower(): row["timeline_id"]
            for row in timeline_list(conn, project_id)
        }

        for t in new_tasks:
            tl_name = (t.get("timeline_name") or "General").strip()
            title = (t.get("title") or "").strip()
            if not title:
                continue

            # Find or create timeline
            if tl_name.lower() in existing_tls:
                tl_id = existing_tls[tl_name.lower()]
            else:
                tl_id = new_id("tl")
                timeline_insert(conn, {
                    "timeline_id": tl_id,
                    "project_id": project_id,
                    "name": tl_name,
                    "description": None,
                    "colour": _pick_colour(timelines_created),
                    "created_at": now,
                    "updated_at": now,
                })
                existing_tls[tl_name.lower()] = tl_id
                timelines_created += 1

            task_id = new_id("tt")
            timeline_task_insert(conn, {
                "task_id": task_id,
                "timeline_id": tl_id,
                "project_id": project_id,
                "title": title,
                "description": t.get("description"),
                "trade": t.get("trade"),
                "task_type": t.get("task_type") or "task",
                "start_date": t["start_date"],
                "end_date": t["end_date"],
                "status": "Not Started",
                "priority": t.get("priority") or "Medium",
                "location": t.get("location"),
                "blocking_note": None,
                "expected_unblock_date": None,
                "sort_order": tasks_created,
                "created_at": now,
                "updated_at": now,
            })
            tasks_created += 1

            for ci_idx, label in enumerate(t.get("checklist") or []):
                label = label.strip()
                if not label:
                    continue
                checklist_insert(conn, {
                    "item_id": new_id("ci"),
                    "task_id": task_id,
                    "label": label,
                    "checked": 0,
                    "sort_order": ci_idx,
                    "checked_at": None,
                    "created_at": now,
                })

        audit_service.record(
            event_type=EventType.TIMELINE_CREATE,
            project_id=project_id,
            actor=actor,
            payload={
                "action": "checkin_sync",
                "marked_done": marked_done,
                "tasks_created": tasks_created,
                "timelines_created": timelines_created,
            },
            correlation_id=corr,
            conn=conn,
        )

    log.info(
        "timeline_checkin_sync",
        extra={
            "project_id": project_id,
            "marked_done": marked_done,
            "tasks_created": tasks_created,
        },
    )
    return {
        "marked_done": marked_done,
        "tasks_created": tasks_created,
        "timelines_created": timelines_created,
    }


_COLOUR_PALETTE = [
    "#E74C3C",  # red
    "#3498DB",  # blue
    "#2ECC71",  # green
    "#F39C12",  # orange
    "#9B59B6",  # purple
    "#1ABC9C",  # teal
]


def sync_action_items_to_timeline(
    project_id: str,
    actor: str = "local_user",
) -> dict[str, int]:
    """Deterministically mirror every open Action Register item onto the timeline.

    For each open (non-Done, non-Cancelled) action item that does not already
    have a timeline task with the same title, a task is created in an
    "Action Register" timeline (auto-created if needed).  No AI involved — this
    is a pure structural sync.

    Returns ``{"tasks_created": N, "already_present": M, "timeline_created": 0|1}``.
    """
    from datetime import date, timedelta
    from src.services import action_service as _action_svc

    open_actions = [
        a for a in _action_svc.list(project_id)
        if a.get("status") not in ("Done", "Cancelled")
    ]
    if not open_actions:
        return {"tasks_created": 0, "already_present": 0, "timeline_created": 0}

    existing_tasks = list_tasks(project_id)
    existing_titles = {t["title"].strip().lower() for t in existing_tasks}

    tasks_created = 0
    already_present = 0
    timeline_created = 0
    corr = new_correlation_id()
    now = _now_iso()
    today = date.today().isoformat()

    with get_conn() as conn:
        _require_project(conn, project_id)

        # Find or create "Action Register" timeline
        timelines = timeline_list(conn, project_id)
        ar_tl = next(
            (t for t in timelines if t["name"].lower() == "action register"),
            None,
        )
        if ar_tl is None:
            ar_tl_id = new_id("tl")
            timeline_insert(conn, {
                "timeline_id": ar_tl_id,
                "project_id": project_id,
                "name": "Action Register",
                "description": "Auto-synced from Action Register items.",
                "colour": "#F59E0B",
                "created_at": now,
                "updated_at": now,
            })
            audit_service.record(
                event_type=EventType.TIMELINE_CREATE,
                project_id=project_id,
                actor=actor,
                payload={"timeline_id": ar_tl_id, "name": "Action Register", "source": "action_sync"},
                correlation_id=corr,
                conn=conn,
            )
            timeline_created = 1
        else:
            ar_tl_id = ar_tl["timeline_id"]

        for action in open_actions:
            title = (action.get("title") or "").strip()
            if not title or title.lower() in existing_titles:
                already_present += 1
                continue

            due_raw = action.get("due_date") or ""
            try:
                end_date = due_raw if due_raw else (
                    date.fromisoformat(today) + timedelta(days=14)
                ).isoformat()
                start_date = (
                    date.fromisoformat(end_date) - timedelta(days=7)
                ).isoformat()
                if start_date < today:
                    start_date = today
                if end_date < start_date:
                    end_date = start_date
            except ValueError:
                start_date = today
                end_date = (date.fromisoformat(today) + timedelta(days=7)).isoformat()

            priority = action.get("priority") or "Medium"
            if priority not in {"Low", "Medium", "High", "Critical"}:
                priority = "Medium"
            trade = action.get("trade") or "Other"
            if trade not in _ALLOWED_TRADES:
                trade = "Other"

            task_id = new_id("tt")
            timeline_task_insert(conn, {
                "task_id": task_id,
                "timeline_id": ar_tl_id,
                "project_id": project_id,
                "title": title,
                "description": (action.get("description") or "")[:500] or None,
                "task_type": "task",
                "start_date": start_date,
                "end_date": end_date,
                "status": "Not Started",
                "priority": priority,
                "trade": trade,
                "location": None,
                "blocking_note": None,
                "expected_unblock_date": None,
                "created_at": now,
                "updated_at": now,
            })
            audit_service.record(
                event_type=EventType.TIMELINE_TASK_CREATE,
                project_id=project_id,
                actor=actor,
                payload={
                    "task_id": task_id,
                    "title": title,
                    "source": "action_register_sync",
                    "action_id": action.get("action_id", ""),
                },
                correlation_id=corr,
                conn=conn,
            )
            existing_titles.add(title.lower())
            tasks_created += 1

    log.info(
        "action_register_sync",
        extra={
            "project_id": project_id,
            "tasks_created": tasks_created,
            "already_present": already_present,
        },
    )
    return {
        "tasks_created": tasks_created,
        "already_present": already_present,
        "timeline_created": timeline_created,
    }


def _pick_colour(index: int) -> str:
    return _COLOUR_PALETTE[index % len(_COLOUR_PALETTE)]


# --- Defect sync -------------------------------------------------------------

_DEFECT_TIMELINE_NAME = "Defects"
_DEFECT_TIMELINE_COLOUR = "#EF4444"


def sync_defect_to_timeline(
    project_id: str,
    *,
    defect_id: str,
    description: str,
    severity: str,
    raised_date: str,
    target_close_date: str,
    location: str | None = None,
    equipment_tag: str | None = None,
    actor: str = "local_user",
) -> bool:
    """Create a timeline closeout task for one defect.

    Idempotent — if a task with the same title already exists on the Defects
    timeline the call is a no-op and returns False.  Returns True when a new
    task is created.
    """
    from datetime import date as _date

    title = f"Close defect: {description}"[:80]
    priority_map = {"Low": "Low", "Medium": "Medium", "High": "High", "Critical": "Critical"}
    priority = priority_map.get(severity, "Medium")

    end_date = target_close_date
    try:
        start_obj = _date.fromisoformat(raised_date)
        end_obj = _date.fromisoformat(end_date)
        if end_obj < start_obj:
            start_obj = end_obj
        start_date = start_obj.isoformat()
    except ValueError:
        from datetime import date as _d2
        start_date = end_date

    loc_parts = [p for p in (location, equipment_tag) if p]
    loc_str = " · ".join(loc_parts) if loc_parts else None
    now = _now_iso()
    corr = new_correlation_id()

    with get_conn() as conn:
        _require_project(conn, project_id)

        # Find or create "Defects" timeline
        timelines = timeline_list(conn, project_id)
        defects_tl = next(
            (t for t in timelines if t["name"].lower() == _DEFECT_TIMELINE_NAME.lower()),
            None,
        )
        if defects_tl is None:
            tl_id = new_id("tl")
            timeline_insert(conn, {
                "timeline_id": tl_id,
                "project_id": project_id,
                "name": _DEFECT_TIMELINE_NAME,
                "description": "Auto-synced defect closeout dates.",
                "colour": _DEFECT_TIMELINE_COLOUR,
                "created_at": now,
                "updated_at": now,
            })
            audit_service.record(
                event_type=EventType.TIMELINE_CREATE,
                project_id=project_id,
                actor=actor,
                payload={"name": _DEFECT_TIMELINE_NAME, "source": "defect_sync"},
                correlation_id=corr,
                conn=conn,
            )
        else:
            tl_id = defects_tl["timeline_id"]

        # Idempotency — skip if already present
        existing = timeline_task_list(conn, project_id, timeline_id=tl_id)
        if any(t["title"].strip().lower() == title.strip().lower() for t in existing):
            return False

        task_id = new_id("tt")
        timeline_task_insert(conn, {
            "task_id": task_id,
            "timeline_id": tl_id,
            "project_id": project_id,
            "title": title,
            "description": f"Defect ID: {defect_id}." + (f" {loc_str}." if loc_str else ""),
            "task_type": "task",
            "start_date": start_date,
            "end_date": end_date,
            "status": "Not Started",
            "priority": priority,
            "trade": "Other",
            "location": loc_str,
            "blocking_note": None,
            "expected_unblock_date": None,
            "sort_order": 0,
            "created_at": now,
            "updated_at": now,
        })
        audit_service.record(
            event_type=EventType.TIMELINE_TASK_CREATE,
            project_id=project_id,
            actor=actor,
            payload={
                "task_id": task_id,
                "title": title,
                "source": "defect_sync",
                "defect_id": defect_id,
            },
            correlation_id=corr,
            conn=conn,
        )

    log.info("defect_sync_to_timeline", extra={"defect_id": defect_id, "task_id": task_id})
    return True


def sync_all_defects_to_timeline(
    project_id: str,
    actor: str = "local_user",
) -> dict[str, int]:
    """Mirror all open defects that have a target close date onto the Defects timeline.

    Returns ``{"tasks_created": N, "already_present": M, "timeline_created": 0|1}``.
    """
    from src.services import defect_service as _defect_svc

    defects = [
        d for d in _defect_svc.list(project_id)
        if d.get("status") != "Closed" and d.get("target_close_date")
    ]
    if not defects:
        return {"tasks_created": 0, "already_present": 0, "timeline_created": 0}

    # Check whether the Defects timeline already exists (to report timeline_created)
    with get_conn() as conn:
        _require_project(conn, project_id)
        existing_tls = timeline_list(conn, project_id)
        tl_existed = any(
            t["name"].lower() == _DEFECT_TIMELINE_NAME.lower() for t in existing_tls
        )

    tasks_created = 0
    already_present = 0
    for d in defects:
        created = sync_defect_to_timeline(
            project_id,
            defect_id=d["defect_id"],
            description=d.get("description") or "",
            severity=d.get("severity") or "Medium",
            raised_date=d.get("raised_date") or d.get("target_close_date"),
            target_close_date=d["target_close_date"],
            location=d.get("location"),
            equipment_tag=d.get("equipment_tag"),
            actor=actor,
        )
        if created:
            tasks_created += 1
        else:
            already_present += 1

    with get_conn() as conn:
        new_tls = timeline_list(conn, project_id)
        tl_now_exists = any(
            t["name"].lower() == _DEFECT_TIMELINE_NAME.lower() for t in new_tls
        )

    return {
        "tasks_created": tasks_created,
        "already_present": already_present,
        "timeline_created": 1 if (not tl_existed and tl_now_exists) else 0,
    }
