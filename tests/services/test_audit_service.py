"""Service tests for audit_service (FR-9).

Covers:
  * FR-9.1   — every action emits exactly one audit row (asserted from
               existing service tests; this file checks coverage by event_type).
  * FR-9.2   — every event has audit_id, project_id, event_type, actor,
               occurred_at (Z-suffixed), and a payload dict.
  * FR-9.3   — rollback restores the most recent snapshot; unknown target
               raises RollbackTargetMissingError.
  * FR-9.4   — pre-rollback state is itself snapshotted, so two rollbacks
               can co-exist with full history.
  * FR-9.5   — list_events filters by event_type, date range, and actor;
               result is reverse-chronological.
  * AT-8     — re-approve a tag run (creates a snapshot), rollback, prior
               output state is restored and a `rollback` audit event is
               present.
"""

from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.domain.errors import (
    NotFoundError,
    RollbackTargetMissingError,
    ValidationError,
)
from src.domain.models import (
    ProjectCreate,
    RollbackRequest,
    TagApproveRequest,
    TagReconcileRequest,
)
from src.services import (
    audit_service,
    commissioning_service,
    project_service,
    tag_service,
)

# ---------- shared fixtures ------------------------------------------------


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    proj = project_service.create_project(
        ProjectCreate(name="AuditTest", base_path=str(project_base_path)),
        actor="alice",
    )
    return proj.project_id


def _seed_tag_csv(path: Path, rows: list[tuple[str, str]]) -> None:
    """Tiny tag CSV writer — `(tag, description)` rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["tag", "description"])
        writer.writerows(rows)


@pytest.fixture
def tag_run_with_snapshot(tmp_env, project_id):
    """Run reconcile + approve + re-approve so a snapshot exists.

    Each approval picks a *different* subset of suggestions so the live
    output bytes after the 2nd approve genuinely differ from the snapshot
    captured before it. Returns ``(run_id, out_dir, snapshot_dir)`` where
    ``snapshot_dir`` holds the FIRST approval's outputs.
    """
    root = Path(tmp_env["root"])
    a = root / "tagsA.csv"
    b = root / "tagsB.csv"
    c = root / "tagsC.csv"
    # Three sources, each with a different variant for the same two tags so
    # reconciliation produces ≥2 suggestions to choose between.
    _seed_tag_csv(a, [("AHU-L03-01", "Air handler"), ("FCU-L02-12", "Fan coil")])
    _seed_tag_csv(b, [("AHU-L03.01", "Air handler"), ("FCU.L02.12", "Fan coil")])
    _seed_tag_csv(c, [("AHU_L03_01", "Air handler"), ("FCU L02-12", "Fan coil")])

    rec = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=str(a),
            source_b_path=str(b),
            source_c_path=str(c),
        ),
    )
    assert len(rec.suggestions) >= 2, "fixture expected ≥2 suggestions"
    first = [rec.suggestions[0].mapping_id]
    both = [s.mapping_id for s in rec.suggestions[:2]]
    # First approval: 1 mapping → writes outputs (no snapshot yet).
    tag_service.approve(
        project_id,
        rec.run_id,
        TagApproveRequest(approved_mapping_ids=first, actor="bob"),
    )
    # Second approval: 2 mappings → snapshots prior outputs first, then
    # writes a CSV with one extra row. Live ≠ snapshot.
    tag_service.approve(
        project_id,
        rec.run_id,
        TagApproveRequest(approved_mapping_ids=both, actor="bob"),
    )
    out_dir = Path(tmp_env["outputs_dir"]) / "tags" / rec.run_id
    snap_root = out_dir / "snapshots"
    snaps = sorted(p for p in snap_root.iterdir() if p.is_dir())
    assert snaps, "fixture expected to produce at least one snapshot"
    return rec.run_id, out_dir, snaps[-1]


# ---------- FR-9.5: list_events filters ------------------------------------


def test_list_events_default_reverse_chronological(project_id):
    audit_service.record(
        event_type="custom_event",
        project_id=project_id,
        actor="bob",
        payload={"step": 1},
    )
    audit_service.record(
        event_type="custom_event",
        project_id=project_id,
        actor="bob",
        payload={"step": 2},
    )
    events = audit_service.list_events(project_id=project_id, limit=10)
    custom = [e for e in events if e.event_type == "custom_event"]
    # Most recent first: step 2 occurs after step 1
    assert custom[0].payload["step"] == 2
    assert custom[1].payload["step"] == 1


def test_list_events_filters_by_event_type(project_id):
    audit_service.record(
        event_type="alpha", project_id=project_id, actor="bob", payload={}
    )
    audit_service.record(
        event_type="beta", project_id=project_id, actor="bob", payload={}
    )
    events = audit_service.list_events(
        project_id=project_id, event_types=["alpha"]
    )
    assert all(e.event_type == "alpha" for e in events)
    assert any(e.event_type == "alpha" for e in events)


def test_list_events_filters_by_actor(project_id):
    audit_service.record(
        event_type="t", project_id=project_id, actor="alice", payload={}
    )
    audit_service.record(
        event_type="t", project_id=project_id, actor="bob", payload={}
    )
    events = audit_service.list_events(project_id=project_id, actor="alice")
    assert all("alice" in e.actor for e in events)


def test_list_events_filters_by_date_range(project_id):
    audit_service.record(
        event_type="ranged", project_id=project_id, actor="bob", payload={}
    )
    now = datetime.now(UTC)
    after = now - timedelta(seconds=5)
    before = now + timedelta(seconds=5)
    events = audit_service.list_events(
        project_id=project_id,
        event_types=["ranged"],
        occurred_after=after,
        occurred_before=before,
    )
    assert any(e.event_type == "ranged" for e in events)
    # Out-of-range yields nothing
    far_future = now + timedelta(days=30)
    out = audit_service.list_events(
        project_id=project_id,
        event_types=["ranged"],
        occurred_after=far_future,
    )
    assert out == []


# ---------- FR-9.2: row shape ----------------------------------------------


def test_event_row_shape(project_id):
    audit_service.record(
        event_type="shape_check",
        project_id=project_id,
        actor="bob",
        payload={"k": "v"},
        correlation_id="corr-1",
    )
    events = audit_service.list_events(
        project_id=project_id, event_types=["shape_check"]
    )
    ev = events[0]
    assert ev.audit_id.startswith("audit_")
    assert ev.project_id == project_id
    assert ev.event_type == "shape_check"
    assert ev.actor == "bob"
    assert ev.payload == {"k": "v"}
    assert ev.correlation_id == "corr-1"
    # Z-suffix means tz-aware UTC after deserialisation
    assert ev.occurred_at.tzinfo is not None


# ---------- FR-9.3 + AT-8: tag rollback happy path -------------------------


def test_rollback_tag_reconciliation_at8(project_id, tag_run_with_snapshot):
    """AT-8: rollback restores prior export state + emits rollback audit row."""
    run_id, out_dir, snap_dir = tag_run_with_snapshot
    snap_csv = snap_dir / "reconciled_tags.csv"
    live_csv = out_dir / "reconciled_tags.csv"
    snapshot_bytes = snap_csv.read_bytes()
    live_bytes_pre = live_csv.read_bytes()

    result = audit_service.rollback(
        project_id,
        RollbackRequest(
            workflow_type="tag_reconciliation", target_run_id=run_id
        ),
        actor="alice",
    )
    assert result.rolled_back is True
    assert Path(result.restored_snapshot).resolve() == snap_dir.resolve()

    # Live file now matches the snapshot we restored from
    assert live_csv.read_bytes() == snapshot_bytes
    # FR-9.4: pre-rollback state preserved as a NEW snapshot
    new_snaps = sorted(p for p in (out_dir / "snapshots").iterdir() if p.is_dir())
    assert len(new_snaps) >= 2
    pre_rollback_snapshot = new_snaps[-1]
    assert pre_rollback_snapshot != snap_dir
    assert (pre_rollback_snapshot / "reconciled_tags.csv").read_bytes() == live_bytes_pre

    # FR-9.1: rollback event written
    events = audit_service.list_events(project_id=project_id, limit=20)
    rb = [e for e in events if e.event_type == "rollback"]
    assert rb, "expected one rollback audit event"
    ev = rb[0]
    assert ev.actor == "alice"
    assert ev.payload.get("workflow_type") == "tag_reconciliation"
    assert ev.payload.get("target_run_id") == run_id
    assert ev.audit_id == result.audit_id


def test_rollback_missing_snapshot_raises(project_id, tmp_env):
    """No snapshot folder → EC-ROLLBACK_TARGET_MISSING."""
    # Create a tag run that was never re-approved (no snapshot).
    root = Path(tmp_env["root"])
    a = root / "x.csv"
    b = root / "y.csv"
    c = root / "z.csv"
    rows = [("AHU-1", "x")]
    _seed_tag_csv(a, rows)
    _seed_tag_csv(b, rows)
    _seed_tag_csv(c, rows)
    rec = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=str(a), source_b_path=str(b), source_c_path=str(c)
        ),
    )
    if rec.suggestions:
        tag_service.approve(
            project_id,
            rec.run_id,
            TagApproveRequest(
                approved_mapping_ids=[rec.suggestions[0].mapping_id],
                actor="bob",
            ),
        )
    with pytest.raises(RollbackTargetMissingError):
        audit_service.rollback(
            project_id,
            RollbackRequest(
                workflow_type="tag_reconciliation", target_run_id=rec.run_id
            ),
        )


def test_rollback_unknown_run_raises(project_id):
    with pytest.raises(RollbackTargetMissingError):
        audit_service.rollback(
            project_id,
            RollbackRequest(
                workflow_type="tag_reconciliation",
                target_run_id="tag_doesnotexist",
            ),
        )


def test_rollback_unknown_project_raises(tmp_env):
    with pytest.raises(NotFoundError):
        audit_service.rollback(
            "proj_missing",
            RollbackRequest(
                workflow_type="tag_reconciliation", target_run_id="tag_x"
            ),
        )


# ---------- FR-9.4: two consecutive rollbacks ------------------------------


def test_two_rollbacks_both_audited_and_recoverable(
    project_id, tag_run_with_snapshot
):
    run_id, out_dir, _ = tag_run_with_snapshot
    state_after_reapprove = (out_dir / "reconciled_tags.csv").read_bytes()

    # First rollback: restores first-approval state.
    audit_service.rollback(
        project_id,
        RollbackRequest(
            workflow_type="tag_reconciliation", target_run_id=run_id
        ),
        actor="alice",
    )
    state_after_rb1 = (out_dir / "reconciled_tags.csv").read_bytes()
    assert state_after_rb1 != state_after_reapprove

    # Second rollback: should restore the (newly snapshotted) state we had
    # right before rollback 1 — i.e. the re-approval state.
    audit_service.rollback(
        project_id,
        RollbackRequest(
            workflow_type="tag_reconciliation", target_run_id=run_id
        ),
        actor="alice",
    )
    state_after_rb2 = (out_dir / "reconciled_tags.csv").read_bytes()
    assert state_after_rb2 == state_after_reapprove

    # Both rollback events present.
    events = audit_service.list_events(project_id=project_id, limit=50)
    rb = [e for e in events if e.event_type == "rollback"]
    assert len(rb) == 2


# ---------- commissioning rollback -----------------------------------------


def _make_pdf(path: Path, text: str = "hello") -> None:
    """Minimal valid PDF (pypdf can't extract text from this stub but it parses)."""
    content = (
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\n"
        b"xref\n0 4\n0000000000 65535 f\n"
        b"0000000010 00000 n\n0000000055 00000 n\n0000000102 00000 n\n"
        b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n160\n%%EOF\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def test_rollback_commissioning_pack(project_id, tmp_env):
    """A built pack folder rolls back: live files removed, snapshot kept."""
    from src.domain.models import (
        CommissioningPackRequest,
        PackAttachment,
    )

    # Use a project-relative attachment to satisfy file-store rules.
    attach = (
        Path(tmp_env["data_dir"]) / "projects" / project_id / "uploads" / "x.pdf"
    )
    _make_pdf(attach)

    template = Path(tmp_env["root"]) / "tpl.csv"
    template.parent.mkdir(parents=True, exist_ok=True)
    template.write_text(
        "item,required,category,notes\n"
        "Pre-start checklist,Y,certificates,\n",
        encoding="utf-8",
    )
    pack_result = commissioning_service.build_pack(
        project_id,
        CommissioningPackRequest(
            area_or_system="AHU-L03-01",
            checklist_template=str(template),
            attachments=[
                PackAttachment(source="browse", path=str(attach), checklist_item="Pre-start checklist")
            ],
            merge_pdfs=False,
        ),
    )
    pack_dir = Path(pack_result.output_path)
    assert (pack_dir / "pack_manifest.json").exists()

    result = audit_service.rollback(
        project_id,
        RollbackRequest(
            workflow_type="commissioning_pack",
            target_run_id=pack_result.pack_id,
        ),
        actor="alice",
    )
    assert result.rolled_back is True
    # Live manifest is gone
    assert not (pack_dir / "pack_manifest.json").exists()
    # State preserved under snapshots
    snap_root = pack_dir / "snapshots"
    assert snap_root.exists() and any(snap_root.iterdir())
    # Audit row written
    events = audit_service.list_events(project_id=project_id, limit=20)
    assert any(e.event_type == "rollback" for e in events)


# ---------- workflow validation --------------------------------------------


def test_rollback_invalid_workflow_type(project_id):
    # Pydantic rejects this at the DTO boundary — surfaces as a model error.
    with pytest.raises(Exception):  # noqa: PT011
        RollbackRequest(workflow_type="not_a_workflow", target_run_id="x")


def test_rollback_blank_target_run_id(project_id):
    with pytest.raises(ValidationError):
        audit_service.rollback(
            project_id,
            RollbackRequest(workflow_type="tag_reconciliation", target_run_id=" "),
        )
