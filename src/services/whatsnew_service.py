"""What's-new service — T1 bell.

Read-only summary of project activity since a given timestamp.
Also persists the "last seen" timestamp per actor in project_last_seen.

Surface:
    get_whats_new(project_id, since_iso) -> dict[str, list[dict]]
    mark_seen(project_id, actor) -> None
    last_seen(project_id, actor) -> str | None
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import sqlalchemy as sa

from src.infrastructure.logging_utils import get_logger
from src.persistence.db import get_conn
from src.persistence.schema import audit_events, project_last_seen

log = get_logger(__name__)

_BUCKET_LIMIT = 5
_MAX_BUCKETS = 6

# Maps audit event_type → friendly bucket label
_BUCKET_MAP: dict[str, str] = {
    "rfi_create": "New RFIs",
    "defect_create": "New defects",
    "action_create": "New actions",
    "document_upload": "Documents uploaded",
    "equipment_canonical_set": "Canonical values set",
    "rfi_patch": "RFIs updated",
    "defect_patch": "Defects updated",
    "action_patch": "Actions updated",
}


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_whats_new(project_id: str, since_iso: str) -> dict[str, list[dict]]:
    """Return grouped activity since since_iso.

    Returns a dict keyed by friendly bucket label, each value a list of
    up to 5 summary dicts. Empty buckets are omitted.
    """
    try:
        with get_conn() as conn:
            rows = conn.execute(
                sa.select(
                    audit_events.c.event_type,
                    audit_events.c.payload_json,
                    audit_events.c.occurred_at,
                ).where(
                    audit_events.c.project_id == project_id,
                    audit_events.c.occurred_at > since_iso,
                )
                .order_by(audit_events.c.occurred_at.desc())
                .limit(300),
            ).fetchall()
    except Exception:
        log.warning("whatsnew_service.get_whats_new failed", exc_info=True)
        return {}

    buckets: dict[str, list[dict]] = {}
    for event_type, payload_json, occurred_at in rows:
        label = _BUCKET_MAP.get(event_type)
        if label is None:
            continue
        if label not in buckets:
            if len(buckets) >= _MAX_BUCKETS:
                continue
            buckets[label] = []
        if len(buckets[label]) >= _BUCKET_LIMIT:
            continue
        try:
            payload = json.loads(payload_json) if payload_json else {}
        except Exception:
            payload = {}
        buckets[label].append(
            {**payload, "occurred_at": occurred_at, "event_type": event_type}
        )

    return buckets


def mark_seen(project_id: str, *, actor: str) -> None:
    """Upsert the last-seen timestamp for this project+actor."""
    now = _now_iso()
    with get_conn() as conn:
        conn.execute(
            sa.text(
                "INSERT INTO project_last_seen (project_id, actor, seen_at) "
                "VALUES (:pid, :actor, :now) "
                "ON CONFLICT(project_id, actor) DO UPDATE SET seen_at = excluded.seen_at"
            ),
            {"pid": project_id, "actor": actor, "now": now},
        )


def last_seen(project_id: str, *, actor: str) -> str | None:
    """Return the ISO timestamp the actor last visited this project, or None."""
    with get_conn() as conn:
        row = conn.execute(
            sa.select(project_last_seen.c.seen_at).where(
                project_last_seen.c.project_id == project_id,
                project_last_seen.c.actor == actor,
            )
        ).fetchone()
    return row[0] if row else None
