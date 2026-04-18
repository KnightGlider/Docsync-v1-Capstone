"""Per-entity read/write helpers. No cross-entity business logic.

Each function takes an open SQLAlchemy Connection so the caller controls the
transaction boundary (services compose multiple repo calls inside one txn).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, select

from src.persistence.schema import audit_events, projects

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
