"""Service-layer tests for register_service preview functions.

Covers analyze_upload() (read-only) and commit_staged_upload() (thin wrapper).
T2 of UX Phase 3.
"""

from __future__ import annotations

import pytest

from src.domain.models import ProjectCreate, StagedUpload
from src.services import project_service, register_service


# ---------- fixtures -------------------------------------------------------


@pytest.fixture
def project_id(tmp_env, project_base_path):
    req = ProjectCreate(name="Preview Test", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


# ---------- tests ----------------------------------------------------------


def test_analyze_upload_returns_staged_upload_for_pdf(project_id):
    """analyze_upload returns a StagedUpload with filename and file_bytes."""
    result = register_service.analyze_upload(
        project_id=project_id,
        filename="WJV-MS-MECH-001-AHU-Schedule.pdf",
        file_bytes=b"fake",
    )
    assert isinstance(result, StagedUpload)
    assert result.filename == "WJV-MS-MECH-001-AHU-Schedule.pdf"
    assert result.file_bytes == b"fake"
    assert isinstance(result.equipment_facts, list)


def test_analyze_upload_no_writes_to_db(project_id):
    """analyze_upload does not write to the database."""
    # Call analyze_upload
    register_service.analyze_upload(
        project_id=project_id,
        filename="Test-Document.pdf",
        file_bytes=b"fake",
    )
    # Verify no documents were created
    docs = register_service.list_documents(project_id)
    assert len(docs) == 0


def test_analyze_upload_detects_supersede_target(project_id):
    """analyze_upload detects a supersede target when family matches."""
    # Upload a document first
    register_service.upload_documents(
        project_id=project_id,
        files=[("WJV-MS-MECH-001-AHU-Schedule.pdf", b"original")],
    )

    # Analyze a new file with same family but different revision
    staged = register_service.analyze_upload(
        project_id=project_id,
        filename="WJV-MS-MECH-001-AHU-Schedule-RevB.pdf",
        file_bytes=b"new",
    )

    # Should detect the supersede target
    assert staged.supersede_document_id is not None
    assert staged.supersede_filename == "WJV-MS-MECH-001-AHU-Schedule.pdf"


def test_commit_staged_upload_writes_document(project_id):
    """commit_staged_upload writes a document to the database."""
    # Analyze
    staged = register_service.analyze_upload(
        project_id=project_id,
        filename="Test-Document.pdf",
        file_bytes=b"hello",
    )

    # Commit
    doc_id = register_service.commit_staged_upload(project_id, staged)

    # Verify it was written
    docs = register_service.list_documents(project_id)
    assert len(docs) == 1
    assert docs[0].document_id == doc_id


def test_commit_staged_upload_respects_user_edits(project_id):
    """commit_staged_upload uses user-edited detected fields."""
    # Analyze
    staged = register_service.analyze_upload(
        project_id=project_id,
        filename="Test-Document.pdf",
        file_bytes=b"hello",
    )

    # Edit the staged revision
    staged.detected_revision = "RevZ"

    # Commit
    doc_id = register_service.commit_staged_upload(project_id, staged)

    # Verify the revision was applied
    doc = register_service.list_documents(project_id)[0]
    assert doc.current_rev == "RevZ"


def test_commit_staged_upload_returns_document_id(project_id):
    """commit_staged_upload returns a document_id starting with doc_."""
    staged = register_service.analyze_upload(
        project_id=project_id,
        filename="Test-Document.pdf",
        file_bytes=b"hello",
    )

    doc_id = register_service.commit_staged_upload(project_id, staged)

    assert isinstance(doc_id, str)
    assert doc_id.startswith("doc_")
