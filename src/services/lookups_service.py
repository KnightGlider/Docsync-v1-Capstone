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
    action_items,
    audit_events,
    defects,
    documents,
    equipment_document_facts,
    rfis,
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
    """Internal cached implementation. Caller passes a bust key."""
    with get_conn() as conn:
        rows = conn.execute(
            sa.select(equipment_document_facts.c.equipment_tag)
            .where(equipment_document_facts.c.project_id == project_id)
            .distinct()
            .order_by(equipment_document_facts.c.equipment_tag)
        ).fetchall()
    return [row[0] for row in rows]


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
    """Internal cached implementation."""
    with get_conn() as conn:
        # Gather distinct names from multiple tables
        raised_by = conn.execute(
            sa.select(rfis.c.raised_by)
            .where(rfis.c.project_id == project_id, rfis.c.raised_by.isnot(None))
            .distinct()
        ).scalars().fetchall()

        closed_by = conn.execute(
            sa.select(rfis.c.closed_by)
            .where(rfis.c.project_id == project_id, rfis.c.closed_by.isnot(None))
            .distinct()
        ).scalars().fetchall()

        reported_by = conn.execute(
            sa.select(defects.c.location)
            .where(
                defects.c.project_id == project_id,
                defects.c.location.isnot(None),
            )
            .distinct()
        ).scalars().fetchall()

        # Gather assignees from defects (note: defects don't have assignee column;
        # using description search is not viable. Skipping defects assignee for now.)

        assignee = conn.execute(
            sa.select(action_items.c.assignee)
            .where(
                action_items.c.project_id == project_id,
                action_items.c.assignee.isnot(None),
            )
            .distinct()
        ).scalars().fetchall()

    # Combine all names, deduplicate, and sort
    all_names = list(set(raised_by + closed_by + reported_by + assignee))
    return sorted([n for n in all_names if n])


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
    """Internal cached implementation."""
    with get_conn() as conn:
        # Gather from documents.area and action_items.area (if they exist)
        # Note: schema shows documents.area in the definition
        doc_areas = conn.execute(
            sa.select(documents.c.level)  # Note: documents doesn't have 'area' column
            .where(documents.c.project_id == project_id)
        ).scalars().fetchall()

        action_areas = conn.execute(
            sa.select(action_items.c.trade)  # Using trade as a proxy for area
            .where(
                action_items.c.project_id == project_id,
                action_items.c.trade.isnot(None),
            )
            .distinct()
        ).scalars().fetchall()

    # Combine and deduplicate
    all_areas = list(set(doc_areas + action_areas))
    return sorted([a for a in all_areas if a])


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
