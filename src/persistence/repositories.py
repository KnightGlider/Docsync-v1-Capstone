"""Per-entity read/write helpers. No cross-entity business logic.

Each function takes an open SQLAlchemy Connection so the caller controls the
transaction boundary (services compose multiple repo calls inside one txn).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, or_, select

from src.persistence.schema import (
    action_items,
    audit_events,
    commissioning_packs,
    commissioning_refrigerant_records,
    compare_runs,
    defects,
    document_versions,
    documents,
    equipment_schedule,
    projects,
    rfis,
    tag_mappings,
    tag_runs,
)

# --- projects ---------------------------------------------------------------


def projects_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(projects.insert().values(**row))


def projects_get(conn: Connection, project_id: str) -> dict[str, Any] | None:
    result = conn.execute(select(projects).where(projects.c.project_id == project_id))
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def projects_get_by_name(conn: Connection, name: str) -> dict[str, Any] | None:
    result = conn.execute(select(projects).where(projects.c.name == name))
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def projects_list(conn: Connection) -> list[dict[str, Any]]:
    result = conn.execute(select(projects).order_by(projects.c.name.asc()))
    return [dict(m) for m in result.mappings().all()]


# --- documents --------------------------------------------------------------


def documents_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(documents.insert().values(**row))


def documents_get(conn: Connection, document_id: str) -> dict[str, Any] | None:
    result = conn.execute(
        select(documents).where(documents.c.document_id == document_id)
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def documents_patch(
    conn: Connection, document_id: str, fields: dict[str, Any]
) -> None:
    if not fields:
        return
    conn.execute(
        documents.update()
        .where(documents.c.document_id == document_id)
        .values(**fields)
    )


def documents_list(
    conn: Connection,
    project_id: str,
    *,
    discipline: str | None = None,
    status: str | None = None,
    family_id: str | None = None,
    search: str | None = None,
    ai_priority: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    stmt = select(documents).where(documents.c.project_id == project_id)
    if discipline is not None:
        stmt = stmt.where(documents.c.discipline == discipline)
    if status is not None:
        stmt = stmt.where(documents.c.status == status)
    if family_id is not None:
        stmt = stmt.where(documents.c.family_id == family_id)
    if ai_priority == "__UNRANKED__":
        stmt = stmt.where(
            or_(documents.c.ai_priority.is_(None), documents.c.ai_priority == "")
        )
    elif ai_priority is not None:
        stmt = stmt.where(documents.c.ai_priority == ai_priority)
    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            or_(documents.c.title.like(like), documents.c.filename.like(like))
        )
    stmt = stmt.order_by(documents.c.updated_at.desc()).limit(limit)
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


# --- document_versions ------------------------------------------------------


def document_versions_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(document_versions.insert().values(**row))


def document_versions_for_document(
    conn: Connection, document_id: str
) -> list[dict[str, Any]]:
    stmt = (
        select(document_versions)
        .where(document_versions.c.document_id == document_id)
        .order_by(document_versions.c.upload_date.asc())
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def document_versions_get(
    conn: Connection, version_id: str
) -> dict[str, Any] | None:
    result = conn.execute(
        select(document_versions).where(document_versions.c.version_id == version_id)
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def document_versions_for_project_family(
    conn: Connection, project_id: str, family_id: str
) -> list[dict[str, Any]]:
    """Join documents + document_versions; used by the compare picker."""
    stmt = (
        select(
            document_versions.c.version_id,
            document_versions.c.document_id,
            document_versions.c.revision,
            document_versions.c.issue_date,
            document_versions.c.upload_date,
            documents.c.filename,
            documents.c.family_id,
        )
        .select_from(
            document_versions.join(
                documents,
                document_versions.c.document_id == documents.c.document_id,
            )
        )
        .where(documents.c.project_id == project_id)
        .where(documents.c.family_id == family_id)
        .order_by(document_versions.c.upload_date.asc())
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def documents_distinct_families(
    conn: Connection, project_id: str
) -> list[str]:
    """Non-null family_ids present in the register for this project, sorted."""
    stmt = (
        select(documents.c.family_id)
        .where(documents.c.project_id == project_id)
        .where(documents.c.family_id.is_not(None))
        .distinct()
        .order_by(documents.c.family_id.asc())
    )
    result = conn.execute(stmt)
    return [r[0] for r in result.all()]


# --- compare_runs -----------------------------------------------------------


def compare_runs_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(compare_runs.insert().values(**row))


def compare_runs_get(conn: Connection, compare_id: str) -> dict[str, Any] | None:
    result = conn.execute(
        select(compare_runs).where(compare_runs.c.compare_id == compare_id)
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def compare_runs_update(
    conn: Connection, compare_id: str, fields: dict[str, Any]
) -> None:
    if not fields:
        return
    conn.execute(
        compare_runs.update()
        .where(compare_runs.c.compare_id == compare_id)
        .values(**fields)
    )


# --- tag_runs / tag_mappings ------------------------------------------------


def tag_runs_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(tag_runs.insert().values(**row))


def tag_runs_get(conn: Connection, tag_run_id: str) -> dict[str, Any] | None:
    result = conn.execute(
        select(tag_runs).where(tag_runs.c.tag_run_id == tag_run_id)
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def tag_runs_for_project(
    conn: Connection, project_id: str
) -> list[dict[str, Any]]:
    stmt = (
        select(tag_runs)
        .where(tag_runs.c.project_id == project_id)
        .order_by(tag_runs.c.created_at.desc())
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def tag_runs_update(
    conn: Connection, tag_run_id: str, fields: dict[str, Any]
) -> None:
    if not fields:
        return
    conn.execute(
        tag_runs.update()
        .where(tag_runs.c.tag_run_id == tag_run_id)
        .values(**fields)
    )


def tag_mappings_insert_many(
    conn: Connection, rows: list[dict[str, Any]]
) -> None:
    if not rows:
        return
    conn.execute(tag_mappings.insert(), rows)


def tag_mappings_for_run(
    conn: Connection, tag_run_id: str
) -> list[dict[str, Any]]:
    stmt = (
        select(tag_mappings)
        .where(tag_mappings.c.tag_run_id == tag_run_id)
        .order_by(tag_mappings.c.from_tag.asc())
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def tag_mappings_approve(
    conn: Connection, tag_run_id: str, mapping_ids: list[str]
) -> int:
    """Flip approved_flag=1 for the given mapping_ids belonging to this run."""
    if not mapping_ids:
        return 0
    result = conn.execute(
        tag_mappings.update()
        .where(tag_mappings.c.tag_run_id == tag_run_id)
        .where(tag_mappings.c.mapping_id.in_(mapping_ids))
        .values(approved_flag=1)
    )
    return result.rowcount or 0


def tag_mappings_reset_approved(conn: Connection, tag_run_id: str) -> None:
    """Clear approved_flag for every mapping under this run (for re-approval)."""
    conn.execute(
        tag_mappings.update()
        .where(tag_mappings.c.tag_run_id == tag_run_id)
        .values(approved_flag=0)
    )


# --- commissioning ----------------------------------------------------------


def commissioning_packs_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(commissioning_packs.insert().values(**row))


def commissioning_packs_get(
    conn: Connection, pack_id: str
) -> dict[str, Any] | None:
    result = conn.execute(
        select(commissioning_packs).where(
            commissioning_packs.c.pack_id == pack_id
        )
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def commissioning_packs_for_project(
    conn: Connection, project_id: str
) -> list[dict[str, Any]]:
    stmt = (
        select(commissioning_packs)
        .where(commissioning_packs.c.project_id == project_id)
        .order_by(commissioning_packs.c.generated_at.desc())
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def commissioning_refrigerant_insert(
    conn: Connection, row: dict[str, Any]
) -> None:
    conn.execute(commissioning_refrigerant_records.insert().values(**row))


def commissioning_refrigerant_for_pack(
    conn: Connection, pack_id: str
) -> list[dict[str, Any]]:
    stmt = select(commissioning_refrigerant_records).where(
        commissioning_refrigerant_records.c.pack_id == pack_id
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


# --- audit ------------------------------------------------------------------


def audit_events_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(audit_events.insert().values(**row))


def audit_events_list(
    conn: Connection,
    project_id: str | None = None,
    limit: int = 200,
    event_types: list[str] | None = None,
    *,
    actor: str | None = None,
    occurred_after_iso: str | None = None,
    occurred_before_iso: str | None = None,
) -> list[dict[str, Any]]:
    """Reverse-chronological scan with optional filters (FR-9.5).

    ``occurred_after_iso`` / ``occurred_before_iso`` are compared as strings —
    safe because ``occurred_at`` is stored ISO-8601 with the ``Z`` suffix and
    that format sorts lexicographically. ``actor`` is a substring match
    (case-insensitive on SQLite via LIKE).
    """
    stmt = select(audit_events)
    if project_id is not None:
        stmt = stmt.where(audit_events.c.project_id == project_id)
    if event_types:
        stmt = stmt.where(audit_events.c.event_type.in_(event_types))
    if actor:
        stmt = stmt.where(audit_events.c.actor.like(f"%{actor}%"))
    if occurred_after_iso:
        stmt = stmt.where(audit_events.c.occurred_at >= occurred_after_iso)
    if occurred_before_iso:
        stmt = stmt.where(audit_events.c.occurred_at <= occurred_before_iso)
    stmt = stmt.order_by(audit_events.c.occurred_at.desc()).limit(limit)
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


# --- equipment_schedule ----------------------------------------------------


def equipment_get_by_tag(
    conn: Connection, project_id: str, tag: str
) -> dict[str, Any] | None:
    stmt = select(equipment_schedule).where(
        equipment_schedule.c.project_id == project_id,
        equipment_schedule.c.tag == tag,
    )
    result = conn.execute(stmt)
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def equipment_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(equipment_schedule.insert().values(**row))


def equipment_update_by_id(
    conn: Connection, equipment_id: str, fields: dict[str, Any]
) -> None:
    if not fields:
        return
    conn.execute(
        equipment_schedule.update()
        .where(equipment_schedule.c.equipment_id == equipment_id)
        .values(**fields)
    )


def equipment_list(
    conn: Connection, project_id: str
) -> list[dict[str, Any]]:
    stmt = (
        select(equipment_schedule)
        .where(equipment_schedule.c.project_id == project_id)
        .order_by(equipment_schedule.c.tag.asc())
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


# --- rfis ------------------------------------------------------------------


def rfi_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(rfis.insert().values(**row))


def rfi_get(conn: Connection, rfi_id: str) -> dict[str, Any] | None:
    result = conn.execute(select(rfis).where(rfis.c.rfi_id == rfi_id))
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def rfi_update(conn: Connection, rfi_id: str, fields: dict[str, Any]) -> None:
    if not fields:
        return
    conn.execute(rfis.update().where(rfis.c.rfi_id == rfi_id).values(**fields))


def rfi_list(conn: Connection, project_id: str) -> list[dict[str, Any]]:
    stmt = (
        select(rfis)
        .where(rfis.c.project_id == project_id)
        .order_by(rfis.c.raised_date.desc(), rfis.c.title.asc())
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


# --- defects ---------------------------------------------------------------


def defect_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(defects.insert().values(**row))


def defect_get(conn: Connection, defect_id: str) -> dict[str, Any] | None:
    result = conn.execute(
        select(defects).where(defects.c.defect_id == defect_id)
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def defect_update(
    conn: Connection, defect_id: str, fields: dict[str, Any]
) -> None:
    if not fields:
        return
    conn.execute(
        defects.update().where(defects.c.defect_id == defect_id).values(**fields)
    )


def defect_list(
    conn: Connection, project_id: str, status_filter: str | None = None
) -> list[dict[str, Any]]:
    stmt = select(defects).where(defects.c.project_id == project_id)
    if status_filter is not None:
        stmt = stmt.where(defects.c.status == status_filter)
    stmt = stmt.order_by(defects.c.raised_date.desc(), defects.c.severity.desc())
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


# --- action_items ----------------------------------------------------------


def action_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(action_items.insert().values(**row))


def action_get(conn: Connection, action_id: str) -> dict[str, Any] | None:
    result = conn.execute(
        select(action_items).where(action_items.c.action_id == action_id)
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def action_update(
    conn: Connection, action_id: str, fields: dict[str, Any]
) -> None:
    if not fields:
        return
    conn.execute(
        action_items.update()
        .where(action_items.c.action_id == action_id)
        .values(**fields)
    )


def action_list(
    conn: Connection,
    project_id: str,
    *,
    status_filter: str | None = None,
    trade_filter: str | None = None,
    priority_filter: str | None = None,
    assignee_filter: str | None = None,
    source_compare_id: str | None = None,
) -> list[dict[str, Any]]:
    """List actions for a project with optional filters.

    Order: most recently created first, then title ascending. (Status- and
    priority-aware ordering is left to the UI layer where filters apply.)
    """
    stmt = select(action_items).where(action_items.c.project_id == project_id)
    if status_filter is not None:
        stmt = stmt.where(action_items.c.status == status_filter)
    if trade_filter is not None:
        stmt = stmt.where(action_items.c.trade == trade_filter)
    if priority_filter is not None:
        stmt = stmt.where(action_items.c.priority == priority_filter)
    if assignee_filter is not None:
        stmt = stmt.where(action_items.c.assignee == assignee_filter)
    if source_compare_id is not None:
        stmt = stmt.where(
            action_items.c.source_compare_id == source_compare_id
        )
    stmt = stmt.order_by(
        action_items.c.created_at.desc(),
        action_items.c.title.asc(),
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]
