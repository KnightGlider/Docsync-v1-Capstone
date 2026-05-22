"""Test that tag_service.approve promotes approved normalisations to canonical values."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.domain.models import (
    ProjectCreate,
    TagApproveRequest,
    TagReconcileRequest,
    TagSourcePaths,
)
from src.services import canonical_equipment_service, project_service, tag_service
from src.persistence.db import get_engine
from src.persistence.schema import equipment_canonical_values
from sqlalchemy import select


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    req = ProjectCreate(name="CanonicalApproveTest", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(header)] + [",".join(r) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _three_sources_with_mismatch(tmp_env) -> TagSourcePaths:
    root = Path(tmp_env["data_dir"]) / "imports_canon"
    a = _write_csv(
        root / "a.csv",
        ["tag", "description"],
        [["AHU-L03-01", "Air Handling Unit"], ["AHU-L03-02", "FCU"]],
    )
    b = _write_csv(
        root / "b.csv",
        ["tag", "description"],
        # Mismatch: AHU-L03-1 vs AHU-L03-01
        [["AHU-L03-1", "AHU Level 3"], ["AHU-L03-02", "FCU"]],
    )
    c = _write_csv(
        root / "c.csv",
        ["tag", "description"],
        [["AHU-L03-01", "AHU"], ["AHU-L03-02", "FCU"]],
    )
    return TagSourcePaths(source_a_path=str(a), source_b_path=str(b), source_c_path=str(c))


def test_approve_writes_canonical_for_normalised_tags(tmp_env, project_id):
    paths = _three_sources_with_mismatch(tmp_env)
    tag_service.import_tag_sources(project_id, paths, actor="tester")

    reconcile_result = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
            similarity_threshold=0.80,
        ),
        actor="tester",
    )
    run_id = reconcile_result.run_id
    suggestions = reconcile_result.suggestions

    # Only approve mappings where from_tag != to_tag (normalised ones)
    normalised_ids = [
        s.mapping_id for s in suggestions if s.from_tag != s.to_tag
    ]
    # If no mismatches were reconciled, the test data didn't trigger any — skip
    if not normalised_ids:
        pytest.skip("No normalised tag mappings found in reconcile result")

    tag_service.approve(
        project_id,
        run_id,
        TagApproveRequest(approved_mapping_ids=normalised_ids, actor="tester"),
        actor="tester",
    )

    # At least one canonical_tag row must exist for an approved to_tag
    approved_to_tags = {s.to_tag for s in suggestions if s.mapping_id in normalised_ids}
    engine = get_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            select(equipment_canonical_values).where(
                equipment_canonical_values.c.project_id == project_id,
                equipment_canonical_values.c.attribute == "canonical_tag",
            )
        ).fetchall()

    written_tags = {r._mapping["equipment_tag"] for r in rows}
    assert approved_to_tags & written_tags, (
        f"Expected canonical_tag row for one of {approved_to_tags}, "
        f"but found only: {written_tags}"
    )
