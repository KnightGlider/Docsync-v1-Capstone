"""Tests for global_search_service (C1 global search bar)."""
from __future__ import annotations

from datetime import date

import pytest

from src.domain.models import (
    ActionCreate,
    DefectCreate,
    ProjectCreate,
    RfiCreate,
)
from src.services import (
    action_service,
    defect_service,
    global_search_service,
    project_service,
    rfi_service,
)


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="GlobalSearchTest", base_path=str(project_base_path)),
        actor="tester",
    )
    return project.project_id


@pytest.fixture
def project_b_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="GlobalSearchTestB", base_path=str(project_base_path)),
        actor="tester",
    )
    return project.project_id


# ---------------------------------------------------------------------------
# 1. Min-length guard
# ---------------------------------------------------------------------------


def test_min_length_guard_returns_empty(project_id):
    assert global_search_service.search(project_id, "ab") == []
    assert global_search_service.search(project_id, "") == []
    assert global_search_service.search(project_id, "  ") == []


# ---------------------------------------------------------------------------
# 2. RFI match
# ---------------------------------------------------------------------------


def test_rfi_match(project_id):
    rfi_service.create(
        project_id,
        RfiCreate(
            number="RFI-100",
            title="Diffuser setout clarification",
            raised_date=date(2026, 5, 1),
            raised_by="Engineer",
            query_text="Please confirm the diffuser positions.",
        ),
        "tester",
    )
    results = global_search_service.search(project_id, "Diffuser")
    assert any(r.entity_type == "rfi" for r in results), (
        f"Expected rfi result, got: {results}"
    )


# ---------------------------------------------------------------------------
# 3. Action match
# ---------------------------------------------------------------------------


def test_action_match(project_id):
    action_service.create(
        project_id,
        ActionCreate(
            title="Coordinate ductwork clashes",
            description="Resolve clashes before ceiling install",
            priority="High",
        ),
        "tester",
    )
    results = global_search_service.search(project_id, "ductwork")
    assert any(r.entity_type == "action" for r in results), (
        f"Expected action result, got: {results}"
    )


# ---------------------------------------------------------------------------
# 4. Defect match
# ---------------------------------------------------------------------------


def test_defect_match(project_id):
    defect_service.create(
        project_id,
        DefectCreate(
            description="Refrigerant leak at condenser unit",
            severity="High",
            raised_date=date(2026, 5, 1),
        ),
        "tester",
    )
    results = global_search_service.search(project_id, "condenser")
    assert any(r.entity_type == "defect" for r in results), (
        f"Expected defect result, got: {results}"
    )


# ---------------------------------------------------------------------------
# 5. Result has required fields
# ---------------------------------------------------------------------------


def test_result_has_required_fields(project_id):
    rfi_service.create(
        project_id,
        RfiCreate(
            number="RFI-200",
            title="Airflow balancing required",
            raised_date=date(2026, 5, 2),
            raised_by="Commissioning Engineer",
            query_text="Confirm airflow balancing spec.",
        ),
        "tester",
    )
    results = global_search_service.search(project_id, "airflow")
    assert results, "Expected at least one result"
    r = results[0]
    assert r.entity_id, "entity_id must be non-empty"
    assert r.title, "title must be non-empty"
    assert r.page, "page must be non-empty"
    assert isinstance(r.prefill_data, dict) and r.prefill_data, (
        "prefill_data must be a non-empty dict"
    )


# ---------------------------------------------------------------------------
# 6. No cross-project leakage
# ---------------------------------------------------------------------------


def test_no_cross_project_leakage(project_id, project_b_id):
    # Create an RFI in project B with a unique token
    rfi_service.create(
        project_b_id,
        RfiCreate(
            number="RFI-B01",
            title="Zygomorphic damper issue",
            raised_date=date(2026, 5, 3),
            raised_by="Engineer B",
            query_text="Confirm zygomorphic damper spec.",
        ),
        "tester",
    )
    # Search in project A — must not find project B's record
    results = global_search_service.search(project_id, "Zygomorphic")
    assert results == [], (
        f"Cross-project leakage detected: {results}"
    )
