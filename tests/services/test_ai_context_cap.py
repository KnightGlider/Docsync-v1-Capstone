"""Tests verifying that _truncate_context keeps JSON payload under 40KB.

The ai_workflow_service._truncate_context function trims long list fields
(documents, equipment, audit_events) so the total serialised context never
bloats Ollama prompt payloads.
"""

from __future__ import annotations

import json

import pytest

from src.services.ai_workflow_service import _truncate_context


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_large_ctx(
    n_documents: int = 30,
    n_equipment: int = 50,
    n_audit: int = 80,
    extra_text_chars: int = 0,
) -> dict:
    """Build a context dict large enough to stress the truncation logic."""
    ctx: dict = {
        "project_name": "LargeTestProject",
        "documents": [
            {"document_id": f"doc_{i}", "filename": f"M-{i:04d}-RevA.pdf", "status": "Issued"}
            for i in range(n_documents)
        ],
        "equipment": [
            {"tag": f"AHU-{i:03d}", "type": "AHU", "capacity_kw": i * 10}
            for i in range(n_equipment)
        ],
        "audit_events": [
            {"event_type": "rfi_create", "actor": "engineer", "created_at": "2026-01-01T00:00:00Z"}
            for _ in range(n_audit)
        ],
    }
    if extra_text_chars:
        ctx["context_text"] = "x" * extra_text_chars
    return ctx


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_small_context_passes_through_unchanged():
    """A context already under 40KB must not be modified."""
    ctx = {
        "project_name": "SmallProject",
        "documents": [{"doc_id": "d1"}],
        "equipment": [{"tag": "AHU-01"}],
        "audit_events": [],
    }
    result = _truncate_context(ctx)
    assert result["documents"] == ctx["documents"]
    assert result["equipment"] == ctx["equipment"]
    assert result["audit_events"] == ctx["audit_events"]


def test_documents_capped_at_20():
    """More than 20 documents must be truncated to the first 20."""
    ctx = _make_large_ctx(n_documents=35, n_equipment=0, n_audit=0)
    result = _truncate_context(ctx)
    assert len(result["documents"]) == 20, (
        f"Expected 20 documents, got {len(result['documents'])}"
    )


def test_equipment_capped_at_30():
    """More than 30 equipment items must be truncated to the first 30."""
    ctx = _make_large_ctx(n_documents=0, n_equipment=55, n_audit=0)
    result = _truncate_context(ctx)
    assert len(result["equipment"]) == 30, (
        f"Expected 30 equipment items, got {len(result['equipment'])}"
    )


def test_audit_events_capped_at_50():
    """More than 50 audit_events must be truncated to the first 50."""
    ctx = _make_large_ctx(n_documents=0, n_equipment=0, n_audit=80)
    result = _truncate_context(ctx)
    assert len(result["audit_events"]) == 50, (
        f"Expected 50 audit events, got {len(result['audit_events'])}"
    )


def test_json_stays_under_40kb_after_truncation():
    """Serialised result must be under 40 000 characters after truncation."""
    ctx = _make_large_ctx(n_documents=30, n_equipment=50, n_audit=80)
    result = _truncate_context(ctx)
    serialised = json.dumps(result)
    assert len(serialised) <= 40_000, (
        f"JSON still too large after truncation: {len(serialised)} chars"
    )


def test_original_dict_is_not_mutated():
    """_truncate_context must return a deep copy — the original must not change."""
    ctx = _make_large_ctx(n_documents=30, n_equipment=50, n_audit=80)
    original_doc_count = len(ctx["documents"])
    original_eq_count = len(ctx["equipment"])
    original_audit_count = len(ctx["audit_events"])

    _truncate_context(ctx)

    assert len(ctx["documents"]) == original_doc_count, "Original documents list was mutated"
    assert len(ctx["equipment"]) == original_eq_count, "Original equipment list was mutated"
    assert len(ctx["audit_events"]) == original_audit_count, "Original audit_events list was mutated"


def test_truncation_flag_set_when_documents_trimmed():
    """When documents are truncated, a truthy indicator must appear in the result."""
    ctx = _make_large_ctx(n_documents=25, n_equipment=0, n_audit=0)
    result = _truncate_context(ctx)
    # The implementation sets documents_truncated=True
    assert result.get("documents_truncated"), (
        "Expected a truthy truncation indicator when documents are trimmed"
    )


def test_truncation_flag_set_when_equipment_trimmed():
    """When equipment is truncated, a truthy indicator must appear in the result."""
    ctx = _make_large_ctx(n_documents=0, n_equipment=40, n_audit=0)
    result = _truncate_context(ctx)
    assert result.get("equipment_truncated"), (
        "Expected a truthy truncation indicator when equipment is trimmed"
    )


def test_no_truncation_flag_when_below_limits():
    """Truncation flags must NOT appear when lists are within limits."""
    ctx = _make_large_ctx(n_documents=10, n_equipment=10, n_audit=10)
    result = _truncate_context(ctx)
    assert not result.get("documents_truncated"), "Unexpected documents_truncated flag"
    assert not result.get("equipment_truncated"), "Unexpected equipment_truncated flag"


def test_missing_keys_are_tolerated():
    """Context without documents/equipment/audit_events must not raise."""
    ctx = {"project_name": "Minimal"}
    result = _truncate_context(ctx)
    assert result["project_name"] == "Minimal"


def test_extra_large_context_text_trimmed():
    """A very long context_text string triggers the secondary fallback trim."""
    ctx = _make_large_ctx(n_documents=0, n_equipment=0, n_audit=0, extra_text_chars=45_000)
    result = _truncate_context(ctx)
    serialised = json.dumps(result)
    assert len(serialised) <= 40_000, (
        f"context_text fallback trim did not keep payload under 40KB: {len(serialised)} chars"
    )


def test_exact_boundary_documents_not_trimmed():
    """Exactly 20 documents must not be trimmed."""
    ctx = _make_large_ctx(n_documents=20, n_equipment=0, n_audit=0)
    result = _truncate_context(ctx)
    assert len(result["documents"]) == 20
    assert not result.get("documents_truncated")


def test_exact_boundary_equipment_not_trimmed():
    """Exactly 30 equipment items must not be trimmed."""
    ctx = _make_large_ctx(n_documents=0, n_equipment=30, n_audit=0)
    result = _truncate_context(ctx)
    assert len(result["equipment"]) == 30
    assert not result.get("equipment_truncated")
