"""Service-layer tests for tag_service (FR-5, FR-6).

Covers:
  * FR-5.1..5.5 — CSV ingest validation, row counts, dedupe
  * FR-6.1..6.4 — missing/duplicate detection, suggestion generation, dry-run
  * FR-6.5 — AT-4: no files written before Approve
  * FR-6.6..6.8 — approval writes outputs, snapshot on re-approval, rationale
  * FR-9.1 — audit events on reconcile + approve
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.domain.errors import (
    CsvMissingColumnError,
    NotFoundError,
    ValidationError,
)
from src.domain.models import (
    ProjectCreate,
    TagApproveRequest,
    TagReconcileRequest,
    TagSourcePaths,
)
from src.services import audit_service, project_service, tag_service

# ---------- fixtures -------------------------------------------------------


@pytest.fixture
def project_id(tmp_env, project_base_path):
    req = ProjectCreate(name="Tag Test", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(header)] + [",".join(r) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _three_sources(tmp_env, *, with_mismatches: bool = True) -> TagSourcePaths:
    """Build three CSVs with a mix of matching tags + reconcilable mismatches."""
    root = Path(tmp_env["data_dir"]) / "imports"
    a = _write_csv(
        root / "drawing.csv",
        ["tag", "description"],
        [
            ["AHU-L03-01", "Air handling unit L3 #1"],
            ["GR-A01", "Grille A1"],
            ["VAV-L02-05", "VAV box"],
        ],
    )
    if with_mismatches:
        b = _write_csv(
            root / "schedule.csv",
            ["tag", "description"],
            [
                ["ahu-l03-01", "lowercase variant"],
                ["GR-A1", "no zero pad"],
                ["VAV-L02-05", "matches"],
                ["EXTRA-B-01", "missing in A"],
            ],
        )
    else:
        b = _write_csv(
            root / "schedule.csv",
            ["tag", "description"],
            [["AHU-L03-01", ""], ["GR-A01", ""], ["VAV-L02-05", ""]],
        )
    c = _write_csv(
        root / "schematic.csv",
        ["tag", "description"],
        [
            ["AHU-L03-01", ""],
            ["GR-A01", ""],
            ["VAV-L02-05", ""],
        ],
    )
    return TagSourcePaths(
        source_a_path=str(a), source_b_path=str(b), source_c_path=str(c)
    )


# ---------- FR-5 import ----------------------------------------------------


def test_import_returns_per_source_counts(tmp_env, project_id):
    paths = _three_sources(tmp_env)
    result = tag_service.import_tag_sources(project_id, paths)
    assert result.source_a_count == 3
    assert result.source_b_count == 4
    assert result.source_c_count == 3
    assert result.run_id.startswith("tag_")


def test_import_dedupes_within_file(tmp_env, project_id):
    """FR-5.5 — duplicate rows collapse."""
    root = Path(tmp_env["data_dir"]) / "imports"
    a = _write_csv(
        root / "dup.csv",
        ["tag"],
        [["AHU-L03-01"], ["AHU-L03-01"], ["GR-A01"]],
    )
    paths = TagSourcePaths(
        source_a_path=str(a), source_b_path=str(a), source_c_path=str(a)
    )
    result = tag_service.import_tag_sources(project_id, paths)
    assert result.source_a_count == 2  # duplicates collapsed


def test_import_skips_bad_rows_without_aborting(tmp_env, project_id):
    """FR-5.4 — empty tag rows skipped, file still imports."""
    root = Path(tmp_env["data_dir"]) / "imports"
    a = _write_csv(
        root / "bad.csv",
        ["tag"],
        [["AHU-L03-01"], [""], ["GR-A01"]],
    )
    paths = TagSourcePaths(
        source_a_path=str(a), source_b_path=str(a), source_c_path=str(a)
    )
    result = tag_service.import_tag_sources(project_id, paths)
    assert result.source_a_count == 2  # blank row skipped


def test_import_missing_required_column_raises(tmp_env, project_id):
    """FR-5.2 — missing `tag` column produces EC-CSV_MISSING_COLUMN."""
    root = Path(tmp_env["data_dir"]) / "imports"
    a = _write_csv(
        root / "no_tag.csv",
        ["description"],
        [["just a description"]],
    )
    paths = TagSourcePaths(
        source_a_path=str(a), source_b_path=str(a), source_c_path=str(a)
    )
    with pytest.raises(CsvMissingColumnError):
        tag_service.import_tag_sources(project_id, paths)


def test_import_unknown_project_raises(tmp_env):
    paths = _three_sources(tmp_env)
    with pytest.raises(NotFoundError):
        tag_service.import_tag_sources("proj_nope", paths)


# ---------- FR-6 reconcile (DRY RUN) ---------------------------------------


def test_reconcile_emits_suggestions_with_rationale(tmp_env, project_id):
    """FR-6.3, FR-6.8 — suggestions carry rule_applied + confidence."""
    paths = _three_sources(tmp_env)
    result = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    assert result.run_id.startswith("tag_")
    assert result.suggestions, "expected at least one suggestion"
    for s in result.suggestions:
        assert s.rule_applied, "every suggestion must carry a rationale"
        assert 0.0 <= s.confidence <= 1.0
        assert set(s.sources_present.keys()) == {"a", "b", "c"}


def test_reconcile_summary_counts_present(tmp_env, project_id):
    """FR-6.1, FR-6.2 — counts surface in the summary block."""
    paths = _three_sources(tmp_env)
    result = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    summary = result.summary
    for key in (
        "source_a_count",
        "source_b_count",
        "source_c_count",
        "missing_count",
        "duplicate_count",
        "suggested_mapping_count",
    ):
        assert key in summary, f"missing summary field: {key}"
    assert summary["missing_count"] >= 1  # EXTRA-B-01 is only in B
    assert summary["duplicate_count"] >= 1  # GR-A1 vs GR-A01


def test_at4_dry_run_writes_no_files(tmp_env, project_id):
    """AT-4 — reconcile (dry-run) MUST NOT create files in outputs/tags/."""
    paths = _three_sources(tmp_env)
    result = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    out_dir = Path(tmp_env["outputs_dir"]) / "tags" / result.run_id
    if out_dir.exists():
        # Allow folder existence but it must contain NO files until approve.
        assert not any(out_dir.iterdir()), "dry-run leaked outputs"


def test_reconcile_persists_run_and_mappings(tmp_env, project_id):
    """tag_runs row + tag_mappings rows exist after reconcile."""
    paths = _three_sources(tmp_env)
    result = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    from src.persistence.db import get_conn
    from src.persistence.repositories import (
        tag_mappings_for_run,
        tag_runs_get,
    )

    with get_conn() as conn:
        row = tag_runs_get(conn, result.run_id)
        mappings = tag_mappings_for_run(conn, result.run_id)
    assert row is not None
    assert row["approved_flag"] == 0
    assert len(mappings) == len(result.suggestions)


def test_reconcile_writes_audit_event(tmp_env, project_id):
    paths = _three_sources(tmp_env)
    before = len(audit_service.list_events(project_id=project_id))
    tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    events = audit_service.list_events(project_id=project_id)
    assert len(events) == before + 1
    assert events[0].event_type == "tag_reconcile"


def test_reconcile_unknown_project_raises(tmp_env):
    paths = _three_sources(tmp_env)
    with pytest.raises(NotFoundError):
        tag_service.reconcile(
            "proj_nope",
            TagReconcileRequest(
                source_a_path=paths.source_a_path,
                source_b_path=paths.source_b_path,
                source_c_path=paths.source_c_path,
            ),
        )


def test_reconcile_invalid_csv_path_raises(tmp_env, project_id):
    with pytest.raises(Exception):
        tag_service.reconcile(
            project_id,
            TagReconcileRequest(
                source_a_path="C:/does/not/exist.csv",
                source_b_path="C:/does/not/exist.csv",
                source_c_path="C:/does/not/exist.csv",
            ),
        )


# ---------- FR-6 approve ---------------------------------------------------


def test_approve_writes_csv_and_html(tmp_env, project_id):
    paths = _three_sources(tmp_env)
    rec = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    ids = [s.mapping_id for s in rec.suggestions]
    res = tag_service.approve(
        project_id,
        rec.run_id,
        TagApproveRequest(approved_mapping_ids=ids, actor="local_user"),
    )
    assert res.approved is True
    csv_path = Path(res.outputs["reconciled_csv"])
    html_path = Path(res.outputs["report"])
    assert csv_path.exists()
    assert html_path.exists()
    body = csv_path.read_bytes()
    assert body.startswith(b"\xef\xbb\xbf")
    assert b"from_tag,to_tag,rule_applied,confidence" in body
    text = html_path.read_text(encoding="utf-8")
    assert rec.run_id in text
    assert "Tag Test" in text


def test_approve_flips_run_approved_flag_and_mapping_flags(tmp_env, project_id):
    paths = _three_sources(tmp_env)
    rec = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    chosen = [rec.suggestions[0].mapping_id]
    tag_service.approve(
        project_id,
        rec.run_id,
        TagApproveRequest(approved_mapping_ids=chosen, actor="local_user"),
    )
    from src.persistence.db import get_conn
    from src.persistence.repositories import (
        tag_mappings_for_run,
        tag_runs_get,
    )

    with get_conn() as conn:
        row = tag_runs_get(conn, rec.run_id)
        mappings = tag_mappings_for_run(conn, rec.run_id)
    assert row["approved_flag"] == 1
    assert row["approved_by"] == "local_user"
    approved = [m for m in mappings if m["approved_flag"] == 1]
    assert len(approved) == 1
    assert approved[0]["mapping_id"] == chosen[0]


def test_approve_snapshots_prior_outputs_on_reapprove(tmp_env, project_id):
    """FR-6.7 — second approval moves prior CSV/HTML into snapshots/<ts>/."""
    paths = _three_sources(tmp_env)
    rec = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    ids = [s.mapping_id for s in rec.suggestions]
    tag_service.approve(
        project_id,
        rec.run_id,
        TagApproveRequest(approved_mapping_ids=ids, actor="local_user"),
    )
    out_dir = Path(tmp_env["outputs_dir"]) / "tags" / rec.run_id
    assert (out_dir / "reconciled_tags.csv").exists()

    # Re-approve (same run_id) → prior outputs should be snapshotted.
    tag_service.approve(
        project_id,
        rec.run_id,
        TagApproveRequest(approved_mapping_ids=ids[:1], actor="local_user"),
    )
    snapshots_root = out_dir / "snapshots"
    assert snapshots_root.exists()
    snapshot_folders = list(snapshots_root.iterdir())
    assert snapshot_folders, "expected a snapshot folder under snapshots/"
    snap = snapshot_folders[0]
    assert (snap / "reconciled_tags.csv").exists()


def test_approve_writes_audit_event(tmp_env, project_id):
    paths = _three_sources(tmp_env)
    rec = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    before = len(audit_service.list_events(project_id=project_id))
    tag_service.approve(
        project_id,
        rec.run_id,
        TagApproveRequest(
            approved_mapping_ids=[rec.suggestions[0].mapping_id],
            actor="local_user",
        ),
    )
    events = audit_service.list_events(project_id=project_id)
    assert len(events) >= before + 1
    approve_events = [e for e in events if e.event_type == "tag_approve"]
    assert len(approve_events) == 1


def test_approve_empty_mapping_list_raises_validation(tmp_env, project_id):
    """An empty approval set is meaningless; surface a ValidationError."""
    paths = _three_sources(tmp_env)
    rec = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    with pytest.raises(ValidationError):
        tag_service.approve(
            project_id,
            rec.run_id,
            TagApproveRequest(approved_mapping_ids=[], actor="local_user"),
        )


def test_approve_unknown_run_raises(tmp_env, project_id):
    with pytest.raises(NotFoundError):
        tag_service.approve(
            project_id,
            "tag_nope",
            TagApproveRequest(
                approved_mapping_ids=["map_nope"], actor="local_user"
            ),
        )


def test_approve_unknown_mapping_id_raises_validation(tmp_env, project_id):
    paths = _three_sources(tmp_env)
    rec = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    with pytest.raises(ValidationError):
        tag_service.approve(
            project_id,
            rec.run_id,
            TagApproveRequest(
                approved_mapping_ids=["map_does_not_exist"],
                actor="local_user",
            ),
        )


# ---------- AT-4 end-to-end -----------------------------------------------


def test_at4_dry_run_then_approve_end_to_end(tmp_env, project_id):
    """AT-4 demo path: reconcile yields suggestions+rationale, no files;
    approve produces files; tag_run row reflects the outcome."""
    paths = _three_sources(tmp_env)

    rec = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    assert rec.suggestions
    assert all(s.rule_applied for s in rec.suggestions)

    out_dir = Path(tmp_env["outputs_dir"]) / "tags" / rec.run_id
    if out_dir.exists():
        assert not any(out_dir.iterdir())

    res = tag_service.approve(
        project_id,
        rec.run_id,
        TagApproveRequest(
            approved_mapping_ids=[s.mapping_id for s in rec.suggestions],
            actor="local_user",
        ),
    )
    assert res.approved
    assert Path(res.outputs["reconciled_csv"]).exists()
    assert Path(res.outputs["report"]).exists()


# ---------- regression: audit + snapshot collision -------------------------


def test_import_writes_tag_import_audit_event(tmp_env, project_id):
    """FR-9.1 / Playbook rule 7 — every state-changing branch audits.

    Regression for an earlier bug where ``import_tag_sources`` wrote a
    ``tag_runs`` row with no audit event.
    """
    before = len(audit_service.list_events(project_id=project_id))
    paths = _three_sources(tmp_env)
    result = tag_service.import_tag_sources(project_id, paths)
    events = audit_service.list_events(project_id=project_id)
    assert len(events) == before + 1
    ev = events[0]
    assert ev.event_type == "tag_import"
    assert ev.payload["run_id"] == result.run_id
    assert ev.payload["source_a_count"] == result.source_a_count
    assert ev.payload["source_b_count"] == result.source_b_count
    assert ev.payload["source_c_count"] == result.source_c_count


def test_approve_back_to_back_in_same_second_keeps_both_snapshots(
    tmp_env, project_id, monkeypatch
):
    """Two approvals in the same UTC second must produce two distinct
    snapshot folders; collision would silently overwrite the prior snapshot.
    """
    paths = _three_sources(tmp_env)
    rec = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
    )
    ids = [s.mapping_id for s in rec.suggestions]

    # First approval seeds the live outputs.
    tag_service.approve(
        project_id,
        rec.run_id,
        TagApproveRequest(approved_mapping_ids=ids, actor="local_user"),
    )

    # Force the snapshot label to be identical for the next two approvals.
    from src.services import audit_service as audsvc

    monkeypatch.setattr(audsvc, "_snapshot_label", lambda: "20260101T000000Z")

    # Two more approvals in the "same second" — both must snapshot.
    tag_service.approve(
        project_id,
        rec.run_id,
        TagApproveRequest(approved_mapping_ids=ids[:1], actor="local_user"),
    )
    tag_service.approve(
        project_id,
        rec.run_id,
        TagApproveRequest(approved_mapping_ids=ids, actor="local_user"),
    )

    out_dir = Path(tmp_env["outputs_dir"]) / "tags" / rec.run_id
    snapshots = sorted((out_dir / "snapshots").iterdir())
    # First (real-clock) + two same-second ones = at least 2 unique folders
    # under the forced label, plus any earlier snapshot from approval #1.
    forced_label_dirs = [
        s for s in snapshots if s.name.startswith("20260101T000000Z")
    ]
    assert len(forced_label_dirs) == 2, [s.name for s in snapshots]
    # And both still contain the snapshotted CSV.
    for snap in forced_label_dirs:
        assert (snap / "reconciled_tags.csv").exists()
