"""Weekly project check-in memory.

Stores human-reviewed weekly meeting notes as Markdown files under the project
data folder. Gemma can draft the structure, but this service only saves content
after the UI calls it from an explicit user action.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from src.domain.enums import EventType
from src.domain.errors import NotFoundError, ValidationError
from src.infrastructure.file_store import ensure_dir, project_dir, write_text_atomic
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import projects_get
from src.services import audit_service

log = get_logger(__name__)

_MAX_NOTE_CHARS = 60_000
_MAX_CONTEXT_NOTE_CHARS = 4_000


@dataclass(frozen=True)
class WeeklyNote:
    note_date: date
    path: str
    title: str
    content: str
    created_at: datetime


def _now_iso_utc() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _require_project(conn, project_id: str) -> dict[str, Any]:
    row = projects_get(conn, project_id)
    if row is None:
        raise NotFoundError(
            f"Project {project_id!r} not found.", {"field": "project_id"}
        )
    return row


def _notes_dir(project_id: str) -> Path:
    return project_dir(project_id) / "weekly_checkins"


def _note_path(project_id: str, note_date: date) -> Path:
    return _notes_dir(project_id) / f"{note_date.isoformat()}.md"


def list_notes(project_id: str) -> list[WeeklyNote]:
    """Return saved weekly notes newest first."""
    with get_conn() as conn:
        _require_project(conn, project_id)
    folder = _notes_dir(project_id)
    if not folder.exists():
        return []
    notes = []
    for path in folder.glob("*.md"):
        try:
            note_date = date.fromisoformat(path.stem)
        except ValueError:
            continue
        content = path.read_text(encoding="utf-8")
        notes.append(
            WeeklyNote(
                note_date=note_date,
                path=path.as_posix(),
                title=_title_from_content(content, note_date),
                content=content,
                created_at=datetime.fromtimestamp(path.stat().st_mtime, UTC),
            )
        )
    return sorted(notes, key=lambda note: note.note_date, reverse=True)


def read_note(project_id: str, note_date: date) -> WeeklyNote:
    """Read one weekly note."""
    with get_conn() as conn:
        _require_project(conn, project_id)
    path = _note_path(project_id, note_date)
    if not path.exists():
        raise NotFoundError(
            f"Weekly check-in note {note_date.isoformat()} not found.",
            {"field": "note_date"},
        )
    content = path.read_text(encoding="utf-8")
    return WeeklyNote(
        note_date=note_date,
        path=path.as_posix(),
        title=_title_from_content(content, note_date),
        content=content,
        created_at=datetime.fromtimestamp(path.stat().st_mtime, UTC),
    )


def save_note(
    project_id: str,
    note_date: date,
    markdown: str,
    *,
    actor: str = "local_user",
) -> WeeklyNote:
    """Persist a reviewed weekly Markdown note and audit the save."""
    content = (markdown or "").strip()
    if not content:
        raise ValidationError(
            "Weekly check-in note must not be blank.", {"field": "markdown"}
        )
    if len(content) > _MAX_NOTE_CHARS:
        raise ValidationError(
            "Weekly check-in note is too large.", {"field": "markdown"}
        )
    correlation_id = new_correlation_id()
    with get_conn() as conn:
        _require_project(conn, project_id)
        audit_id = audit_service.record(
            event_type=EventType.WEEKLY_CHECKIN_SAVE.value,
            project_id=project_id,
            actor=actor,
            payload={
                "note_date": note_date.isoformat(),
                "path": _note_path(project_id, note_date).as_posix(),
                "title": _title_from_content(content, note_date),
            },
            correlation_id=correlation_id,
            conn=conn,
        )
    folder = _notes_dir(project_id)
    ensure_dir(folder)
    path = _note_path(project_id, note_date)
    write_text_atomic(path, content + "\n")
    log.info(
        "weekly_checkin_save",
        extra={
            "correlation_id": correlation_id,
            "audit_id": audit_id,
            "project_id": project_id,
            "note_date": note_date.isoformat(),
        },
    )
    return read_note(project_id, note_date)


def build_markdown(
    *,
    note_date: date,
    attendees: str,
    status_update: str,
    upcoming_work: str,
    risks_blockers: str,
    decisions: str,
    reminders: str,
    follow_up_answers: str,
    draft: dict[str, Any] | None = None,
    approved_action_ids: list[str] | None = None,
) -> str:
    """Build the standard Markdown note from reviewed inputs and AI draft."""
    data = draft or {}
    lines = [
        f"# Weekly Check-In - {note_date.isoformat()}",
        "",
        "## Attendees / Context",
        _blank_if_empty(attendees),
        "",
        "## Team Update",
        _blank_if_empty(status_update),
        "",
        "## Upcoming Work",
        _blank_if_empty(upcoming_work),
        "",
        "## Risks / Blockers",
        _blank_if_empty(risks_blockers),
        "",
        "## Decisions",
        _blank_if_empty(decisions),
        "",
        "## Reminders / Things To Remember",
        _blank_if_empty(reminders),
        "",
        "## Gemma Follow-Up Questions",
        _markdown_list(data.get("follow_up_questions")),
        "",
        "## Team Answers",
        _blank_if_empty(follow_up_answers),
        "",
        "## Gemma Weekly Summary",
        _blank_if_empty(data.get("weekly_summary")),
        "",
        "## Gemma Decisions",
        _markdown_list(data.get("decisions")),
        "",
        "## Gemma Risks",
        _markdown_list(data.get("risks")),
        "",
        "## Carry-Over Items",
        _markdown_list(data.get("carry_over_items")),
        "",
        "## Approved Action References",
        _markdown_list(approved_action_ids),
    ]
    return "\n".join(lines).strip() + "\n"


def build_checkin_context(
    project_id: str,
    *,
    current_inputs: dict[str, Any],
    prior_note_limit: int = 6,
) -> dict[str, Any]:
    """Build Gemma context from weekly notes and current project evidence."""
    with get_conn() as conn:
        project = _require_project(conn, project_id)
    notes = list_notes(project_id)[:prior_note_limit]
    from src.services import project_knowledge_service

    sources = project_knowledge_service.collect_sources(
        project_id, include_project_files=False
    )
    source_counts: dict[str, int] = {}
    for source in sources:
        source_counts[source.source_type] = source_counts.get(source.source_type, 0) + 1
    return {
        "project": {
            "project_id": project_id,
            "name": project.get("name"),
        },
        "current_checkin": current_inputs,
        "prior_weekly_notes": [
            {
                "date": note.note_date.isoformat(),
                "title": note.title,
                "content_excerpt": note.content[:_MAX_CONTEXT_NOTE_CHARS],
            }
            for note in notes
        ],
        "project_evidence_counts": source_counts,
        "project_evidence_titles": [
            {"type": source.source_type, "title": source.title}
            for source in sources[:40]
        ],
    }


def _title_from_content(content: str, note_date: date) -> str:
    for line in content.splitlines():
        cleaned = line.strip()
        if cleaned.startswith("#"):
            return cleaned.lstrip("#").strip() or f"Weekly Check-In {note_date}"
    return f"Weekly Check-In {note_date.isoformat()}"


def _blank_if_empty(value: Any) -> str:
    text = str(value or "").strip()
    return text or "_No update recorded._"


def _markdown_list(value: Any) -> str:
    if isinstance(value, str):
        value = [value] if value.strip() else []
    if not isinstance(value, list) or not value:
        return "- None recorded."
    out = []
    for item in value:
        text = str(item or "").strip()
        if not text:
            continue
        text = re.sub(r"\s+", " ", text)
        out.append(f"- {text}")
    return "\n".join(out) if out else "- None recorded."


# ── export_status_docx ────────────────────────────────────────────────────────


def export_status_docx(project_id: str, actor: str = "system") -> Path:
    """Build a weekly status DOCX and return its path.

    Emits STATUS_REPORT_EXPORT audit event in the same transaction.
    """
    import json
    from datetime import UTC, datetime, timedelta

    import sqlalchemy as sa
    from docx import Document
    from docx.shared import Pt

    from src import config
    from src.infrastructure.file_store import output_dir
    from src.persistence.schema import (
        audit_events,
        defects,
        equipment_conflict_records,
        projects,
        rfis,
    )
    from src.services import canonical_equipment_service

    # Query project name
    with get_conn() as conn:
        project_row = projects_get(conn, project_id)
        if project_row is None:
            raise NotFoundError(
                f"Project {project_id!r} not found.", {"field": "project_id"}
            )
        project_name = project_row.get("name", project_id)

    # Get latest weekly check-in file
    notes_dir = _notes_dir(project_id)
    checkin_text = "No weekly check-in recorded this week."
    if notes_dir.exists():
        md_files = sorted(notes_dir.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
        if md_files:
            checkin_text = md_files[0].read_text(encoding="utf-8")

    # Query open RFIs
    with get_conn() as conn:
        rfi_rows = conn.execute(
            sa.select(rfis).where(
                rfis.c.project_id == project_id,
                rfis.c.closed_date.is_(None),
            ).order_by(rfis.c.raised_date.desc())
        ).mappings().all()
        rfi_list = [dict(r) for r in rfi_rows]

    # Query open defects
    with get_conn() as conn:
        defect_rows = conn.execute(
            sa.select(defects).where(
                defects.c.project_id == project_id,
                defects.c.closed_date.is_(None),
            ).order_by(defects.c.severity.desc(), defects.c.raised_date.desc())
        ).mappings().all()
        defect_list = [dict(r) for r in defect_rows]

    # Get open equipment conflicts
    conflicts = canonical_equipment_service.get_open_conflicts(project_id)

    # Query most recent procurement_plan for cashflow
    cashflow_items = []
    with get_conn() as conn:
        plan_events = conn.execute(
            sa.select(audit_events).where(
                audit_events.c.project_id == project_id,
                audit_events.c.event_type == "procurement_plan",
            ).order_by(audit_events.c.occurred_at.desc()).limit(1)
        ).mappings().all()

    if plan_events:
        payload_json = plan_events[0].get("payload_json")
        if payload_json:
            try:
                payload = json.loads(payload_json)
                items = payload.get("items", [])
                today = datetime.now(UTC).date()
                in_90 = today + timedelta(days=90)
                for item in items:
                    need_date_str = item.get("need_date")
                    if need_date_str:
                        try:
                            need_date = date.fromisoformat(need_date_str)
                            if today <= need_date <= in_90:
                                cashflow_items.append(item)
                        except (ValueError, TypeError):
                            pass
            except (json.JSONDecodeError, KeyError):
                pass

    # Build DOCX
    doc = Document()

    # Title page
    title_para = doc.add_heading(f"Weekly Status Report — {project_name}", level=0)
    gen_date = datetime.now(UTC).date().strftime("%d/%m/%Y")
    doc.add_paragraph(f"Generated {gen_date}")
    doc.add_paragraph("")

    # Section 1: Weekly Check-In
    doc.add_heading("Weekly Check-In Note", level=1)
    for line in checkin_text.split("\n"):
        line = line.strip()
        if line.startswith("##"):
            doc.add_heading(line.lstrip("#").strip(), level=2)
        elif line.startswith("#"):
            continue  # Skip main title
        elif line:
            doc.add_paragraph(line)

    # Section 2: Open RFIs
    doc.add_heading("Open RFIs", level=1)
    doc.add_paragraph(f"Total open: {len(rfi_list)}")

    # Top 5 overdue RFIs
    today = datetime.now(UTC).date()
    overdue = [r for r in rfi_list if r.get("response_due_date") and date.fromisoformat(r["response_due_date"]) < today][:5]
    if overdue:
        table = doc.add_table(rows=1, cols=3)
        table.style = "Light Grid Accent 1"
        hdr_cells = table.rows[0].cells
        hdr_cells[0].text = "RFI #"
        hdr_cells[1].text = "Title"
        hdr_cells[2].text = "Due Date"
        for rfi in overdue:
            row_cells = table.add_row().cells
            row_cells[0].text = str(rfi.get("number") or "-")
            row_cells[1].text = str(rfi.get("title") or "-")[:80]
            row_cells[2].text = str(rfi.get("response_due_date") or "-")
    else:
        doc.add_paragraph("No overdue RFIs.")

    # Section 3: Open Defects
    doc.add_heading("Open Defects", level=1)
    doc.add_paragraph(f"Total open: {len(defect_list)}")

    # Top 5 critical/high defects
    critical_high = [d for d in defect_list if d.get("severity") in ("Critical", "High")][:5]
    if critical_high:
        table = doc.add_table(rows=1, cols=3)
        table.style = "Light Grid Accent 1"
        hdr_cells = table.rows[0].cells
        hdr_cells[0].text = "Defect ID"
        hdr_cells[1].text = "Description"
        hdr_cells[2].text = "Severity"
        for defect in critical_high:
            row_cells = table.add_row().cells
            row_cells[0].text = str(defect.get("defect_id") or "-")[:20]
            row_cells[1].text = str(defect.get("description") or "-")[:60]
            row_cells[2].text = str(defect.get("severity") or "-")
    else:
        doc.add_paragraph("No critical or high defects.")

    # Section 4: Procurement
    doc.add_heading("Procurement — Upcoming Items", level=1)
    if cashflow_items:
        table = doc.add_table(rows=1, cols=3)
        table.style = "Light Grid Accent 1"
        hdr_cells = table.rows[0].cells
        hdr_cells[0].text = "Need Date"
        hdr_cells[1].text = "Item Name"
        hdr_cells[2].text = "Total Cost"
        for item in cashflow_items[:10]:
            row_cells = table.add_row().cells
            row_cells[0].text = str(item.get("need_date") or "-")
            row_cells[1].text = str(item.get("item_name") or "-")[:60]
            cost = item.get("total_cost")
            row_cells[2].text = f"${cost}" if cost else "-"
    else:
        doc.add_paragraph("No procurement items due in next 90 days.")

    # Section 5: Equipment Conflicts
    doc.add_heading("Equipment Conflicts", level=1)
    doc.add_paragraph(f"Open conflicts: {len(conflicts)}")
    if conflicts:
        table = doc.add_table(rows=1, cols=3)
        table.style = "Light Grid Accent 1"
        hdr_cells = table.rows[0].cells
        hdr_cells[0].text = "Tag"
        hdr_cells[1].text = "Attribute"
        hdr_cells[2].text = "Detected"
        for conflict in conflicts[:5]:
            row_cells = table.add_row().cells
            row_cells[0].text = str(conflict.get("equipment_tag") or "-")
            row_cells[1].text = str(conflict.get("attribute_name") or "-")
            detected = conflict.get("detected_at") or "-"
            row_cells[2].text = str(detected)[:10]
    else:
        doc.add_paragraph("No open equipment conflicts.")

    # Footer text (simple)
    doc.add_paragraph("")
    doc.add_paragraph("Generated by DocSync Scheduler — draft only, not for distribution", style="Normal")

    # Save file
    out_dir = Path(config.settings.outputs_dir) / "status_reports" / project_id
    out_dir.mkdir(parents=True, exist_ok=True)
    output_path = out_dir / f"{datetime.now(UTC).date().isoformat()}_status.docx"
    doc.save(output_path)

    # Emit audit event
    with get_conn() as conn:
        audit_service.record(
            event_type=EventType.STATUS_REPORT_EXPORT.value,
            project_id=project_id,
            actor=actor,
            payload={
                "output_path": str(output_path),
                "sections": ["checkin", "rfis", "defects", "procurement", "conflicts"],
            },
            conn=conn,
        )

    return output_path
