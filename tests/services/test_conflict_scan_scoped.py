"""Tests verifying that scan_conflicts respects the equipment_tags filter.

When equipment_tags is provided, only conflicts for those specific tags should
be detected and persisted — even if other tags in the project also have
conflicting facts.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.domain.models import ProjectCreate
from src.persistence.db import get_conn
from src.persistence.schema import (
    documents,
    equipment_conflict_records,
    equipment_document_facts,
)
from src.services import canonical_equipment_service, project_service


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _seed_document(conn, project_id: str, doc_id: str, filename: str) -> None:
    """Insert a minimal document row (status=Issued, no series/placeholder)."""
    now = _now_iso()
    conn.execute(
        documents.insert().values(
            document_id=doc_id,
            project_id=project_id,
            series_id=None,
            placeholder_id=None,
            family_id=None,
            title=filename,
            filename=filename,
            stored_path=f"/tmp/{filename}",
            level=None,
            discipline=None,
            status="Issued",
            current_rev="A",
            ai_priority=None,
            manual_override=0,
            created_at=now,
            updated_at=now,
        )
    )


def _seed_fact(
    conn,
    project_id: str,
    doc_id: str,
    fact_id: str,
    tag: str,
    attribute: str,
    value: str,
) -> None:
    """Insert an equipment_document_facts row."""
    conn.execute(
        equipment_document_facts.insert().values(
            fact_id=fact_id,
            project_id=project_id,
            document_id=doc_id,
            equipment_tag=tag,
            equipment_type="AHU",
            attribute=attribute,
            value=value,
            unit="kW",
            evidence=None,
            source="auto",
            confidence=0.9,
            created_at=_now_iso(),
        )
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="ConflictScanScope", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return project.project_id


@pytest.fixture
def seeded_project(project_id) -> str:
    """Seed conflicting facts for two tags: AHU-01 and FCU-01.

    AHU-01 capacity_kw: doc_a=10kW, doc_b=12kW  → conflict
    FCU-01 capacity_kw: doc_a=2kW, doc_b=3kW    → conflict (different tag)
    """
    with get_conn() as conn:
        _seed_document(conn, project_id, "doc_a", "M-001-RevA.pdf")
        _seed_document(conn, project_id, "doc_b", "M-001-RevB.pdf")

        # AHU-01 conflict: two documents, two different values
        _seed_fact(conn, project_id, "doc_a", "fact_ahu_a", "AHU-01", "capacity_kw", "10")
        _seed_fact(conn, project_id, "doc_b", "fact_ahu_b", "AHU-01", "capacity_kw", "12")

        # FCU-01 conflict: two documents, two different values
        _seed_fact(conn, project_id, "doc_a", "fact_fcu_a", "FCU-01", "capacity_kw", "2")
        _seed_fact(conn, project_id, "doc_b", "fact_fcu_b", "FCU-01", "capacity_kw", "3")

    return project_id


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_unscoped_scan_finds_both_conflicts(seeded_project):
    """Without equipment_tags filter, both AHU-01 and FCU-01 conflicts are found."""
    conflicts = canonical_equipment_service.scan_conflicts(seeded_project)
    tags = {c.equipment_tag for c in conflicts}
    assert "AHU-01" in tags
    assert "FCU-01" in tags


def test_scoped_scan_finds_only_requested_tag(seeded_project):
    """With equipment_tags=["AHU-01"], only AHU-01 conflict is returned."""
    conflicts = canonical_equipment_service.scan_conflicts(
        seeded_project, equipment_tags=["AHU-01"]
    )
    tags = {c.equipment_tag for c in conflicts}
    assert "AHU-01" in tags, "Expected AHU-01 conflict to be returned"
    assert "FCU-01" not in tags, "FCU-01 conflict must NOT appear when scoped to AHU-01"


def test_scoped_scan_only_writes_scoped_conflict_records(seeded_project):
    """Scoped scan must not persist conflict records for out-of-scope tags."""
    canonical_equipment_service.scan_conflicts(
        seeded_project, equipment_tags=["AHU-01"]
    )

    with get_conn() as conn:
        rows = conn.execute(
            equipment_conflict_records.select().where(
                equipment_conflict_records.c.project_id == seeded_project,
                equipment_conflict_records.c.status == "open",
            )
        ).fetchall()

    tags_in_db = {r[2] for r in rows}  # column index 2 = equipment_tag
    assert "AHU-01" in tags_in_db
    assert "FCU-01" not in tags_in_db, (
        "Scoped scan must not write conflict records for FCU-01"
    )


def test_scoped_scan_with_multiple_tags(seeded_project):
    """Passing both tags returns conflicts for both."""
    conflicts = canonical_equipment_service.scan_conflicts(
        seeded_project, equipment_tags=["AHU-01", "FCU-01"]
    )
    tags = {c.equipment_tag for c in conflicts}
    assert "AHU-01" in tags
    assert "FCU-01" in tags


def test_scoped_scan_with_nonexistent_tag_returns_empty(seeded_project):
    """Passing a tag that has no facts should produce no conflicts."""
    conflicts = canonical_equipment_service.scan_conflicts(
        seeded_project, equipment_tags=["EF-99"]
    )
    scoped_tags = {c.equipment_tag for c in conflicts}
    assert "AHU-01" not in scoped_tags
    assert "FCU-01" not in scoped_tags


def test_scoped_scan_is_idempotent(seeded_project):
    """Calling scan_conflicts twice for the same tag must not duplicate records."""
    canonical_equipment_service.scan_conflicts(
        seeded_project, equipment_tags=["AHU-01"]
    )
    canonical_equipment_service.scan_conflicts(
        seeded_project, equipment_tags=["AHU-01"]
    )

    with get_conn() as conn:
        rows = conn.execute(
            equipment_conflict_records.select().where(
                equipment_conflict_records.c.project_id == seeded_project,
                equipment_conflict_records.c.equipment_tag == "AHU-01",
                equipment_conflict_records.c.status == "open",
            )
        ).fetchall()

    # Only one open conflict record for AHU-01/capacity_kw despite two scans
    assert len(rows) == 1, (
        f"Idempotency failed: expected 1 open conflict for AHU-01, got {len(rows)}"
    )
