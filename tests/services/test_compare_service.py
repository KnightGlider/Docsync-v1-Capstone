"""Service-layer tests for compare_service (FR-4).

Covers FR-4.1..FR-4.6 and the acceptance tests AT-3 (compare two revisions) +
AT-10 (crash-proof on a corrupt PDF). Audit events per FR-9.1 also verified.

Tests that need deterministic text extraction monkeypatch
`pdf_tools.extract_text`; tests for AT-10 lean on the real (safely-degrading)
implementation against invalid PDF bytes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.domain.enums import DocStatus, TextDiffStatus
from src.domain.errors import NotFoundError, ValidationError
from src.domain.models import (
    CompareRequest,
    DocumentPatch,
    ProjectCreate,
)
from src.services import (
    audit_service,
    compare_service,
    project_service,
    register_service,
)

# ---------- fixtures -------------------------------------------------------


@pytest.fixture
def project_id(tmp_env, project_base_path):
    req = ProjectCreate(name="Cmp Test", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


def _file(name: str, body: bytes = b"pdfbytes") -> tuple[str, bytes]:
    return (name, body)


def _two_family_versions(project_id: str) -> tuple[str, str]:
    """Upload two docs in the same family; return (left_version_id, right_version_id)."""
    register_service.upload_documents(
        project_id,
        [
            _file("L3-HVAC-Plan-RevA.pdf", b"left-content"),
            _file("L3-HVAC-Plan-RevB.pdf", b"right-content"),
        ],
    )
    # Pull versions via the public helper to validate wiring.
    versions = compare_service.list_versions_for_family(
        project_id, family_id="L3-HVAC-Plan"
    )
    assert len(versions) == 2
    left = next(v for v in versions if v.revision == "RevA")
    right = next(v for v in versions if v.revision == "RevB")
    return left.version_id, right.version_id


def _patch_extract(monkeypatch, results: dict[str, tuple[str, TextDiffStatus, str | None]]):
    """Stub pdf_tools.extract_text so tests don't depend on real PDFs.

    Keyed by the basename portion of the stored_path.
    """
    import src.services.compare_service as svc

    def fake_extract(path):
        name = Path(path).name
        for key, value in results.items():
            if key in name:
                return value
        return ("", TextDiffStatus.SKIPPED, "no stub matched")

    monkeypatch.setattr(svc.pdf_tools, "extract_text", fake_extract)


# ---------- FR-4.1 list helpers -------------------------------------------


def test_list_families_returns_sorted_distinct(project_id):
    register_service.upload_documents(
        project_id,
        [
            _file("L3-HVAC-Plan-RevA.pdf"),
            _file("L3-HVAC-Plan-RevB.pdf"),
            _file("L2-ELEC-Schedule-RevA.pdf"),
        ],
    )
    families = compare_service.list_families(project_id)
    assert families == sorted(families)
    assert "L3-HVAC-Plan" in families
    assert "L2-ELEC-Schedule" in families


def test_list_versions_for_family_filters_by_family(project_id):
    register_service.upload_documents(
        project_id,
        [
            _file("L3-HVAC-Plan-RevA.pdf"),
            _file("L3-HVAC-Plan-RevB.pdf"),
            _file("L2-ELEC-Schedule-RevA.pdf"),
        ],
    )
    versions = compare_service.list_versions_for_family(
        project_id, family_id="L3-HVAC-Plan"
    )
    assert {v.revision for v in versions} == {"RevA", "RevB"}
    assert all(v.family_id == "L3-HVAC-Plan" for v in versions)


# ---------- FR-4.2 metadata changes ---------------------------------------


def test_compare_metadata_diff_returns_revision_change(project_id, monkeypatch):
    left_id, right_id = _two_family_versions(project_id)
    # Make text extraction deterministic so only metadata is in play.
    _patch_extract(
        monkeypatch,
        {
            "RevA": ("alpha beta gamma", TextDiffStatus.COMPLETED, None),
            "RevB": ("alpha delta gamma", TextDiffStatus.COMPLETED, None),
        },
    )
    result = compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left_id, right_version_id=right_id),
    )
    fields = {c.field: (c.before, c.after) for c in result.summary.metadata_changes}
    assert "revision" in fields
    assert fields["revision"] == ("RevA", "RevB")


def test_compare_metadata_diff_includes_status_change(project_id, monkeypatch):
    # Upload two docs in the same family, patch one's status so they differ.
    register_service.upload_documents(
        project_id,
        [
            _file("L3-HVAC-Plan-RevA.pdf"),
            _file("L3-HVAC-Plan-RevB.pdf"),
        ],
    )
    versions = compare_service.list_versions_for_family(
        project_id, family_id="L3-HVAC-Plan"
    )
    left = next(v for v in versions if v.revision == "RevA")
    right = next(v for v in versions if v.revision == "RevB")
    # Flip right doc status
    register_service.patch_document(
        project_id, right.document_id, DocumentPatch(status=DocStatus.ISSUED)
    )
    _patch_extract(
        monkeypatch,
        {
            "RevA": ("same", TextDiffStatus.COMPLETED, None),
            "RevB": ("same", TextDiffStatus.COMPLETED, None),
        },
    )
    result = compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left.version_id, right_version_id=right.version_id),
    )
    fields = {c.field: (c.before, c.after) for c in result.summary.metadata_changes}
    # Register placeholders now automatically supersede older current
    # revisions when a newer revision is uploaded into the same family.
    assert fields.get("status") == ("Superseded", "Issued")


# ---------- FR-4.3 text diff completed branch -----------------------------


def test_text_diff_completed_when_both_pdfs_extractable(project_id, monkeypatch):
    left_id, right_id = _two_family_versions(project_id)
    _patch_extract(
        monkeypatch,
        {
            "RevA": ("line one\nline two\nline three", TextDiffStatus.COMPLETED, None),
            "RevB": ("line one\nline TWO\nline three", TextDiffStatus.COMPLETED, None),
        },
    )
    result = compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left_id, right_version_id=right_id),
    )
    assert result.summary.text_diff_status == TextDiffStatus.COMPLETED
    assert result.summary.text_diff_reason is None
    # difflib.unified_diff yields at least one hunk when lines differ
    assert (result.summary.likely_changed_sections or 0) >= 1


def test_compare_summary_json_includes_equipment_airflow_context(project_id, monkeypatch):
    left_id, right_id = _two_family_versions(project_id)
    _patch_extract(
        monkeypatch,
        {
            "RevA": (
                "General fan note without an equipment number\n"
                "AHU-L03-01 supply air 1,200 L/s\n"
                "FCU-L03-01 supply air 220 L/s",
                TextDiffStatus.COMPLETED,
                None,
            ),
            "RevB": (
                "General fan note without an equipment number\n"
                "AHU-L03-01 supply air 1,450 L/s\n"
                "FCU-L03-01 supply air 220 L/s",
                TextDiffStatus.COMPLETED,
                None,
            ),
        },
    )

    result = compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left_id, right_version_id=right_id),
    )

    from src.infrastructure.exporters import read_summary_json
    from src.infrastructure.file_store import output_dir

    summary = read_summary_json(output_dir("compare", result.compare_id) / "summary.json")
    rows = {
        row["equipment_tag"]: row
        for row in summary["equipment_airflow_comparison"]
    }

    assert "left_text_excerpt" in summary
    assert rows["AHU-L03-01"]["left_airflow"] == "1,200 L/S"
    assert rows["AHU-L03-01"]["right_airflow"] == "1,450 L/S"
    assert rows["AHU-L03-01"]["status"] == "changed"
    assert rows["FCU-L03-01"]["status"] == "matches"
    assert "FAN" not in rows


# ---------- FR-4.4 + AT-10 crash-proof on bad PDFs ------------------------


def test_compare_never_raises_on_corrupt_pdf(project_id):
    """AT-10: Deliberately upload non-PDF bytes and run compare."""
    left_id, right_id = _two_family_versions(project_id)
    # No monkeypatching → real pdf_tools runs on garbage bytes.
    result = compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left_id, right_version_id=right_id),
    )
    assert result.summary.text_diff_status == TextDiffStatus.SKIPPED
    assert result.summary.text_diff_reason  # non-empty reason string
    # Metadata diff still produced regardless
    assert any(c.field == "revision" for c in result.summary.metadata_changes)


def test_compare_skipped_reason_includes_scanned_pdf_hint(project_id, monkeypatch):
    left_id, right_id = _two_family_versions(project_id)
    _patch_extract(
        monkeypatch,
        {
            "RevA": ("", TextDiffStatus.SKIPPED, "PDF appears to be scanned."),
            "RevB": ("some text", TextDiffStatus.COMPLETED, None),
        },
    )
    result = compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left_id, right_version_id=right_id),
    )
    assert result.summary.text_diff_status == TextDiffStatus.SKIPPED
    assert "scanned" in (result.summary.text_diff_reason or "").lower()


# ---------- FR-4.5 export to HTML + CSV -----------------------------------


def test_export_creates_html_and_csv(tmp_env, project_id, monkeypatch):
    left_id, right_id = _two_family_versions(project_id)
    _patch_extract(
        monkeypatch,
        {
            "RevA": ("alpha", TextDiffStatus.COMPLETED, None),
            "RevB": ("beta", TextDiffStatus.COMPLETED, None),
        },
    )
    res = compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left_id, right_version_id=right_id),
    )
    exported = compare_service.export_compare(project_id, res.compare_id)
    html_path = Path(exported.report_path)
    csv_path = Path(exported.csv_path)
    assert html_path.exists()
    assert csv_path.exists()
    assert html_path.parent == csv_path.parent
    assert html_path.parent.name == res.compare_id
    assert html_path.parent.parent.name == "compare"
    # CSV has BOM + header row
    body = csv_path.read_bytes()
    assert body.startswith(b"\xef\xbb\xbf")
    assert b"field,before,after" in body
    # HTML contains project name and compare_id
    text = html_path.read_text(encoding="utf-8")
    assert "Cmp Test" in text
    assert res.compare_id in text


def test_export_updates_exported_flag(tmp_env, project_id, monkeypatch):
    left_id, right_id = _two_family_versions(project_id)
    _patch_extract(
        monkeypatch,
        {"RevA": ("a", TextDiffStatus.COMPLETED, None),
         "RevB": ("b", TextDiffStatus.COMPLETED, None)},
    )
    res = compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left_id, right_version_id=right_id),
    )
    # Before export: exported_flag = 0
    from src.persistence.db import get_conn
    from src.persistence.repositories import compare_runs_get

    with get_conn() as conn:
        row = compare_runs_get(conn, res.compare_id)
    assert row["exported_flag"] == 0

    compare_service.export_compare(project_id, res.compare_id)

    with get_conn() as conn:
        row = compare_runs_get(conn, res.compare_id)
    assert row["exported_flag"] == 1


# ---------- FR-4.6 compare_runs row written regardless of export ----------


def test_compare_run_row_written_even_without_export(tmp_env, project_id, monkeypatch):
    left_id, right_id = _two_family_versions(project_id)
    _patch_extract(
        monkeypatch,
        {"RevA": ("x", TextDiffStatus.COMPLETED, None),
         "RevB": ("y", TextDiffStatus.COMPLETED, None)},
    )
    res = compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left_id, right_version_id=right_id),
    )
    from src.persistence.db import get_conn
    from src.persistence.repositories import compare_runs_get

    with get_conn() as conn:
        row = compare_runs_get(conn, res.compare_id)
    assert row is not None
    assert row["exported_flag"] == 0
    assert row["text_diff_status"] == "completed"


# ---------- FR-9.1 audit events on write ----------------------------------


def test_compare_writes_audit_event(project_id, monkeypatch):
    left_id, right_id = _two_family_versions(project_id)
    _patch_extract(
        monkeypatch,
        {"RevA": ("x", TextDiffStatus.COMPLETED, None),
         "RevB": ("y", TextDiffStatus.COMPLETED, None)},
    )
    before = len(audit_service.list_events(project_id=project_id))
    compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left_id, right_version_id=right_id),
    )
    events = audit_service.list_events(project_id=project_id)
    assert len(events) == before + 1
    assert events[0].event_type == "compare_run"


def test_export_writes_audit_event(project_id, monkeypatch):
    left_id, right_id = _two_family_versions(project_id)
    _patch_extract(
        monkeypatch,
        {"RevA": ("x", TextDiffStatus.COMPLETED, None),
         "RevB": ("y", TextDiffStatus.COMPLETED, None)},
    )
    res = compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left_id, right_version_id=right_id),
    )
    before = len(audit_service.list_events(project_id=project_id))
    compare_service.export_compare(project_id, res.compare_id)
    events = audit_service.list_events(project_id=project_id)
    assert len(events) == before + 1
    assert events[0].event_type == "compare_export"


# ---------- negative cases -------------------------------------------------


def test_compare_unknown_project_raises(tmp_env):
    with pytest.raises(NotFoundError):
        compare_service.compare_versions(
            "proj_nope",
            CompareRequest(left_version_id="ver_x", right_version_id="ver_y"),
        )


def test_compare_unknown_version_raises(project_id):
    with pytest.raises(NotFoundError):
        compare_service.compare_versions(
            project_id,
            CompareRequest(left_version_id="ver_nope", right_version_id="ver_also_nope"),
        )


def test_compare_same_version_raises_validation(project_id):
    left_id, _ = _two_family_versions(project_id)
    with pytest.raises(ValidationError):
        compare_service.compare_versions(
            project_id,
            CompareRequest(left_version_id=left_id, right_version_id=left_id),
        )


def test_export_unknown_compare_raises(project_id):
    with pytest.raises(NotFoundError):
        compare_service.export_compare(project_id, "cmp_nope")


# ---------- AT-3 end-to-end ------------------------------------------------


def test_at3_compare_two_revisions_end_to_end(tmp_env, project_id, monkeypatch):
    """AT-3: Compare RevA vs RevB of L3-HVAC-Plan; export succeeds."""
    left_id, right_id = _two_family_versions(project_id)
    _patch_extract(
        monkeypatch,
        {
            "RevA": ("preamble\nmiddle\nfooter", TextDiffStatus.COMPLETED, None),
            "RevB": ("preamble\nchanged middle\nfooter", TextDiffStatus.COMPLETED, None),
        },
    )
    res = compare_service.compare_versions(
        project_id,
        CompareRequest(left_version_id=left_id, right_version_id=right_id),
    )
    assert res.summary.metadata_changes  # non-empty
    assert res.summary.text_diff_status in (
        TextDiffStatus.COMPLETED,
        TextDiffStatus.SKIPPED,
    )

    exported = compare_service.export_compare(project_id, res.compare_id)
    assert Path(exported.report_path).exists()
    assert Path(exported.csv_path).exists()
