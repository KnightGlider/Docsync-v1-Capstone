"""Canonical Equipment Service — Equipment Truth Hub.

Provides the project-level canonical equipment value layer that sits above
the per-document `equipment_document_facts` evidence layer.

Surface:
    scan_conflicts(project_id, actor) -> list[EquipmentConflictRecord]
    set_canonical_value(project_id, tag, attribute, value, unit, ...) -> EquipmentCanonicalValueRead
    get_canonical_values(project_id) -> list[EquipmentCanonicalValueRead]
    get_canonical_value(project_id, equipment_tag, attribute) -> EquipmentCanonicalValueRead | None
    get_open_conflicts(project_id) -> list[EquipmentConflictRecord]
    dismiss_conflict(conflict_id, note, actor) -> None

All DB writes use audit-first pattern: audit_service.record(..., conn=conn)
joins the caller's transaction.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa

from src.domain.enums import EventType
from src.domain.errors import NotFoundError
from src.domain.ids import new_id
from src.domain.models import EquipmentCanonicalValueRead, EquipmentConflictRecord
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.schema import equipment_canonical_values, equipment_conflict_records
from src.services import audit_service

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _now_iso_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _row_to_conflict(row: dict) -> EquipmentConflictRecord:
    return EquipmentConflictRecord(
        conflict_id=row["conflict_id"],
        project_id=row["project_id"],
        equipment_tag=row["equipment_tag"],
        attribute=row["attribute"],
        detected_at=row["detected_at"],
        status=row["status"],
        resolved_at=row.get("resolved_at") or None,
        resolved_by=row.get("resolved_by") or None,
        resolution_note=row.get("resolution_note") or None,
    )


def _row_to_canonical(row: dict) -> EquipmentCanonicalValueRead:
    return EquipmentCanonicalValueRead(
        canonical_id=row["canonical_id"],
        project_id=row["project_id"],
        equipment_tag=row["equipment_tag"],
        attribute=row["attribute"],
        value=row["value"],
        unit=row.get("unit") or None,
        source_fact_id=row.get("source_fact_id") or None,
        source_note=row.get("source_note") or None,
        set_by=row["set_by"],
        set_at=row["set_at"],
        conflict_id=row.get("conflict_id") or None,
        source_filename=row.get("source_filename") or None,
        source_revision=row.get("source_revision") or None,
    )


def _open_conflict_for(
    conn: Any, project_id: str, equipment_tag: str, attribute: str
) -> dict | None:
    """Return the open conflict row for a project/tag/attribute triple, or None."""
    row = conn.execute(
        sa.select(equipment_conflict_records).where(
            equipment_conflict_records.c.project_id == project_id,
            equipment_conflict_records.c.equipment_tag == equipment_tag,
            equipment_conflict_records.c.attribute == attribute,
            equipment_conflict_records.c.status == "open",
        )
    ).mappings().fetchone()
    return dict(row) if row else None


def _fetch_canonical_joined(conn: Any, where_clause: Any) -> list[dict]:
    """Run a joined canonical+docs query with mappings, returning dicts."""
    from src.persistence.schema import documents, equipment_document_facts

    ecv = equipment_canonical_values
    edf = equipment_document_facts
    docs = documents
    stmt = (
        sa.select(
            ecv,
            docs.c.filename.label("source_filename"),
            docs.c.current_rev.label("source_revision"),
        )
        .outerjoin(edf, ecv.c.source_fact_id == edf.c.fact_id)
        .outerjoin(docs, edf.c.document_id == docs.c.document_id)
        .where(where_clause)
        .order_by(ecv.c.equipment_tag, ecv.c.attribute)
    )
    return [dict(r) for r in conn.execute(stmt).mappings().all()]


# ---------------------------------------------------------------------------
# Public surface
# ---------------------------------------------------------------------------


def scan_conflicts(
    project_id: str,
    actor: str = "system",
    *,
    equipment_tags: list[str] | None = None,
) -> list[EquipmentConflictRecord]:
    """Detect cross-document conflicts and persist new ones to `equipment_conflict_records`.

    Idempotent: if an open record already exists for a project/tag/attribute
    triple, a second call does not create a duplicate.  Returns the full list
    of *open* conflict records for the project after the scan.

    Pass `equipment_tags` to restrict the scan to a subset of tags — useful
    after saving reviewed facts for just a few pieces of equipment.
    """
    from src.services import register_service  # local import to break circular

    correlation_id = new_correlation_id()
    # Pass equipment_tags directly to search so the IN-list filter runs in SQL,
    # not in Python — avoids loading all project facts when only a few tags changed.
    all_facts = register_service.search_equipment_documents(
        project_id,
        equipment_tags=equipment_tags,  # None = no filter = all tags
    )
    detected = register_service.equipment_document_conflicts(all_facts)

    now = _now_iso_utc()
    new_count = 0

    with get_conn() as conn:
        # Bulk-fetch all existing open conflicts for this project in one query
        # instead of issuing one SELECT per detected conflict.
        existing_open: set[tuple[str, str]] = set()
        if detected:
            rows = conn.execute(
                sa.select(
                    equipment_conflict_records.c.equipment_tag,
                    equipment_conflict_records.c.attribute,
                ).where(
                    equipment_conflict_records.c.project_id == project_id,
                    equipment_conflict_records.c.status == "open",
                )
            ).fetchall()
            existing_open = {(r[0], r[1]) for r in rows}

        for conflict in detected:
            tag = conflict["equipment_tag"]
            attr = conflict["attribute"]
            if (tag, attr) in existing_open:
                continue
            conn.execute(
                equipment_conflict_records.insert().values(
                    conflict_id=new_id("ecr"),
                    project_id=project_id,
                    equipment_tag=tag,
                    attribute=attr,
                    detected_at=now,
                    status="open",
                    resolved_at=None,
                    resolved_by=None,
                    resolution_note=None,
                )
            )
            new_count += 1

        audit_service.record(
            event_type=EventType.EQUIPMENT_CONFLICT_SCAN.value,
            project_id=project_id,
            actor=actor,
            payload={
                "conflicts_found": len(detected),
                "conflicts_new": new_count,
            },
            correlation_id=correlation_id,
            conn=conn,
        )

        rows = [
            dict(r)
            for r in conn.execute(
                sa.select(equipment_conflict_records).where(
                    equipment_conflict_records.c.project_id == project_id,
                    equipment_conflict_records.c.status == "open",
                )
            ).mappings().all()
        ]

    log.info(
        "equipment_conflict_scan",
        extra={
            "project_id": project_id,
            "conflicts_found": len(detected),
            "conflicts_new": new_count,
        },
    )
    return [_row_to_conflict(r) for r in rows]


def get_open_conflicts(project_id: str) -> list[EquipmentConflictRecord]:
    """Return all open conflict records for a project (no scan, no write)."""
    with get_conn() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                sa.select(equipment_conflict_records).where(
                    equipment_conflict_records.c.project_id == project_id,
                    equipment_conflict_records.c.status == "open",
                )
            ).mappings().all()
        ]
    return [_row_to_conflict(r) for r in rows]


def get_canonical_values(project_id: str) -> list[EquipmentCanonicalValueRead]:
    """Return all canonical rows for a project, joined with source document info."""
    with get_conn() as conn:
        rows = _fetch_canonical_joined(
            conn, equipment_canonical_values.c.project_id == project_id
        )
    return [_row_to_canonical(r) for r in rows]


def get_canonical_value(
    project_id: str, equipment_tag: str, attribute: str
) -> EquipmentCanonicalValueRead | None:
    """Return the single canonical value for a tag+attribute pair, or None."""
    tag = equipment_tag.strip().upper()
    with get_conn() as conn:
        rows = _fetch_canonical_joined(
            conn,
            sa.and_(
                equipment_canonical_values.c.project_id == project_id,
                equipment_canonical_values.c.equipment_tag == tag,
                equipment_canonical_values.c.attribute == attribute,
            ),
        )
    return _row_to_canonical(rows[0]) if rows else None


def set_canonical_value(
    project_id: str,
    equipment_tag: str,
    attribute: str,
    value: str,
    *,
    unit: str | None = None,
    source_fact_id: str | None = None,
    source_note: str | None = None,
    actor: str,
) -> EquipmentCanonicalValueRead:
    """Upsert the canonical value for a project/tag/attribute triple.

    If an open conflict record exists for the same triple, it is marked
    ``resolved`` within the same transaction.  Emits ``EQUIPMENT_CANONICAL_SET``.
    """
    tag = equipment_tag.strip().upper()
    correlation_id = new_correlation_id()
    now = _now_iso_utc()

    with get_conn() as conn:
        # Check for existing canonical row
        existing = conn.execute(
            sa.select(equipment_canonical_values).where(
                equipment_canonical_values.c.project_id == project_id,
                equipment_canonical_values.c.equipment_tag == tag,
                equipment_canonical_values.c.attribute == attribute,
            )
        ).mappings().fetchone()
        existing = dict(existing) if existing else None

        # Resolve open conflict if present
        open_conflict = _open_conflict_for(conn, project_id, tag, attribute)
        conflict_id = open_conflict["conflict_id"] if open_conflict else None

        if existing:
            canonical_id = existing["canonical_id"]
            conn.execute(
                equipment_canonical_values.update()
                .where(equipment_canonical_values.c.canonical_id == canonical_id)
                .values(
                    value=value,
                    unit=unit,
                    source_fact_id=source_fact_id,
                    source_note=source_note,
                    set_by=actor,
                    set_at=now,
                    conflict_id=conflict_id or existing.get("conflict_id"),
                )
            )
        else:
            canonical_id = new_id("ecv")
            conn.execute(
                equipment_canonical_values.insert().values(
                    canonical_id=canonical_id,
                    project_id=project_id,
                    equipment_tag=tag,
                    attribute=attribute,
                    value=value,
                    unit=unit,
                    source_fact_id=source_fact_id,
                    source_note=source_note,
                    set_by=actor,
                    set_at=now,
                    conflict_id=conflict_id,
                )
            )

        # Mark the open conflict resolved in the same transaction
        if open_conflict:
            conn.execute(
                equipment_conflict_records.update()
                .where(equipment_conflict_records.c.conflict_id == conflict_id)
                .values(
                    status="resolved",
                    resolved_at=now,
                    resolved_by=actor,
                )
            )

        audit_service.record(
            event_type=EventType.EQUIPMENT_CANONICAL_SET.value,
            project_id=project_id,
            actor=actor,
            payload={
                "equipment_tag": tag,
                "attribute": attribute,
                "value": value,
                "unit": unit,
                "conflict_resolved": open_conflict is not None,
                "conflict_id": conflict_id,
            },
            correlation_id=correlation_id,
            conn=conn,
        )

        # Re-fetch the written row with joins
        rows = _fetch_canonical_joined(
            conn, equipment_canonical_values.c.canonical_id == canonical_id
        )

    log.info(
        "equipment_canonical_set",
        extra={"project_id": project_id, "tag": tag, "attribute": attribute},
    )
    return _row_to_canonical(rows[0])


def dismiss_conflict(conflict_id: str, *, note: str, actor: str) -> None:
    """Dismiss an open conflict record without setting a canonical value."""
    correlation_id = new_correlation_id()
    now = _now_iso_utc()

    with get_conn() as conn:
        row = conn.execute(
            sa.select(equipment_conflict_records).where(
                equipment_conflict_records.c.conflict_id == conflict_id
            )
        ).mappings().fetchone()
        if row is None:
            raise NotFoundError(
                f"Conflict {conflict_id!r} not found.",
                {"field": "conflict_id"},
            )
        project_id = row["project_id"]
        conn.execute(
            equipment_conflict_records.update()
            .where(equipment_conflict_records.c.conflict_id == conflict_id)
            .values(
                status="dismissed",
                resolved_at=now,
                resolved_by=actor,
                resolution_note=note,
            )
        )
        audit_service.record(
            event_type=EventType.EQUIPMENT_CONFLICT_SCAN.value,
            project_id=project_id,
            actor=actor,
            payload={"action": "dismiss", "conflict_id": conflict_id, "note": note},
            correlation_id=correlation_id,
            conn=conn,
        )
