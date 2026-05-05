"""Equipment schedule service — FR-12 (P1 HVAC track).

Surface (API §7):
    import_schedule(project_id, items: list[EquipmentItem], actor) -> int
    list_equipment(project_id) -> list[EquipmentItem]

Semantics
---------
``import_schedule`` upserts on the ``(project_id, tag)`` pair so a re-import
with the same tag updates the existing row in place rather than producing
duplicates. The return value is the number of rows touched (insert + update).

Audit event vocabulary
----------------------
``equipment_import`` is added to ``EventType`` for FR-9.1 + Playbook rule 7
(every state-changing branch emits an audit event). FR-9.1's literal list
predates the P1 HVAC track and does not name this event; flagged in
CLAUDE.md so the supervisor can confirm the extension.

Cross-module integration (deferred — flagged in CLAUDE.md)
---------------------------------------------------------
* FR-12.2 (equipment tags as a tag-reconciliation source) — not wired;
  the tag page would need a "use equipment schedule" toggle.
* FR-12.3 (commissioning-pack side panel showing the matching equipment
  row) — not wired; would require a UI hook on the pack page.

Both are nice-to-haves with no acceptance test attached.
"""

from __future__ import annotations

from typing import Any

from src.domain.enums import EventType
from src.domain.errors import NotFoundError, ValidationError
from src.domain.ids import new_id
from src.domain.models import EquipmentItem
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    equipment_get_by_tag,
    equipment_insert,
    equipment_list,
    equipment_update_by_id,
    projects_get,
)
from src.services import audit_service

log = get_logger(__name__)


def _validate_items(items: list[EquipmentItem]) -> None:
    """Catch validation rules Pydantic doesn't (whitespace-only tags)."""
    for i, item in enumerate(items):
        if not item.tag or not item.tag.strip():
            raise ValidationError(
                f"Item #{i + 1}: tag must not be blank.",
                {"field": "tag", "index": i},
            )


def _row_from_item(
    item: EquipmentItem, project_id: str, equipment_id: str
) -> dict[str, Any]:
    return {
        "equipment_id": equipment_id,
        "project_id": project_id,
        "tag": item.tag.strip(),
        "equipment_type": item.equipment_type,
        "manufacturer": item.manufacturer,
        "model": item.model,
        "serial_no": item.serial_no,
        "location": item.location,
        "duty_description": item.duty_description,
        "capacity_kw": item.capacity_kw,
        "refrigerant_type": item.refrigerant_type,
        "refrigerant_charge_kg": item.refrigerant_charge_kg,
    }


def _update_fields_from_item(item: EquipmentItem) -> dict[str, Any]:
    """Same shape as `_row_from_item` minus the immutable PK + project_id."""
    return {
        "tag": item.tag.strip(),
        "equipment_type": item.equipment_type,
        "manufacturer": item.manufacturer,
        "model": item.model,
        "serial_no": item.serial_no,
        "location": item.location,
        "duty_description": item.duty_description,
        "capacity_kw": item.capacity_kw,
        "refrigerant_type": item.refrigerant_type,
        "refrigerant_charge_kg": item.refrigerant_charge_kg,
    }


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------


def import_schedule(
    project_id: str,
    items: list[EquipmentItem],
    actor: str = "local_user",
) -> int:
    """Upsert each item by (project_id, tag). Returns rows touched."""
    _validate_items(items)
    correlation_id = new_correlation_id()
    inserted = 0
    updated = 0

    with get_conn() as conn:
        if projects_get(conn, project_id) is None:
            raise NotFoundError(
                f"Project {project_id!r} not found.",
                {"field": "project_id"},
            )

        for item in items:
            existing = equipment_get_by_tag(conn, project_id, item.tag.strip())
            if existing is None:
                equipment_id = new_id("equip")
                equipment_insert(
                    conn, _row_from_item(item, project_id, equipment_id)
                )
                inserted += 1
            else:
                equipment_update_by_id(
                    conn,
                    existing["equipment_id"],
                    _update_fields_from_item(item),
                )
                updated += 1

        audit_service.record(
            event_type=EventType.EQUIPMENT_IMPORT.value,
            project_id=project_id,
            actor=actor,
            payload={
                "imported": inserted + updated,
                "inserted": inserted,
                "updated": updated,
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    log.info(
        "equipment_import",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "inserted": inserted,
            "updated": updated,
        },
    )
    return inserted + updated


def list_equipment(project_id: str) -> list[EquipmentItem]:
    """Return every equipment row for the project, alphabetised by tag."""
    with get_conn() as conn:
        if projects_get(conn, project_id) is None:
            raise NotFoundError(
                f"Project {project_id!r} not found.",
                {"field": "project_id"},
            )
        rows = equipment_list(conn, project_id)
    return [
        EquipmentItem(
            tag=r["tag"],
            equipment_type=r.get("equipment_type"),
            manufacturer=r.get("manufacturer"),
            model=r.get("model"),
            serial_no=r.get("serial_no"),
            location=r.get("location"),
            duty_description=r.get("duty_description"),
            capacity_kw=r.get("capacity_kw"),
            refrigerant_type=r.get("refrigerant_type"),
            refrigerant_charge_kg=r.get("refrigerant_charge_kg"),
        )
        for r in rows
    ]
