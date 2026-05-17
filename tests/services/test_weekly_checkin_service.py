from __future__ import annotations

from datetime import date

import pytest

from src.domain.errors import NotFoundError
from src.domain.models import ProjectCreate
from src.services import (
    audit_service,
    project_knowledge_service,
    project_service,
    weekly_checkin_service,
)


@pytest.fixture
def project_id(tmp_env, project_base_path):
    project = project_service.create_project(
        ProjectCreate(name="Weekly Test", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return project.project_id


def test_save_weekly_note_writes_markdown_and_audit(project_id, tmp_env):
    markdown = "# Weekly Check-In - 2026-05-10\n\nAHU balance due next week."

    saved = weekly_checkin_service.save_note(
        project_id,
        date(2026, 5, 10),
        markdown,
        actor="tester",
    )

    assert saved.note_date == date(2026, 5, 10)
    assert saved.title == "Weekly Check-In - 2026-05-10"
    assert "AHU balance due next week" in saved.content
    assert (
        tmp_env["data_dir"]
        / "projects"
        / project_id
        / "weekly_checkins"
        / "2026-05-10.md"
    ).exists()
    events = audit_service.list_events(project_id=project_id)
    assert any(
        event.event_type == "weekly_checkin_save"
        and event.payload.get("note_date") == "2026-05-10"
        for event in events
    )


def test_list_notes_newest_first(project_id):
    weekly_checkin_service.save_note(
        project_id, date(2026, 5, 3), "# Older\n\nOld note."
    )
    weekly_checkin_service.save_note(
        project_id, date(2026, 5, 10), "# Newer\n\nNew note."
    )

    notes = weekly_checkin_service.list_notes(project_id)

    assert [note.note_date for note in notes] == [
        date(2026, 5, 10),
        date(2026, 5, 3),
    ]


def test_weekly_note_unknown_project_raises(tmp_env):
    with pytest.raises(NotFoundError):
        weekly_checkin_service.save_note(
            "proj_missing",
            date(2026, 5, 10),
            "# Weekly\n\nMissing project.",
        )


def test_weekly_notes_are_project_knowledge_sources(project_id):
    weekly_checkin_service.save_note(
        project_id,
        date(2026, 5, 10),
        "# Weekly Check-In - 2026-05-10\n\nRemember AHU-LG-08 TAB chase.",
    )

    hits = project_knowledge_service.search(project_id, "AHU-LG-08 TAB")

    assert any(
        hit.source.source_type == "weekly_checkin"
        and "AHU-LG-08" in hit.excerpt
        for hit in hits
    )


def test_build_markdown_has_standard_sections():
    markdown = weekly_checkin_service.build_markdown(
        note_date=date(2026, 5, 10),
        attendees="PM, site lead",
        status_update="Installed AHU pipework.",
        upcoming_work="TAB next week.",
        risks_blockers="Access pending.",
        decisions="Use night shift.",
        reminders="Check balancing report.",
        follow_up_answers="Access permit will be issued Monday.",
        draft={
            "follow_up_questions": ["Was the permit approved?"],
            "weekly_summary": "AHU works progressed.",
            "decisions": ["Night shift agreed."],
            "risks": ["Access remains a risk."],
            "carry_over_items": ["Chase TAB report."],
        },
        approved_action_ids=["action_123"],
    )

    assert "## Gemma Follow-Up Questions" in markdown
    assert "- Was the permit approved?" in markdown
    assert "- action_123" in markdown


# ── export_status_docx ────────────────────────────────────────────────────────


def test_export_status_docx_creates_file(project_id):
    """File is created at the expected path."""
    from src.services import weekly_checkin_service
    out = weekly_checkin_service.export_status_docx(project_id)
    assert out.exists()
    assert out.suffix == ".docx"
    assert out.parent.name == project_id


def test_export_status_docx_emits_audit_event(project_id):
    """STATUS_REPORT_EXPORT event is written."""
    from src.domain.enums import EventType
    from src.services import audit_service, weekly_checkin_service

    weekly_checkin_service.export_status_docx(project_id, actor="test_actor")
    events = audit_service.list_events(
        project_id=project_id, event_types=[EventType.STATUS_REPORT_EXPORT.value]
    )
    assert len(events) == 1
    assert events[0].actor == "test_actor"


def test_export_status_docx_no_checkin_uses_fallback(project_id):
    """No checkins directory → uses fallback string, does not raise."""
    from src.services import weekly_checkin_service
    out = weekly_checkin_service.export_status_docx(project_id)
    assert out.exists()


def test_export_status_docx_includes_rfis(project_id):
    """Open RFIs feed into the document without error."""
    from src.domain.models import RfiCreate
    from src.services import rfi_service, weekly_checkin_service

    rfi_service.create(
        project_id,
        RfiCreate(
            title="Test RFI",
            raised_by="tester",
            raised_date="2026-04-15",
            response_due_date="2026-05-01",
        ),
        actor="tester",
    )
    out = weekly_checkin_service.export_status_docx(project_id)
    assert out.exists()


def test_export_status_docx_is_idempotent(project_id):
    """Calling twice overwrites the file without error."""
    from src.services import weekly_checkin_service
    p1 = weekly_checkin_service.export_status_docx(project_id)
    p2 = weekly_checkin_service.export_status_docx(project_id)
    assert p1 == p2
    assert p2.exists()
