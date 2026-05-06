"""Register service — FR-2 (intake, filter) and FR-3 (family, supersede).

Signatures per API Contract §7:
    upload_documents(project_id, files, overrides=None, actor="local_user") -> list[DocumentRead]
    list_documents(project_id, filters=None) -> list[DocumentRead]
    patch_document(project_id, document_id, patch, actor="local_user") -> DocumentRead
    mark_supersedes(project_id, superseding_id, superseded_id, actor="local_user") -> None

Every write emits an audit event via the shared transaction (Playbook rule 7).
Source bytes are copied into `data/projects/{project_id}/uploads/` — originals
outside the managed tree are never touched (FR-2.8).
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.domain.enums import DocStatus, EventType
from src.domain.errors import FamilyMismatchError, NotFoundError, ValidationError
from src.domain.ids import new_id
from src.domain.models import DocumentFilters, DocumentPatch, DocumentRead
from src.domain.parsing import parse_filename
from src.infrastructure.file_store import (
    ensure_dir,
    uploads_dir,
    write_bytes_atomic,
)
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    document_versions_insert,
    documents_get,
    documents_insert,
    documents_list,
    documents_patch,
    projects_get,
)
from src.services import audit_service

log = get_logger(__name__)


def _now_iso_utc() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _parse_iso(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def _safe_filename(name: str) -> str:
    """Strip path separators and control characters; preserve extension."""
    clean = re.sub(r"[\x00-\x1f\\/]+", "_", Path(name).name).strip()
    return clean or "unnamed"


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _to_read(row: dict[str, Any]) -> DocumentRead:
    return DocumentRead(
        document_id=row["document_id"],
        project_id=row["project_id"],
        family_id=row.get("family_id"),
        title=row.get("title"),
        filename=row["filename"],
        stored_path=row["stored_path"],
        level=row.get("level"),
        discipline=row.get("discipline"),
        status=DocStatus(row["status"]),
        current_rev=row.get("current_rev"),
        ai_priority=row.get("ai_priority"),
        manual_override=bool(row.get("manual_override") or 0),
        created_at=_parse_iso(row["created_at"]),
        updated_at=_parse_iso(row["updated_at"]),
    )


def _require_project(conn, project_id: str) -> None:
    if projects_get(conn, project_id) is None:
        raise NotFoundError(
            f"Project {project_id!r} not found.", {"field": "project_id"}
        )


def upload_documents(
    project_id: str,
    files: list[tuple[str, bytes]],
    overrides: list[DocumentPatch] | None = None,
    actor: str = "local_user",
) -> list[DocumentRead]:
    """FR-2.1–FR-2.3, FR-2.7, FR-2.8. Writes one audit event per file."""
    if not files:
        raise ValidationError(
            "No files were provided for upload.", {"field": "files"}
        )
    if overrides is not None and len(overrides) != len(files):
        raise ValidationError(
            "overrides length must match files length.",
            {"field": "overrides"},
        )

    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    uploads = uploads_dir(project_id)
    results: list[DocumentRead] = []
    pending_writes: list[tuple[Path, bytes]] = []

    with get_conn() as conn:
        _require_project(conn, project_id)
        ensure_dir(uploads)

        for idx, (raw_name, content) in enumerate(files):
            filename = _safe_filename(raw_name)
            parsed, _ = parse_filename(filename)
            override = overrides[idx] if overrides else None

            # manual overrides take precedence over parsed values
            title = (override.title if override and override.title else parsed.title)
            family_id = (
                override.family_id
                if override and override.family_id
                else parsed.family_id_suggested
            )
            level = override.level if override and override.level else parsed.level
            discipline = (
                override.discipline
                if override and override.discipline
                else parsed.discipline
            )
            revision = (
                override.revision if override and override.revision else parsed.revision
            )
            status_val = (
                override.status.value
                if override and override.status
                else DocStatus.DRAFT.value
            )
            ai_priority = override.ai_priority if override else None
            manual_override = 1 if override and any(
                [
                    override.title,
                    override.family_id,
                    override.level,
                    override.discipline,
                    override.revision,
                    override.status,
                    override.ai_priority,
                ]
            ) else 0

            document_id = new_id("doc")
            stored_path = (uploads / f"{document_id}_{filename}").as_posix()

            # B4 FIX: defer file write until after the DB+audit transaction
            # commits. Path is deterministic from document_id so the DB row
            # can already store it; the bytes follow on a successful commit.
            pending_writes.append((Path(stored_path), content))

            doc_row = {
                "document_id": document_id,
                "project_id": project_id,
                "family_id": family_id,
                "title": title,
                "filename": filename,
                "stored_path": stored_path,
                "level": level,
                "discipline": discipline,
                "status": status_val,
                "current_rev": revision,
                "ai_priority": ai_priority,
                "manual_override": manual_override,
                "created_at": now,
                "updated_at": now,
            }
            documents_insert(conn, doc_row)

            version_row = {
                "version_id": new_id("ver"),
                "document_id": document_id,
                "revision": revision,
                "issue_date": parsed.issue_date.isoformat() if parsed.issue_date else None,
                "upload_date": now,
                "checksum": _sha256_hex(content),
                "notes": None,
            }
            document_versions_insert(conn, version_row)

            audit_service.record(
                event_type=EventType.DOCUMENT_UPLOAD.value,
                project_id=project_id,
                actor=actor,
                payload={
                    "document_id": document_id,
                    "filename": filename,
                    "family_id": family_id,
                    "revision": revision,
                },
                correlation_id=correlation_id,
                conn=conn,
            )
            results.append(_to_read(doc_row))

    # Transaction committed — promote the staged bytes onto disk atomically.
    for final_path, content in pending_writes:
        write_bytes_atomic(final_path, content)

    log.info(
        "document_upload",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "count": len(results),
        },
    )
    return results


def list_documents(
    project_id: str, filters: DocumentFilters | None = None
) -> list[DocumentRead]:
    """FR-2.5 — filter by discipline, status, family, title/filename substring."""
    f = filters or DocumentFilters()
    with get_conn() as conn:
        _require_project(conn, project_id)
        rows = documents_list(
            conn,
            project_id,
            discipline=f.discipline,
            status=f.status.value if f.status else None,
            family_id=f.family_id,
            search=f.search,
            ai_priority=f.ai_priority,
            limit=f.limit,
        )
    return [_to_read(r) for r in rows]


def patch_document(
    project_id: str,
    document_id: str,
    patch: DocumentPatch,
    actor: str = "local_user",
) -> DocumentRead:
    """FR-2.4, FR-2.6 — manual edit; flips manual_override to True."""
    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    fields: dict[str, Any] = {}
    supplied = patch.model_fields_set
    if "title" in supplied:
        fields["title"] = patch.title
    if "family_id" in supplied:
        fields["family_id"] = patch.family_id
    if "revision" in supplied:
        fields["current_rev"] = patch.revision
    if "status" in supplied and patch.status is not None:
        fields["status"] = patch.status.value
    if "level" in supplied:
        fields["level"] = patch.level
    if "discipline" in supplied:
        fields["discipline"] = patch.discipline
    if "ai_priority" in supplied:
        fields["ai_priority"] = patch.ai_priority

    if not fields:
        raise ValidationError(
            "Patch must set at least one field.", {"field": "patch"}
        )

    if any(k != "ai_priority" for k in fields):
        fields["manual_override"] = 1
    fields["updated_at"] = now

    with get_conn() as conn:
        _require_project(conn, project_id)
        row = documents_get(conn, document_id)
        if row is None or row["project_id"] != project_id:
            raise NotFoundError(
                f"Document {document_id!r} not found.",
                {"field": "document_id"},
            )
        documents_patch(conn, document_id, fields)
        updated = documents_get(conn, document_id)
        assert updated is not None
        audit_service.record(
            event_type=EventType.DOCUMENT_PATCH.value,
            project_id=project_id,
            actor=actor,
            payload={"document_id": document_id, "changes": list(fields.keys())},
            correlation_id=correlation_id,
            conn=conn,
        )

    log.info(
        "document_patch",
        extra={"correlation_id": correlation_id, "document_id": document_id},
    )
    return _to_read(updated)


def mark_supersedes(
    project_id: str,
    superseding_id: str,
    superseded_id: str,
    actor: str = "local_user",
) -> None:
    """FR-3.3, FR-3.5 — flip the older doc to Superseded; same family only."""
    if superseding_id == superseded_id:
        raise ValidationError(
            "A document cannot supersede itself.",
            {"field": "document_id"},
        )
    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    with get_conn() as conn:
        _require_project(conn, project_id)
        new_doc = documents_get(conn, superseding_id)
        old_doc = documents_get(conn, superseded_id)
        if new_doc is None or new_doc["project_id"] != project_id:
            raise NotFoundError(
                f"Document {superseding_id!r} not found.",
                {"field": "superseding_id"},
            )
        if old_doc is None or old_doc["project_id"] != project_id:
            raise NotFoundError(
                f"Document {superseded_id!r} not found.",
                {"field": "superseded_id"},
            )
        if (
            new_doc.get("family_id") is None
            or old_doc.get("family_id") is None
            or new_doc["family_id"] != old_doc["family_id"]
        ):
            raise FamilyMismatchError(
                "Cannot mark supersession across different families.",
                {
                    "superseding_family": new_doc.get("family_id"),
                    "superseded_family": old_doc.get("family_id"),
                },
            )
        documents_patch(
            conn,
            superseded_id,
            {"status": DocStatus.SUPERSEDED.value, "updated_at": now},
        )
        audit_service.record(
            event_type=EventType.DOCUMENT_PATCH.value,
            project_id=project_id,
            actor=actor,
            payload={
                "action": "supersede",
                "superseding_id": superseding_id,
                "superseded_id": superseded_id,
                "family_id": new_doc["family_id"],
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    log.info(
        "document_supersede",
        extra={
            "correlation_id": correlation_id,
            "superseding_id": superseding_id,
            "superseded_id": superseded_id,
        },
    )
