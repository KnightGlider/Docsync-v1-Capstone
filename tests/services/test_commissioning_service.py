"""Service-layer tests for commissioning_service (FR-7).

Covers:
  * FR-7.1, 7.2 — area/system + checklist template loading
  * FR-7.3 — register and browse attachment sources resolve to real files
  * FR-7.4 / AT-6 — missing required items surfaced; build NOT blocked
  * FR-7.5 — categorised subfolders under outputs/packs/{pack_id}/
  * FR-7.6 — merged PDF (skip non-PDFs with note)
  * FR-7.7 — ARC refrigerant record persists to DB
  * FR-7.8 — pack_manifest.json with checksums for every attached file
  * FR-9.1 — pack_generate audit event
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from pypdf import PdfWriter

from src.domain.errors import (
    CsvMissingColumnError,
    CsvParseError,
    NotFoundError,
    ValidationError,
)
from src.domain.models import (
    CommissioningPackRequest,
    PackAttachment,
    ProjectCreate,
    RefrigerantRecord,
)
from src.services import (
    audit_service,
    commissioning_service,
    project_service,
    register_service,
)

# ---------- helpers --------------------------------------------------------


def _make_pdf(path: Path) -> Path:
    """Write a minimal one-page PDF so pypdf.PdfReader can parse it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    w = PdfWriter()
    w.add_blank_page(width=612, height=792)
    with path.open("wb") as fh:
        w.write(fh)
    return path


def _write_checklist(path: Path, rows: list[list[str]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = "item,required,category,notes\n"
    body = "\n".join(",".join(r) for r in rows) + "\n"
    path.write_text(header + body, encoding="utf-8")
    return path


@pytest.fixture
def project_id(tmp_env, project_base_path):
    req = ProjectCreate(name="Comm Test", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


@pytest.fixture
def default_template(tmp_env) -> Path:
    """A 6-row template covering the FR-7.2 default item set."""
    return _write_checklist(
        Path(tmp_env["data_dir"]) / "templates" / "commissioning_test.csv",
        [
            ["Pre-start checklist", "Y", "certificates", ""],
            ["Installation certificate", "Y", "certificates", ""],
            ["TAB report", "Y", "tab_reports", "AIRAH DA27"],
            ["ARC refrigerant record", "Y", "refrigerant", ""],
            ["O&M manual", "Y", "om_manuals", ""],
            ["As-built drawings", "Y", "drawings", ""],
            ["Vibration test", "N", "tab_reports", ""],
        ],
    )


# ---------- FR-7.1, 7.2 ----------------------------------------------------


def test_build_pack_returns_pack_id_and_output_path(
    tmp_env, project_id, default_template
):
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[],
    )
    res = commissioning_service.build_pack(project_id, req)
    assert res.pack_id.startswith("pack_")
    out = Path(res.output_path)
    assert out.exists()
    assert out.is_dir()
    assert out.name == res.pack_id


def test_build_pack_unknown_project_raises(tmp_env, default_template):
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[],
    )
    with pytest.raises(NotFoundError):
        commissioning_service.build_pack("proj_nope", req)


def test_build_pack_missing_template_raises(tmp_env, project_id):
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template="C:/does/not/exist.csv",
        attachments=[],
    )
    with pytest.raises(CsvParseError):
        commissioning_service.build_pack(project_id, req)


def test_build_pack_invalid_template_raises(tmp_env, project_id):
    bad = Path(tmp_env["data_dir"]) / "templates" / "bad.csv"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("name,must,group\nThing,Y,certificates\n", encoding="utf-8")
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(bad),
        attachments=[],
    )
    with pytest.raises(CsvMissingColumnError):
        commissioning_service.build_pack(project_id, req)


def test_build_pack_empty_area_raises_validation(
    tmp_env, project_id, default_template
):
    req = CommissioningPackRequest(
        area_or_system="   ",
        checklist_template=str(default_template),
        attachments=[],
    )
    with pytest.raises(ValidationError):
        commissioning_service.build_pack(project_id, req)


# ---------- FR-7.3 attachments ---------------------------------------------


def test_build_pack_browse_attachment_copied_into_category_folder(
    tmp_env, project_id, default_template
):
    src = _make_pdf(Path(tmp_env["root"]) / "external" / "tab_l3.pdf")
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[
            PackAttachment(
                source="browse",
                path=str(src),
                checklist_item="TAB report",
            )
        ],
    )
    res = commissioning_service.build_pack(project_id, req)
    out = Path(res.output_path)
    copied = out / "tab_reports" / "tab_l3.pdf"
    assert copied.exists()


def test_build_pack_register_attachment_uses_stored_path(
    tmp_env, project_id, default_template
):
    """source='register' + document_id resolves to the document's stored_path."""
    pdf_bytes = (Path(tmp_env["root"]) / "tmp.pdf")
    _make_pdf(pdf_bytes)
    register_service.upload_documents(
        project_id,
        [("L3-HVAC-AsBuilt-RevA.pdf", pdf_bytes.read_bytes())],
    )
    docs = register_service.list_documents(project_id)
    doc_id = docs[0].document_id

    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[
            PackAttachment(
                source="register",
                document_id=doc_id,
                checklist_item="As-built drawings",
            )
        ],
    )
    res = commissioning_service.build_pack(project_id, req)
    assert any(
        Path(res.output_path, "drawings").glob("*.pdf")
    )


def test_build_pack_register_attachment_unknown_document_raises(
    tmp_env, project_id, default_template
):
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[
            PackAttachment(
                source="register",
                document_id="doc_nope",
                checklist_item="As-built drawings",
            )
        ],
    )
    with pytest.raises(ValidationError):
        commissioning_service.build_pack(project_id, req)


def test_build_pack_browse_attachment_missing_path_raises(
    tmp_env, project_id, default_template
):
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[
            PackAttachment(
                source="browse", path=None, checklist_item="TAB report"
            )
        ],
    )
    with pytest.raises(ValidationError):
        commissioning_service.build_pack(project_id, req)


# ---------- FR-7.4 / AT-6 missing-item detection ---------------------------


def test_at6_missing_required_items_surfaced_but_build_succeeds(
    tmp_env, project_id, default_template
):
    """AT-6: TAB + ARC missing → both reported; build still produces outputs."""
    src = _make_pdf(Path(tmp_env["root"]) / "ext" / "manual.pdf")
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[
            PackAttachment(
                source="browse", path=str(src), checklist_item="O&M manual"
            )
        ],
    )
    res = commissioning_service.build_pack(project_id, req)
    assert "TAB report" in res.missing_items
    assert "ARC refrigerant record" in res.missing_items
    assert "O&M manual" not in res.missing_items
    # Optional items don't show up.
    assert "Vibration test" not in res.missing_items


def test_optional_item_not_flagged_missing(tmp_env, project_id, default_template):
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[],
    )
    res = commissioning_service.build_pack(project_id, req)
    assert "Vibration test" not in res.missing_items


# ---------- FR-7.5 folder tree ---------------------------------------------


def test_build_pack_creates_category_subfolders(
    tmp_env, project_id, default_template
):
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[],
    )
    res = commissioning_service.build_pack(project_id, req)
    out = Path(res.output_path)
    for subfolder in (
        "drawings",
        "certificates",
        "tab_reports",
        "refrigerant",
        "om_manuals",
        "other",
    ):
        assert (out / subfolder).is_dir(), f"{subfolder} should exist"


# ---------- FR-7.6 merged PDF ---------------------------------------------


def test_build_pack_merge_produces_merged_pdf(
    tmp_env, project_id, default_template
):
    pdf_a = _make_pdf(Path(tmp_env["root"]) / "ext" / "a.pdf")
    pdf_b = _make_pdf(Path(tmp_env["root"]) / "ext" / "b.pdf")
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[
            PackAttachment(
                source="browse", path=str(pdf_a), checklist_item="TAB report"
            ),
            PackAttachment(
                source="browse", path=str(pdf_b), checklist_item="O&M manual"
            ),
        ],
        merge_pdfs=True,
    )
    res = commissioning_service.build_pack(project_id, req)
    assert res.merged_pdf is not None
    assert Path(res.merged_pdf).exists()


def test_build_pack_merge_skips_non_pdf_attachments(
    tmp_env, project_id, default_template
):
    pdf_path = _make_pdf(Path(tmp_env["root"]) / "ext" / "real.pdf")
    docx_path = Path(tmp_env["root"]) / "ext" / "manual.docx"
    docx_path.write_bytes(b"not a pdf")
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[
            PackAttachment(
                source="browse", path=str(pdf_path), checklist_item="TAB report"
            ),
            PackAttachment(
                source="browse", path=str(docx_path), checklist_item="O&M manual"
            ),
        ],
        merge_pdfs=True,
    )
    res = commissioning_service.build_pack(project_id, req)
    # Merge succeeded for the real PDF, manifest records the skipped docx.
    assert res.merged_pdf is not None
    manifest = json.loads(Path(res.manifest).read_text(encoding="utf-8"))
    skipped = manifest.get("merge_skipped") or []
    assert any("docx" in s.get("file", "") or "docx" in s.get("reason", "") for s in skipped)


def test_build_pack_no_merge_flag_means_no_merged_pdf(
    tmp_env, project_id, default_template
):
    pdf_a = _make_pdf(Path(tmp_env["root"]) / "ext" / "a.pdf")
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[
            PackAttachment(
                source="browse", path=str(pdf_a), checklist_item="TAB report"
            )
        ],
        merge_pdfs=False,
    )
    res = commissioning_service.build_pack(project_id, req)
    assert res.merged_pdf is None


# ---------- FR-7.7 ARC refrigerant record ----------------------------------


def test_build_pack_with_refrigerant_record_persists_row(
    tmp_env, project_id, default_template
):
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[],
        refrigerant_record=RefrigerantRecord(
            refrigerant_type="R32",
            charge_kg=3.4,
            arc_licence_no="ARC1234567",
            technician_name="Jane Doe",
            record_date=date(2026, 3, 5),
        ),
    )
    res = commissioning_service.build_pack(project_id, req)
    assert res.refrigerant_record_id is not None
    from src.persistence.db import get_conn
    from src.persistence.repositories import commissioning_refrigerant_for_pack

    with get_conn() as conn:
        rows = commissioning_refrigerant_for_pack(conn, res.pack_id)
    assert len(rows) == 1
    assert rows[0]["refrigerant_type"] == "R32"
    assert rows[0]["charge_kg"] == 3.4
    assert rows[0]["arc_licence_no"] == "ARC1234567"


def test_record_refrigerant_attaches_record_to_existing_pack(
    tmp_env, project_id, default_template
):
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[],
    )
    pack = commissioning_service.build_pack(project_id, req)
    record_id = commissioning_service.record_refrigerant(
        project_id,
        pack.pack_id,
        RefrigerantRecord(
            refrigerant_type="R410A",
            charge_kg=5.0,
            arc_licence_no="ARC9876543",
            technician_name="John Smith",
            record_date=date(2026, 3, 10),
        ),
    )
    assert record_id.startswith("rec_")


def test_record_refrigerant_emits_dedicated_audit_event(
    tmp_env, project_id, default_template
):
    """Regression: refrigerant attach must NOT reuse ``pack_generate``.

    Before the fix, the audit-log "pack_generate" filter incorrectly
    surfaced refrigerant-only writes.
    """
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[],
    )
    pack = commissioning_service.build_pack(project_id, req)
    before = audit_service.list_events(project_id=project_id)
    commissioning_service.record_refrigerant(
        project_id,
        pack.pack_id,
        RefrigerantRecord(
            refrigerant_type="R32",
            charge_kg=2.0,
            arc_licence_no="ARC0000001",
            technician_name="Tech",
            record_date=date(2026, 3, 1),
        ),
    )
    after = audit_service.list_events(project_id=project_id)
    new_events = after[: len(after) - len(before)]
    assert any(ev.event_type == "pack_refrigerant_record" for ev in new_events)
    assert all(ev.event_type != "pack_generate" for ev in new_events)


def test_record_refrigerant_unknown_pack_raises(tmp_env, project_id):
    with pytest.raises(NotFoundError):
        commissioning_service.record_refrigerant(
            project_id,
            "pack_nope",
            RefrigerantRecord(
                refrigerant_type="R32",
                charge_kg=2.0,
                arc_licence_no="ARC0000001",
                technician_name="Tech",
                record_date=date(2026, 3, 1),
            ),
        )


# ---------- FR-7.8 manifest ------------------------------------------------


def test_pack_manifest_lists_files_with_checksums(
    tmp_env, project_id, default_template
):
    src = _make_pdf(Path(tmp_env["root"]) / "ext" / "tab_l3.pdf")
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[
            PackAttachment(
                source="browse", path=str(src), checklist_item="TAB report"
            )
        ],
    )
    res = commissioning_service.build_pack(project_id, req)
    manifest = json.loads(Path(res.manifest).read_text(encoding="utf-8"))
    assert manifest["pack_id"] == res.pack_id
    assert manifest["area_or_system"] == "AHU-L03-01"
    files = manifest["files"]
    assert any(f["category"] == "tab_reports" for f in files)
    sample = files[0]
    assert "checksum" in sample
    assert len(sample["checksum"]) == 64  # sha256 hex


def test_pack_manifest_records_missing_items(
    tmp_env, project_id, default_template
):
    req = CommissioningPackRequest(
        area_or_system="AHU-L03-01",
        checklist_template=str(default_template),
        attachments=[],
    )
    res = commissioning_service.build_pack(project_id, req)
    manifest = json.loads(Path(res.manifest).read_text(encoding="utf-8"))
    assert "missing_items" in manifest
    assert set(manifest["missing_items"]) == set(res.missing_items)


# ---------- FR-9.1 audit ---------------------------------------------------


def test_build_pack_writes_audit_event(tmp_env, project_id, default_template):
    before = len(audit_service.list_events(project_id=project_id))
    commissioning_service.build_pack(
        project_id,
        CommissioningPackRequest(
            area_or_system="AHU-L03-01",
            checklist_template=str(default_template),
            attachments=[],
        ),
    )
    events = audit_service.list_events(project_id=project_id)
    assert len(events) == before + 1
    assert events[0].event_type == "pack_generate"
