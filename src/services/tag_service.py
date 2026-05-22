"""Tag service — FR-5 (import) + FR-6 (reconcile + approve).

Signatures per API Contract §7:
    import_tag_sources(project_id, paths, actor) -> TagImportResult
    reconcile(project_id, req, actor) -> TagReconcileResult     # DRY-RUN
    approve(project_id, run_id, req, actor) -> TagApproveResult

Contract highlights (FR-6.5 / AT-4):
  * `reconcile` writes a tag_run + tag_mappings row but NEVER produces files
    in `outputs/tags/{run_id}/`. The directory may not even exist after a
    dry-run.
  * `approve` is the only function that writes reconciled outputs. It
    snapshots any prior outputs into `snapshots/<iso-timestamp>/` before
    overwriting (FR-6.7).

Audit events `tag_reconcile` and `tag_approve` are emitted in the same
transaction as the primary write (Playbook rule 7).
"""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from typing import Any

from src.domain.enums import EventType
from src.domain.errors import NotFoundError, ValidationError
from src.domain.ids import new_id
from src.domain.matching import (
    SOURCE_KEYS,
    Mapping,
    count_duplicates,
    count_missing,
    suggest_mappings,
)
from src.domain.models import (
    TagApproveRequest,
    TagApproveResult,
    TagImportResult,
    TagReconcileRequest,
    TagReconcileResult,
    TagSourcePaths,
    TagSuggestion,
)
from src.infrastructure.file_store import output_dir, staged_writes
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.infrastructure.tag_io import (
    read_tag_source,
    write_reconciled_csv,
    write_reconciliation_html,
)
from src.persistence.db import get_conn
from src.persistence.repositories import (
    projects_get,
    tag_mappings_approve,
    tag_mappings_for_run,
    tag_mappings_insert_many,
    tag_mappings_reset_approved,
    tag_runs_get,
    tag_runs_insert,
    tag_runs_update,
)
from src.services import audit_service

log = get_logger(__name__)


def _now_iso_utc() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _require_project(conn, project_id: str) -> dict[str, Any]:
    row = projects_get(conn, project_id)
    if row is None:
        raise NotFoundError(
            f"Project {project_id!r} not found.", {"field": "project_id"}
        )
    return row


def _read_three_sources(
    paths: TagSourcePaths,
) -> tuple[dict[str, list[str]], dict[str, dict[str, Any]]]:
    """Read all three tag sources — supports CSV, PDF, and Excel."""
    tags_a, info_a = read_tag_source(paths.source_a_path)
    tags_b, info_b = read_tag_source(paths.source_b_path)
    tags_c, info_c = read_tag_source(paths.source_c_path)
    return (
        {"a": tags_a, "b": tags_b, "c": tags_c},
        {"a": info_a, "b": info_b, "c": info_c},
    )


def _to_suggestion(mapping_id: str, m: Mapping) -> TagSuggestion:
    return TagSuggestion(
        mapping_id=mapping_id,
        from_tag=m.from_tag,
        to_tag=m.to_tag,
        rule_applied=m.rule_applied,
        confidence=m.confidence,
        sources_present={k: bool(m.sources_present.get(k, False)) for k in SOURCE_KEYS},
    )


# --- public API -----------------------------------------------------------


def import_tag_sources(
    project_id: str,
    paths: TagSourcePaths,
    actor: str = "local_user",
) -> TagImportResult:
    """FR-5 — read CSVs, persist a tag_run row, return per-source counts.

    No matching is performed. Use `reconcile` for the dry-run analysis.
    """
    correlation_id = new_correlation_id()
    tags_by_source, _info = _read_three_sources(paths)

    run_id = new_id("tag")
    now = _now_iso_utc()
    source_counts = {
        "source_a_count": len(tags_by_source["a"]),
        "source_b_count": len(tags_by_source["b"]),
        "source_c_count": len(tags_by_source["c"]),
    }
    with get_conn() as conn:
        _require_project(conn, project_id)
        tag_runs_insert(
            conn,
            {
                "tag_run_id": run_id,
                "project_id": project_id,
                "source_a_path": paths.source_a_path,
                "source_b_path": paths.source_b_path,
                "source_c_path": paths.source_c_path,
                "suggestion_count": 0,
                "missing_count": 0,
                "duplicate_count": 0,
                "mapping_path": None,
                "approved_flag": 0,
                "approved_at": None,
                "approved_by": None,
                "created_at": now,
            },
        )
        # FR-9.1 / Playbook rule 7: state-changing branch must audit.
        audit_service.record(
            event_type=EventType.TAG_IMPORT.value,
            project_id=project_id,
            actor=actor,
            payload={"run_id": run_id, **source_counts},
            correlation_id=correlation_id,
            conn=conn,
        )

    log.info(
        "tag_import",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "run_id": run_id,
        },
    )
    return TagImportResult(
        run_id=run_id,
        source_a_count=source_counts["source_a_count"],
        source_b_count=source_counts["source_b_count"],
        source_c_count=source_counts["source_c_count"],
    )


def reconcile(
    project_id: str,
    req: TagReconcileRequest,
    actor: str = "local_user",
) -> TagReconcileResult:
    """FR-6 — DRY RUN. Compute suggestions, persist run + mappings, NO files."""
    correlation_id = new_correlation_id()
    tags_by_source, _info = _read_three_sources(
        TagSourcePaths(
            source_a_path=req.source_a_path,
            source_b_path=req.source_b_path,
            source_c_path=req.source_c_path,
        )
    )

    raw_mappings = suggest_mappings(
        tags_by_source, threshold=req.similarity_threshold
    )
    missing_n = count_missing(tags_by_source)
    duplicate_n = count_duplicates(tags_by_source)

    run_id = new_id("tag")
    now = _now_iso_utc()
    suggestions: list[TagSuggestion] = []
    mapping_rows: list[dict[str, Any]] = []
    for m in raw_mappings:
        mapping_id = new_id("map")
        suggestions.append(_to_suggestion(mapping_id, m))
        mapping_rows.append(
            {
                "mapping_id": mapping_id,
                "tag_run_id": run_id,
                "from_tag": m.from_tag,
                "to_tag": m.to_tag,
                "rule_applied": m.rule_applied,
                "confidence": float(m.confidence),
                "approved_flag": 0,
            }
        )

    with get_conn() as conn:
        _require_project(conn, project_id)
        tag_runs_insert(
            conn,
            {
                "tag_run_id": run_id,
                "project_id": project_id,
                "source_a_path": req.source_a_path,
                "source_b_path": req.source_b_path,
                "source_c_path": req.source_c_path,
                "suggestion_count": len(mapping_rows),
                "missing_count": missing_n,
                "duplicate_count": duplicate_n,
                "mapping_path": None,
                "approved_flag": 0,
                "approved_at": None,
                "approved_by": None,
                "created_at": now,
            },
        )
        tag_mappings_insert_many(conn, mapping_rows)
        audit_service.record(
            event_type=EventType.TAG_RECONCILE.value,
            project_id=project_id,
            actor=actor,
            payload={
                "run_id": run_id,
                "suggestion_count": len(mapping_rows),
                "missing_count": missing_n,
                "duplicate_count": duplicate_n,
                "similarity_threshold": req.similarity_threshold,
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    summary = {
        "source_a_count": len(tags_by_source["a"]),
        "source_b_count": len(tags_by_source["b"]),
        "source_c_count": len(tags_by_source["c"]),
        "missing_count": missing_n,
        "duplicate_count": duplicate_n,
        "suggested_mapping_count": len(mapping_rows),
    }
    log.info(
        "tag_reconcile",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "run_id": run_id,
            **summary,
        },
    )
    return TagReconcileResult(
        run_id=run_id, summary=summary, suggestions=suggestions
    )


def approve(
    project_id: str,
    run_id: str,
    req: TagApproveRequest,
    actor: str = "local_user",
) -> TagApproveResult:
    """FR-6.5..FR-6.8 — write outputs, snapshot prior, mark run approved."""
    if not req.approved_mapping_ids:
        raise ValidationError(
            "At least one mapping must be approved.",
            {"field": "approved_mapping_ids"},
        )

    correlation_id = new_correlation_id()
    out_dir = output_dir("tags", run_id)
    csv_path = out_dir / "reconciled_tags.csv"
    html_path = out_dir / "reconciliation_report.html"

    # B3 FIX: write the live csv + html into sibling temps via staged_writes.
    # The temp→final renames happen on clean staged_writes exit, which is
    # AFTER the inner conn block has committed. A failed audit/DB write
    # deletes both temps; the live files never see a partial state.
    with staged_writes([csv_path, html_path]) as staged:
        with get_conn() as conn:
            project = _require_project(conn, project_id)
            run = tag_runs_get(conn, run_id)
            if run is None or run["project_id"] != project_id:
                raise NotFoundError(
                    f"Tag run {run_id!r} not found.", {"field": "run_id"}
                )

            existing = tag_mappings_for_run(conn, run_id)
            existing_ids = {m["mapping_id"] for m in existing}
            unknown = [
                mid for mid in req.approved_mapping_ids if mid not in existing_ids
            ]
            if unknown:
                raise ValidationError(
                    f"Unknown mapping_id(s) for run {run_id}: {unknown}",
                    {"field": "approved_mapping_ids", "unknown": unknown},
                )

            # FR-6.7 snapshot prior outputs BEFORE overwriting. The snapshot
            # is a backup of the existing live files (still in place at this
            # point — staged temps haven't been renamed in yet). If the audit
            # below fails, the rollback leaves the live files unchanged and
            # the snapshot becomes a redundant orphan (acceptable).
            if csv_path.exists() or html_path.exists():
                snap_dir = audit_service._unique_snapshot_dir(
                    out_dir / "snapshots"
                )
                for src in (csv_path, html_path):
                    if src.exists():
                        shutil.copy2(src, snap_dir / src.name)

            # Reset prior approvals, then flip the selected subset.
            tag_mappings_reset_approved(conn, run_id)
            flipped = tag_mappings_approve(conn, run_id, req.approved_mapping_ids)

            approved_set = set(req.approved_mapping_ids)
            approved_rows = [
                {
                    "from_tag": m["from_tag"],
                    "to_tag": m["to_tag"],
                    "rule_applied": m["rule_applied"],
                    "confidence": float(m["confidence"]),
                    "sources_present": {},
                }
                for m in existing
                if m["mapping_id"] in approved_set
            ]
            rejected_rows = [
                {
                    "from_tag": m["from_tag"],
                    "to_tag": m["to_tag"],
                    "rule_applied": m["rule_applied"],
                    "confidence": float(m["confidence"]),
                    "sources_present": {},
                }
                for m in existing
                if m["mapping_id"] not in approved_set
            ]

            write_reconciled_csv(staged[csv_path], approved_rows)
            write_reconciliation_html(
                staged[html_path],
                project_name=project["name"],
                actor=actor,
                generated_at=_now_utc(),
                run_id=run_id,
                summary={
                    "approved": len(approved_rows),
                    "rejected": len(rejected_rows),
                    "total_suggested": len(existing),
                    "missing_count": run["missing_count"],
                    "duplicate_count": run["duplicate_count"],
                },
                approved_mappings=approved_rows,
                rejected_mappings=rejected_rows,
            )

            approved_at = _now_iso_utc()
            tag_runs_update(
                conn,
                run_id,
                {
                    "approved_flag": 1,
                    "approved_at": approved_at,
                    "approved_by": actor,
                    "mapping_path": csv_path.as_posix(),
                },
            )
            audit_id = audit_service.record(
                event_type=EventType.TAG_APPROVE.value,
                project_id=project_id,
                actor=actor,
                payload={
                    "run_id": run_id,
                    "approved_count": flipped,
                    "outputs": {
                        "reconciled_csv": csv_path.as_posix(),
                        "report": html_path.as_posix(),
                    },
                },
                correlation_id=correlation_id,
                conn=conn,
            )

    # Promote approved normalisations to canonical values (best-effort — a
    # canonical-service failure must never block a tag approval).
    for row in approved_rows:
        to_tag = row.get("to_tag", "")
        from_tag = row.get("from_tag", "")
        if to_tag and to_tag != from_tag:
            try:
                from src.services import canonical_equipment_service  # lazy to avoid circular import
                canonical_equipment_service.set_canonical_value(
                    project_id,
                    to_tag,
                    "canonical_tag",
                    to_tag,
                    unit=None,
                    actor=actor,
                )
            except Exception as _exc:
                log.warning(
                    "tag_approve_canonical_write_failed",
                    extra={
                        "project_id": project_id,
                        "to_tag": to_tag,
                        "error": str(_exc),
                    },
                )

    log.info(
        "tag_approve",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "run_id": run_id,
            "approved_count": flipped,
        },
    )
    return TagApproveResult(
        run_id=run_id,
        approved=True,
        approved_at=datetime.fromisoformat(approved_at.replace("Z", "+00:00")),
        outputs={
            "reconciled_csv": csv_path.as_posix(),
            "report": html_path.as_posix(),
        },
        audit_id=audit_id,
    )


def _snapshot_label() -> str:
    """Filesystem-safe ISO timestamp (no colons) for snapshot folder names."""
    return _now_utc().strftime("%Y%m%dT%H%M%SZ")
