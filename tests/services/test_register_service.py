"""Service-layer tests for register_service.

Covers FR-2.1-2.8 (intake, parsing, checksum, managed tree), FR-3.1-3.5
(family + supersede), FR-9.1 (audit events on every write), FR-11.3 (no row
committed on failure). AT-2 is exercised end-to-end at the bottom.
"""

from __future__ import annotations

import hashlib
from html import escape
from io import BytesIO
from zipfile import ZipFile

import pytest

from src.domain.enums import DocStatus
from src.domain.errors import FamilyMismatchError, NotFoundError, ValidationError
from src.domain.models import (
    DocumentFilters,
    DocumentPatch,
    DocumentPlaceholderCreate,
    DocumentSeriesCreate,
    ProjectCreate,
)
from src.services import audit_service, project_service, register_service

# ---------- fixtures -------------------------------------------------------


@pytest.fixture
def project_id(tmp_env, project_base_path):
    req = ProjectCreate(name="Reg Test", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


def _file(name: str, body: bytes = b"hello") -> tuple[str, bytes]:
    return (name, body)


def _xlsx_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
    def cell_ref(col_idx: int, row_idx: int) -> str:
        name = ""
        col = col_idx + 1
        while col:
            col, rem = divmod(col - 1, 26)
            name = chr(65 + rem) + name
        return f"{name}{row_idx}"

    sheet_rows = []
    for row_idx, row in enumerate([headers, *rows], start=1):
        cells = []
        for col_idx, value in enumerate(row):
            cells.append(
                f'<c r="{cell_ref(col_idx, row_idx)}" t="inlineStr">'
                f"<is><t>{escape(str(value))}</t></is></c>"
            )
        sheet_rows.append(f'<row r="{row_idx}">{"".join(cells)}</row>')

    buffer = BytesIO()
    with ZipFile(buffer, "w") as zf:
        zf.writestr(
            "[Content_Types].xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                "</Types>"
            ),
        )
        zf.writestr(
            "xl/workbook.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/>'
                "</sheets></workbook>"
            ),
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>'
            ),
        )
    return buffer.getvalue()


# ---------- FR-2.1 / FR-2.3 upload + parse ---------------------------------


def test_upload_single_file_parses_metadata(project_id):
    reads = register_service.upload_documents(
        project_id, [_file("L3-HVAC-Plan-RevB.pdf", b"pdfbytes")]
    )
    assert len(reads) == 1
    r = reads[0]
    assert r.document_id.startswith("doc_")
    assert r.filename == "L3-HVAC-Plan-RevB.pdf"
    assert r.level == "L3"
    assert r.discipline == "HVAC"
    assert r.current_rev == "RevB"
    assert r.title == "Plan"
    assert r.family_id == "L3-HVAC-Plan"
    assert r.status == DocStatus.DRAFT
    assert r.manual_override is False


def test_upload_multiple_files_inserts_one_row_each(project_id):
    files = [
        _file("L2-HVAC-Schedule-RevA.pdf", b"a"),
        _file("L3-ELEC-Plan-RevC.pdf", b"b"),
    ]
    reads = register_service.upload_documents(project_id, files)
    assert len(reads) == 2
    listed = register_service.list_documents(project_id)
    assert len(listed) == 2


# ---------- FR-2.7 checksum ------------------------------------------------


def test_checksum_sha256_matches_content(project_id):
    payload = b"the quick brown fox"
    register_service.upload_documents(project_id, [_file("foo-RevA.pdf", payload)])
    # Inspect raw version row via repo
    from src.persistence.db import get_conn
    from src.persistence.repositories import (
        document_versions_for_document,
        documents_list,
    )

    with get_conn() as conn:
        doc = documents_list(conn, project_id)[0]
        versions = document_versions_for_document(conn, doc["document_id"])
    assert len(versions) == 1
    assert versions[0]["checksum"] == hashlib.sha256(payload).hexdigest()


# ---------- FR-2.8 files land under managed tree ---------------------------


def test_uploaded_bytes_land_in_uploads_dir(tmp_env, project_id):
    register_service.upload_documents(project_id, [_file("x-RevA.pdf", b"zzz")])
    uploads = tmp_env["data_dir"] / "projects" / project_id / "uploads"
    stored = list(uploads.iterdir())
    assert len(stored) == 1
    assert stored[0].read_bytes() == b"zzz"


def test_upload_does_not_touch_external_source(tmp_env, project_id):
    # Simulate a user-supplied file outside the managed tree. It must remain
    # untouched after upload (we read bytes, not move the file).
    external = tmp_env["root"] / "external_drawing.pdf"
    external.write_bytes(b"ORIGINAL")
    register_service.upload_documents(
        project_id, [_file(external.name, external.read_bytes())]
    )
    assert external.exists()
    assert external.read_bytes() == b"ORIGINAL"


# ---------- FR-2.4 override precedence + manual_override flag --------------


def test_overrides_win_over_parser(project_id):
    override = DocumentPatch(title="Custom Title", family_id="CUSTOM-FAM")
    reads = register_service.upload_documents(
        project_id, [_file("L1-HVAC-ignored-RevA.pdf", b"x")], overrides=[override]
    )
    assert reads[0].title == "Custom Title"
    assert reads[0].family_id == "CUSTOM-FAM"
    assert reads[0].manual_override is True


def test_upload_overrides_length_mismatch_raises(project_id):
    with pytest.raises(ValidationError):
        register_service.upload_documents(
            project_id,
            [_file("a-RevA.pdf"), _file("b-RevA.pdf")],
            overrides=[DocumentPatch(title="only one")],
        )


def test_upload_empty_list_raises(project_id):
    with pytest.raises(ValidationError):
        register_service.upload_documents(project_id, [])


def test_upload_unknown_project_raises(tmp_env):
    with pytest.raises(NotFoundError):
        register_service.upload_documents("proj_nope", [_file("a-RevA.pdf")])


# ---------- FR-2.5 filters -------------------------------------------------


def test_list_documents_status_filter(project_id):
    register_service.upload_documents(
        project_id,
        [_file("L1-HVAC-A-RevA.pdf"), _file("L2-ELEC-B-RevB.pdf")],
    )
    all_docs = register_service.list_documents(project_id)
    target = next(d for d in all_docs if "ELEC" in (d.filename or ""))
    register_service.patch_document(
        project_id, target.document_id, DocumentPatch(status=DocStatus.SUPERSEDED)
    )
    superseded = register_service.list_documents(
        project_id, DocumentFilters(status=DocStatus.SUPERSEDED)
    )
    assert len(superseded) == 1
    assert superseded[0].document_id == target.document_id


def test_list_documents_discipline_filter(project_id):
    register_service.upload_documents(
        project_id,
        [_file("L1-HVAC-A-RevA.pdf"), _file("L2-ELEC-B-RevA.pdf")],
    )
    hvac = register_service.list_documents(
        project_id, DocumentFilters(discipline="HVAC")
    )
    assert len(hvac) == 1
    assert hvac[0].discipline == "HVAC"


def test_list_documents_search_matches_filename(project_id):
    register_service.upload_documents(
        project_id,
        [_file("L1-HVAC-Alpha-RevA.pdf"), _file("L2-ELEC-Beta-RevA.pdf")],
    )
    hits = register_service.list_documents(
        project_id, DocumentFilters(search="Alpha")
    )
    assert len(hits) == 1
    assert "Alpha" in hits[0].filename


def test_list_documents_ai_priority_filter(project_id):
    reads = register_service.upload_documents(
        project_id,
        [_file("L1-HVAC-Alpha-RevA.pdf"), _file("L2-ELEC-Beta-RevA.pdf")],
    )
    register_service.patch_document(
        project_id,
        reads[0].document_id,
        DocumentPatch(ai_priority="High"),
    )

    high = register_service.list_documents(
        project_id, DocumentFilters(ai_priority="High")
    )
    unranked = register_service.list_documents(
        project_id, DocumentFilters(ai_priority="__UNRANKED__")
    )

    assert [d.document_id for d in high] == [reads[0].document_id]
    assert [d.document_id for d in unranked] == [reads[1].document_id]


# ---------- FR-2.4 patch + FR-2.6 status enum ------------------------------


def test_patch_document_updates_fields_and_flips_override(project_id):
    reads = register_service.upload_documents(
        project_id, [_file("L1-HVAC-A-RevA.pdf")]
    )
    doc_id = reads[0].document_id

    patched = register_service.patch_document(
        project_id,
        doc_id,
        DocumentPatch(
            title="New Title",
            status=DocStatus.ISSUED,
            level="L5",
        ),
    )
    assert patched.title == "New Title"
    assert patched.status == DocStatus.ISSUED
    assert patched.level == "L5"
    assert patched.manual_override is True


def test_patch_document_ai_priority_does_not_flip_manual_override(project_id):
    reads = register_service.upload_documents(
        project_id, [_file("L1-HVAC-A-RevA.pdf")]
    )
    patched = register_service.patch_document(
        project_id,
        reads[0].document_id,
        DocumentPatch(ai_priority="Critical"),
    )

    assert patched.ai_priority == "Critical"
    assert patched.manual_override is False


def test_patch_document_explicit_none_clears_optional_metadata(project_id):
    reads = register_service.upload_documents(
        project_id, [_file("L1-HVAC-A-RevA.pdf")]
    )
    doc_id = reads[0].document_id
    register_service.patch_document(
        project_id,
        doc_id,
        DocumentPatch(
            title="Manual title",
            family_id="MANUAL-FAM",
            revision="RevX",
            level="L9",
            discipline="MECH",
        ),
    )

    patched = register_service.patch_document(
        project_id,
        doc_id,
        DocumentPatch(
            title=None,
            family_id=None,
            revision=None,
            level=None,
            discipline=None,
        ),
    )

    assert patched.title is None
    assert patched.family_id is None
    assert patched.current_rev is None
    assert patched.level is None
    assert patched.discipline is None
    assert patched.manual_override is True


def test_patch_document_empty_patch_raises(project_id):
    reads = register_service.upload_documents(
        project_id, [_file("L1-HVAC-A-RevA.pdf")]
    )
    with pytest.raises(ValidationError):
        register_service.patch_document(
            project_id, reads[0].document_id, DocumentPatch()
        )


def test_patch_document_missing_id_raises(project_id):
    with pytest.raises(NotFoundError):
        register_service.patch_document(
            project_id, "doc_missing", DocumentPatch(title="x")
        )


# ---------- FR-3.3 / FR-3.5 supersede --------------------------------------


def test_supersede_within_same_family_flips_status(project_id):
    reads = register_service.upload_documents(
        project_id,
        [
            _file("L3-HVAC-Plan-RevA.pdf"),
            _file("L3-HVAC-Plan-RevB.pdf"),
        ],
    )
    # Both parsed to family L3-HVAC-Plan; revB supersedes revA
    older = next(d for d in reads if d.current_rev == "RevA")
    newer = next(d for d in reads if d.current_rev == "RevB")

    register_service.mark_supersedes(project_id, newer.document_id, older.document_id)

    listed = {d.document_id: d for d in register_service.list_documents(project_id)}
    assert listed[older.document_id].status == DocStatus.SUPERSEDED
    assert listed[newer.document_id].status == DocStatus.DRAFT


def test_supersede_across_families_raises_family_mismatch(project_id):
    reads = register_service.upload_documents(
        project_id,
        [
            _file("L3-HVAC-Plan-RevA.pdf"),
            _file("L3-ELEC-Schedule-RevA.pdf"),
        ],
    )
    a, b = reads
    with pytest.raises(FamilyMismatchError):
        register_service.mark_supersedes(project_id, a.document_id, b.document_id)


def test_supersede_self_raises_validation(project_id):
    reads = register_service.upload_documents(
        project_id, [_file("L1-HVAC-A-RevA.pdf")]
    )
    with pytest.raises(ValidationError):
        register_service.mark_supersedes(
            project_id, reads[0].document_id, reads[0].document_id
        )


# ---------- FR-9.1 audit events on every write -----------------------------


def test_upload_writes_one_audit_event_per_file(project_id):
    before = len(audit_service.list_events(project_id=project_id))
    register_service.upload_documents(
        project_id,
        [_file("L1-HVAC-A-RevA.pdf"), _file("L2-ELEC-B-RevB.pdf")],
    )
    events = audit_service.list_events(project_id=project_id)
    upload_events = [e for e in events if e.event_type == "document_upload"]
    assert len(upload_events) == 2
    assert len(events) >= before + 2


def test_patch_writes_audit_event(project_id):
    reads = register_service.upload_documents(
        project_id, [_file("L1-HVAC-A-RevA.pdf")]
    )
    before = len(audit_service.list_events(project_id=project_id))
    register_service.patch_document(
        project_id, reads[0].document_id, DocumentPatch(title="x")
    )
    events = audit_service.list_events(project_id=project_id)
    assert len(events) == before + 1
    assert events[0].event_type == "document_patch"


# ---------- AT-2 end-to-end ------------------------------------------------


def test_at2_upload_ten_docs_edit_three_filter(project_id):
    files = [
        (f"L{(i % 4) + 1}-HVAC-Plan{i}-RevA.pdf", f"body{i}".encode())
        for i in range(10)
    ]
    reads = register_service.upload_documents(project_id, files)
    assert len(reads) == 10

    # edit 3
    for r in reads[:3]:
        register_service.patch_document(
            project_id, r.document_id, DocumentPatch(title="EDITED")
        )

    # listing reflects edits
    all_docs = register_service.list_documents(
        project_id, DocumentFilters(limit=50)
    )
    edited = [d for d in all_docs if d.title == "EDITED"]
    assert len(edited) == 3

    # filter narrows rows
    by_level = register_service.list_documents(
        project_id, DocumentFilters(search="Plan0")
    )
    # "Plan0" matches Plan0 only (digits 0, not 10). Plan0 exists once.
    assert any("Plan0-RevA" in d.filename for d in by_level)


# ---------- FR-11.3 rollback: B4 — DB failure leaves no orphan disk artefact


def test_upload_db_failure_leaves_no_disk_artifact(project_id, monkeypatch, tmp_env):
    """B4 contract — if any DB write fails, no doc/version/audit row persists
    AND no orphan bytes are written to the managed uploads tree.

    Pre-fix, register_service.upload_documents wrote bytes to disk before
    documents_insert. A failed insert rolled back the DB rows but left the
    bytes on disk. The B4 fix defers all disk writes until after the DB
    transaction commits, so a DB failure means nothing ever touches disk.
    """
    from src.infrastructure.file_store import uploads_dir
    from src.persistence import repositories

    real_insert = repositories.documents_insert
    call_count = {"n": 0}

    def explode_after_first(conn, row):
        call_count["n"] += 1
        if call_count["n"] >= 1:
            raise RuntimeError("simulated db insert failure")
        real_insert(conn, row)

    monkeypatch.setattr(repositories, "documents_insert", explode_after_first)
    # The service imports documents_insert by name, so patch there too.
    monkeypatch.setattr(
        "src.services.register_service.documents_insert", explode_after_first
    )

    with pytest.raises(RuntimeError, match="simulated db insert failure"):
        register_service.upload_documents(
            project_id, [_file("L1-HVAC-A-RevA.pdf", b"orphan-bytes")]
        )

    # No DB rows.
    assert register_service.list_documents(project_id) == []
    events = audit_service.list_events(project_id=project_id)
    assert all(e.event_type != "document_upload" for e in events)

    # No orphan bytes in the managed tree.
    target_dir = uploads_dir(project_id)
    if target_dir.exists():
        survivors = [p for p in target_dir.iterdir() if p.is_file()]
        assert survivors == [], (
            f"B4 regression — orphan files left after DB rollback: {survivors}"
        )


def test_upload_db_failure_leaves_no_deterministic_managed_path(
    project_id, monkeypatch, tmp_env
):
    filename = "L1-HVAC-B-RevA.pdf"
    expected_doc_id = "doc_phase_e_b4"
    expected_path = (
        tmp_env["data_dir"]
        / "projects"
        / project_id
        / "uploads"
        / f"{expected_doc_id}_{filename}"
    )

    def deterministic_id(prefix: str) -> str:
        if prefix == "doc":
            return expected_doc_id
        return f"{prefix}_phase_e_b4"

    def fail_insert(conn, row):
        raise RuntimeError("db insert failed after managed path assignment")

    monkeypatch.setattr("src.services.register_service.new_id", deterministic_id)
    monkeypatch.setattr("src.services.register_service.documents_insert", fail_insert)

    with pytest.raises(RuntimeError, match="managed path assignment"):
        register_service.upload_documents(project_id, [_file(filename, b"phase-e")])

    assert register_service.list_documents(project_id) == []
    assert not expected_path.exists()
    events = audit_service.list_events(project_id=project_id)
    assert all(e.event_type != "document_upload" for e in events)


def test_upload_writes_files_only_after_commit(project_id, monkeypatch):
    """The atomic write happens AFTER the DB transaction commits, not inside it."""
    from src.infrastructure.file_store import uploads_dir
    from src.persistence import db as db_module

    write_call_order: list[str] = []
    real_get_conn = db_module.get_conn
    real_write_atomic = __import__(
        "src.infrastructure.file_store", fromlist=["write_bytes_atomic"]
    ).write_bytes_atomic

    from contextlib import contextmanager

    @contextmanager
    def tracked_get_conn():
        with real_get_conn() as conn:
            yield conn
        # context exit happens AFTER the with-block body returns, i.e. after
        # the DB has committed. Record this at the same boundary.
        write_call_order.append("commit")

    def tracked_write_bytes_atomic(path, data):
        write_call_order.append(f"write:{path.name}")
        real_write_atomic(path, data)

    # Patch get_conn at the import site used by the service.
    monkeypatch.setattr(
        "src.services.register_service.get_conn", tracked_get_conn
    )
    monkeypatch.setattr(
        "src.services.register_service.write_bytes_atomic",
        tracked_write_bytes_atomic,
    )

    register_service.upload_documents(
        project_id, [_file("L1-HVAC-X-RevA.pdf", b"abc")]
    )

    # Commit must happen before the write.
    assert "commit" in write_call_order
    commit_idx = write_call_order.index("commit")
    write_idx = next(
        i for i, s in enumerate(write_call_order) if s.startswith("write:")
    )
    assert commit_idx < write_idx, (
        f"file written before DB commit: {write_call_order}"
    )
    # File now exists on disk.
    files = list(uploads_dir(project_id).iterdir())
    assert len(files) == 1
    assert files[0].read_bytes() == b"abc"


def test_document_series_and_placeholder_supersede_flow(project_id, tmp_env):
    first = register_service.upload_documents(
        project_id,
        [
            _file(
                "L3-HVAC-AHU-Schedule-RevA.txt",
                b"AHU-01 supply air 300 L/s",
            )
        ],
    )[0]
    second = register_service.upload_documents(
        project_id,
        [
            _file(
                "L3-HVAC-AHU-Schedule-RevB.txt",
                b"AHU-01 supply air 350 L/s",
            )
        ],
    )[0]

    listed = {d.document_id: d for d in register_service.list_documents(project_id)}
    assert listed[first.document_id].status == DocStatus.SUPERSEDED
    assert listed[second.document_id].placeholder_id == listed[first.document_id].placeholder_id

    placeholders = register_service.list_placeholders(project_id)
    placeholder = next(p for p in placeholders if p.placeholder_id == second.placeholder_id)
    assert placeholder.current_document_id == second.document_id

    library = tmp_env["data_dir"] / "projects" / project_id / "library"
    current_files = list((library / "in_use" / "Schedules").rglob("*.txt"))
    superseded_files = list((library / "superseded" / "Schedules").rglob("*.txt"))
    assert [p.name for p in current_files] == [f"{second.document_id}.txt"]
    assert [p.name for p in superseded_files] == [f"{first.document_id}.txt"]


def test_spaced_revision_upload_reuses_placeholder_and_updates_current(project_id):
    first = register_service.upload_documents(
        project_id,
        [_file("L3-HVAC-Plan-Rev A.txt", b"AHU-01 300 L/s")],
    )[0]
    second = register_service.upload_documents(
        project_id,
        [_file("L3-HVAC-Plan-Rev B.txt", b"AHU-01 350 L/s")],
    )[0]

    listed = {d.document_id: d for d in register_service.list_documents(project_id)}
    placeholders = register_service.list_placeholders(project_id)
    placeholder = next(p for p in placeholders if p.placeholder_id == second.placeholder_id)

    assert first.placeholder_id == second.placeholder_id
    assert first.family_id == second.family_id == "L3-HVAC-Plan"
    assert listed[first.document_id].status == DocStatus.SUPERSEDED
    assert listed[second.document_id].current_rev == "RevB"
    assert placeholder.current_document_id == second.document_id


def test_equipment_facts_are_indexed_and_conflicts_flagged(project_id):
    register_service.upload_documents(
        project_id,
        [
            _file("L3-HVAC-AHU-Schedule-RevA.txt", b"AHU-01 supply air 300 L/s"),
            _file("L3-HVAC-AHU-Schematic-RevA.txt", b"AHU-01 supply air 350 L/s"),
        ],
    )

    facts = register_service.search_equipment_documents(
        project_id, equipment_tag="AHU-01"
    )
    conflicts = register_service.equipment_document_conflicts(facts)

    airflow_values = {
        (f.filename, f.value, f.unit)
        for f in facts
        if f.equipment_tag == "AHU-01" and f.attribute == "airflow"
    }
    assert len(airflow_values) == 2
    assert conflicts == [
        {
            "equipment_tag": "AHU-01",
            "attribute": "airflow",
            "unit": "L/S",
            "values": ["300", "350"],
            "documents": sorted({f.filename for f in facts if f.filename}),
            "severity": "High",
        }
    ]


def test_equipment_facts_are_indexed_from_excel_schedule(project_id):
    register_service.upload_documents(
        project_id,
        [
            _file(
                "WJV-MS-SCD-05-Air-Handling-Unit-Schedule-RevA.xlsx",
                _xlsx_bytes(
                    ["Tag", "Supply Air"],
                    [["AHU-01", "300 L/s"], ["FCU-02", "80 L/s"]],
                ),
            )
        ],
    )

    facts = register_service.search_equipment_documents(project_id)
    flow_rows = {(f.equipment_tag, f.attribute, f.value, f.unit) for f in facts}

    assert ("AHU-01", "airflow", "300", "L/S") in flow_rows
    assert ("FCU-02", "airflow", "80", "L/S") in flow_rows


def test_transposed_ahu_schedule_indexes_supply_air_by_equipment_column(project_id):
    register_service.upload_documents(
        project_id,
        [
            _file(
                "nSFM-AHU-Schedule-IFC-A.xlsx",
                _xlsx_bytes(
                    ["", "", "", "", "", ""],
                    [
                        ["GENERAL DATA", "Designation", "-", "AHU-LG-06", "AHU-MZ-01", "AHU-MZ-02"],
                        ["Area/Zone Served", "-", "-", "Crate Wash", "Buyer Room", "South Office"],
                        ["Supply Air Flow", "L/s", "Supply Air Flow L/s", "2700", "1750", "1159"],
                        ["Outside Air Flow", "L/s min", "Outside Air Flow L/s min", "2700", "85", "376"],
                    ],
                ),
            )
        ],
    )

    facts = register_service.search_equipment_documents(project_id)
    rows = {(f.equipment_tag, f.attribute, f.value, f.unit) for f in facts}

    assert ("AHU-LG-06", "airflow", "2700", "L/S") in rows
    assert ("AHU-MZ-01", "airflow", "1750", "L/S") in rows
    assert ("AHU-MZ-02", "airflow", "1159", "L/S") in rows


def test_chw_schematic_indexes_only_tagged_hvac_water_flows(project_id):
    register_service.upload_documents(
        project_id,
        [
            _file(
                "ECJ-ME-11011[L]-Chilled-Water-Piping-Schematic.txt",
                (
                    b"General note 20 L/s no equipment tag\n"
                    b"BMS-01 panel note 500 L/s should not be equipment indexed\n"
                    b"CHWP-01 duty flow 2.4 L/s\n"
                    b"HEX-01 water flow 1.8 L/s\n"
                    b"AHU-01 listed here only\n"
                    b"350 L/s on the next line without equipment tag\n"
                ),
            )
        ],
    )

    facts = register_service.search_equipment_documents(project_id)
    flow_rows = {(f.equipment_tag, f.attribute, f.value, f.unit) for f in facts}

    assert ("CHWP-01", "water_flow", "2.4", "L/S") in flow_rows
    assert ("HEX-01", "water_flow", "1.8", "L/S") in flow_rows
    assert all(f.equipment_tag != "BMS-01" for f in facts)
    assert all(f.value != "20" for f in facts)
    assert all(
        not (
            f.equipment_tag == "AHU-01"
            and f.attribute == "water_flow"
            and f.value == "350"
        )
        for f in facts
    )


def test_trash_document_voids_and_removes_equipment_search(project_id):
    doc = register_service.upload_documents(
        project_id,
        [_file("L3-HVAC-AHU-Schedule-RevA.txt", b"AHU-01 supply air 300 L/s")],
    )[0]
    assert register_service.search_equipment_documents(project_id, equipment_tag="AHU-01")

    trashed = register_service.trash_document(project_id, doc.document_id)

    assert trashed.status == DocStatus.VOID
    assert register_service.search_equipment_documents(
        project_id, equipment_tag="AHU-01"
    ) == []
    events = audit_service.list_events(project_id=project_id)
    assert any(
        e.event_type == "document_patch"
        and e.payload.get("action") == "trash"
        and e.payload.get("document_id") == doc.document_id
        for e in events
    )


def test_save_equipment_facts_for_document_replaces_duplicates(project_id):
    doc = register_service.upload_documents(
        project_id,
        [_file("L3-HVAC-AHU-Schedule-RevA.txt", b"AHU-01 supply air 300 L/s")],
    )[0]

    saved = register_service.save_equipment_facts_for_document(
        project_id,
        doc.document_id,
        [
            {
                "equipment_tag": "AHU-01",
                "equipment_type": "AHU",
                "attribute": "airflow",
                "value": "310",
                "unit": "L/S",
                "evidence": "manual correction",
            },
            {
                "equipment_tag": "AHU-01",
                "equipment_type": "AHU",
                "attribute": "airflow",
                "value": "999",
                "unit": "L/S",
                "evidence": "duplicate should be ignored",
            },
        ],
    )

    assert len(saved) == 1
    assert saved[0].equipment_tag == "AHU-01"
    assert saved[0].value == "310"
    assert saved[0].source == "manual_review"
    searched = register_service.search_equipment_documents(
        project_id, equipment_tag="AHU-01"
    )
    assert len(searched) == 1
    assert searched[0].value == "310"


def test_trash_series_voids_child_documents_and_hides_series(project_id):
    parent = register_service.create_series(
        project_id, DocumentSeriesCreate(name="Water Schematics", code="WS")
    )
    child = register_service.create_series(
        project_id,
        DocumentSeriesCreate(name="CHW", parent_series_id=parent.series_id),
    )
    doc = register_service.upload_documents(
        project_id,
        [_file("CHW-RevA.txt", b"CHWP-01 duty 2.4 L/s")],
        overrides=[DocumentPatch(series_id=child.series_id)],
    )[0]

    trashed = register_service.trash_series(project_id, parent.series_id)
    listed = register_service.list_series(project_id)
    docs = {d.document_id: d for d in register_service.list_documents(project_id)}

    assert trashed.trashed_at is not None
    assert parent.series_id not in {s.series_id for s in listed}
    assert child.series_id not in {s.series_id for s in listed}
    assert docs[doc.document_id].status == DocStatus.VOID
    assert register_service.search_equipment_documents(project_id) == []


def test_custom_series_subseries_and_placeholder_can_be_created(project_id):
    parent = register_service.create_series(
        project_id, DocumentSeriesCreate(name="Shop Drawings", code="SHOP")
    )
    child = register_service.create_series(
        project_id,
        DocumentSeriesCreate(
            name="Mechanical Details",
            parent_series_id=parent.series_id,
        ),
    )
    placeholder = register_service.create_placeholder(
        project_id,
        DocumentPlaceholderCreate(
            series_id=child.series_id,
            title="AHU detail drawing",
            family_id="AHU-DETAIL",
        ),
    )

    reads = register_service.upload_documents(
        project_id,
        [_file("AHU-DETAIL-RevA.txt", b"AHU-01 detail")],
        overrides=[DocumentPatch(placeholder_id=placeholder.placeholder_id)],
    )

    assert reads[0].series_id == child.series_id
    assert reads[0].placeholder_id == placeholder.placeholder_id
    assert reads[0].family_id == "AHU-DETAIL"
