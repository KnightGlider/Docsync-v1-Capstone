"""Equipment Attachments service.

Manages project-level calibration certificates and generic supporting documents
that apply across all commissioning checklists (e.g. balometer certs, manometer
certs, method statements).

Per-session specific uploads (markups, photos tied to one checklist run) are
handled by ``comm_session_service.upload_attachment``.

Public API
----------
  list(project_id)                                                     -> list[dict]
  add(project_id, instrument_name, category, cert_number, valid_from,
      expiry_date, filename, file_bytes, notes, actor)                 -> str
  get(attachment_id)                                                   -> dict | None
  delete(attachment_id)                                                -> None
  get_file_bytes(attachment_id)                                        -> bytes | None

Categories
----------
  calibration_cert   — Calibration certificate for a test instrument
  instrument_manual  — Manufacturer's instruction/operation manual
  test_report        — Third-party or lab test report
  method_statement   — Safe work / installation method statement
  other              — Catch-all
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete as _sa_delete
from sqlalchemy import insert, select

from src.domain.ids import new_id
from src.infrastructure.file_store import ensure_dir
from src.persistence.db import get_engine
from src.persistence.schema import equipment_attachments

CATEGORIES = [
    "calibration_cert",
    "instrument_manual",
    "test_report",
    "method_statement",
    "other",
]

CATEGORY_LABELS = {
    "calibration_cert": "Calibration Certificate",
    "instrument_manual": "Instrument Manual",
    "test_report": "Test Report",
    "method_statement": "Method Statement",
    "other": "Other",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _attachment_dir(project_id: str) -> Path:
    from src import config as _cfg

    base = Path(_cfg.settings.data_dir) / "projects" / project_id / "equipment_attachments"
    ensure_dir(base)
    return base


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------


def list(project_id: str) -> list[dict]:
    """Return all attachments for the project, newest first."""
    engine = get_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            select(equipment_attachments)
            .where(equipment_attachments.c.project_id == project_id)
            .order_by(equipment_attachments.c.created_at.desc())
        ).fetchall()
    return [dict(r._mapping) for r in rows]


def get(attachment_id: str) -> dict | None:
    engine = get_engine()
    with engine.connect() as conn:
        row = conn.execute(
            select(equipment_attachments).where(
                equipment_attachments.c.attachment_id == attachment_id
            )
        ).fetchone()
    return dict(row._mapping) if row else None


def get_file_bytes(attachment_id: str) -> bytes | None:
    """Return raw file bytes for the attachment, or None if file is missing."""
    rec = get(attachment_id)
    if not rec:
        return None
    path = Path(rec["stored_path"])
    if not path.exists():
        return None
    return path.read_bytes()


# ---------------------------------------------------------------------------
# Write
# ---------------------------------------------------------------------------


def add(
    project_id: str,
    instrument_name: str,
    category: str = "calibration_cert",
    cert_number: str | None = None,
    valid_from: str | None = None,
    expiry_date: str | None = None,
    filename: str | None = None,
    file_bytes: bytes | None = None,
    notes: str | None = None,
    actor: str = "user",
) -> str:
    """Save an attachment file and create the DB record. Returns attachment_id."""
    if not instrument_name.strip():
        raise ValueError("instrument_name is required")
    if category not in CATEGORIES:
        raise ValueError(f"category must be one of {CATEGORIES}")

    attachment_id = new_id("eatt")
    attach_dir = _attachment_dir(project_id)

    if file_bytes is not None and filename:
        stem = Path(filename).stem
        suffix = Path(filename).suffix
        target = attach_dir / filename
        n = 1
        while target.exists():
            target = attach_dir / f"{stem}_{n}{suffix}"
            n += 1
        target.write_bytes(file_bytes)
        stored_path = str(target)
    else:
        stored_path = ""

    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            insert(equipment_attachments).values(
                attachment_id=attachment_id,
                project_id=project_id,
                instrument_name=instrument_name.strip(),
                category=category,
                cert_number=cert_number or None,
                valid_from=valid_from or None,
                expiry_date=expiry_date or None,
                filename=filename or "",
                stored_path=stored_path,
                notes=notes or None,
                created_at=_now(),
                created_by=actor,
            )
        )
    return attachment_id


def delete(attachment_id: str) -> None:
    """Remove the DB record (and managed file if it exists)."""
    rec = get(attachment_id)
    if not rec:
        return
    # Remove managed file
    if rec.get("stored_path"):
        path = Path(rec["stored_path"])
        if path.exists():
            path.unlink(missing_ok=True)
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            _sa_delete(equipment_attachments).where(
                equipment_attachments.c.attachment_id == attachment_id
            )
        )
