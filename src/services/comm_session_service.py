"""Commissioning / ITP template library and fill-session service.

Public API (all functions are the surface — no class wrapper):

  Template management
  -------------------
  seed_builtin_templates()            -> None   (idempotent)
  list_templates(project_id=None)     -> list[dict]
  create_template(project_id, ...)    -> str    (template_id)
  get_template(template_id)           -> dict   (with items list)
  clone_template(template_id, project_id, new_name) -> str
  add_template_item(template_id, item_data) -> str (item_id)
  update_template_item(item_id, patch)      -> None
  delete_template_item(item_id)             -> None
  reorder_items(template_id, ordered_ids)   -> None

  Session management
  ------------------
  create_session(project_id, template_id, area_or_system, technician) -> str
  list_sessions(project_id)           -> list[dict]
  get_session(session_id)             -> dict   (with items + results + uploads)
  save_result(session_id, item_id, result_type, measured_value, comment) -> None
  complete_session(session_id)        -> None

  Attachments
  -----------
  upload_attachment(session_id, filename, file_bytes, label, category) -> str
  delete_attachment(upload_id)        -> None

  Export
  ------
  export_docx(session_id)  -> bytes   (filled checklist as .docx)
  export_zip(session_id)   -> bytes   (docx + all uploaded attachments as .zip)
"""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, insert, select, update

from src.domain.enums import EventType
from src.domain.errors import NotFoundError, ValidationError
from src.domain.ids import new_id
from src.infrastructure.comm_templates_builtin import (
    BUILTIN_TEMPLATES,
    CHECKPOINT_TYPES,
    RESULT_TYPES,
    UPLOAD_CATEGORIES,
)
from src.infrastructure.file_store import ensure_dir
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.schema import (
    comm_session_results,
    comm_session_uploads,
    comm_sessions,
    comm_template_items,
    comm_templates,
    projects,
)
from src.services import audit_service

log = get_logger(__name__)

_CATEGORY_COLOURS: dict[str, str] = {
    "pre_commissioning": "4A90D9",
    "mechanical":        "E67E22",
    "electrical":        "8E44AD",
    "controls":          "27AE60",
    "performance":       "2980B9",
    "safety":            "C0392B",
    "certificates":      "7F8C8D",
    "general":           "95A5A6",
}

_RESULT_COLOURS: dict[str, str] = {
    "Pass":    "27AE60",
    "Fail":    "C0392B",
    "N/A":     "7F8C8D",
    "Comment": "2980B9",
}


def _now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _require_project(conn, project_id: str) -> None:
    row = conn.execute(
        select(projects.c.project_id).where(projects.c.project_id == project_id)
    ).fetchone()
    if row is None:
        raise NotFoundError(
            f"Project {project_id!r} not found.", {"field": "project_id"}
        )


def _require_template(conn, template_id: str) -> dict:
    row = conn.execute(
        select(comm_templates).where(comm_templates.c.template_id == template_id)
    ).mappings().fetchone()
    if row is None:
        raise NotFoundError(
            f"Template {template_id!r} not found.", {"field": "template_id"}
        )
    return dict(row)


def _require_session(conn, session_id: str) -> dict:
    row = conn.execute(
        select(comm_sessions).where(comm_sessions.c.session_id == session_id)
    ).mappings().fetchone()
    if row is None:
        raise NotFoundError(
            f"Session {session_id!r} not found.", {"field": "session_id"}
        )
    return dict(row)


# ---------------------------------------------------------------------------
# Template management
# ---------------------------------------------------------------------------

def seed_builtin_templates() -> None:
    """Insert built-in templates once. Safe to call on every page load."""
    with get_conn() as conn:
        existing_names = {
            row[0]
            for row in conn.execute(
                select(comm_templates.c.name).where(
                    comm_templates.c.is_builtin == 1
                )
            )
        }
        for tpl in BUILTIN_TEMPLATES:
            if tpl["name"] in existing_names:
                continue
            tpl_id = new_id("ctpl")
            conn.execute(
                insert(comm_templates).values(
                    template_id=tpl_id,
                    name=tpl["name"],
                    equipment_type=tpl["equipment_type"],
                    description=tpl.get("description"),
                    is_builtin=1,
                    project_id=None,
                    created_at=_now_iso(),
                )
            )
            for idx, item in enumerate(tpl["items"]):
                conn.execute(
                    insert(comm_template_items).values(
                        item_id=new_id("citem"),
                        template_id=tpl_id,
                        sort_order=idx,
                        label=item["label"],
                        category=item.get("category", "general"),
                        required=1 if item.get("required", True) else 0,
                        checkpoint_type=item.get("checkpoint_type", "pass_fail"),
                        expected_value=item.get("expected_value"),
                        notes=item.get("notes"),
                    )
                )


def list_templates(project_id: str | None = None) -> list[dict]:
    """Return all builtin templates + templates owned by project_id."""
    with get_conn() as conn:
        q = select(comm_templates).order_by(
            comm_templates.c.is_builtin.desc(),
            comm_templates.c.equipment_type,
            comm_templates.c.name,
        )
        rows = conn.execute(q).mappings().fetchall()
        result = []
        for row in rows:
            d = dict(row)
            if d["is_builtin"] or (project_id and d["project_id"] == project_id):
                # Count items
                cnt = conn.execute(
                    select(comm_template_items).where(
                        comm_template_items.c.template_id == d["template_id"]
                    )
                ).fetchall()
                d["item_count"] = len(cnt)
                result.append(d)
        return result


def get_template(template_id: str) -> dict:
    """Return template dict with an ``items`` key."""
    with get_conn() as conn:
        tpl = _require_template(conn, template_id)
        items = conn.execute(
            select(comm_template_items)
            .where(comm_template_items.c.template_id == template_id)
            .order_by(comm_template_items.c.sort_order)
        ).mappings().fetchall()
        tpl["items"] = [dict(r) for r in items]
        return tpl


def create_template(
    project_id: str,
    name: str,
    equipment_type: str = "",
    description: str = "",
    items: list[dict] | None = None,
) -> str:
    """Create a user-defined template under project_id. Returns template_id."""
    if not name.strip():
        raise ValidationError("Template name must not be empty.", {"field": "name"})
    correlation_id = new_correlation_id()
    tpl_id = new_id("ctpl")
    now = _now_iso()
    with get_conn() as conn:
        _require_project(conn, project_id)
        conn.execute(
            insert(comm_templates).values(
                template_id=tpl_id,
                name=name.strip(),
                equipment_type=equipment_type.strip() or None,
                description=description.strip() or None,
                is_builtin=0,
                project_id=project_id,
                created_at=now,
            )
        )
        for idx, item in enumerate(items or []):
            cktype = item.get("checkpoint_type", "pass_fail")
            if cktype not in CHECKPOINT_TYPES:
                raise ValidationError(
                    f"Item {idx}: checkpoint_type must be one of {CHECKPOINT_TYPES}.",
                    {"field": "checkpoint_type", "item_index": idx},
                )
            conn.execute(
                insert(comm_template_items).values(
                    item_id=new_id("citem"),
                    template_id=tpl_id,
                    sort_order=idx,
                    label=item.get("label", "").strip(),
                    category=item.get("category", "general"),
                    required=1 if item.get("required", True) else 0,
                    checkpoint_type=cktype,
                    expected_value=item.get("expected_value"),
                    notes=item.get("notes"),
                )
            )
        audit_service.record(
            event_type=EventType.COMM_TEMPLATE_CREATE,
            project_id=project_id,
            actor="local_user",
            payload={"template_id": tpl_id, "name": name},
            correlation_id=correlation_id,
            conn=conn,
        )
    log.info(
        "comm_template_create",
        extra={"project_id": project_id, "template_id": tpl_id},
    )
    return tpl_id


def clone_template(template_id: str, project_id: str, new_name: str) -> str:
    """Copy a template (builtin or other) into project_id as a custom template."""
    src = get_template(template_id)
    return create_template(
        project_id=project_id,
        name=new_name.strip() or f"{src['name']} (copy)",
        equipment_type=src.get("equipment_type") or "",
        description=src.get("description") or "",
        items=src["items"],
    )


def add_template_item(template_id: str, item_data: dict) -> str:
    """Append a checkpoint item to a template. Returns item_id."""
    if not item_data.get("label", "").strip():
        raise ValidationError("Item label must not be empty.", {"field": "label"})
    cktype = item_data.get("checkpoint_type", "pass_fail")
    if cktype not in CHECKPOINT_TYPES:
        raise ValidationError(
            f"checkpoint_type must be one of {CHECKPOINT_TYPES}.",
            {"field": "checkpoint_type"},
        )
    item_id = new_id("citem")
    with get_conn() as conn:
        _require_template(conn, template_id)
        # Max sort_order
        max_order = conn.execute(
            select(comm_template_items.c.sort_order)
            .where(comm_template_items.c.template_id == template_id)
            .order_by(comm_template_items.c.sort_order.desc())
            .limit(1)
        ).scalar() or 0
        conn.execute(
            insert(comm_template_items).values(
                item_id=item_id,
                template_id=template_id,
                sort_order=max_order + 1,
                label=item_data["label"].strip(),
                category=item_data.get("category", "general"),
                required=1 if item_data.get("required", True) else 0,
                checkpoint_type=cktype,
                expected_value=item_data.get("expected_value"),
                notes=item_data.get("notes"),
            )
        )
    return item_id


def update_template_item(item_id: str, patch: dict) -> None:
    with get_conn() as conn:
        row = conn.execute(
            select(comm_template_items).where(
                comm_template_items.c.item_id == item_id
            )
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Item {item_id!r} not found.", {"field": "item_id"})
        updates: dict[str, Any] = {}
        if "label" in patch:
            updates["label"] = patch["label"].strip()
        if "category" in patch:
            updates["category"] = patch["category"]
        if "required" in patch:
            updates["required"] = 1 if patch["required"] else 0
        if "checkpoint_type" in patch:
            updates["checkpoint_type"] = patch["checkpoint_type"]
        if "expected_value" in patch:
            updates["expected_value"] = patch["expected_value"]
        if "notes" in patch:
            updates["notes"] = patch["notes"]
        if updates:
            conn.execute(
                update(comm_template_items)
                .where(comm_template_items.c.item_id == item_id)
                .values(**updates)
            )


def delete_template_item(item_id: str) -> None:
    with get_conn() as conn:
        conn.execute(
            delete(comm_template_items).where(
                comm_template_items.c.item_id == item_id
            )
        )


def reorder_items(template_id: str, ordered_ids: list[str]) -> None:
    with get_conn() as conn:
        for idx, iid in enumerate(ordered_ids):
            conn.execute(
                update(comm_template_items)
                .where(
                    (comm_template_items.c.item_id == iid)
                    & (comm_template_items.c.template_id == template_id)
                )
                .values(sort_order=idx)
            )


# ---------------------------------------------------------------------------
# Session management
# ---------------------------------------------------------------------------

def create_session(
    project_id: str,
    template_id: str,
    area_or_system: str,
    technician: str = "",
    actor: str = "local_user",
) -> str:
    """Start a new fill session. Returns session_id."""
    if not area_or_system.strip():
        raise ValidationError(
            "area_or_system must not be empty.", {"field": "area_or_system"}
        )
    correlation_id = new_correlation_id()
    session_id = new_id("csess")
    now = _now_iso()
    with get_conn() as conn:
        _require_project(conn, project_id)
        _require_template(conn, template_id)
        conn.execute(
            insert(comm_sessions).values(
                session_id=session_id,
                project_id=project_id,
                template_id=template_id,
                area_or_system=area_or_system.strip(),
                technician=technician.strip() or None,
                status="draft",
                created_at=now,
                completed_at=None,
            )
        )
        audit_service.record(
            event_type=EventType.COMM_SESSION_CREATE,
            project_id=project_id,
            actor=actor,
            payload={
                "session_id": session_id,
                "template_id": template_id,
                "area_or_system": area_or_system,
            },
            correlation_id=correlation_id,
            conn=conn,
        )
    log.info(
        "comm_session_create",
        extra={
            "project_id": project_id,
            "session_id": session_id,
            "template_id": template_id,
        },
    )
    return session_id


def list_sessions(project_id: str) -> list[dict]:
    """List all sessions for a project, most recent first."""
    with get_conn() as conn:
        rows = conn.execute(
            select(comm_sessions)
            .where(comm_sessions.c.project_id == project_id)
            .order_by(comm_sessions.c.created_at.desc())
        ).mappings().fetchall()
        result = []
        for row in rows:
            d = dict(row)
            # Attach template name
            tpl = conn.execute(
                select(comm_templates.c.name, comm_templates.c.equipment_type)
                .where(comm_templates.c.template_id == d["template_id"])
            ).fetchone()
            d["template_name"] = tpl[0] if tpl else "(unknown)"
            d["equipment_type"] = tpl[1] if tpl else None
            # Result counts
            results = conn.execute(
                select(comm_session_results.c.result_type)
                .where(comm_session_results.c.session_id == d["session_id"])
            ).fetchall()
            d["filled_count"] = len(results)
            # Template item count
            item_cnt = conn.execute(
                select(comm_template_items.c.item_id)
                .where(comm_template_items.c.template_id == d["template_id"])
            ).fetchall()
            d["total_items"] = len(item_cnt)
            result.append(d)
        return result


def get_session(session_id: str) -> dict:
    """Return session with template items merged with recorded results."""
    with get_conn() as conn:
        sess = _require_session(conn, session_id)
        tpl = _require_template(conn, sess["template_id"])
        items = conn.execute(
            select(comm_template_items)
            .where(comm_template_items.c.template_id == sess["template_id"])
            .order_by(comm_template_items.c.sort_order)
        ).mappings().fetchall()
        results_raw = conn.execute(
            select(comm_session_results)
            .where(comm_session_results.c.session_id == session_id)
        ).mappings().fetchall()
        results_by_item = {r["item_id"]: dict(r) for r in results_raw}
        uploads = conn.execute(
            select(comm_session_uploads)
            .where(comm_session_uploads.c.session_id == session_id)
            .order_by(comm_session_uploads.c.created_at)
        ).mappings().fetchall()
        merged_items = []
        for item in items:
            d = dict(item)
            res = results_by_item.get(item["item_id"])
            d["result_type"] = res["result_type"] if res else None
            d["measured_value"] = res["measured_value"] if res else None
            d["comment"] = res["comment"] if res else None
            d["result_id"] = res["result_id"] if res else None
            merged_items.append(d)
        sess["template_name"] = tpl["name"]
        sess["equipment_type"] = tpl["equipment_type"]
        sess["items"] = merged_items
        sess["uploads"] = [dict(u) for u in uploads]
        return sess


def save_result(
    session_id: str,
    item_id: str,
    result_type: str | None,
    measured_value: str | None = None,
    comment: str | None = None,
) -> None:
    """Upsert a result for one checklist item."""
    if result_type and result_type not in RESULT_TYPES:
        raise ValidationError(
            f"result_type must be one of {RESULT_TYPES}.",
            {"field": "result_type"},
        )
    now = _now_iso()
    with get_conn() as conn:
        _require_session(conn, session_id)
        existing = conn.execute(
            select(comm_session_results.c.result_id)
            .where(
                (comm_session_results.c.session_id == session_id)
                & (comm_session_results.c.item_id == item_id)
            )
        ).scalar()
        if existing:
            conn.execute(
                update(comm_session_results)
                .where(comm_session_results.c.result_id == existing)
                .values(
                    result_type=result_type,
                    measured_value=measured_value,
                    comment=comment,
                    recorded_at=now,
                )
            )
        else:
            conn.execute(
                insert(comm_session_results).values(
                    result_id=new_id("cres"),
                    session_id=session_id,
                    item_id=item_id,
                    result_type=result_type,
                    measured_value=measured_value,
                    comment=comment,
                    recorded_at=now,
                )
            )


def complete_session(session_id: str, actor: str = "local_user") -> None:
    """Mark a session as complete and emit audit event."""
    correlation_id = new_correlation_id()
    now = _now_iso()
    with get_conn() as conn:
        sess = _require_session(conn, session_id)
        conn.execute(
            update(comm_sessions)
            .where(comm_sessions.c.session_id == session_id)
            .values(status="complete", completed_at=now)
        )
        audit_service.record(
            event_type=EventType.COMM_SESSION_COMPLETE,
            project_id=sess["project_id"],
            actor=actor,
            payload={"session_id": session_id},
            correlation_id=correlation_id,
            conn=conn,
        )


# ---------------------------------------------------------------------------
# Attachments
# ---------------------------------------------------------------------------

def upload_attachment(
    session_id: str,
    filename: str,
    file_bytes: bytes,
    label: str = "",
    category: str = "certificates",
    item_id: str | None = None,
    actor: str = "local_user",
) -> str:
    """Save a supporting document and attach it to the session. Returns upload_id."""
    if category not in UPLOAD_CATEGORIES:
        category = "other"
    upload_id = new_id("cupl")
    now = _now_iso()
    correlation_id = new_correlation_id()
    with get_conn() as conn:
        sess = _require_session(conn, session_id)
        project_id = sess["project_id"]
        # Persist file to data/projects/{pid}/comm_uploads/{session_id}/
        from src import config
        upload_dir = (
            Path(config.settings.data_dir)
            / "projects"
            / project_id
            / "comm_uploads"
            / session_id
        )
        ensure_dir(upload_dir)
        # Disambiguate filename clashes
        target = upload_dir / filename
        n = 1
        while target.exists():
            stem = Path(filename).stem
            suffix = Path(filename).suffix
            target = upload_dir / f"{stem}_{n}{suffix}"
            n += 1
        target.write_bytes(file_bytes)
        conn.execute(
            insert(comm_session_uploads).values(
                upload_id=upload_id,
                session_id=session_id,
                filename=target.name,
                stored_path=str(target),
                label=label.strip() or None,
                category=category,
                item_id=item_id or None,
                created_at=now,
            )
        )
        audit_service.record(
            event_type=EventType.COMM_SESSION_UPLOAD,
            project_id=project_id,
            actor=actor,
            payload={
                "session_id": session_id,
                "upload_id": upload_id,
                "filename": target.name,
                "category": category,
            },
            correlation_id=correlation_id,
            conn=conn,
        )
    return upload_id


def list_attachments_for_item(session_id: str, item_id: str) -> list[dict]:
    """Return all uploads that are linked to a specific checklist item."""
    with get_conn() as conn:
        rows = conn.execute(
            select(comm_session_uploads)
            .where(
                comm_session_uploads.c.session_id == session_id,
                comm_session_uploads.c.item_id == item_id,
            )
            .order_by(comm_session_uploads.c.created_at)
        ).mappings().fetchall()
    return [dict(r) for r in rows]


def delete_attachment(upload_id: str) -> None:
    with get_conn() as conn:
        row = conn.execute(
            select(comm_session_uploads).where(
                comm_session_uploads.c.upload_id == upload_id
            )
        ).mappings().fetchone()
        if row:
            p = Path(row["stored_path"])
            if p.exists():
                p.unlink(missing_ok=True)
            conn.execute(
                delete(comm_session_uploads).where(
                    comm_session_uploads.c.upload_id == upload_id
                )
            )


# ---------------------------------------------------------------------------
# DOCX export
# ---------------------------------------------------------------------------

def export_docx(session_id: str) -> bytes:
    """Generate a filled ITP checklist as a .docx and return the raw bytes."""
    try:
        from docx import Document  # type: ignore
        from docx.shared import Pt, RGBColor, Inches  # type: ignore
        from docx.enum.text import WD_ALIGN_PARAGRAPH  # type: ignore
        from docx.oxml.ns import qn  # type: ignore
        from docx.oxml import OxmlElement  # type: ignore
    except ImportError:
        # Fallback: return a UTF-8 plain-text representation
        return _export_text_fallback(session_id).encode("utf-8")

    sess = get_session(session_id)
    doc = Document()

    # --- Page layout (Letter 8.5" × 11", 1" margins → 6.5" content width) ---
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)

    # --- Title ---
    title_para = doc.add_paragraph()
    title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title_para.add_run("Commissioning / ITP Checklist")
    run.bold = True
    run.font.size = Pt(16)

    # --- Header info table ---
    info_table = doc.add_table(rows=3, cols=4)
    info_table.style = "Table Grid"
    info_data = [
        ("Template:", sess.get("template_name", ""), "Equipment:", sess.get("equipment_type", "")),
        ("Area / System:", sess.get("area_or_system", ""), "Technician:", sess.get("technician") or ""),
        ("Status:", sess.get("status", "").title(), "Date:", sess.get("created_at", "")[:10]),
    ]
    for row_idx, (k1, v1, k2, v2) in enumerate(info_data):
        cells = info_table.rows[row_idx].cells
        for c, txt in zip(cells, (k1, v1, k2, v2)):
            c.text = txt
            c.paragraphs[0].runs[0].bold = (txt in (k1, k2))

    doc.add_paragraph()  # spacer

    # --- Stats banner ---
    items = sess["items"]
    pass_c = sum(1 for i in items if i.get("result_type") == "Pass")
    fail_c = sum(1 for i in items if i.get("result_type") == "Fail")
    na_c = sum(1 for i in items if i.get("result_type") == "N/A")
    pend_c = sum(1 for i in items if not i.get("result_type"))
    banner = doc.add_paragraph()
    for label, value, colour_hex in [
        ("PASS", pass_c, "27AE60"),
        ("  FAIL", fail_c, "C0392B"),
        ("  N/A", na_c, "7F8C8D"),
        ("  PENDING", pend_c, "E67E22"),
    ]:
        run = banner.add_run(f"{label}: {value}")
        run.bold = True
        r, g, b = tuple(int(colour_hex[i:i+2], 16) for i in (0, 2, 4))
        run.font.color.rgb = RGBColor(r, g, b)

    doc.add_paragraph()

    # --- Checklist table (fits 6.5" content width: 2.5+0.5+0.7+0.6+1.0+1.2=6.5") ---
    col_widths = [Inches(2.5), Inches(0.5), Inches(0.7), Inches(0.6), Inches(1.0), Inches(1.2)]
    headers = ["Checkpoint", "Req'd", "Type", "Result", "Measured Value", "Comment"]
    tbl = doc.add_table(rows=1, cols=6)
    tbl.style = "Table Grid"

    # Header row
    hdr_cells = tbl.rows[0].cells
    for i, (cell, header) in enumerate(zip(hdr_cells, headers)):
        cell.text = header
        cell.width = col_widths[i]
        run = cell.paragraphs[0].runs[0]
        run.bold = True
        run.font.size = Pt(9)
        # Blue background for header
        tc = cell._tc
        tcp = tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:fill"), "2C3E50")
        shd.set(qn("w:color"), "FFFFFF")
        shd.set(qn("w:val"), "clear")
        tcp.append(shd)
        run.font.color.rgb = RGBColor(255, 255, 255)

    # Group by category
    prev_category = None
    for item in items:
        cat = item.get("category", "general")
        if cat != prev_category:
            # Category header row
            cat_row = tbl.add_row()
            merged = cat_row.cells[0].merge(cat_row.cells[-1])
            merged.text = cat.replace("_", " ").title()
            run = merged.paragraphs[0].runs[0]
            run.bold = True
            run.font.size = Pt(8)
            cat_colour = _CATEGORY_COLOURS.get(cat, "95A5A6")
            tc = merged._tc
            tcp = tc.get_or_add_tcPr()
            shd = OxmlElement("w:shd")
            shd.set(qn("w:fill"), cat_colour)
            shd.set(qn("w:val"), "clear")
            tcp.append(shd)
            run.font.color.rgb = RGBColor(255, 255, 255)
            prev_category = cat

        data_row = tbl.add_row()
        cells = data_row.cells
        result = item.get("result_type")
        result_colour = _RESULT_COLOURS.get(result or "", "000000") if result else None

        def _set_cell(cell, text: str, width, bold: bool = False) -> None:
            cell.text = str(text)
            cell.width = width
            run = cell.paragraphs[0].runs[0]
            run.font.size = Pt(8)
            run.bold = bold

        _set_cell(cells[0], item["label"], col_widths[0])
        _set_cell(cells[1], "Yes" if item.get("required") else "No", col_widths[1])
        _set_cell(cells[2], item.get("checkpoint_type", "").replace("_", " ").title(), col_widths[2])

        # Result cell — set text then style existing run (avoids duplicate runs)
        cells[3].text = result or "—"
        cells[3].width = col_widths[3]
        result_run = cells[3].paragraphs[0].runs[0]
        result_run.bold = bool(result)
        result_run.font.size = Pt(8)
        if result_colour and result:
            r, g, b = tuple(int(result_colour[i:i+2], 16) for i in (0, 2, 4))
            result_run.font.color.rgb = RGBColor(r, g, b)

        _set_cell(cells[4], item.get("measured_value") or "", col_widths[4])
        _set_cell(cells[5], item.get("comment") or "", col_widths[5])

        # Shade failed rows lightly
        if result == "Fail":
            for cell in cells:
                tc = cell._tc
                tcp = tc.get_or_add_tcPr()
                shd = OxmlElement("w:shd")
                shd.set(qn("w:fill"), "FDECEA")
                shd.set(qn("w:val"), "clear")
                tcp.append(shd)

    doc.add_paragraph()

    # --- Uploads index ---
    uploads = sess.get("uploads", [])
    if uploads:
        doc.add_heading("Supporting Documents", level=2)
        up_tbl = doc.add_table(rows=1, cols=3)
        up_tbl.style = "Table Grid"
        for cell, hdr in zip(up_tbl.rows[0].cells, ["Label", "Filename", "Category"]):
            cell.text = hdr
            cell.paragraphs[0].runs[0].bold = True
            cell.paragraphs[0].runs[0].font.size = Pt(9)
        for upl in uploads:
            row = up_tbl.add_row()
            row.cells[0].text = upl.get("label") or ""
            row.cells[1].text = upl.get("filename", "")
            row.cells[2].text = upl.get("category", "")
            for cell in row.cells:
                cell.paragraphs[0].runs[0].font.size = Pt(8)

    doc.add_paragraph()

    # --- Signature block ---
    doc.add_heading("Sign-off", level=2)
    sig_table = doc.add_table(rows=2, cols=3)
    sig_table.style = "Table Grid"
    sig_headers = ["Commissioning Engineer", "Witnessed By (Client)", "Date"]
    for cell, hdr in zip(sig_table.rows[0].cells, sig_headers):
        cell.text = hdr
        cell.paragraphs[0].runs[0].bold = True
        cell.paragraphs[0].runs[0].font.size = Pt(9)
    for cell in sig_table.rows[1].cells:
        cell.text = " " * 40  # blank signature line
        cell.paragraphs[0].runs[0].font.size = Pt(9)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _export_text_fallback(session_id: str) -> str:
    """Plain-text fallback when python-docx is not installed."""
    sess = get_session(session_id)
    lines: list[str] = [
        "COMMISSIONING / ITP CHECKLIST",
        "=" * 60,
        f"Template:       {sess.get('template_name', '')}",
        f"Equipment:      {sess.get('equipment_type', '')}",
        f"Area / System:  {sess.get('area_or_system', '')}",
        f"Technician:     {sess.get('technician') or ''}",
        f"Status:         {sess.get('status', '')}",
        f"Date:           {sess.get('created_at', '')[:10]}",
        "",
    ]
    prev_cat = None
    for item in sess["items"]:
        cat = item.get("category", "general")
        if cat != prev_cat:
            lines += ["", f"--- {cat.replace('_', ' ').upper()} ---", ""]
            prev_cat = cat
        result = item.get("result_type") or "PENDING"
        mval = f"  [{item['measured_value']}]" if item.get("measured_value") else ""
        cmt = f"  // {item['comment']}" if item.get("comment") else ""
        lines.append(
            f"  {'[R]' if item.get('required') else '[ ]'}  "
            f"{item['label']:<60}  {result}{mval}{cmt}"
        )
    uploads = sess.get("uploads", [])
    if uploads:
        lines += ["", "SUPPORTING DOCUMENTS", "-" * 40]
        for u in uploads:
            lines.append(f"  - {u.get('label') or u['filename']}  ({u.get('category', '')})")
    return "\n".join(lines)


def export_zip(session_id: str) -> bytes:
    """Return a ZIP containing the DOCX checklist + all uploaded supporting docs.

    Includes:
    - checklist_{area}.docx           — filled checklist
    - attachments/{filename}          — session-specific uploads (markups, photos)
    - project_certs/{filename}        — project-level calibration certs from
                                        Equipment Attachments page
    """
    sess = get_session(session_id)
    project_id = sess.get("project_id", "")
    area_slug = (
        sess.get("area_or_system", "session")
        .replace(" ", "_")
        .replace("/", "-")[:40]
    )
    docx_bytes = export_docx(session_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"checklist_{area_slug}.docx", docx_bytes)
        # Session-specific attachments (markups, photos, etc.)
        for upl in sess.get("uploads", []):
            path = Path(upl["stored_path"])
            if path.exists():
                zf.write(path, arcname=f"attachments/{upl['filename']}")
        # Project-level calibration certs from Equipment Attachments page
        if project_id:
            try:
                from src.services import equipment_attachment_service as _ea_svc

                for cert in _ea_svc.list(project_id):
                    cert_path = Path(cert.get("stored_path", ""))
                    if cert_path.exists():
                        zf.write(
                            cert_path,
                            arcname=f"project_certs/{cert['filename']}",
                        )
            except Exception:
                pass  # Never let cert bundling crash the export
    buf.seek(0)
    return buf.read()
