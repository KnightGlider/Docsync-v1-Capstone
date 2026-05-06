"""Service-layer tests for register_service.

Covers FR-2.1-2.8 (intake, parsing, checksum, managed tree), FR-3.1-3.5
(family + supersede), FR-9.1 (audit events on every write), FR-11.3 (no row
committed on failure). AT-2 is exercised end-to-end at the bottom.
"""

from __future__ import annotations

import hashlib

import pytest

from src.domain.enums import DocStatus
from src.domain.errors import FamilyMismatchError, NotFoundError, ValidationError
from src.domain.models import DocumentFilters, DocumentPatch, ProjectCreate
from src.services import audit_service, project_service, register_service

# ---------- fixtures -------------------------------------------------------


@pytest.fixture
def project_id(tmp_env, project_base_path):
    req = ProjectCreate(name="Reg Test", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


def _file(name: str, body: bytes = b"hello") -> tuple[str, bytes]:
    return (name, body)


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
    # one project_create + two uploads
    assert len(events) == before + 2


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
