"""Service tests for links_service (G1 Related-items panel)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pytest

from src.domain.models import ActionCreate, DefectCreate, RfiCreate
from src.services import (
    action_service,
    defect_service,
    links_service,
    project_service,
    register_service,
)
from src.domain.models import ProjectCreate


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="LinksTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return project.project_id


# ---------------------------------------------------------------------------
# Test 1: unknown entity_id returns all-empty slots
# ---------------------------------------------------------------------------

def test_empty_entity_returns_empty_slots(project_id):
    result = links_service.related_items(project_id, "rfi", "rfi_nonexistent_xyz")
    assert set(result.keys()) == {"rfis", "defects", "actions", "documents", "equipment_tags"}
    for key, val in result.items():
        assert val == [], f"Expected empty list for slot '{key}'"


# ---------------------------------------------------------------------------
# Test 2: action linked to document via FK
# ---------------------------------------------------------------------------

def test_action_linked_to_document_via_fk(tmp_env, project_id):
    # Upload a minimal fake PDF so the document exists in the DB.
    fake_pdf = b"%PDF-1.4 fake"
    docs = register_service.upload_documents(
        project_id, [("HVAC-Spec-RevA.pdf", fake_pdf)]
    )
    assert docs, "upload_documents should return at least one DocumentRead"
    doc_id = docs[0].document_id

    # Create an action that references this document via source_document_id.
    action_id = action_service.create(
        project_id,
        ActionCreate(
            title="Review HVAC spec changes",
            source_document_id=doc_id,
        ),
    )

    result = links_service.related_items(project_id, "action", action_id)

    assert len(result["documents"]) == 1, "Expected the linked document in 'documents' slot"
    assert result["documents"][0]["document_id"] == doc_id


# ---------------------------------------------------------------------------
# Test 3: defect description mentions rfi_id → appears in rfi related defects
# ---------------------------------------------------------------------------

def test_defect_related_to_rfi_by_token(project_id):
    # Create an RFI.
    rfi_id = rfi_service_create(project_id)

    # Create a defect whose description contains the rfi_id token.
    defect_service.create(
        project_id,
        DefectCreate(
            description=f"Issue cross-referenced from {rfi_id}",
            severity="Low",
            raised_date=date(2026, 5, 1),
        ),
    )

    result = links_service.related_items(project_id, "rfi", rfi_id)

    assert len(result["defects"]) == 1, "Expected the defect mentioning the rfi_id"
    assert rfi_id in result["defects"][0]["description"]


def rfi_service_create(project_id: str) -> str:
    """Helper: create one Open RFI and return its rfi_id."""
    from src.services import rfi_service

    return rfi_service.create(
        project_id,
        RfiCreate(
            title="Clarify duct sizing",
            raised_date=date(2026, 5, 1),
        ),
    )


# ---------------------------------------------------------------------------
# Test 4: graceful handling when get_conn raises
# ---------------------------------------------------------------------------

def test_graceful_on_db_error(monkeypatch):
    """links_service.related_items must return all-empty dict if DB fails."""

    @contextmanager
    def _boom():
        raise RuntimeError("DB connection failed")
        yield  # unreachable

    monkeypatch.setattr(links_service, "get_conn", _boom)

    result = links_service.related_items("proj_any", "rfi", "rfi_any")

    assert isinstance(result, dict)
    assert set(result.keys()) == {"rfis", "defects", "actions", "documents", "equipment_tags"}
    for val in result.values():
        assert val == []
