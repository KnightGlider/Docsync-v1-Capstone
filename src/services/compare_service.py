"""Compare service — FR-4 revision compare.

Signatures per API Contract §7:
    list_families(project_id) -> list[str]
    list_versions_for_family(project_id, family_id) -> list[VersionSummary]
    compare_versions(project_id, req: CompareRequest) -> CompareResult
    export_compare(project_id, compare_id) -> ExportResult

Contract highlights:
  - Metadata diff always runs (FR-4.2). Joins documents + document_versions per side.
  - Text diff is best-effort via pypdf (FR-4.3). pdf_tools.extract_text never raises
    (FR-4.4 / AT-10); a SKIPPED result just carries a human-readable reason.
  - `compare_run` audit event fires on compare, `compare_export` on export (FR-9.1).
  - Summary JSON is persisted so `export_compare` can regenerate reports without
    re-extracting PDFs.

`pdf_tools` is imported as a module so tests can monkeypatch `extract_text`.
"""

from __future__ import annotations

import difflib
import json
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.domain.enums import EventType, TextDiffStatus
from src.domain.errors import NotFoundError, ValidationError
from src.domain.ids import new_id
from src.domain.models import (
    CompareRequest,
    CompareResult,
    CompareSummary,
    ExportResult,
    MetadataChange,
    VersionSummary,
)
from src.infrastructure import pdf_tools
from src.infrastructure.exporters import (
    read_summary_json,
    write_compare_csv,
    write_compare_html,
)
from src.infrastructure.file_store import (
    output_dir,
    staged_writes,
    write_text_atomic,
)
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    compare_runs_get,
    compare_runs_insert,
    compare_runs_update,
    document_versions_for_project_family,
    document_versions_get,
    documents_distinct_families,
    documents_get,
    projects_get,
)
from src.services import audit_service

log = get_logger(__name__)

@lru_cache(maxsize=64)
def _cached_extract(path_str: str, mtime: float) -> tuple:
    """LRU-bounded PDF text extraction. Evicts least-recently-used after 64 entries.

    Keyed by (path, mtime) so a re-uploaded file invalidates automatically.
    The previous unbounded dict grew without eviction; 64 entries covers all
    realistic active documents while preventing memory exhaustion on long-running servers.
    """
    return pdf_tools.extract_text(Path(path_str))


def _extract_text_cached(path: Path | str) -> tuple:
    """Extract text from a PDF, using the LRU cache when the file is readable.

    Accepts both ``Path`` and ``str`` to remain compatible with callers that
    store managed file paths as strings.
    """
    p = Path(path)
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return pdf_tools.extract_text(p)
    return _cached_extract(str(p), mtime)


_TEXT_DIFF_PREVIEW_LINES = 200
_TEXT_EXCERPT_CHARS = 12000
_META_FIELDS = ("title", "revision", "status", "issue_date", "level", "discipline")
_EQUIPMENT_TAG_RE = re.compile(
    r"\b(?:AHU|FCU|VAV|CAV|FAN|EF|SF|RAF|OAF|FAHU|MAU|PAC|AC|CU|CH|CT|PMP|PUMP|"
    r"DMP|VCD|FD|SD|BMS|HEX|ERV|HRV)(?=[A-Z0-9_/-]*\d)[A-Z0-9]*"
    r"(?:[-_/][A-Z0-9]+)*\b",
    re.IGNORECASE,
)
_AIRFLOW_RE = re.compile(
    r"\b\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*(?:L/S|LPS|M3/S|M³/S|CFM)\b",
    re.IGNORECASE,
)


def _now_iso_utc() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _parse_iso(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def _require_project(conn, project_id: str) -> dict[str, Any]:
    row = projects_get(conn, project_id)
    if row is None:
        raise NotFoundError(
            f"Project {project_id!r} not found.", {"field": "project_id"}
        )
    return row


def _require_version(
    conn, project_id: str, version_id: str, *, field: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (version_row, document_row). Enforces project match."""
    vrow = document_versions_get(conn, version_id)
    if vrow is None:
        raise NotFoundError(
            f"Version {version_id!r} not found.", {"field": field}
        )
    drow = documents_get(conn, vrow["document_id"])
    if drow is None or drow["project_id"] != project_id:
        raise NotFoundError(
            f"Version {version_id!r} does not belong to project {project_id!r}.",
            {"field": field},
        )
    return vrow, drow


def _version_summary(vrow: dict[str, Any], drow: dict[str, Any]) -> VersionSummary:
    issue_date = vrow.get("issue_date")
    return VersionSummary(
        version_id=vrow["version_id"],
        document_id=vrow["document_id"],
        family_id=drow.get("family_id"),
        filename=drow["filename"],
        revision=vrow.get("revision"),
        issue_date=datetime.fromisoformat(issue_date).date() if issue_date else None,
        upload_date=_parse_iso(vrow["upload_date"]),
    )


def _label(vrow: dict[str, Any], drow: dict[str, Any]) -> str:
    rev = vrow.get("revision") or "—"
    return f"{drow['filename']} ({rev})"


def _compose_side(vrow: dict[str, Any], drow: dict[str, Any]) -> dict[str, Any]:
    """Flatten the fields we diff on."""
    return {
        "title": drow.get("title"),
        "revision": vrow.get("revision"),
        "status": drow.get("status"),
        "issue_date": vrow.get("issue_date"),
        "level": drow.get("level"),
        "discipline": drow.get("discipline"),
    }


def _metadata_changes(
    left: dict[str, Any], right: dict[str, Any]
) -> list[MetadataChange]:
    changes: list[MetadataChange] = []
    for field in _META_FIELDS:
        lval = left.get(field)
        rval = right.get(field)
        if (lval or None) != (rval or None):
            changes.append(
                MetadataChange(
                    field=field,
                    before=str(lval) if lval is not None else None,
                    after=str(rval) if rval is not None else None,
                )
            )
    return changes


def _text_diff(
    left_path: str, right_path: str, left_label: str, right_label: str
) -> tuple[
    TextDiffStatus,
    str | None,
    str | None,
    int | None,
    str | None,
    str | None,
    list[dict[str, str]],
]:
    """Return diff status plus AI/reviewer context.

    Extraction failures collapse to SKIPPED with a combined reason so the compare
    output is always renderable (FR-4.4 / AT-10).
    """
    left_text, left_status, left_reason = _extract_text_cached(left_path)
    right_text, right_status, right_reason = _extract_text_cached(right_path)
    left_excerpt = _limit_text(left_text) if left_status == TextDiffStatus.COMPLETED else None
    right_excerpt = (
        _limit_text(right_text) if right_status == TextDiffStatus.COMPLETED else None
    )

    if left_status != TextDiffStatus.COMPLETED or right_status != TextDiffStatus.COMPLETED:
        reasons = []
        if left_status != TextDiffStatus.COMPLETED:
            reasons.append(f"left: {left_reason or left_status.value}")
        if right_status != TextDiffStatus.COMPLETED:
            reasons.append(f"right: {right_reason or right_status.value}")
        return (
            TextDiffStatus.SKIPPED,
            "; ".join(reasons),
            None,
            None,
            left_excerpt,
            right_excerpt,
            [],
        )

    left_lines = left_text.splitlines()
    right_lines = right_text.splitlines()
    diff_iter = difflib.unified_diff(
        left_lines,
        right_lines,
        fromfile=left_label,
        tofile=right_label,
        lineterm="",
    )
    diff_lines = list(diff_iter)
    likely = sum(1 for line in diff_lines if line.startswith("@@"))
    preview = "\n".join(diff_lines[:_TEXT_DIFF_PREVIEW_LINES])
    if len(diff_lines) > _TEXT_DIFF_PREVIEW_LINES:
        preview += "\n… (truncated)"
    equipment_comparison = _equipment_airflow_comparison(left_text, right_text)
    return (
        TextDiffStatus.COMPLETED,
        None,
        preview,
        likely,
        left_excerpt,
        right_excerpt,
        equipment_comparison,
    )


def _limit_text(text: str, limit: int = _TEXT_EXCERPT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "\n[truncated]"


def _clean_tag(raw: str) -> str:
    return raw.strip(".,;:()[]{}").upper().replace("_", "-")


def _normalise_airflow(raw: str) -> str:
    return " ".join(raw.upper().replace("LPS", "L/S").split())


def _extract_equipment_airflows(text: str) -> dict[str, dict[str, Any]]:
    lines = [line.strip() for line in text.splitlines()]
    found: dict[str, dict[str, Any]] = {}
    for idx, line in enumerate(lines):
        if not line:
            continue
        tags = [_clean_tag(match.group(0)) for match in _EQUIPMENT_TAG_RE.finditer(line)]
        if not tags:
            continue
        window = " ".join(lines[idx : min(idx + 3, len(lines))])
        same_line_airflows = [
            _normalise_airflow(match.group(0)) for match in _AIRFLOW_RE.finditer(line)
        ]
        nearby_airflows = [
            _normalise_airflow(match.group(0)) for match in _AIRFLOW_RE.finditer(window)
        ]
        airflows = same_line_airflows or nearby_airflows
        evidence = window[:240]
        for tag in tags:
            row = found.setdefault(tag, {"airflows": [], "evidence": []})
            for airflow in airflows:
                if airflow not in row["airflows"]:
                    row["airflows"].append(airflow)
            if evidence and evidence not in row["evidence"]:
                row["evidence"].append(evidence)
    return found


def _equipment_airflow_comparison(left_text: str, right_text: str) -> list[dict[str, str]]:
    left = _extract_equipment_airflows(left_text)
    right = _extract_equipment_airflows(right_text)
    rows: list[dict[str, str]] = []
    for tag in sorted(set(left) | set(right)):
        left_airflows = left.get(tag, {}).get("airflows", [])
        right_airflows = right.get(tag, {}).get("airflows", [])
        left_value = "; ".join(left_airflows) if left_airflows else "TBD"
        right_value = "; ".join(right_airflows) if right_airflows else "TBD"
        if tag not in left:
            status = "missing_in_left"
            comment = "Tag appears only in the right revision text."
        elif tag not in right:
            status = "missing_in_right"
            comment = "Tag appears only in the left revision text."
        elif left_airflows and right_airflows and left_airflows == right_airflows:
            status = "matches"
            comment = "Airflow value appears unchanged in extracted text."
        elif left_airflows and right_airflows:
            status = "changed"
            comment = "Airflow value differs between revisions."
        else:
            status = "needs_review"
            comment = "Tag appears in both revisions but airflow value is not clear."
        rows.append(
            {
                "equipment_tag": tag,
                "left_airflow": left_value,
                "right_airflow": right_value,
                "status": status,
                "comment": comment,
                "left_evidence": " | ".join(left.get(tag, {}).get("evidence", [])[:2]),
                "right_evidence": " | ".join(right.get(tag, {}).get("evidence", [])[:2]),
            }
        )
    return rows


# --- public API -----------------------------------------------------------


def list_families(project_id: str) -> list[str]:
    """FR-4.1 — distinct family_ids registered for this project."""
    with get_conn() as conn:
        _require_project(conn, project_id)
        return documents_distinct_families(conn, project_id)


def list_versions_for_family(
    project_id: str, family_id: str
) -> list[VersionSummary]:
    """FR-4.1 — version picker feed."""
    with get_conn() as conn:
        _require_project(conn, project_id)
        rows = document_versions_for_project_family(conn, project_id, family_id)
    out: list[VersionSummary] = []
    for r in rows:
        issue_date = r.get("issue_date")
        out.append(
            VersionSummary(
                version_id=r["version_id"],
                document_id=r["document_id"],
                family_id=r.get("family_id"),
                filename=r["filename"],
                revision=r.get("revision"),
                issue_date=(
                    datetime.fromisoformat(issue_date).date() if issue_date else None
                ),
                upload_date=_parse_iso(r["upload_date"]),
            )
        )
    return out


def compare_versions(
    project_id: str,
    req: CompareRequest,
    actor: str = "local_user",
) -> CompareResult:
    """FR-4.2, FR-4.3, FR-4.6 — diff metadata, attempt text diff, persist run."""
    if req.left_version_id == req.right_version_id:
        raise ValidationError(
            "Left and right versions must differ.",
            {"field": "right_version_id"},
        )

    correlation_id = new_correlation_id()
    compare_id = new_id("cmp")
    now_iso = _now_iso_utc()

    with get_conn() as conn:
        _require_project(conn, project_id)
        left_v, left_d = _require_version(
            conn, project_id, req.left_version_id, field="left_version_id"
        )
        right_v, right_d = _require_version(
            conn, project_id, req.right_version_id, field="right_version_id"
        )

        meta_changes = _metadata_changes(
            _compose_side(left_v, left_d), _compose_side(right_v, right_d)
        )

        if req.include_text_diff:
            (
                status,
                reason,
                preview,
                likely,
                left_text_excerpt,
                right_text_excerpt,
                equipment_airflow_comparison,
            ) = _text_diff(
                left_d["stored_path"],
                right_d["stored_path"],
                _label(left_v, left_d),
                _label(right_v, right_d),
            )
        else:
            status = TextDiffStatus.SKIPPED
            reason = "Text diff disabled by caller."
            preview = None
            likely = None
            left_text_excerpt = None
            right_text_excerpt = None
            equipment_airflow_comparison = []

        # B3 FIX: compute summary.json content in memory; write AFTER commit.
        # The summary path is deterministic from compare_id, so the DB row
        # records it before the file exists.
        out_dir = output_dir("compare", compare_id)
        summary_path = out_dir / "summary.json"
        payload = {
            "compare_id": compare_id,
            "project_id": project_id,
            "generated_at": now_iso,
            "actor": actor,
            "left": {
                "version_id": left_v["version_id"],
                "document_id": left_d["document_id"],
                "label": _label(left_v, left_d),
                "stored_path": left_d["stored_path"],
            },
            "right": {
                "version_id": right_v["version_id"],
                "document_id": right_d["document_id"],
                "label": _label(right_v, right_d),
                "stored_path": right_d["stored_path"],
            },
            "metadata_changes": [c.model_dump() for c in meta_changes],
            "text_diff_status": status.value,
            "text_diff_reason": reason,
            "text_diff_preview": preview,
            "left_text_excerpt": left_text_excerpt,
            "right_text_excerpt": right_text_excerpt,
            "equipment_airflow_comparison": equipment_airflow_comparison,
            "likely_changed_sections": likely,
        }
        summary_text = json.dumps(
            payload, indent=2, default=str, ensure_ascii=False
        )

        all_tags = sorted({
            row["equipment_tag"]
            for row in equipment_airflow_comparison
            if row.get("equipment_tag")
        })
        tags_str = ",".join(all_tags) if all_tags else None

        compare_runs_insert(
            conn,
            {
                "compare_id": compare_id,
                "project_id": project_id,
                "left_version_id": left_v["version_id"],
                "right_version_id": right_v["version_id"],
                "summary_path": summary_path.as_posix(),
                "text_diff_status": status.value,
                "exported_flag": 0,
                "tags_mentioned": tags_str,
                "created_at": now_iso,
            },
        )
        audit_service.record(
            event_type=EventType.COMPARE_RUN.value,
            project_id=project_id,
            actor=actor,
            payload={
                "compare_id": compare_id,
                "left_version_id": left_v["version_id"],
                "right_version_id": right_v["version_id"],
                "text_diff_status": status.value,
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    # Transaction committed — write summary.json atomically.
    write_text_atomic(summary_path, summary_text)

    log.info(
        "compare_run",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "compare_id": compare_id,
            "text_diff_status": status.value,
        },
    )
    return CompareResult(
        compare_id=compare_id,
        summary=CompareSummary(
            metadata_changes=meta_changes,
            text_diff_status=status,
            text_diff_reason=reason,
            likely_changed_sections=likely,
        ),
        report_path=None,
    )


def export_compare(
    project_id: str,
    compare_id: str,
    actor: str = "local_user",
) -> ExportResult:
    """FR-4.5, FR-10 — write HTML + CSV alongside the summary; flip exported_flag.

    B3 FIX: HTML+CSV are written into a sibling temp pair via staged_writes;
    they are renamed atomically only after compare_runs_update + audit_service
    commit. A failed DB commit deletes the temps; final paths never see a
    partial state.
    """
    correlation_id = new_correlation_id()
    out_dir = output_dir("compare", compare_id)
    html_path = out_dir / "report.html"
    csv_path = out_dir / "report.csv"

    with staged_writes([html_path, csv_path]) as staged:
        with get_conn() as conn:
            project = _require_project(conn, project_id)
            row = compare_runs_get(conn, compare_id)
            if row is None or row["project_id"] != project_id:
                raise NotFoundError(
                    f"Compare run {compare_id!r} not found.",
                    {"field": "compare_id"},
                )

            summary = read_summary_json(Path(row["summary_path"]))
            metadata_changes = summary.get("metadata_changes", [])

            # Write into staging — finals only become visible on clean exit.
            write_compare_csv(staged[csv_path], metadata_changes)
            write_compare_html(
                staged[html_path],
                project_name=project["name"],
                actor=actor,
                generated_at=_now_utc(),
                compare_id=compare_id,
                left_label=summary["left"]["label"],
                right_label=summary["right"]["label"],
                metadata_changes=metadata_changes,
                text_diff_status=summary["text_diff_status"],
                text_diff_reason=summary.get("text_diff_reason"),
                text_diff_preview=summary.get("text_diff_preview"),
                likely_changed_sections=summary.get("likely_changed_sections"),
            )

            compare_runs_update(conn, compare_id, {"exported_flag": 1})
            audit_service.record(
                event_type=EventType.COMPARE_EXPORT.value,
                project_id=project_id,
                actor=actor,
                payload={
                    "compare_id": compare_id,
                    "report_path": html_path.as_posix(),
                    "csv_path": csv_path.as_posix(),
                },
                correlation_id=correlation_id,
                conn=conn,
            )

    log.info(
        "compare_export",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "compare_id": compare_id,
        },
    )
    return ExportResult(
        compare_id=compare_id,
        report_path=html_path.as_posix(),
        csv_path=csv_path.as_posix(),
    )
