"""Audit event persistence + rollback (FR-9).

Surface (API §7):
    record(event_type, project_id, actor, payload, correlation_id, conn) -> str
    list_events(project_id, limit, event_types,
                actor, occurred_after, occurred_before) -> list[AuditEventRead]
    rollback(project_id, req: RollbackRequest, actor) -> RollbackResult

Rollback semantics (FR-9.3 / FR-9.4)
------------------------------------
Two supported workflows:

* ``tag_reconciliation`` — restores the latest folder under
  ``outputs/tags/{run_id}/snapshots/`` over the live `reconciled_tags.csv`
  + `reconciliation_report.html`. Before doing so, the current live state is
  itself snapshotted so the rollback is reversible (FR-9.4).

* ``commissioning_pack`` — copies the entire current pack folder
  ``outputs/packs/{pack_id}/`` (excluding the ``snapshots/`` subtree) into
  ``outputs/packs/{pack_id}/snapshots/<iso>/``, then deletes the live files.
  This effectively un-publishes the pack while keeping a recoverable copy.

Both paths emit a ``rollback`` audit event in the same transaction as any
other DB writes (Playbook rule 7). If snapshot folders don't exist or the
target ID isn't valid, raise ``RollbackTargetMissingError`` (EC-ROLLBACK_
TARGET_MISSING) without touching the filesystem and without writing an
audit row (per UI/UX §5 empty-state row: "Audit event NOT written.").
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Connection

from src.domain.enums import EventType
from src.domain.errors import (
    NotFoundError,
    RollbackTargetMissingError,
    ValidationError,
)
from src.domain.ids import new_id
from src.domain.models import AuditEventRead, RollbackRequest, RollbackResult
from src.infrastructure.file_store import (
    copy_file_atomic,
    ensure_dir,
    output_dir,
)
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    audit_events_insert,
    audit_events_list,
    commissioning_packs_get,
    projects_get,
    tag_runs_get,
)

log = get_logger(__name__)

_TAG_LIVE_FILES = ("reconciled_tags.csv", "reconciliation_report.html")
_SNAPSHOT_DIR_NAME = "snapshots"


def _now_iso_utc() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _snapshot_label() -> str:
    """Filesystem-safe ISO timestamp used for snapshot folder names."""
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _to_iso_z(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# record + list
# ---------------------------------------------------------------------------


def record(
    event_type: str,
    project_id: str | None,
    actor: str,
    payload: dict[str, Any],
    correlation_id: str | None = None,
    conn: Connection | None = None,
) -> str:
    """Insert one audit_events row and return the new audit_id.

    Pass an existing ``conn`` to share the caller's transaction — this
    guarantees the audit row rolls back with the primary write if the
    service fails (Playbook rule 7 + API Contract §8 audit-first).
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
    *,
    actor: str | None = None,
    occurred_after: datetime | None = None,
    occurred_before: datetime | None = None,
) -> list[AuditEventRead]:
    """FR-9.5 — reverse-chronological scan with optional filters."""
    with get_conn() as conn:
        rows = audit_events_list(
            conn,
            project_id,
            limit,
            event_types,
            actor=actor,
            occurred_after_iso=_to_iso_z(occurred_after),
            occurred_before_iso=_to_iso_z(occurred_before),
        )
    out: list[AuditEventRead] = []
    for r in rows:
        payload = json.loads(r["payload_json"]) if r.get("payload_json") else {}
        out.append(
            AuditEventRead(
                audit_id=r["audit_id"],
                project_id=r["project_id"],
                event_type=r["event_type"],
                actor=r["actor"],
                occurred_at=datetime.fromisoformat(
                    r["occurred_at"].replace("Z", "+00:00")
                ),
                payload=payload,
                correlation_id=r["correlation_id"],
            )
        )
    return out


# ---------------------------------------------------------------------------
# rollback
# ---------------------------------------------------------------------------


def rollback(
    project_id: str,
    req: RollbackRequest,
    actor: str = "local_user",
) -> RollbackResult:
    """FR-9.3 / FR-9.4 — restore the most recent snapshot for a workflow.

    B3 FIX: validation + planning happen inside the conn block so the audit
    row commits as part of the same transaction; the actual FS restoration
    runs AFTER the conn commits. A failed audit means no FS change has been
    attempted yet (no orphan-snapshot/half-restored state).

    Trade-off: if the post-commit FS restore raises, the audit row exists
    for a rollback that did not complete. The user retries; the next attempt
    will see the original state and re-plan from scratch.
    """
    if not req.target_run_id or not req.target_run_id.strip():
        raise ValidationError(
            "target_run_id must not be blank.", {"field": "target_run_id"}
        )

    correlation_id = new_correlation_id()

    with get_conn() as conn:
        if projects_get(conn, project_id) is None:
            raise NotFoundError(
                f"Project {project_id!r} not found.", {"field": "project_id"}
            )

        if req.workflow_type == "tag_reconciliation":
            snap_dir_str, executor = _plan_tag_rollback(
                conn, project_id, req.target_run_id
            )
        elif req.workflow_type == "commissioning_pack":
            snap_dir_str, executor = _plan_pack_rollback(
                conn, project_id, req.target_run_id
            )
        else:
            # DTO Literal narrows this at the type level; runtime safety net.
            raise ValidationError(
                f"Unsupported workflow_type {req.workflow_type!r}.",
                {"field": "workflow_type"},
            )

        audit_id = record(
            event_type=EventType.ROLLBACK.value,
            project_id=project_id,
            actor=actor,
            payload={
                "workflow_type": req.workflow_type,
                "target_run_id": req.target_run_id,
                "restored_snapshot": snap_dir_str,
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    # Audit committed — now mutate the filesystem.
    executor()

    log.info(
        "rollback",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "workflow_type": req.workflow_type,
            "target_run_id": req.target_run_id,
            "restored_snapshot": snap_dir_str,
        },
    )
    return RollbackResult(
        rolled_back=True,
        restored_snapshot=snap_dir_str,
        audit_id=audit_id,
    )


# ---------------------------------------------------------------------------
# rollback helpers
# ---------------------------------------------------------------------------


def _latest_snapshot_dir(snapshots_root: Path) -> Path | None:
    """Return the lexicographically-greatest subfolder name (= most recent ISO ts)."""
    if not snapshots_root.exists():
        return None
    candidates = sorted(
        (p for p in snapshots_root.iterdir() if p.is_dir()),
        key=lambda p: p.name,
    )
    return candidates[-1] if candidates else None


def _unique_snapshot_dir(snapshots_root: Path) -> Path:
    """Return a fresh snapshot path that does not collide with existing dirs.

    The label uses second-precision UTC. If a snapshot already exists with
    the current label (e.g. two rollbacks in the same second), append `_N`
    until unique. Guarantees we never write into / damage an existing snapshot.
    """
    base = _snapshot_label()
    candidate = snapshots_root / base
    n = 1
    while candidate.exists():
        candidate = snapshots_root / f"{base}_{n}"
        n += 1
    return ensure_dir(candidate)


def _plan_snapshot_path(snapshots_root: Path) -> Path:
    """Compute a unique snapshot path WITHOUT creating the directory on disk.

    Use this during the planning phase (inside the DB transaction) so the
    audit payload can record the intended path before the commit. Call
    ``ensure_dir(path)`` inside the executor closure, after the commit,
    to actually create the directory. This prevents orphaned empty directories
    when the audit commit fails.
    """
    base = _snapshot_label()
    candidate = snapshots_root / base
    n = 1
    while candidate.exists():
        candidate = snapshots_root / f"{base}_{n}"
        n += 1
    return candidate  # NOT created yet


def _plan_tag_rollback(
    conn: Connection, project_id: str, run_id: str
) -> tuple[str, Callable[[], None]]:
    """Validate against DB; return (target snapshot path, FS executor closure).

    The executor is invoked AFTER the audit row commits so a failed audit
    cannot leave the filesystem in a partially-restored state.
    """
    run_row = tag_runs_get(conn, run_id)
    if run_row is None or run_row["project_id"] != project_id:
        raise RollbackTargetMissingError(
            f"Tag run {run_id!r} not found in project.",
            {"field": "target_run_id"},
        )

    out_dir = output_dir("tags", run_id)
    snapshots_root = out_dir / _SNAPSHOT_DIR_NAME
    target_snap = _latest_snapshot_dir(snapshots_root)
    if target_snap is None:
        raise RollbackTargetMissingError(
            f"No snapshot to restore for tag run {run_id!r}.",
            {"field": "target_run_id"},
        )

    def execute() -> None:
        # FR-9.4: snapshot the CURRENT live state into a unique folder.
        pre_snap_dir = _unique_snapshot_dir(snapshots_root)
        for name in _TAG_LIVE_FILES:
            live = out_dir / name
            if live.exists():
                copy_file_atomic(live, pre_snap_dir / name)
        # Restore each known live file from the target snapshot.
        for name in _TAG_LIVE_FILES:
            src = target_snap / name
            if src.exists():
                copy_file_atomic(src, out_dir / name)

    return target_snap.as_posix(), execute


def _plan_pack_rollback(
    conn: Connection, project_id: str, pack_id: str
) -> tuple[str, Callable[[], None]]:
    """Validate against DB; return (pre-snapshot path, FS executor closure).

    Pack rollback un-publishes the live pack folder by copying it into a
    fresh snapshot then removing the live entries (snapshots/ subtree
    excepted). Pack folder is kept on disk so a re-rollback could restore.

    The pre-snapshot path is reserved here so the audit payload can record
    where the live state will go; the actual copy + delete only run after
    the audit commits.
    """
    pack_row = commissioning_packs_get(conn, pack_id)
    if pack_row is None or pack_row["project_id"] != project_id:
        raise RollbackTargetMissingError(
            f"Pack {pack_id!r} not found in project.",
            {"field": "target_run_id"},
        )

    out_dir = output_dir("packs", pack_id)
    if not out_dir.exists():
        raise RollbackTargetMissingError(
            f"Pack folder {out_dir.as_posix()!r} does not exist.",
            {"field": "target_run_id"},
        )

    snapshots_root = out_dir / _SNAPSHOT_DIR_NAME
    # Plan the path without creating the directory — the directory is created
    # inside execute() AFTER the audit row commits (H1 fix).
    pre_snap_dir = _plan_snapshot_path(snapshots_root)

    def execute() -> None:
        # Create the pre-snapshot directory now, after audit commits.
        ensure_dir(pre_snap_dir)
        # Copy every top-level entry except the snapshots root itself.
        for entry in out_dir.iterdir():
            if entry.name == _SNAPSHOT_DIR_NAME:
                continue
            target = pre_snap_dir / entry.name
            if entry.is_dir():
                shutil.copytree(entry, target)
            else:
                copy_file_atomic(entry, target)

        # Remove the live state (everything except snapshots/).
        for entry in list(out_dir.iterdir()):
            if entry.name == _SNAPSHOT_DIR_NAME:
                continue
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)

    return pre_snap_dir.as_posix(), execute
