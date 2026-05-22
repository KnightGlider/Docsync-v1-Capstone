# lookups_service.py

"""Lookups service — LRU-cached picker data for Streamlit dropdowns.

All queries are read-only. Cache keys use MAX(audit_id) to invalidate stale
data after any project write. No audit events emitted.

Surface:
    equipment_tags(project_id) -> list[str]
    documents_for_picker(project_id) -> list[dict]
    people_seen(project_id) -> list[str]
    levels_seen(project_id) -> list[str]
    areas_seen(project_id) -> list[str]
    invalidate(project_id) -> None
"""

from __future__ import annotations

import functools
from typing import Any

import sqlalchemy as sa

from src import config
from src.persistence.db import get_conn
from src.persistence.schema import (
    audit_events,
    documents,
    equipment_document_facts,
    equipment_schedule,
)


def _last_audit_id(project_id: str) -> str:
    """Return MAX(audit_id) for project, or '0' if no events. Used as cache key."""
    with get_conn() as conn:
        row = conn.execute(
            sa.select(sa.func.max(audit_events.c.audit_id)).where(
                audit_events.c.project_id == project_id
            )
        ).fetchone()
    return row[0] or "0"


@functools.lru_cache(maxsize=256)
def _cached_equipment_tags(project_id: str, _bust: str) -> list[str]:
    """Internal cached implementation. Combines equipment_schedule + equipment_document_facts
    in one UNION ALL round-trip so picker shows both registered and document-indexed tags.
    """
    with get_conn() as conn:
        rows = conn.execute(
            sa.text("""
                SELECT DISTINCT tag AS equipment_tag
                  FROM equipment_schedule
                  WHERE project_id = :pid AND tag IS NOT NULL
                UNION
                SELECT DISTINCT equipment_tag
                  FROM equipment_document_facts
                  WHERE project_id = :pid AND equipment_tag IS NOT NULL
                ORDER BY equipment_tag
            """),
            {"pid": project_id},
        ).fetchall()
    return [row[0] for row in rows if row[0]]


def equipment_tags(project_id: str) -> list[str]:
    """Return distinct equipment tags from equipment_document_facts, sorted."""
    return _cached_equipment_tags(project_id, _last_audit_id(project_id))


@functools.lru_cache(maxsize=256)
def _cached_documents_for_picker(
    project_id: str, _bust: str
) -> list[dict[str, Any]]:
    """Internal cached implementation."""
    with get_conn() as conn:
        rows = conn.execute(
            sa.select(
                documents.c.document_id,
                documents.c.filename,
                documents.c.current_rev.label("revision"),
                documents.c.status,
                documents.c.family_id,
                documents.c.title,
            )
            .where(
                documents.c.project_id == project_id,
                documents.c.status != "Void",
            )
            .order_by(documents.c.filename)
        ).mappings().fetchall()
    return [dict(r) for r in rows]


def documents_for_picker(project_id: str) -> list[dict[str, Any]]:
    """Return non-Void documents with document_id, filename, revision, status, family_id, title."""
    return _cached_documents_for_picker(project_id, _last_audit_id(project_id))


@functools.lru_cache(maxsize=256)
def _cached_people_seen(project_id: str, _bust: str) -> list[str]:
    """Internal cached implementation. Consolidates 4 tables into one UNION ALL."""
    with get_conn() as conn:
        # Single UNION ALL round-trip replaces 4 separate queries
        rows = conn.execute(
            sa.text("""
                SELECT DISTINCT raised_by AS name FROM rfis
                  WHERE project_id = :pid AND raised_by IS NOT NULL
                UNION
                SELECT DISTINCT closed_by FROM rfis
                  WHERE project_id = :pid AND closed_by IS NOT NULL
                UNION
                SELECT DISTINCT location FROM defects
                  WHERE project_id = :pid AND location IS NOT NULL
                UNION
                SELECT DISTINCT assignee FROM action_items
                  WHERE project_id = :pid AND assignee IS NOT NULL
            """),
            {"pid": project_id},
        ).fetchall()
    return sorted([row[0] for row in rows if row[0]])


def people_seen(project_id: str) -> list[str]:
    """Return distinct names from RFI/defect/action tables, sorted and deduplicated."""
    return _cached_people_seen(project_id, _last_audit_id(project_id))


@functools.lru_cache(maxsize=256)
def _cached_levels_seen(project_id: str, _bust: str) -> list[str]:
    """Internal cached implementation."""
    with get_conn() as conn:
        rows = conn.execute(
            sa.select(documents.c.level)
            .where(
                documents.c.project_id == project_id,
                documents.c.level.isnot(None),
                sa.func.length(documents.c.level) > 0,
            )
            .distinct()
            .order_by(documents.c.level)
        ).scalars().fetchall()
    return [row for row in rows if row]


def levels_seen(project_id: str) -> list[str]:
    """Return distinct non-empty level values from documents, sorted."""
    return _cached_levels_seen(project_id, _last_audit_id(project_id))


@functools.lru_cache(maxsize=256)
def _cached_areas_seen(project_id: str, _bust: str) -> list[str]:
    """Internal cached implementation. Consolidates 2 queries into one UNION ALL."""
    with get_conn() as conn:
        # Single UNION ALL round-trip replaces 2 separate queries
        rows = conn.execute(
            sa.text("""
                SELECT DISTINCT level AS area FROM documents
                  WHERE project_id = :pid AND level IS NOT NULL AND length(level) > 0
                UNION
                SELECT DISTINCT trade FROM action_items
                  WHERE project_id = :pid AND trade IS NOT NULL
            """),
            {"pid": project_id},
        ).fetchall()
    return sorted([row[0] for row in rows if row[0]])


def areas_seen(project_id: str) -> list[str]:
    """Return distinct non-empty areas from documents and action_items, sorted."""
    return _cached_areas_seen(project_id, _last_audit_id(project_id))


def invalidate(project_id: str) -> None:
    """Clear LRU cache so next call recomputes all cached functions."""
    _cached_equipment_tags.cache_clear()
    _cached_documents_for_picker.cache_clear()
    _cached_people_seen.cache_clear()
    _cached_levels_seen.cache_clear()
    _cached_areas_seen.cache_clear()
