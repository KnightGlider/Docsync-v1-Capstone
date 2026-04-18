"""Audit event persistence. This session implements `record()` only.

`list_events()` and `rollback()` land with the audit module (module 7, per
Playbook §4). Every state-changing service writes an event via `record()`.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection

from src.domain.ids import new_id
from src.domain.models import AuditEventRead
from src.persistence.db import get_conn
from src.persistence.repositories import audit_events_insert, audit_events_list


def _now_iso_utc() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def record(
    event_type: str,
    project_id: str | None,
    actor: str,
    payload: dict[str, Any],
    correlation_id: str | None = None,
    conn: Connection | None = None,
) -> str:
    """Insert one audit_events row and return the new audit_id.

    Pass an existing `conn` to share the caller's transaction — this guarantees
    the audit row rolls back with the primary write if the service fails
    (Playbook rule 7 + API Contract §8 audit-first).
    """
    audit_id = new_id("audit")
    row = {
        "audit_id": audit_id,
        "project_id": project_id,
        "event_type": event_type,
        "actor": actor,
        "occurred_at": _now_iso_utc(),
        "payload_json": json.dumps(payload, default=str),
        "correlation_id": correlation_id,
    }
    if conn is not None:
        audit_events_insert(conn, row)
    else:
        with get_conn() as new_c:
            audit_events_insert(new_c, row)
    return audit_id


def list_events(
    project_id: str | None = None,
    limit: int = 200,
    event_types: list[str] | None = None,
) -> list[AuditEventRead]:
    with get_conn() as conn:
        rows = audit_events_list(conn, project_id, limit, event_types)
    out: list[AuditEventRead] = []
    for r in rows:
        payload = json.loads(r["payload_json"]) if r.get("payload_json") else {}
        out.append(
            AuditEventRead(
                audit_id=r["audit_id"],
                project_id=r["project_id"],
                event_type=r["event_type"],
                actor=r["actor"],
                occurred_at=datetime.fromisoformat(r["occurred_at"].replace("Z", "+00:00")),
                payload=payload,
                correlation_id=r["correlation_id"],
            )
        )
    return out
