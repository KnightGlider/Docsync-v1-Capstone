"""Register service — FR-2 (intake, filter) and FR-3 (family, supersede).

Signatures per API Contract §7:
    upload_documents(project_id, files, overrides=None, actor="local_user") -> list[DocumentRead]
    list_documents(project_id, filters=None) -> list[DocumentRead]
    patch_document(project_id, document_id, patch, actor="local_user") -> DocumentRead
    mark_supersedes(project_id, superseding_id, superseded_id, actor="local_user") -> None

Every write emits an audit event via the shared transaction (Playbook rule 7).
Source bytes are copied into `data/projects/{project_id}/uploads/` — originals
outside the managed tree are never touched (FR-2.8).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.domain.enums import DocStatus, EventType
from src.domain.equipment_facts import ExtractedEquipmentFact, extract_equipment_facts
from src.domain.errors import FamilyMismatchError, NotFoundError, ValidationError
from src.domain.ids import new_id
from src.domain.models import (
    DocumentFilters,
    DocumentPatch,
    DocumentPlaceholderCreate,
    DocumentPlaceholderRead,
    DocumentRead,
    DocumentSeriesCreate,
    DocumentSeriesRead,
    EquipmentDocumentFactRead,
    StagedUpload,
)
from src.domain.parsing import parse_filename
from src.infrastructure import excel_tools
from src.infrastructure.file_store import (
    copy_file_atomic,
    ensure_dir,
    project_dir,
    uploads_dir,
    write_bytes_atomic,
)
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    document_placeholders_find,
    document_placeholders_get,
    document_placeholders_insert,
    document_placeholders_list,
    document_placeholders_update,
    document_series_find,
    document_series_get,
    document_series_insert,
    document_series_list,
    document_series_update,
    document_versions_insert,
    documents_for_series_ids,
    documents_get,
    documents_insert,
    documents_list,
    documents_patch,
    equipment_document_facts_for_document,
    equipment_document_facts_replace_for_document,
    equipment_document_facts_search,
    projects_get,
)
from src.services import audit_service, project_knowledge_service

log = get_logger(__name__)

DEFAULT_SERIES: tuple[tuple[str, str], ...] = (
    ("Drawings", "DRW"),
    ("Schematics", "SCH"),
    ("Schedules", "SCHD"),
    ("Scope", "SCOPE"),
    ("Calculations", "CALC"),
    ("Specifications", "SPEC"),
    ("Other", "OTHER"),
)
_SERIES_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Schedules", ("schedule", "sched", "equipment list", "register")),
    ("Schematics", ("schematic", "p&id", "pid", "control diagram")),
    ("Scope", ("scope", "specification of work", "sow")),
    ("Calculations", ("calculation", "calc", "heat load", "load calc")),
    ("Drawings", ("drawing", "plan", "layout", "detail", "section")),
)


def _now_iso_utc() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _parse_iso(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def _safe_filename(name: str) -> str:
    """Strip path separators and control characters; preserve extension."""
    clean = re.sub(r"[\x00-\x1f\\/]+", "_", Path(name).name).strip()
    return clean or "unnamed"


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _to_read(row: dict[str, Any]) -> DocumentRead:
    return DocumentRead(
        document_id=row["document_id"],
        project_id=row["project_id"],
        series_id=row.get("series_id"),
        placeholder_id=row.get("placeholder_id"),
        family_id=row.get("family_id"),
        title=row.get("title"),
        filename=row["filename"],
        stored_path=row["stored_path"],
        level=row.get("level"),
        discipline=row.get("discipline"),
        status=DocStatus(row["status"]),
        current_rev=row.get("current_rev"),
        ai_priority=row.get("ai_priority"),
        manual_override=bool(row.get("manual_override") or 0),
        created_at=_parse_iso(row["created_at"]),
        updated_at=_parse_iso(row["updated_at"]),
    )


def _to_series(row: dict[str, Any]) -> DocumentSeriesRead:
    return DocumentSeriesRead(
        series_id=row["series_id"],
        project_id=row["project_id"],
        parent_series_id=row.get("parent_series_id"),
        name=row["name"],
        code=row["code"],
        is_preset=bool(row.get("is_preset") or 0),
        trashed_at=_parse_iso(row["trashed_at"]) if row.get("trashed_at") else None,
        created_at=_parse_iso(row["created_at"]),
        updated_at=_parse_iso(row["updated_at"]),
    )


def _to_placeholder(row: dict[str, Any]) -> DocumentPlaceholderRead:
    return DocumentPlaceholderRead(
        placeholder_id=row["placeholder_id"],
        project_id=row["project_id"],
        series_id=row["series_id"],
        title=row["title"],
        family_id=row.get("family_id"),
        current_document_id=row.get("current_document_id"),
        trashed_at=_parse_iso(row["trashed_at"]) if row.get("trashed_at") else None,
        created_at=_parse_iso(row["created_at"]),
        updated_at=_parse_iso(row["updated_at"]),
    )


def _to_fact(row: Mapping[str, Any]) -> EquipmentDocumentFactRead:
    return EquipmentDocumentFactRead(
        fact_id=str(row["fact_id"]),
        project_id=str(row["project_id"]),
        document_id=str(row["document_id"]),
        equipment_tag=str(row["equipment_tag"]),
        equipment_type=row.get("equipment_type"),
        attribute=str(row["attribute"]),
        value=str(row["value"]),
        unit=row.get("unit"),
        evidence=row.get("evidence"),
        source=str(row["source"]),
        confidence=float(row.get("confidence") or 0),
        created_at=_parse_iso(str(row["created_at"])),
        filename=row.get("filename"),
        document_title=row.get("document_title"),
        revision=row.get("revision"),
        series_name=row.get("series_name"),
        placeholder_title=row.get("placeholder_title"),
        document_status=row.get("document_status"),
    )


def _require_project(conn, project_id: str) -> None:
    if projects_get(conn, project_id) is None:
        raise NotFoundError(
            f"Project {project_id!r} not found.", {"field": "project_id"}
        )


def _code_from_name(name: str) -> str:
    code = re.sub(r"[^A-Z0-9]+", "", name.upper())
    return (code[:12] or "SERIES")


def _safe_folder_name(value: str | None) -> str:
    clean = re.sub(r"[^A-Za-z0-9._ -]+", "_", value or "Unfiled").strip(" ._")
    return clean or "Unfiled"


def _canonical_family_key(value: str | None) -> str:
    text = (value or "").upper()
    text = re.sub(r"(?:(?<=\d)|^)[\[(][A-Z0-9]{1,3}[\])](?=(?:[\s._-]|$))", " ", text)
    text = re.sub(r"\bREV(?:ISION)?[-_\s]*[A-Z0-9]{1,3}\b", " ", text)
    text = re.sub(r"\bR[A-Z0-9]{1,2}\b", " ", text)
    text = re.sub(r"[^A-Z0-9]+", " ", text)
    return " ".join(text.split())


def _infer_series_name(filename: str, title: str | None, discipline: str | None) -> str:
    text = f"{filename} {title or ''} {discipline or ''}".lower()
    for series_name, keywords in _SERIES_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return series_name
    return "Other"


def _fact_document_kind(
    filename: str,
    title: str | None,
    series_name: str | None,
) -> str:
    text = f"{filename} {title or ''} {series_name or ''}".lower()
    water_terms = (
        "chilled water",
        "chw",
        "heating water",
        "hhw",
        "condenser water",
        "cw schematic",
        "water schematic",
        "piping schematic",
    )
    if "schematic" in text and any(term in text for term in water_terms):
        return "water_schematic"
    if "schematic" in text:
        return "air_schematic"
    if (series_name or "").lower() == "drawings":
        return "drawing"
    if (series_name or "").lower() == "schedules":
        return "schedule"
    return "generic"


def _ensure_default_series_txn(
    conn,
    project_id: str,
    *,
    actor: str,
    correlation_id: str | None = None,
) -> list[dict[str, Any]]:
    now = _now_iso_utc()
    created: list[str] = []
    rows: list[dict[str, Any]] = []
    for name, code in DEFAULT_SERIES:
        row = document_series_find(conn, project_id, name, None)
        if row is None:
            row = {
                "series_id": new_id(f"series_{code.lower()}"),
                "project_id": project_id,
                "parent_series_id": None,
                "name": name,
                "code": code,
                "is_preset": 1,
                "created_at": now,
                "updated_at": now,
            }
            document_series_insert(conn, row)
            created.append(name)
        rows.append(row)
    if created:
        audit_service.record(
            event_type=EventType.DOCUMENT_SERIES_CREATE.value,
            project_id=project_id,
            actor=actor,
            payload={"preset_series": created},
            correlation_id=correlation_id,
            conn=conn,
        )
    return rows


def _resolve_series_txn(
    conn,
    project_id: str,
    *,
    series_id: str | None,
    filename: str,
    title: str | None,
    discipline: str | None,
    actor: str,
    correlation_id: str,
) -> dict[str, Any]:
    series_rows = _ensure_default_series_txn(
        conn, project_id, actor=actor, correlation_id=correlation_id
    )
    if series_id:
        row = document_series_get(conn, series_id)
        if row is None or row["project_id"] != project_id:
            raise NotFoundError(
                f"Document series {series_id!r} not found.",
                {"field": "series_id"},
            )
        return row
    inferred = _infer_series_name(filename, title, discipline)
    for row in series_rows:
        if row["name"] == inferred:
            return row
    return next(row for row in series_rows if row["name"] == "Other")


def _resolve_placeholder_txn(
    conn,
    project_id: str,
    *,
    placeholder_id: str | None,
    series_id: str,
    family_id: str | None,
    title: str | None,
    filename: str,
    actor: str,
    correlation_id: str,
) -> dict[str, Any]:
    now = _now_iso_utc()
    if placeholder_id:
        row = document_placeholders_get(conn, placeholder_id)
        if (
            row is None
            or row["project_id"] != project_id
            or row["series_id"] != series_id
        ):
            raise NotFoundError(
                f"Document placeholder {placeholder_id!r} not found in series.",
                {"field": "placeholder_id"},
            )
        return row

    placeholder_title = title or family_id or Path(filename).stem
    row = document_placeholders_find(
        conn,
        project_id,
        series_id,
        family_id,
        title=placeholder_title,
    )
    if row is not None:
        return row
    requested_key = _canonical_family_key(family_id or placeholder_title or filename)
    if requested_key:
        for existing in document_placeholders_list(conn, project_id, series_id):
            existing_key = _canonical_family_key(
                existing.get("family_id") or existing.get("title")
            )
            if existing_key and existing_key == requested_key:
                return existing
    row = {
        "placeholder_id": new_id("ph"),
        "project_id": project_id,
        "series_id": series_id,
        "title": placeholder_title[:160],
        "family_id": family_id,
        "current_document_id": None,
        "created_at": now,
        "updated_at": now,
    }
    document_placeholders_insert(conn, row)
    audit_service.record(
        event_type=EventType.DOCUMENT_PLACEHOLDER_CREATE.value,
        project_id=project_id,
        actor=actor,
        payload={
            "placeholder_id": row["placeholder_id"],
            "series_id": series_id,
            "title": row["title"],
            "family_id": family_id,
        },
        correlation_id=correlation_id,
        conn=conn,
    )
    return row


def _series_folder_path(
    conn,
    series_id: str,
) -> list[str]:
    parts: list[str] = []
    seen: set[str] = set()
    current = document_series_get(conn, series_id)
    while current is not None and current["series_id"] not in seen:
        seen.add(current["series_id"])
        parts.append(_safe_folder_name(current.get("name")))
        parent = current.get("parent_series_id")
        current = document_series_get(conn, parent) if parent else None
    return list(reversed(parts)) or ["Other"]


def _library_path(
    project_id: str,
    lane: str,
    series_parts: list[str],
    placeholder_title: str | None,
    document_id: str,
    filename: str,
) -> Path:
    path = project_dir(project_id) / "library" / lane
    for part in series_parts:
        path /= part
    path /= _safe_folder_name(placeholder_title)
    return path / f"{document_id}{Path(filename).suffix}"


def _index_document_equipment(
    project_id: str,
    document_id: str,
    *,
    actor: str,
    correlation_id: str | None,
    preextracted_text: str | None = None,
) -> None:
    """Refresh the equipment evidence index for one document.

    This runs after the upload bytes are visible on disk. It is automatic but
    conservative: only deterministic facts from extractable text are persisted.

    ``preextracted_text`` may be supplied by callers that already extracted the
    document text (e.g. ``commit_staged_upload`` with a populated
    ``StagedUpload.extracted_text``) to avoid reading the file a second time.
    """
    with get_conn() as conn:
        doc = documents_get(conn, document_id)
        if doc is None or doc["project_id"] != project_id:
            return
        text = preextracted_text if preextracted_text is not None else _document_text_for_equipment_index(doc["stored_path"])
        if text.startswith("[PDF text unavailable"):
            text = ""
        now = _now_iso_utc()
        series = document_series_get(conn, doc["series_id"]) if doc.get("series_id") else None
        document_kind = _fact_document_kind(
            doc["filename"], doc.get("title"), series.get("name") if series else None
        )
        facts = _extract_document_equipment_facts(
            doc["stored_path"],
            text=text,
            document_kind=document_kind,
        )
        facts = _collapse_equipment_facts(facts)
        rows = [
            {
                "fact_id": new_id("fact"),
                "project_id": project_id,
                "document_id": document_id,
                "equipment_tag": fact.equipment_tag,
                "equipment_type": fact.equipment_type,
                "attribute": fact.attribute,
                "value": fact.value,
                "unit": fact.unit,
                "evidence": fact.evidence,
                "source": "deterministic_text",
                "confidence": fact.confidence,
                "created_at": now,
            }
            for fact in facts
        ]
        equipment_document_facts_replace_for_document(conn, document_id, rows)
        audit_service.record(
            event_type=EventType.DOCUMENT_EQUIPMENT_INDEX.value,
            project_id=project_id,
            actor=actor,
            payload={
                "document_id": document_id,
                "filename": doc["filename"],
                "fact_count": len(rows),
                "equipment_count": len({r["equipment_tag"] for r in rows}),
                "source": "deterministic_text",
                "document_kind": document_kind,
            },
            correlation_id=correlation_id,
            conn=conn,
        )


_SCHEDULE_TAG_CELL_RE = re.compile(
    r"^(?:[A-Z]{1,4}-)?(?:AHU|FCU|VAV|CAV|FAN|EF|SF|RAF|OAF|FAHU|MAU|PAC|AC|CU|"
    r"CHLR|CHILLER|CT|PMP|PUMP|CHWP|CWP|HHWP|HEX|HX|EVAP|EVAPORATOR|ERV|"
    r"HRV|DHU|HUM|HUMIDIFIER)(?=[A-Z0-9_/-]*\d)[A-Z0-9]*(?:[-_/][A-Z0-9]+)*$",
    re.IGNORECASE,
)
_NUMBER_CELL_RE = re.compile(r"^\s*(\d{1,3}(?:,\d{3})*|\d+)(?:\.\d+)?\s*$")
_FLOW_WITH_UNIT_RE = re.compile(
    r"\b(\d{1,3}(?:,\d{3})*|\d+)(?:\.\d+)?\s*(L/S|LPS|M3/S|M³/S|CFM)\b",
    re.IGNORECASE,
)


def _extract_document_equipment_facts(
    path: str,
    *,
    text: str,
    document_kind: str,
) -> list[ExtractedEquipmentFact]:
    suffix = Path(path).suffix.lower()
    if suffix in {".xlsx", ".xls"} and document_kind == "schedule":
        schedule_facts = _extract_excel_schedule_facts(path)
        if schedule_facts:
            return schedule_facts
    return extract_equipment_facts(text, document_kind=document_kind)


def _extract_excel_schedule_facts(path: str) -> list[ExtractedEquipmentFact]:
    try:
        _, selected_sheet, df = excel_tools.read_excel_raw(path, nrows=1500)
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "document_equipment_excel_table_failed",
            extra={"path": path, "error": str(exc)},
        )
        return []
    if df.empty:
        return []
    matrix = [
        [_clean_excel_cell(cell) for cell in row]
        for row in df.itertuples(index=False, name=None)
    ]
    tag_row_idx, tags_by_col = _schedule_tag_columns(matrix)
    flow_row_idx = _schedule_airflow_row(matrix)
    if tag_row_idx is None or flow_row_idx is None:
        return []
    facts: list[ExtractedEquipmentFact] = []
    seen: set[str] = set()
    for col_idx, tag in sorted(tags_by_col.items()):
        if tag in seen:
            continue
        if flow_row_idx >= len(matrix) or col_idx >= len(matrix[flow_row_idx]):
            continue
        value_unit = _schedule_flow_value(matrix[flow_row_idx][col_idx])
        if value_unit is None:
            continue
        value, unit = value_unit
        seen.add(tag)
        evidence = _schedule_fact_evidence(
            selected_sheet,
            tag,
            matrix[tag_row_idx],
            matrix[flow_row_idx],
            col_idx,
        )
        facts.append(
            ExtractedEquipmentFact(
                equipment_tag=tag,
                equipment_type=_schedule_equipment_type(tag),
                attribute="airflow",
                value=value,
                unit=unit,
                evidence=evidence,
                confidence=0.94,
            )
        )
    return facts


def _schedule_tag_columns(
    matrix: list[list[str]],
) -> tuple[int | None, dict[int, str]]:
    best_idx: int | None = None
    best_tags: dict[int, str] = {}
    for idx, row in enumerate(matrix[:40]):
        tags: dict[int, str] = {}
        for col_idx, cell in enumerate(row):
            tag = _schedule_clean_tag_cell(cell)
            if tag:
                tags[col_idx] = tag
        if len(tags) > len(best_tags):
            best_idx = idx
            best_tags = tags
    if len(best_tags) < 2:
        return None, {}
    return best_idx, best_tags


def _schedule_airflow_row(matrix: list[list[str]]) -> int | None:
    best_idx: int | None = None
    best_score = 0
    for idx, row in enumerate(matrix[:120]):
        label = " ".join(cell.lower() for cell in row[:6] if cell)
        score = 0
        if "supply air flow" in label:
            score += 8
        if "total air" in label or "total airflow" in label:
            score += 10
        if "air flow" in label or "airflow" in label:
            score += 4
        if "l/s" in label or "lps" in label:
            score += 2
        if "outside air" in label or "return air" in label:
            score -= 5
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx if best_score >= 4 else None


def _schedule_flow_value(cell: str) -> tuple[str, str] | None:
    unit_match = _FLOW_WITH_UNIT_RE.search(cell)
    if unit_match:
        unit = unit_match.group(2).upper().replace("LPS", "L/S")
        return (unit_match.group(1).replace(",", ""), unit)
    number_match = _NUMBER_CELL_RE.match(cell)
    if number_match:
        return (number_match.group(1).replace(",", ""), "L/S")
    return None


def _schedule_clean_tag_cell(cell: str) -> str | None:
    text = cell.strip().upper().replace("_", "-")
    if not text or not _SCHEDULE_TAG_CELL_RE.match(text):
        return None
    parts = text.split("-")
    if parts and re.search(r"\d[A-Z]{3,}$", parts[-1]):
        return None
    return text


def _schedule_equipment_type(tag: str) -> str:
    parts = tag.upper().split("-")
    equipment_tokens = {
        "AHU",
        "FCU",
        "VAV",
        "CAV",
        "FAN",
        "EF",
        "SF",
        "RAF",
        "OAF",
        "DHU",
        "HEX",
        "HX",
        "CHLR",
        "CHILLER",
        "PMP",
        "PUMP",
    }
    for part in parts:
        if part in equipment_tokens:
            return "Fan" if part in {"EF", "SF", "RAF", "OAF", "FAN"} else part
    return parts[0] if parts else ""


def _schedule_fact_evidence(
    sheet: str,
    tag: str,
    tag_row: list[str],
    flow_row: list[str],
    col_idx: int,
) -> str:
    label = _schedule_row_label(flow_row)
    value = flow_row[col_idx] if col_idx < len(flow_row) else ""
    row_tag = tag_row[col_idx] if col_idx < len(tag_row) else tag
    return f"{sheet}: {row_tag} | {label} | {value}"[:320]


def _schedule_row_label(row: list[str]) -> str:
    parts: list[str] = []
    for cell in row[:8]:
        if not cell:
            continue
        if _schedule_flow_value(cell) is not None and parts:
            break
        parts.append(cell)
        if len(parts) >= 3:
            break
    return " ".join(parts) or "Supply Air Flow"


def _collapse_equipment_facts(
    facts: list[ExtractedEquipmentFact],
) -> list[ExtractedEquipmentFact]:
    selected: dict[str, ExtractedEquipmentFact] = {}
    for fact in facts:
        current = selected.get(fact.equipment_tag)
        if current is None:
            selected[fact.equipment_tag] = fact
            continue
        current_score = (current.attribute != "mentioned", current.confidence)
        fact_score = (fact.attribute != "mentioned", fact.confidence)
        if fact_score > current_score:
            selected[fact.equipment_tag] = fact
    return list(selected.values())


def _clean_excel_cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text.lower() == "nan":
        return ""
    return " ".join(text.split())


def _document_text_for_equipment_index(path: str) -> str:
    suffix = Path(path).suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        try:
            return excel_tools.excel_text(path)
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "document_equipment_excel_text_failed",
                extra={"path": path, "error": str(exc)},
            )
            return ""
    return project_knowledge_service.extract_document_text(path)


def upload_documents(
    project_id: str,
    files: list[tuple[str, bytes]],
    overrides: list[DocumentPatch] | None = None,
    actor: str = "local_user",
) -> list[DocumentRead]:
    """FR-2.1–FR-2.3, FR-2.7, FR-2.8. Writes one audit event per file."""
    if not files:
        raise ValidationError(
            "No files were provided for upload.", {"field": "files"}
        )
    if overrides is not None and len(overrides) != len(files):
        raise ValidationError(
            "overrides length must match files length.",
            {"field": "overrides"},
        )

    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    uploads = uploads_dir(project_id)
    results: list[DocumentRead] = []
    pending_writes: list[tuple[Path, bytes]] = []
    pending_copies: list[tuple[Path, Path]] = []
    pending_deletes: list[Path] = []
    uploaded_doc_ids: list[str] = []

    with get_conn() as conn:
        _require_project(conn, project_id)
        ensure_dir(uploads)

        for idx, (raw_name, content) in enumerate(files):
            filename = _safe_filename(raw_name)
            parsed, _ = parse_filename(filename)
            override = overrides[idx] if overrides else None

            # manual overrides take precedence over parsed values
            title = (override.title if override and override.title else parsed.title)
            family_id = (
                override.family_id
                if override and override.family_id
                else parsed.family_id_suggested
            )
            level = override.level if override and override.level else parsed.level
            discipline = (
                override.discipline
                if override and override.discipline
                else parsed.discipline
            )
            revision = (
                override.revision if override and override.revision else parsed.revision
            )
            status_val = (
                override.status.value
                if override and override.status
                else DocStatus.DRAFT.value
            )
            ai_priority = override.ai_priority if override else None
            manual_override = 1 if override and any(
                [
                    override.title,
                    override.family_id,
                    override.level,
                    override.discipline,
                    override.revision,
                    override.status,
                    override.series_id,
                    override.placeholder_id,
                    override.ai_priority,
                ]
            ) else 0

            selected_placeholder = None
            override_series_id = override.series_id if override else None
            override_placeholder_id = override.placeholder_id if override else None
            if override_placeholder_id:
                selected_placeholder = document_placeholders_get(
                    conn, override_placeholder_id
                )
                if selected_placeholder is None or selected_placeholder["project_id"] != project_id:
                    raise NotFoundError(
                        f"Document placeholder {override_placeholder_id!r} not found.",
                        {"field": "placeholder_id"},
                    )
                override_series_id = selected_placeholder["series_id"]
                family_id = family_id or selected_placeholder.get("family_id")
                title = title or selected_placeholder.get("title")

            series = _resolve_series_txn(
                conn,
                project_id,
                series_id=override_series_id,
                filename=filename,
                title=title,
                discipline=discipline,
                actor=actor,
                correlation_id=correlation_id,
            )
            placeholder = selected_placeholder or _resolve_placeholder_txn(
                conn,
                project_id,
                placeholder_id=override_placeholder_id,
                series_id=series["series_id"],
                family_id=family_id,
                title=title,
                filename=filename,
                actor=actor,
                correlation_id=correlation_id,
            )
            family_id = family_id or placeholder.get("family_id")
            placeholder_title = placeholder.get("title")
            old_current_doc_id = placeholder.get("current_document_id")
            old_current_doc = (
                documents_get(conn, old_current_doc_id) if old_current_doc_id else None
            )

            document_id = new_id("doc")
            stored_path = (uploads / f"{document_id}_{filename}").as_posix()

            # B4 FIX: defer file write until after the DB+audit transaction
            # commits. Path is deterministic from document_id so the DB row
            # can already store it; the bytes follow on a successful commit.
            pending_writes.append((Path(stored_path), content))

            doc_row = {
                "document_id": document_id,
                "project_id": project_id,
                "series_id": series["series_id"],
                "placeholder_id": placeholder["placeholder_id"],
                "family_id": family_id,
                "title": title,
                "filename": filename,
                "stored_path": stored_path,
                "level": level,
                "discipline": discipline,
                "status": status_val,
                "current_rev": revision,
                "ai_priority": ai_priority,
                "manual_override": manual_override,
                "created_at": now,
                "updated_at": now,
            }
            documents_insert(conn, doc_row)

            series_parts = _series_folder_path(conn, series["series_id"])
            current_mirror = _library_path(
                project_id,
                "in_use",
                series_parts,
                placeholder_title,
                document_id,
                filename,
            )
            pending_writes.append((current_mirror, content))

            if old_current_doc and old_current_doc.get("document_id") != document_id:
                documents_patch(
                    conn,
                    old_current_doc["document_id"],
                    {
                        "status": DocStatus.SUPERSEDED.value,
                        "updated_at": now,
                    },
                )
                old_current_path = _library_path(
                    project_id,
                    "in_use",
                    series_parts,
                    placeholder_title,
                    old_current_doc["document_id"],
                    old_current_doc["filename"],
                )
                superseded_path = _library_path(
                    project_id,
                    "superseded",
                    series_parts,
                    placeholder_title,
                    old_current_doc["document_id"],
                    old_current_doc["filename"],
                )
                pending_deletes.append(old_current_path)
                pending_copies.append((Path(old_current_doc["stored_path"]), superseded_path))

            document_placeholders_update(
                conn,
                placeholder["placeholder_id"],
                {
                    "current_document_id": document_id,
                    "family_id": family_id,
                    "updated_at": now,
                },
            )

            version_row = {
                "version_id": new_id("ver"),
                "document_id": document_id,
                "revision": revision,
                "issue_date": parsed.issue_date.isoformat() if parsed.issue_date else None,
                "upload_date": now,
                "checksum": _sha256_hex(content),
                "notes": None,
            }
            document_versions_insert(conn, version_row)

            audit_service.record(
                event_type=EventType.DOCUMENT_UPLOAD.value,
                project_id=project_id,
                actor=actor,
                payload={
                    "document_id": document_id,
                    "filename": filename,
                    "family_id": family_id,
                    "revision": revision,
                    "series_id": series["series_id"],
                    "placeholder_id": placeholder["placeholder_id"],
                    "superseded_document_id": old_current_doc["document_id"] if old_current_doc else None,
                },
                correlation_id=correlation_id,
                conn=conn,
            )
            audit_service.record(
                event_type=EventType.DOCUMENT_PLACEHOLDER_UPDATE.value,
                project_id=project_id,
                actor=actor,
                payload={
                    "placeholder_id": placeholder["placeholder_id"],
                    "current_document_id": document_id,
                    "superseded_document_id": old_current_doc["document_id"] if old_current_doc else None,
                },
                correlation_id=correlation_id,
                conn=conn,
            )
            results.append(_to_read(doc_row))
            uploaded_doc_ids.append(document_id)

    # Transaction committed — promote the staged bytes onto disk atomically.
    for final_path, content in pending_writes:
        write_bytes_atomic(final_path, content)
    for source, dest in pending_copies:
        if source.exists():
            copy_file_atomic(source, dest)
    for path in pending_deletes:
        path.unlink(missing_ok=True)
    for doc_id in uploaded_doc_ids:
        try:
            _index_document_equipment(
                project_id,
                doc_id,
                actor=actor,
                correlation_id=correlation_id,
            )
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "document_equipment_index_failed",
                extra={
                    "correlation_id": correlation_id,
                    "project_id": project_id,
                    "document_id": doc_id,
                    "error": str(exc),
                },
            )

    log.info(
        "document_upload",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "count": len(results),
        },
    )
    return results


def list_documents(
    project_id: str, filters: DocumentFilters | None = None
) -> list[DocumentRead]:
    """FR-2.5 — filter by discipline, status, family, title/filename substring."""
    f = filters or DocumentFilters()
    with get_conn() as conn:
        _require_project(conn, project_id)
        rows = documents_list(
            conn,
            project_id,
            discipline=f.discipline,
            status=f.status.value if f.status else None,
            family_id=f.family_id,
            series_id=f.series_id,
            placeholder_id=f.placeholder_id,
            search=f.search,
            ai_priority=f.ai_priority,
            limit=f.limit,
        )
    return [_to_read(r) for r in rows]


def patch_document(
    project_id: str,
    document_id: str,
    patch: DocumentPatch,
    actor: str = "local_user",
) -> DocumentRead:
    """FR-2.4, FR-2.6 — manual edit; flips manual_override to True."""
    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    fields: dict[str, Any] = {}
    supplied = patch.model_fields_set
    if "title" in supplied:
        fields["title"] = patch.title
    if "family_id" in supplied:
        fields["family_id"] = patch.family_id
    if "revision" in supplied:
        fields["current_rev"] = patch.revision
    if "status" in supplied and patch.status is not None:
        fields["status"] = patch.status.value
    if "level" in supplied:
        fields["level"] = patch.level
    if "discipline" in supplied:
        fields["discipline"] = patch.discipline
    if "series_id" in supplied:
        fields["series_id"] = patch.series_id
    if "placeholder_id" in supplied:
        fields["placeholder_id"] = patch.placeholder_id
    if "ai_priority" in supplied:
        fields["ai_priority"] = patch.ai_priority

    if not fields:
        raise ValidationError(
            "Patch must set at least one field.", {"field": "patch"}
        )

    if any(k != "ai_priority" for k in fields):
        fields["manual_override"] = 1
    fields["updated_at"] = now

    with get_conn() as conn:
        _require_project(conn, project_id)
        row = documents_get(conn, document_id)
        if row is None or row["project_id"] != project_id:
            raise NotFoundError(
                f"Document {document_id!r} not found.",
                {"field": "document_id"},
            )
        if patch.series_id:
            series_row = document_series_get(conn, patch.series_id)
            if series_row is None or series_row["project_id"] != project_id:
                raise NotFoundError(
                    f"Document series {patch.series_id!r} not found.",
                    {"field": "series_id"},
                )
        if patch.placeholder_id:
            placeholder_row = document_placeholders_get(conn, patch.placeholder_id)
            if placeholder_row is None or placeholder_row["project_id"] != project_id:
                raise NotFoundError(
                    f"Document placeholder {patch.placeholder_id!r} not found.",
                    {"field": "placeholder_id"},
                )
        documents_patch(conn, document_id, fields)
        updated = documents_get(conn, document_id)
        assert updated is not None
        audit_service.record(
            event_type=EventType.DOCUMENT_PATCH.value,
            project_id=project_id,
            actor=actor,
            payload={"document_id": document_id, "changes": list(fields.keys())},
            correlation_id=correlation_id,
            conn=conn,
        )

    log.info(
        "document_patch",
        extra={"correlation_id": correlation_id, "document_id": document_id},
    )
    return _to_read(updated)


def mark_supersedes(
    project_id: str,
    superseding_id: str,
    superseded_id: str,
    actor: str = "local_user",
) -> None:
    """FR-3.3, FR-3.5 — flip the older doc to Superseded; same family only."""
    if superseding_id == superseded_id:
        raise ValidationError(
            "A document cannot supersede itself.",
            {"field": "document_id"},
    )
    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    copy_plan: tuple[Path, Path] | None = None
    delete_plan: Path | None = None
    with get_conn() as conn:
        _require_project(conn, project_id)
        new_doc = documents_get(conn, superseding_id)
        old_doc = documents_get(conn, superseded_id)
        if new_doc is None or new_doc["project_id"] != project_id:
            raise NotFoundError(
                f"Document {superseding_id!r} not found.",
                {"field": "superseding_id"},
            )
        if old_doc is None or old_doc["project_id"] != project_id:
            raise NotFoundError(
                f"Document {superseded_id!r} not found.",
                {"field": "superseded_id"},
            )
        if (
            new_doc.get("family_id") is None
            or old_doc.get("family_id") is None
            or new_doc["family_id"] != old_doc["family_id"]
        ):
            raise FamilyMismatchError(
                "Cannot mark supersession across different families.",
                {
                    "superseding_family": new_doc.get("family_id"),
                    "superseded_family": old_doc.get("family_id"),
                },
            )
        documents_patch(
            conn,
            superseded_id,
            {"status": DocStatus.SUPERSEDED.value, "updated_at": now},
        )
        placeholder_id = new_doc.get("placeholder_id") or old_doc.get("placeholder_id")
        if placeholder_id:
            placeholder = document_placeholders_get(conn, placeholder_id)
            if placeholder and placeholder["project_id"] == project_id:
                document_placeholders_update(
                    conn,
                    placeholder_id,
                    {
                        "current_document_id": superseding_id,
                        "updated_at": now,
                    },
                )
                if new_doc.get("series_id"):
                    series_parts = _series_folder_path(conn, new_doc["series_id"])
                    delete_plan = _library_path(
                        project_id,
                        "in_use",
                        series_parts,
                        placeholder.get("title"),
                        old_doc["document_id"],
                        old_doc["filename"],
                    )
                    copy_plan = (
                        Path(old_doc["stored_path"]),
                        _library_path(
                            project_id,
                            "superseded",
                            series_parts,
                            placeholder.get("title"),
                            old_doc["document_id"],
                            old_doc["filename"],
                        ),
                    )
        audit_service.record(
            event_type=EventType.DOCUMENT_PATCH.value,
            project_id=project_id,
            actor=actor,
            payload={
                "action": "supersede",
                "superseding_id": superseding_id,
                "superseded_id": superseded_id,
                "family_id": new_doc["family_id"],
            },
            correlation_id=correlation_id,
            conn=conn,
        )

    if copy_plan and copy_plan[0].exists():
        copy_file_atomic(copy_plan[0], copy_plan[1])
    if delete_plan:
        delete_plan.unlink(missing_ok=True)

    log.info(
        "document_supersede",
        extra={
            "correlation_id": correlation_id,
            "superseding_id": superseding_id,
            "superseded_id": superseded_id,
        },
    )


def trash_document(
    project_id: str,
    document_id: str,
    actor: str = "local_user",
) -> DocumentRead:
    """Soft-trash a document by marking it Void and removing live fact indexes."""
    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    with get_conn() as conn:
        _require_project(conn, project_id)
        row = documents_get(conn, document_id)
        if row is None or row["project_id"] != project_id:
            raise NotFoundError(
                f"Document {document_id!r} not found.",
                {"field": "document_id"},
            )
        documents_patch(
            conn,
            document_id,
            {"status": DocStatus.VOID.value, "updated_at": now},
        )
        placeholder_id = row.get("placeholder_id")
        if placeholder_id:
            placeholder = document_placeholders_get(conn, placeholder_id)
            if (
                placeholder
                and placeholder["project_id"] == project_id
                and placeholder.get("current_document_id") == document_id
            ):
                document_placeholders_update(
                    conn,
                    placeholder_id,
                    {"current_document_id": None, "updated_at": now},
                )
        equipment_document_facts_replace_for_document(conn, document_id, [])
        updated = documents_get(conn, document_id)
        assert updated is not None
        audit_service.record(
            event_type=EventType.DOCUMENT_PATCH.value,
            project_id=project_id,
            actor=actor,
            payload={"action": "trash", "document_id": document_id},
            correlation_id=correlation_id,
            conn=conn,
        )
    log.info(
        "document_trash",
        extra={"correlation_id": correlation_id, "document_id": document_id},
    )
    return _to_read(updated)


def _series_descendant_ids(
    rows: list[dict[str, Any]], root_series_id: str
) -> list[str]:
    children: dict[str | None, list[str]] = {}
    for row in rows:
        children.setdefault(row.get("parent_series_id"), []).append(row["series_id"])
    out: list[str] = []
    stack = [root_series_id]
    while stack:
        current = stack.pop()
        if current in out:
            continue
        out.append(current)
        stack.extend(children.get(current, []))
    return out


def trash_series(
    project_id: str,
    series_id: str,
    actor: str = "local_user",
) -> DocumentSeriesRead:
    """Soft-trash a series and its child series, placeholders, docs, and indexes."""
    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    with get_conn() as conn:
        _require_project(conn, project_id)
        root = document_series_get(conn, series_id)
        if root is None or root["project_id"] != project_id:
            raise NotFoundError(
                f"Document series {series_id!r} not found.",
                {"field": "series_id"},
            )
        all_series = document_series_list(conn, project_id, include_trashed=True)
        affected_ids = _series_descendant_ids(all_series, series_id)
        affected_docs = documents_for_series_ids(conn, project_id, affected_ids)
        for doc in affected_docs:
            documents_patch(
                conn,
                doc["document_id"],
                {"status": DocStatus.VOID.value, "updated_at": now},
            )
            equipment_document_facts_replace_for_document(conn, doc["document_id"], [])
        for sid in affected_ids:
            for placeholder in document_placeholders_list(conn, project_id, sid):
                document_placeholders_update(
                    conn,
                    placeholder["placeholder_id"],
                    {
                        "current_document_id": None,
                        "trashed_at": now,
                        "updated_at": now,
                    },
                )
            document_series_update(
                conn,
                sid,
                {"trashed_at": now, "updated_at": now},
            )
        updated = document_series_get(conn, series_id)
        assert updated is not None
        audit_service.record(
            event_type=EventType.DOCUMENT_SERIES_TRASH.value,
            project_id=project_id,
            actor=actor,
            payload={
                "series_id": series_id,
                "series_ids": affected_ids,
                "document_count": len(affected_docs),
            },
            correlation_id=correlation_id,
            conn=conn,
        )
    return _to_series(updated)


def trash_placeholder(
    project_id: str,
    placeholder_id: str,
    actor: str = "local_user",
) -> DocumentPlaceholderRead:
    """Soft-trash a placeholder by marking it as trashed and clearing current_document_id.
    Documents linked to this placeholder are NOT voided (consistent with FR-2.8).
    """
    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    with get_conn() as conn:
        _require_project(conn, project_id)
        row = document_placeholders_get(conn, placeholder_id)
        if row is None or row["project_id"] != project_id:
            raise NotFoundError(
                f"Document placeholder {placeholder_id!r} not found.",
                {"field": "placeholder_id"},
            )
        document_placeholders_update(
            conn,
            placeholder_id,
            {"current_document_id": None, "trashed_at": now, "updated_at": now},
        )
        updated = document_placeholders_get(conn, placeholder_id)
        assert updated is not None
        audit_service.record(
            event_type=EventType.DOCUMENT_PLACEHOLDER_TRASH.value,
            project_id=project_id,
            actor=actor,
            payload={
                "placeholder_id": placeholder_id,
                "title": row["title"],
            },
            correlation_id=correlation_id,
            conn=conn,
        )
    return _to_placeholder(updated)


def ensure_default_series(
    project_id: str, actor: str = "local_user"
) -> list[DocumentSeriesRead]:
    correlation_id = new_correlation_id()
    with get_conn() as conn:
        _require_project(conn, project_id)
        rows = _ensure_default_series_txn(
            conn,
            project_id,
            actor=actor,
            correlation_id=correlation_id,
        )
    return [_to_series(row) for row in rows]


def create_series(
    project_id: str,
    req: DocumentSeriesCreate,
    actor: str = "local_user",
) -> DocumentSeriesRead:
    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    with get_conn() as conn:
        _require_project(conn, project_id)
        if req.parent_series_id:
            parent = document_series_get(conn, req.parent_series_id)
            if parent is None or parent["project_id"] != project_id:
                raise NotFoundError(
                    f"Parent series {req.parent_series_id!r} not found.",
                    {"field": "parent_series_id"},
                )
        existing = document_series_find(
            conn, project_id, req.name.strip(), req.parent_series_id
        )
        if existing is not None:
            return _to_series(existing)
        row = {
            "series_id": new_id("series"),
            "project_id": project_id,
            "parent_series_id": req.parent_series_id,
            "name": req.name.strip(),
            "code": (req.code or _code_from_name(req.name)).strip().upper(),
            "is_preset": 0,
            "created_at": now,
            "updated_at": now,
        }
        document_series_insert(conn, row)
        audit_service.record(
            event_type=EventType.DOCUMENT_SERIES_CREATE.value,
            project_id=project_id,
            actor=actor,
            payload={
                "series_id": row["series_id"],
                "parent_series_id": req.parent_series_id,
                "name": row["name"],
                "code": row["code"],
            },
            correlation_id=correlation_id,
            conn=conn,
        )
    return _to_series(row)


def list_series(project_id: str) -> list[DocumentSeriesRead]:
    with get_conn() as conn:
        _require_project(conn, project_id)
        rows = document_series_list(conn, project_id)
    return [_to_series(row) for row in rows]


def create_placeholder(
    project_id: str,
    req: DocumentPlaceholderCreate,
    actor: str = "local_user",
) -> DocumentPlaceholderRead:
    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    with get_conn() as conn:
        _require_project(conn, project_id)
        series = document_series_get(conn, req.series_id)
        if series is None or series["project_id"] != project_id:
            raise NotFoundError(
                f"Document series {req.series_id!r} not found.",
                {"field": "series_id"},
            )
        existing = document_placeholders_find(
            conn,
            project_id,
            req.series_id,
            req.family_id,
            title=req.title.strip(),
        )
        if existing is not None:
            return _to_placeholder(existing)
        row = {
            "placeholder_id": new_id("ph"),
            "project_id": project_id,
            "series_id": req.series_id,
            "title": req.title.strip(),
            "family_id": req.family_id.strip() if req.family_id else None,
            "current_document_id": None,
            "created_at": now,
            "updated_at": now,
        }
        document_placeholders_insert(conn, row)
        audit_service.record(
            event_type=EventType.DOCUMENT_PLACEHOLDER_CREATE.value,
            project_id=project_id,
            actor=actor,
            payload={
                "placeholder_id": row["placeholder_id"],
                "series_id": req.series_id,
                "title": row["title"],
                "family_id": row["family_id"],
            },
            correlation_id=correlation_id,
            conn=conn,
        )
    return _to_placeholder(row)


def list_placeholders(
    project_id: str,
    series_id: str | None = None,
    *,
    include_trashed: bool = False,
) -> list[DocumentPlaceholderRead]:
    with get_conn() as conn:
        _require_project(conn, project_id)
        rows = document_placeholders_list(
            conn, project_id, series_id, include_trashed=include_trashed
        )
    return [_to_placeholder(row) for row in rows]


def list_equipment_facts_for_document(
    project_id: str, document_id: str
) -> list[EquipmentDocumentFactRead]:
    with get_conn() as conn:
        _require_project(conn, project_id)
        doc = documents_get(conn, document_id)
        if doc is None or doc["project_id"] != project_id:
            raise NotFoundError(
                f"Document {document_id!r} not found.",
                {"field": "document_id"},
            )
        rows = equipment_document_facts_for_document(conn, project_id, document_id)
    return [_to_fact(row) for row in rows]


def refresh_equipment_facts_for_document(
    project_id: str,
    document_id: str,
    actor: str = "local_user",
) -> list[EquipmentDocumentFactRead]:
    """Re-run deterministic equipment indexing for an already-uploaded document."""
    correlation_id = new_correlation_id()
    with get_conn() as conn:
        _require_project(conn, project_id)
        doc = documents_get(conn, document_id)
        if doc is None or doc["project_id"] != project_id:
            raise NotFoundError(
                f"Document {document_id!r} not found.",
                {"field": "document_id"},
            )
    _index_document_equipment(
        project_id,
        document_id,
        actor=actor,
        correlation_id=correlation_id,
    )
    return list_equipment_facts_for_document(project_id, document_id)


def save_equipment_facts_for_document(
    project_id: str,
    document_id: str,
    rows: list[Mapping[str, Any]],
    actor: str = "local_user",
) -> list[EquipmentDocumentFactRead]:
    """Replace a document's equipment facts after human QA review."""
    correlation_id = new_correlation_id()
    now = _now_iso_utc()
    cleaned: list[dict[str, Any]] = []
    seen_tags: set[str] = set()
    with get_conn() as conn:
        _require_project(conn, project_id)
        doc = documents_get(conn, document_id)
        if doc is None or doc["project_id"] != project_id:
            raise NotFoundError(
                f"Document {document_id!r} not found.",
                {"field": "document_id"},
            )
        for row in rows:
            tag = str(row.get("equipment_tag") or "").strip().upper()
            if not tag or tag in seen_tags:
                continue
            seen_tags.add(tag)
            attribute = str(row.get("attribute") or "mentioned").strip() or "mentioned"
            value = str(row.get("value") or "").strip()
            if not value:
                continue
            unit = str(row.get("unit") or "").strip().upper() or None
            if attribute == "mentioned":
                unit = None
            cleaned.append(
                {
                    "fact_id": new_id("fact"),
                    "project_id": project_id,
                    "document_id": document_id,
                    "equipment_tag": tag,
                    "equipment_type": str(row.get("equipment_type") or "").strip() or None,
                    "attribute": attribute,
                    "value": value,
                    "unit": unit,
                    "evidence": str(row.get("evidence") or "").strip()[:320] or None,
                    "source": str(row.get("source") or "manual_review"),
                    "confidence": float(row.get("confidence") if row.get("confidence") is not None else 1.0),
                    "created_at": now,
                }
            )
        equipment_document_facts_replace_for_document(conn, document_id, cleaned)
        audit_service.record(
            event_type=EventType.DOCUMENT_EQUIPMENT_INDEX.value,
            project_id=project_id,
            actor=actor,
            payload={
                "document_id": document_id,
                "filename": doc["filename"],
                "fact_count": len(cleaned),
                "equipment_count": len(cleaned),
                "source": str(rows[0].get("source") or "manual_review") if rows else "manual_review",
            },
            correlation_id=correlation_id,
            conn=conn,
        )
        saved = equipment_document_facts_for_document(conn, project_id, document_id)

    # Scan for cross-document conflicts after facts are saved (outside the
    # equipment-facts transaction so it uses its own connection).
    # Pass only the tags just saved so the scan is targeted instead of full-project.
    saved_tags = list({row["equipment_tag"] for row in cleaned})
    try:
        from src.services import canonical_equipment_service
        canonical_equipment_service.scan_conflicts(
            project_id, actor=actor, equipment_tags=saved_tags or None
        )
    except Exception:  # noqa: BLE001 — never block a fact save over a conflict scan
        log.warning("conflict_scan_failed_after_fact_save", extra={"project_id": project_id})

    return [_to_fact(row) for row in saved]


def search_equipment_documents(
    project_id: str,
    *,
    equipment_tag: str | None = None,
    equipment_tags: list[str] | None = None,
    equipment_type: str | None = None,
) -> list[EquipmentDocumentFactRead]:
    """Search equipment document facts.

    ``equipment_tag`` applies a LIKE prefix filter (for user-facing search).
    ``equipment_tags`` applies an exact IN-list filter (for programmatic scoping,
    e.g. conflict scan limited to tags that just changed).
    """
    tag = equipment_tag.strip().upper() if equipment_tag else None
    tags_in = [t.strip().upper() for t in equipment_tags] if equipment_tags else None
    eq_type = equipment_type.strip() if equipment_type else None
    with get_conn() as conn:
        _require_project(conn, project_id)
        rows = equipment_document_facts_search(
            conn,
            project_id,
            equipment_tag=tag or None,
            equipment_tags_in=tags_in or None,
            equipment_type=eq_type or None,
        )
    return [_to_fact(row) for row in rows]


def equipment_document_conflicts(
    facts: list[EquipmentDocumentFactRead],
) -> list[dict[str, Any]]:
    """Flag attributes where the same equipment has conflicting values."""
    groups: dict[tuple[str, str, str | None], dict[str, set[str]]] = {}
    for fact in facts:
        if fact.attribute == "mentioned":
            continue
        key = (fact.equipment_tag, fact.attribute, fact.unit)
        groups.setdefault(key, {"values": set(), "documents": set()})
        groups[key]["values"].add(_normalised_fact_value(fact.value))
        if fact.filename:
            groups[key]["documents"].add(fact.filename)

    conflicts = []
    for (tag, attribute, unit), data in sorted(groups.items()):
        if len(data["values"]) <= 1:
            continue
        conflicts.append(
            {
                "equipment_tag": tag,
                "attribute": attribute,
                "unit": unit or "",
                "values": sorted(data["values"]),
                "documents": sorted(data["documents"]),
                "severity": "High" if attribute == "airflow" else "Medium",
            }
        )
    return conflicts


def _normalised_fact_value(value: str) -> str:
    return " ".join(str(value).upper().replace(",", "").split())


def analyze_upload(
    project_id: str,
    filename: str,
    file_bytes: bytes,
) -> StagedUpload:
    """Parse and preview a document WITHOUT writing anything to disk or DB.

    Runs the read-only detection phase:
      1. parse_filename(filename) → detected metadata
      2. Read-only DB lookups → best matching series and placeholder
      3. Supersede target → the placeholder's current_document_id if any
      4. _extract_document_equipment_facts() → equipment facts list

    Returns a StagedUpload the UI can display and the user can edit.
    The caller must then pass it to commit_staged_upload() to persist.
    """
    from src.domain.models import StagedUpload

    filename = _safe_filename(filename)
    parsed, _ = parse_filename(filename)

    with get_conn() as conn:
        _require_project(conn, project_id)

        # Infer the series name from parsed metadata
        inferred_series_name = _infer_series_name(filename, parsed.title, parsed.discipline)

        # Ensure default series exist and find the best matching series
        series_rows = _ensure_default_series_txn(
            conn, project_id, actor="local_user", correlation_id=None
        )
        matched_series = None
        for row in series_rows:
            if row.get("name") == inferred_series_name:
                matched_series = row
                break
        if matched_series is None:
            matched_series = next((r for r in series_rows if r.get("name") == "Other"), None)

        series_id = matched_series["series_id"] if matched_series else None

        # Find the best matching placeholder
        matched_placeholder = None
        supersede_doc = None
        if series_id:
            family_key = _canonical_family_key(parsed.family_id_suggested or parsed.title or filename)
            placeholders = document_placeholders_list(conn, project_id, series_id, include_trashed=False)
            for ph in placeholders:
                ph_key = _canonical_family_key(ph.get("family_id") or ph.get("title"))
                if family_key and ph_key and family_key == ph_key:
                    matched_placeholder = ph
                    break

            # If we found a matching placeholder with a current_document_id, that's the supersede target
            if matched_placeholder and matched_placeholder.get("current_document_id"):
                supersede_doc = documents_get(conn, matched_placeholder["current_document_id"])

        # Infer document kind
        document_kind = _fact_document_kind(filename, parsed.title, inferred_series_name)

        # Extract equipment facts from basic text (filename-based for preview)
        # Note: full text extraction from bytes is deferred to commit phase when
        # the file is written to disk and can be read by extract_document_text()
        basic_text = f"{filename} {parsed.title or ''} {inferred_series_name or ''}".lower()
        facts = extract_equipment_facts(basic_text, document_kind=document_kind)
        facts_collapsed = _collapse_equipment_facts(facts)
        facts_dicts = [
            {
                "equipment_tag": fact.equipment_tag,
                "equipment_type": fact.equipment_type,
                "attribute": fact.attribute,
                "value": fact.value,
                "unit": fact.unit,
                "evidence": fact.evidence,
                "confidence": fact.confidence,
            }
            for fact in facts_collapsed
        ]

        return StagedUpload(
            filename=filename,
            file_bytes=file_bytes,
            detected_title=parsed.title,
            detected_family=parsed.family_id_suggested,
            detected_series_name=inferred_series_name,
            detected_placeholder_name=matched_placeholder.get("title") if matched_placeholder else None,
            detected_revision=parsed.revision,
            detected_status="Draft",
            detected_discipline=parsed.discipline,
            detected_level=parsed.level,
            matched_series_id=series_id,
            matched_placeholder_id=matched_placeholder["placeholder_id"] if matched_placeholder else None,
            supersede_document_id=supersede_doc["document_id"] if supersede_doc else None,
            supersede_filename=supersede_doc["filename"] if supersede_doc else None,
            equipment_facts=facts_dicts,
        )


def commit_staged_upload(
    project_id: str,
    staged: StagedUpload,
    actor: str = "local_user",
) -> str:
    """Commit a previewed upload. Delegates entirely to upload_documents().

    If ``staged.extracted_text`` is populated (e.g. set by a caller that
    extracted PDF text before the upload dialog), the equipment index is
    re-built from that text instead of re-reading the file from disk,
    eliminating a second extraction round-trip (P3-E).
    """
    patch = DocumentPatch(
        title=staged.detected_title or None,
        family_id=staged.detected_family or None,
        revision=staged.detected_revision or None,
        status=(
            DocStatus(staged.detected_status)
            if staged.detected_status in {status.value for status in DocStatus}
            else None
        ),
        discipline=staged.detected_discipline or None,
        level=staged.detected_level or None,
        series_id=staged.matched_series_id or None,
        placeholder_id=staged.matched_placeholder_id or None,
    )
    results = upload_documents(
        project_id=project_id,
        files=[(staged.filename, staged.file_bytes)],
        overrides=[patch],
        actor=actor,
    )
    document_id = results[0].document_id
    if staged.extracted_text is not None:
        # Re-index using pre-extracted text to avoid a second disk read.
        try:
            _index_document_equipment(
                project_id,
                document_id,
                actor=actor,
                correlation_id=None,
                preextracted_text=staged.extracted_text,
            )
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "commit_staged_reindex_failed",
                extra={
                    "project_id": project_id,
                    "document_id": document_id,
                    "error": str(exc),
                },
            )
    return document_id
