"""Commissioning pack builder — FR-7.

Signatures per API Contract §7:
    build_pack(project_id, req: CommissioningPackRequest, actor) -> CommissioningPackResult
    record_refrigerant(project_id, pack_id, record: RefrigerantRecord, actor) -> str  # record_id

Sequence (Architecture §8.2):
  1. Load checklist template (`item`, `required`, `category`, `notes`).
  2. Resolve each PackAttachment to a real file (register lookup or browse path).
  3. Compute missing required items (FR-7.4).
  4. Create `outputs/packs/{pack_id}/` with the FR-7.5 subfolder tree.
  5. Copy attachments into their category subfolder.
  6. Write `pack_manifest.json` (FR-7.8).
  7. If `merge_pdfs=True`, run `pdf_tools.merge_pdfs` and patch the manifest
     with the skip list.
  8. Insert `commissioning_packs` row.
  9. If `refrigerant_record` provided, insert `commissioning_refrigerant_records`.
 10. Audit `pack_generate`.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.domain.enums import EventType
from src.domain.errors import NotFoundError, ValidationError
from src.domain.ids import new_id
from src.domain.models import (
    CommissioningPackRequest,
    CommissioningPackResult,
    PackAttachment,
    RefrigerantRecord,
)
from src.infrastructure import pdf_tools
from src.infrastructure.checklist import (
    PACK_CATEGORIES,
    ChecklistItem,
    read_checklist,
    sha256_hex,
    write_pack_manifest,
)
from src.infrastructure.file_store import ensure_dir, output_dir, staged_directory
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    commissioning_packs_get,
    commissioning_packs_insert,
    commissioning_refrigerant_insert,
    documents_get,
    projects_get,
)
from src.services import audit_service

log = get_logger(__name__)


def _now_iso_utc() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _require_project(conn, project_id: str) -> dict[str, Any]:
    row = projects_get(conn, project_id)
    if row is None:
        raise NotFoundError(
            f"Project {project_id!r} not found.", {"field": "project_id"}
        )
    return row


def _category_for_item(
    item_label: str | None, items_by_label: dict[str, ChecklistItem]
) -> str:
    """Look up the checklist row's category. Unknown items → 'other'."""
    if item_label and item_label in items_by_label:
        return items_by_label[item_label].category
    return "other"


def _resolve_attachment(
    conn, project_id: str, att: PackAttachment
) -> Path:
    """Resolve a PackAttachment to a file on disk. Raises on unresolvable input."""
    if att.source == "register":
        if not att.document_id:
            raise ValidationError(
                "Register attachment requires document_id.",
                {"field": "document_id"},
            )
        doc = documents_get(conn, att.document_id)
        if doc is None or doc["project_id"] != project_id:
            raise ValidationError(
                f"Document {att.document_id!r} not in project {project_id}.",
                {"field": "document_id"},
            )
        path = Path(doc["stored_path"])
        if not path.exists():
            raise ValidationError(
                f"Document file is missing on disk: {path.name}",
                {"field": "stored_path"},
            )
        return path

    # source == "browse"
    if not att.path:
        raise ValidationError(
            "Browse attachment requires a path.", {"field": "path"}
        )
    path = Path(att.path)
    if not path.exists() or not path.is_file():
        raise ValidationError(
            f"Browse attachment file not found: {path.name}",
            {"field": "path"},
        )
    return path


def _ensure_category_tree(out_dir: Path) -> None:
    for cat in PACK_CATEGORIES:
        ensure_dir(out_dir / cat)


def _copy_attachment(src: Path, out_dir: Path, category: str) -> Path:
    """Copy `src` into the category subfolder. Disambiguates filename clashes."""
    target_dir = out_dir / category
    ensure_dir(target_dir)
    candidate = target_dir / src.name
    n = 1
    while candidate.exists():
        candidate = target_dir / f"{src.stem}_{n}{src.suffix}"
        n += 1
    shutil.copy2(src, candidate)
    return candidate


# --- public API -----------------------------------------------------------


def build_pack(
    project_id: str,
    req: CommissioningPackRequest,
    actor: str = "local_user",
) -> CommissioningPackResult:
    """Generate a commissioning pack folder + manifest. See module docstring."""
    if not req.area_or_system or not req.area_or_system.strip():
        raise ValidationError(
            "area_or_system must not be empty.", {"field": "area_or_system"}
        )

    correlation_id = new_correlation_id()
    pack_id = new_id("pack")
    now_iso = _now_iso_utc()

    checklist = read_checklist(req.checklist_template)
    items_by_label = {item.item: item for item in checklist}

    # B3 FIX: build the entire pack in a sibling temp directory; rename
    # to the final output_dir only after the inner conn block commits. A
    # failed audit/DB write deletes the staging tree and the final pack
    # folder never appears.
    final_out_dir = output_dir("packs", pack_id)

    manifest_files: list[dict[str, Any]] = []
    pdf_paths: list[Path] = []
    items_with_attachments: set[str] = set()
    has_merged = False

    with staged_directory(final_out_dir) as staging:
        _ensure_category_tree(staging)

        with get_conn() as conn:
            _require_project(conn, project_id)
            # Resolve every attachment up front so we fail fast on bad input
            # before any files are written.
            resolved: list[tuple[PackAttachment, Path]] = [
                (att, _resolve_attachment(conn, project_id, att))
                for att in req.attachments
            ]

            for att, src in resolved:
                category = _category_for_item(att.checklist_item, items_by_label)
                copied = _copy_attachment(src, staging, category)
                manifest_files.append(
                    {
                        "item": att.checklist_item,
                        "category": category,
                        "filename": copied.name,
                        "stored_path": copied.relative_to(staging).as_posix(),
                        "source": att.source,
                        "checksum": sha256_hex(copied),
                    }
                )
                if att.checklist_item:
                    items_with_attachments.add(att.checklist_item)
                if copied.suffix.lower() == ".pdf":
                    pdf_paths.append(copied)

            missing_items = [
                it.item
                for it in checklist
                if it.required and it.item not in items_with_attachments
            ]

            merge_skipped: list[dict[str, str]] = []
            if req.merge_pdfs:
                merge_target = staging / "merged.pdf"
                merge_result = pdf_tools.merge_pdfs(pdf_paths, merge_target)
                merge_skipped = list(merge_result.skipped)
                # If non-PDF attachments came in via browse paths, surface them too.
                for _att, src in resolved:
                    if src.suffix.lower() != ".pdf":
                        merge_skipped.append(
                            {"file": src.name, "reason": "non-PDF attachment"}
                        )
                has_merged = merge_result.output_path is not None

            manifest_payload: dict[str, Any] = {
                "pack_id": pack_id,
                "project_id": project_id,
                "area_or_system": req.area_or_system,
                "checklist_template": req.checklist_template,
                "generated_at": now_iso,
                "actor": actor,
                "files": manifest_files,
                "missing_items": missing_items,
                "merge_pdfs": bool(req.merge_pdfs),
                "merged_pdf": "merged.pdf" if has_merged else None,
                "merge_skipped": merge_skipped,
            }
            write_pack_manifest(staging / "pack_manifest.json", manifest_payload)

            commissioning_packs_insert(
                conn,
                {
                    "pack_id": pack_id,
                    "project_id": project_id,
                    "area_or_system": req.area_or_system,
                    "checklist_path": req.checklist_template,
                    "output_path": final_out_dir.as_posix(),
                    "missing_items_json": json.dumps(missing_items),
                    "generated_at": now_iso,
                },
            )

            refrigerant_record_id: str | None = None
            if req.refrigerant_record is not None:
                refrigerant_record_id = _insert_refrigerant(
                    conn, pack_id, req.refrigerant_record
                )

            audit_id = audit_service.record(
                event_type=EventType.PACK_GENERATE.value,
                project_id=project_id,
                actor=actor,
                payload={
                    "pack_id": pack_id,
                    "area_or_system": req.area_or_system,
                    "missing_count": len(missing_items),
                    "attachment_count": len(manifest_files),
                    "merged": has_merged,
                },
                correlation_id=correlation_id,
                conn=conn,
            )

    log.info(
        "pack_generate",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "pack_id": pack_id,
            "missing_count": len(missing_items),
            "attachment_count": len(manifest_files),
        },
    )
    return CommissioningPackResult(
        pack_id=pack_id,
        output_path=final_out_dir.as_posix(),
        merged_pdf=(
            (final_out_dir / "merged.pdf").as_posix() if has_merged else None
        ),
        manifest=(final_out_dir / "pack_manifest.json").as_posix(),
        missing_items=missing_items,
        refrigerant_record_id=refrigerant_record_id,
        audit_id=audit_id,
    )


def record_refrigerant(
    project_id: str,
    pack_id: str,
    record: RefrigerantRecord,
    actor: str = "local_user",
) -> str:
    """FR-7.7 — attach a refrigerant record to an existing pack."""
    correlation_id = new_correlation_id()
    with get_conn() as conn:
        _require_project(conn, project_id)
        pack = commissioning_packs_get(conn, pack_id)
        if pack is None or pack["project_id"] != project_id:
            raise NotFoundError(
                f"Pack {pack_id!r} not found.", {"field": "pack_id"}
            )
        record_id = _insert_refrigerant(conn, pack_id, record)
        audit_service.record(
            event_type=EventType.PACK_REFRIGERANT_RECORD.value,
            project_id=project_id,
            actor=actor,
            payload={
                "action": "refrigerant_record",
                "pack_id": pack_id,
                "record_id": record_id,
            },
            correlation_id=correlation_id,
            conn=conn,
        )
    log.info(
        "pack_refrigerant",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "pack_id": pack_id,
            "record_id": record_id,
        },
    )
    return record_id


# --- internal helpers ------------------------------------------------------


def _insert_refrigerant(
    conn, pack_id: str, record: RefrigerantRecord
) -> str:
    record_id = new_id("rec")
    commissioning_refrigerant_insert(
        conn,
        {
            "record_id": record_id,
            "pack_id": pack_id,
            "refrigerant_type": record.refrigerant_type,
            "charge_kg": float(record.charge_kg),
            "arc_licence_no": record.arc_licence_no,
            "technician_name": record.technician_name,
            "record_date": record.record_date.isoformat(),
        },
    )
    return record_id


