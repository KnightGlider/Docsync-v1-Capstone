"""Equipment lifecycle notes — add, list, delete per equipment tag."""
from __future__ import annotations

import sqlalchemy as sa

from src.domain.enums import EventType
from src.domain.ids import new_id
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.schema import equipment_notes
from src.services import audit_service
from src.services.rfi_service import _require_project  # noqa: PLC2701

log = get_logger(__name__)


def _now_iso_utc() -> str:
    from datetime import UTC, datetime
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def add_note(
    project_id: str,
    equipment_tag: str,
    note_text: str,
    actor: str = "local_user",
) -> str:
    """Insert a lifecycle note for one equipment tag. Returns note_id."""
    note_id = new_id("note")
    now = _now_iso_utc()
    tag = equipment_tag.strip().upper()
    correlation_id = new_correlation_id()
    with get_conn() as conn:
        _require_project(conn, project_id)
        conn.execute(
            equipment_notes.insert().values(
                note_id=note_id,
                project_id=project_id,
                equipment_tag=tag,
                note_text=note_text.strip(),
                actor=actor,
                created_at=now,
            )
        )
        audit_service.record(
            event_type=EventType.EQUIPMENT_NOTE_ADD.value,
            project_id=project_id,
            actor=actor,
            payload={"note_id": note_id, "equipment_tag": tag},
            correlation_id=correlation_id,
            conn=conn,
        )
    return note_id


def list_notes(project_id: str, equipment_tag: str) -> list[dict]:
    """Return notes for a tag ordered oldest-first."""
    tag = equipment_tag.strip().upper()
    with get_conn() as conn:
        rows = conn.execute(
            sa.select(equipment_notes)
            .where(
                equipment_notes.c.project_id == project_id,
                equipment_notes.c.equipment_tag == tag,
            )
            .order_by(equipment_notes.c.created_at.asc())
        ).mappings().all()
    return [dict(r) for r in rows]


def delete_note(
    project_id: str,
    note_id: str,
    actor: str = "local_user",
) -> None:
    """Delete a lifecycle note and emit an audit event."""
    correlation_id = new_correlation_id()
    with get_conn() as conn:
        _require_project(conn, project_id)
        row = conn.execute(
            sa.select(equipment_notes).where(
                equipment_notes.c.note_id == note_id,
                equipment_notes.c.project_id == project_id,
            )
        ).mappings().first()
        if row is None:
            return
        tag = row["equipment_tag"]
        conn.execute(
            equipment_notes.delete().where(
                equipment_notes.c.note_id == note_id,
                equipment_notes.c.project_id == project_id,
            )
        )
        audit_service.record(
            event_type=EventType.EQUIPMENT_NOTE_DELETE.value,
            project_id=project_id,
            actor=actor,
            payload={"note_id": note_id, "equipment_tag": tag},
            correlation_id=correlation_id,
            conn=conn,
        )
