# tag_360_service.py

"""Tag 360° Service — Equipment tag across all project records.

Assembles a comprehensive 360° view of an equipment tag across all project
records: canonical values, conflicts, document facts, RFIs, defects, actions,
and recent compare runs.

Surface:
    assemble(project_id, tag) -> dict
"""

from __future__ import annotations

import functools
from typing import Any

import sqlalchemy as sa

from src.persistence.db import get_conn
from src.persistence.schema import (
    action_items,
    audit_events,
    compare_runs,
    defects,
    documents,
    equipment_canonical_values,
    equipment_conflict_records,
    equipment_document_facts,
    rfis,
)
from src.services import lookups_service


@functools.lru_cache(maxsize=512)
def _cached_assemble(project_id: str, tag: str, _bust: str) -> dict[str, Any]:
    """Internal cached implementation. Caller passes a bust key for cache invalidation."""
    with get_conn() as conn:
        # 1. Get canonical values for this tag
        canonical_rows = conn.execute(
            sa.select(equipment_canonical_values).where(
                equipment_canonical_values.c.project_id == project_id,
                equipment_canonical_values.c.equipment_tag == tag,
            )
        ).mappings().fetchall()
        canonical = [dict(r) for r in canonical_rows]

        # 2. Get open conflicts for this tag
        conflict_rows = conn.execute(
            sa.select(equipment_conflict_records).where(
                equipment_conflict_records.c.project_id == project_id,
                equipment_conflict_records.c.equipment_tag == tag,
                equipment_conflict_records.c.status == "open",
            )
        ).mappings().fetchall()
        conflicts = [dict(r) for r in conflict_rows]

        # 3. Get document facts for this tag, joined to document filename/revision
        stmt = (
            sa.select(
                equipment_document_facts,
                documents.c.filename.label("source_filename"),
                documents.c.current_rev.label("source_revision"),
            )
            .outerjoin(
                documents,
                equipment_document_facts.c.document_id == documents.c.document_id,
            )
            .where(
                equipment_document_facts.c.project_id == project_id,
                equipment_document_facts.c.equipment_tag == tag,
            )
            .order_by(
                equipment_document_facts.c.document_id,
                equipment_document_facts.c.attribute,
            )
        )
        fact_rows = conn.execute(stmt).mappings().fetchall()
        document_facts = [dict(r) for r in fact_rows]

        # 4. Get RFIs where related_equipment_tag matches
        rfi_rows = conn.execute(
            sa.select(rfis).where(
                rfis.c.project_id == project_id,
                rfis.c.related_equipment_tag == tag,
            )
        ).mappings().fetchall()
        rfi_list = [dict(r) for r in rfi_rows]

        # 5. Get defects where equipment_tag matches
        defect_rows = conn.execute(
            sa.select(defects).where(
                defects.c.project_id == project_id,
                defects.c.equipment_tag == tag,
            )
        ).mappings().fetchall()
        defect_list = [dict(r) for r in defect_rows]

        # 6. Get action items where description contains the tag
        # (using LIKE search since schema doesn't have equipment_tag column)
        action_rows = conn.execute(
            sa.select(action_items).where(
                action_items.c.project_id == project_id,
                sa.or_(
                    action_items.c.description.like(f"%{tag}%"),
                    action_items.c.title.like(f"%{tag}%"),
                    action_items.c.notes.like(f"%{tag}%"),
                ),
            )
        ).mappings().fetchall()
        action_list = [dict(r) for r in action_rows]

        # 7. Get recent compare runs mentioning this tag (last 5).
        # tags_mentioned is a comma-separated list populated at compare time;
        # LIKE filter avoids reading summary JSON files for every run.
        compare_rows = conn.execute(
            sa.select(compare_runs)
            .where(
                compare_runs.c.project_id == project_id,
                sa.or_(
                    compare_runs.c.tags_mentioned.like(f"%{tag}%"),
                    compare_runs.c.tags_mentioned.is_(None),
                ),
            )
            .order_by(compare_runs.c.created_at.desc())
            .limit(5)
        ).mappings().fetchall()
        compare_list = [dict(r) for r in compare_rows]

    return {
        "canonical": canonical,
        "conflicts": conflicts,
        "document_facts": document_facts,
        "rfis": rfi_list,
        "defects": defect_list,
        "actions": action_list,
        "compare_runs": compare_list,
    }


def assemble(project_id: str, tag: str) -> dict[str, Any]:
    """Assemble a 360° view of an equipment tag across all project records.

    Returns dict with keys:
        canonical: list of canonical values
        conflicts: list of open conflicts
        document_facts: list of facts joined to source docs
        rfis: list of RFIs linked to this tag
        defects: list of defects for this tag
        actions: list of actions mentioning this tag
        compare_runs: list of recent compare runs (last 5)

    Cache busts on any project audit event.
    """
    bust = lookups_service._last_audit_id(project_id)
    return _cached_assemble(project_id, tag, bust)
