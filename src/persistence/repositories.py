"""Per-entity read/write helpers. No cross-entity business logic.

Each function takes an open SQLAlchemy Connection so the caller controls the
transaction boundary (services compose multiple repo calls inside one txn).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, func, or_, select

from src.persistence.schema import (
    action_items,
    audit_events,
    commissioning_packs,
    commissioning_refrigerant_records,
    compare_runs,
    defects,
    document_placeholders,
    document_series,
    document_versions,
    documents,
    equipment_document_facts,
    equipment_schedule,
    projects,
    rfis,
    tag_mappings,
    tag_runs,
    task_checklist_items,
    timeline_tasks,
    timelines,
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


def projects_get_dashboard_summary(
    conn: Connection, project_id: str, ai_assist_cutoff_iso: str
) -> dict[str, Any]:
    """Consolidated KPI counts + recent events — all counts in one UNION ALL round-trip."""
    from sqlalchemy import text as sa_text

    counts_sql = sa_text("""
        SELECT 'documents'       AS kind, COUNT(*) AS n
          FROM documents         WHERE project_id = :pid
        UNION ALL
        SELECT 'rfis',           COUNT(*) FROM rfis
          WHERE project_id = :pid
        UNION ALL
        SELECT 'defects',        COUNT(*) FROM defects
          WHERE project_id = :pid
        UNION ALL
        SELECT 'actions',        COUNT(*) FROM action_items
          WHERE project_id = :pid
        UNION ALL
        SELECT 'open_conflicts', COUNT(*) FROM equipment_conflict_records
          WHERE project_id = :pid AND status = 'open'
        UNION ALL
        SELECT 'open_rfis',      COUNT(*) FROM rfis
          WHERE project_id = :pid AND status NOT IN ('Closed', 'Answered')
        UNION ALL
        SELECT 'open_defects',   COUNT(*) FROM defects
          WHERE project_id = :pid AND status NOT IN ('Closed')
        UNION ALL
        SELECT 'open_actions',   COUNT(*) FROM action_items
          WHERE project_id = :pid AND status NOT IN ('Done', 'Cancelled')
        UNION ALL
        SELECT 'ai_assists',     COUNT(*) FROM audit_events
          WHERE project_id = :pid AND event_type = 'ai_assist'
        UNION ALL
        SELECT 'ai_assists_last_30', COUNT(*) FROM audit_events
          WHERE project_id = :pid AND event_type = 'ai_assist'
            AND occurred_at >= :cutoff
    """)
    counts = {
        row[0]: (row[1] or 0)
        for row in conn.execute(counts_sql, {"pid": project_id, "cutoff": ai_assist_cutoff_iso}).fetchall()
    }

    recent_stmt = (
        select(audit_events)
        .where(audit_events.c.project_id == project_id)
        .order_by(audit_events.c.occurred_at.desc())
        .limit(10)
    )
    recent = [dict(m) for m in conn.execute(recent_stmt).mappings().all()]

    return {
        "documents": counts.get("documents", 0),
        "rfis": counts.get("rfis", 0),
        "defects": counts.get("defects", 0),
        "actions": counts.get("actions", 0),
        "open_conflicts": counts.get("open_conflicts", 0),
        "open_rfis": counts.get("open_rfis", 0),
        "open_defects": counts.get("open_defects", 0),
        "open_actions": counts.get("open_actions", 0),
        "ai_assists": counts.get("ai_assists", 0),
        "ai_assists_last_30": counts.get("ai_assists_last_30", 0),
        "recent_events": recent,
    }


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
    series_id: str | None = None,
    placeholder_id: str | None = None,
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
    if series_id is not None:
        stmt = stmt.where(documents.c.series_id == series_id)
    if placeholder_id is not None:
        stmt = stmt.where(documents.c.placeholder_id == placeholder_id)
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


# --- document library -------------------------------------------------------


def document_series_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(document_series.insert().values(**row))


def document_series_get(
    conn: Connection, series_id: str
) -> dict[str, Any] | None:
    result = conn.execute(
        select(document_series).where(document_series.c.series_id == series_id)
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def document_series_update(
    conn: Connection, series_id: str, fields: dict[str, Any]
) -> None:
    if not fields:
        return
    conn.execute(
        document_series.update()
        .where(document_series.c.series_id == series_id)
        .values(**fields)
    )


def document_series_find(
    conn: Connection,
    project_id: str,
    name: str,
    parent_series_id: str | None,
) -> dict[str, Any] | None:
    stmt = (
        select(document_series)
        .where(document_series.c.project_id == project_id)
        .where(document_series.c.name == name)
        .where(document_series.c.trashed_at.is_(None))
    )
    if parent_series_id is None:
        stmt = stmt.where(document_series.c.parent_series_id.is_(None))
    else:
        stmt = stmt.where(document_series.c.parent_series_id == parent_series_id)
    mapping = conn.execute(stmt).mappings().first()
    return dict(mapping) if mapping else None


def document_series_list(
    conn: Connection, project_id: str, *, include_trashed: bool = False
) -> list[dict[str, Any]]:
    stmt = (
        select(document_series)
        .where(document_series.c.project_id == project_id)
        .order_by(
            document_series.c.parent_series_id.is_not(None).asc(),
            document_series.c.name.asc(),
        )
    )
    if not include_trashed:
        stmt = stmt.where(document_series.c.trashed_at.is_(None))
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def documents_for_series_ids(
    conn: Connection, project_id: str, series_ids: list[str]
) -> list[dict[str, Any]]:
    if not series_ids:
        return []
    stmt = (
        select(documents)
        .where(documents.c.project_id == project_id)
        .where(documents.c.series_id.in_(series_ids))
        .order_by(documents.c.updated_at.desc())
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def document_placeholders_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(document_placeholders.insert().values(**row))


def document_placeholders_get(
    conn: Connection, placeholder_id: str
) -> dict[str, Any] | None:
    result = conn.execute(
        select(document_placeholders).where(
            document_placeholders.c.placeholder_id == placeholder_id
        )
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def document_placeholders_find(
    conn: Connection,
    project_id: str,
    series_id: str,
    family_id: str | None,
    title: str | None = None,
) -> dict[str, Any] | None:
    stmt = (
        select(document_placeholders)
        .where(document_placeholders.c.project_id == project_id)
        .where(document_placeholders.c.series_id == series_id)
    )
    if family_id:
        stmt = stmt.where(document_placeholders.c.family_id == family_id)
    elif title:
        stmt = stmt.where(document_placeholders.c.title == title)
    else:
        return None
    mapping = conn.execute(stmt).mappings().first()
    return dict(mapping) if mapping else None


def document_placeholders_update(
    conn: Connection, placeholder_id: str, fields: dict[str, Any]
) -> None:
    if not fields:
        return
    conn.execute(
        document_placeholders.update()
        .where(document_placeholders.c.placeholder_id == placeholder_id)
        .values(**fields)
    )


def document_placeholders_list(
    conn: Connection,
    project_id: str,
    series_id: str | None = None,
    *,
    include_trashed: bool = False,
) -> list[dict[str, Any]]:
    stmt = select(document_placeholders).where(
        document_placeholders.c.project_id == project_id
    )
    if series_id is not None:
        stmt = stmt.where(document_placeholders.c.series_id == series_id)
    if not include_trashed:
        stmt = stmt.where(document_placeholders.c.trashed_at.is_(None))
    stmt = stmt.order_by(document_placeholders.c.title.asc())
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def equipment_document_facts_replace_for_document(
    conn: Connection, document_id: str, rows: list[dict[str, Any]]
) -> None:
    conn.execute(
        equipment_document_facts.delete().where(
            equipment_document_facts.c.document_id == document_id
        )
    )
    if rows:
        conn.execute(equipment_document_facts.insert(), rows)


def equipment_document_facts_for_document(
    conn: Connection, project_id: str, document_id: str
) -> list[dict[str, Any]]:
    stmt = (
        select(equipment_document_facts)
        .where(equipment_document_facts.c.project_id == project_id)
        .where(equipment_document_facts.c.document_id == document_id)
        .order_by(
            equipment_document_facts.c.equipment_tag.asc(),
            equipment_document_facts.c.attribute.asc(),
        )
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def equipment_facts_for_tag(
    conn: Connection, project_id: str, equipment_tag: str
) -> list[dict[str, Any]]:
    stmt = (
        select(equipment_document_facts)
        .where(equipment_document_facts.c.project_id == project_id)
        .where(equipment_document_facts.c.equipment_tag == equipment_tag)
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def equipment_document_facts_search(
    conn: Connection,
    project_id: str,
    *,
    equipment_tag: str | None = None,
    equipment_tags_in: list[str] | None = None,
    equipment_type: str | None = None,
) -> list[dict[str, Any]]:
    stmt = (
        select(
            equipment_document_facts,
            documents.c.filename.label("filename"),
            documents.c.title.label("document_title"),
            documents.c.current_rev.label("revision"),
            documents.c.status.label("document_status"),
            document_series.c.name.label("series_name"),
            document_placeholders.c.title.label("placeholder_title"),
        )
        .select_from(
            equipment_document_facts.join(
                documents,
                equipment_document_facts.c.document_id == documents.c.document_id,
            )
            .outerjoin(
                document_series,
                documents.c.series_id == document_series.c.series_id,
            )
            .outerjoin(
                document_placeholders,
                documents.c.placeholder_id == document_placeholders.c.placeholder_id,
            )
        )
        .where(equipment_document_facts.c.project_id == project_id)
        .where(documents.c.status != "Void")
        .where(
            or_(
                document_series.c.series_id.is_(None),
                document_series.c.trashed_at.is_(None),
            )
        )
    )
    if equipment_tag:
        stmt = stmt.where(
            equipment_document_facts.c.equipment_tag.like(f"%{equipment_tag}%")
        )
    if equipment_tags_in:
        # Exact IN-list filter — used by conflict scan to scope to specific tags (P3-B)
        stmt = stmt.where(
            equipment_document_facts.c.equipment_tag.in_(equipment_tags_in)
        )
    if equipment_type:
        stmt = stmt.where(equipment_document_facts.c.equipment_type == equipment_type)
    stmt = stmt.order_by(
        equipment_document_facts.c.equipment_tag.asc(),
        documents.c.filename.asc(),
        equipment_document_facts.c.attribute.asc(),
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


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
    that format sorts lexicographically. ``actor`` is a prefix match
    (case-insensitive on SQLite via LIKE with no leading wildcard).
    """
    stmt = select(audit_events)
    if project_id is not None:
        stmt = stmt.where(audit_events.c.project_id == project_id)
    if event_types:
        stmt = stmt.where(audit_events.c.event_type.in_(event_types))
    if actor:
        # Prefix search only — leading-wildcard would prevent index use
        stmt = stmt.where(audit_events.c.actor.like(f"{actor}%"))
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


# --- timelines -----------------------------------------------------------------


def timeline_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(timelines.insert().values(**row))


def timeline_get(conn: Connection, timeline_id: str) -> dict[str, Any] | None:
    result = conn.execute(
        select(timelines).where(timelines.c.timeline_id == timeline_id)
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def timeline_list(conn: Connection, project_id: str) -> list[dict[str, Any]]:
    stmt = (
        select(timelines)
        .where(timelines.c.project_id == project_id)
        .order_by(timelines.c.created_at.asc())
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def timeline_delete(conn: Connection, timeline_id: str) -> None:
    conn.execute(timelines.delete().where(timelines.c.timeline_id == timeline_id))


# --- timeline_tasks ------------------------------------------------------------


def timeline_task_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(timeline_tasks.insert().values(**row))


def timeline_task_get(conn: Connection, task_id: str) -> dict[str, Any] | None:
    result = conn.execute(
        select(timeline_tasks).where(timeline_tasks.c.task_id == task_id)
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def timeline_task_update(
    conn: Connection, task_id: str, fields: dict[str, Any]
) -> None:
    if not fields:
        return
    conn.execute(
        timeline_tasks.update()
        .where(timeline_tasks.c.task_id == task_id)
        .values(**fields)
    )


def timeline_task_delete(conn: Connection, task_id: str) -> None:
    conn.execute(
        timeline_tasks.delete().where(timeline_tasks.c.task_id == task_id)
    )


def timeline_task_list(
    conn: Connection,
    project_id: str,
    *,
    timeline_id: str | None = None,
    status_filter: str | None = None,
    task_type_filter: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(timeline_tasks).where(
        timeline_tasks.c.project_id == project_id
    )
    if timeline_id is not None:
        stmt = stmt.where(timeline_tasks.c.timeline_id == timeline_id)
    if status_filter is not None:
        stmt = stmt.where(timeline_tasks.c.status == status_filter)
    if task_type_filter is not None:
        stmt = stmt.where(timeline_tasks.c.task_type == task_type_filter)
    stmt = stmt.order_by(
        timeline_tasks.c.start_date.asc(),
        timeline_tasks.c.sort_order.asc(),
        timeline_tasks.c.title.asc(),
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


# --- task_checklist_items ------------------------------------------------------


def checklist_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(task_checklist_items.insert().values(**row))


def checklist_get(conn: Connection, item_id: str) -> dict[str, Any] | None:
    result = conn.execute(
        select(task_checklist_items).where(
            task_checklist_items.c.item_id == item_id
        )
    )
    mapping = result.mappings().first()
    return dict(mapping) if mapping else None


def checklist_update(
    conn: Connection, item_id: str, fields: dict[str, Any]
) -> None:
    if not fields:
        return
    conn.execute(
        task_checklist_items.update()
        .where(task_checklist_items.c.item_id == item_id)
        .values(**fields)
    )


def checklist_delete(conn: Connection, item_id: str) -> None:
    conn.execute(
        task_checklist_items.delete().where(
            task_checklist_items.c.item_id == item_id
        )
    )


def checklist_list(
    conn: Connection, task_id: str
) -> list[dict[str, Any]]:
    stmt = (
        select(task_checklist_items)
        .where(task_checklist_items.c.task_id == task_id)
        .order_by(
            task_checklist_items.c.sort_order.asc(),
            task_checklist_items.c.created_at.asc(),
        )
    )
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]


def checklist_delete_all(conn: Connection, task_id: str) -> None:
    conn.execute(
        task_checklist_items.delete().where(
            task_checklist_items.c.task_id == task_id
        )
    )
