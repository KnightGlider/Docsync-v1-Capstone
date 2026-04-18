"""Per-entity read/write helpers. No cross-entity business logic.

Each function takes an open SQLAlchemy Connection so the caller controls the
transaction boundary (services compose multiple repo calls inside one txn).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, or_, select

from src.persistence.schema import audit_events, document_versions, documents, projects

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
    limit: int = 50,
) -> list[dict[str, Any]]:
    stmt = select(documents).where(documents.c.project_id == project_id)
    if discipline is not None:
        stmt = stmt.where(documents.c.discipline == discipline)
    if status is not None:
        stmt = stmt.where(documents.c.status == status)
    if family_id is not None:
        stmt = stmt.where(documents.c.family_id == family_id)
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


# --- audit ------------------------------------------------------------------


def audit_events_insert(conn: Connection, row: dict[str, Any]) -> None:
    conn.execute(audit_events.insert().values(**row))


def audit_events_list(
    conn: Connection,
    project_id: str | None = None,
    limit: int = 200,
    event_types: list[str] | None = None,
) -> list[dict[str, Any]]:
    stmt = select(audit_events)
    if project_id is not None:
        stmt = stmt.where(audit_events.c.project_id == project_id)
    if event_types:
        stmt = stmt.where(audit_events.c.event_type.in_(event_types))
    stmt = stmt.order_by(audit_events.c.occurred_at.desc()).limit(limit)
    result = conn.execute(stmt)
    return [dict(m) for m in result.mappings().all()]
