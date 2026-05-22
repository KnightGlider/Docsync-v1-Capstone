"""Project-wide knowledge search and local AI Q&A.

This is a retrieval-first layer for the freeform "ask the project" workflow.
It searches structured DocSync records, uploaded register files, compare
summaries, and optional project-folder files, then asks the configured local
Ollama model to answer only from the retrieved evidence.
"""

from __future__ import annotations

import json
import re
import time
import zipfile
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from sqlalchemy import select

from src import config
from src.domain.enums import EventType, TextDiffStatus
from src.domain.errors import ValidationError
from src.infrastructure import pdf_tools
from src.infrastructure.exporters import read_summary_json
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import (
    commissioning_packs_for_project,
    defect_list,
    documents_list,
    equipment_list,
    projects_get,
    rfi_list,
    tag_runs_for_project,
)
from src.persistence.schema import compare_runs
from src.services import audit_service, local_ai_service

log = get_logger(__name__)

# Module-level cache: project_id -> (sources, monotonic_timestamp)
# TTL of 120 s avoids re-querying 7 tables + audit service on every chat turn.
_sources_cache: dict[str, tuple[list, float]] = {}
_SOURCES_TTL = 120

_MAX_TEXT_CHARS = 12000
_MAX_EXCERPT_CHARS = 420
_MAX_FILE_BYTES = 750_000
_MAX_PROJECT_FILES = 60
_TEXT_EXTENSIONS = {
    ".csv",
    ".htm",
    ".html",
    ".json",
    ".log",
    ".md",
    ".rst",
    ".txt",
    ".xml",
}
_SUPPORTED_FOLDER_EXTENSIONS = _TEXT_EXTENSIONS | {".docx", ".pdf"}
_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,}")


@dataclass(frozen=True)
class KnowledgeSource:
    source_id: str
    source_type: str
    title: str
    citation: str
    text: str
    path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class KnowledgeHit:
    source: KnowledgeSource
    score: float
    excerpt: str


@dataclass(frozen=True)
class KnowledgeAnswer:
    question: str
    answer: str
    evidence: list[KnowledgeHit]
    model: str | None
    audit_id: str | None
    correlation_id: str | None


def invalidate_sources_cache(project_id: str) -> None:
    """Evict a project's cached sources immediately (call after writes)."""
    _sources_cache.pop(project_id, None)


def collect_sources(
    project_id: str,
    *,
    include_project_files: bool = False,
) -> list[KnowledgeSource]:
    """Collect searchable project evidence without mutating app state.

    Results are cached for _SOURCES_TTL seconds per project to avoid
    re-querying 7+ tables on every chat turn. Pass include_project_files=True
    to bypass the cache (directory walk is always slow and never cached).
    """
    if not include_project_files:
        cached = _sources_cache.get(project_id)
        if cached is not None and time.monotonic() - cached[1] < _SOURCES_TTL:
            return cached[0]

    with get_conn() as conn:
        project = projects_get(conn, project_id)
        if project is None:
            raise ValidationError(
                f"Project {project_id!r} not found.",
                {"field": "project_id"},
            )
        docs = documents_list(conn, project_id, limit=500)
        compare_rows = _compare_rows_for_project(conn, project_id)
        tag_rows = tag_runs_for_project(conn, project_id)
        pack_rows = commissioning_packs_for_project(conn, project_id)
        equipment_rows = equipment_list(conn, project_id)
        rfi_rows = rfi_list(conn, project_id)
        defect_rows = defect_list(conn, project_id)

    events = audit_service.list_events(project_id=project_id, limit=120)
    sources: list[KnowledgeSource] = []
    sources.append(_project_source(project))
    sources.extend(_document_sources(docs))
    sources.extend(_compare_sources(compare_rows))
    sources.extend(_tag_sources(tag_rows))
    sources.extend(_pack_sources(pack_rows))
    sources.extend(_equipment_sources(equipment_rows))
    sources.extend(_rfi_sources(rfi_rows))
    sources.extend(_defect_sources(defect_rows))
    sources.extend(_audit_sources(events))
    sources.extend(_weekly_checkin_sources(project_id))
    if include_project_files:
        sources.extend(_project_file_sources(project))
    else:
        _sources_cache[project_id] = (sources, time.monotonic())
    return sources


def extract_document_text(path: str | Path) -> str:
    """Extract text from one registered document using the knowledge pipeline."""
    return _read_supported_file(Path(path))


def search(
    project_id: str,
    question: str,
    *,
    limit: int = 8,
    include_project_files: bool = False,
) -> list[KnowledgeHit]:
    """Return the best evidence snippets for a question."""
    query = _clean_question(question)
    tokens = _query_tokens(query)
    sources = collect_sources(
        project_id,
        include_project_files=include_project_files,
    )
    scored: list[KnowledgeHit] = []
    phrase = query.lower()
    for source in sources:
        haystack = f"{source.title}\n{source.citation}\n{source.text}".lower()
        score = _score_source(source, haystack, tokens, phrase)
        if score <= 0:
            continue
        scored.append(
            KnowledgeHit(
                source=source,
                score=score,
                excerpt=_excerpt(source.text, tokens),
            )
        )
    return sorted(scored, key=lambda h: h.score, reverse=True)[:limit]


def answer_question(
    project_id: str,
    question: str,
    *,
    include_project_files: bool = False,
    actor: str = "local_user",
    limit: int = 8,
) -> KnowledgeAnswer:
    """Answer a project question with retrieved evidence and audit metadata."""
    query = _clean_question(question)
    evidence = search(
        project_id,
        query,
        limit=limit,
        include_project_files=include_project_files,
    )
    if not evidence:
        return KnowledgeAnswer(
            question=query,
            answer=(
                "I could not find matching evidence in the indexed project "
                "records. Try a drawing number, RFI number, equipment tag, "
                "scope keyword, or enable project-folder files and search again."
            ),
            evidence=[],
            model=None,
            audit_id=None,
            correlation_id=None,
        )

    messages = build_messages(query, evidence)
    response = local_ai_service.chat(
        messages,
        model=config.settings.local_ai_model,
        temperature=0.1,
    )
    correlation_id = new_correlation_id()
    audit_id = audit_service.record(
        event_type=EventType.AI_ASSIST.value,
        project_id=project_id,
        actor=actor,
        payload={
            "task": "project_knowledge_chat",
            "model": response.model,
            "draft_only": True,
            "context_keys": ["question", "evidence"],
            "context_counts": {
                "question": 1,
                "evidence": len(evidence),
                **_source_type_counts(evidence),
            },
            "question_length": len(query),
            "include_project_files": include_project_files,
            "generated_at_utc": datetime.now(UTC).isoformat().replace(
                "+00:00", "Z"
            ),
            "correlation_id": correlation_id,
        },
        correlation_id=correlation_id,
    )
    log.info(
        "project_knowledge_chat",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "evidence_count": len(evidence),
        },
    )
    return KnowledgeAnswer(
        question=query,
        answer=response.content.strip(),
        evidence=evidence,
        model=response.model,
        audit_id=audit_id,
        correlation_id=correlation_id,
    )


def build_messages(question: str, evidence: Sequence[KnowledgeHit]) -> list[dict[str, str]]:
    """Build the local-model prompt for evidence-grounded Q&A."""
    evidence_blocks = []
    for idx, hit in enumerate(evidence, start=1):
        source = hit.source
        evidence_blocks.append(
            "\n".join(
                [
                    f"[K{idx}] {source.citation}",
                    f"Type: {source.source_type}",
                    f"Title: {source.title}",
                    "Excerpt:",
                    hit.excerpt,
                ]
            )
        )

    system = (
        "You are DocSync Scheduler's local project knowledge assistant for an "
        "Australian HVAC mechanical subcontractor. Answer only from the "
        "provided evidence blocks. Cite sources inline using [K1], [K2], etc. "
        "If the evidence does not answer the question, say that the indexed "
        "project data does not confirm it. Do not invent dates, drawing IDs, "
        "scope items, RFI numbers, equipment tags, dollar values, or approvals. "
        "Use Australian English and dd/mm/yyyy dates. The answer is advisory "
        "only and does not save, create, approve, export, or update records. "
        "IMPORTANT: When citing an RFI or question marked [OPEN QUESTION], you "
        "MUST explicitly state that this matter is STILL UNDER REVIEW and has "
        "NOT been confirmed or resolved. Never treat an open RFI as confirmed "
        "evidence."
    )
    evidence_text = "\n\n".join(evidence_blocks)
    user = (
        "Question:\n"
        f"{question.strip()}\n\n"
        "Evidence blocks:\n"
        f"{evidence_text}\n\n"
        "Answer format:\n"
        "- **Short answer** — direct answer in 1-3 bullets.\n"
        "- **Evidence** — bullets citing [K#] and explaining what each source proves.\n"
        "- **Gaps / uncertainty** — what the indexed project data does not confirm.\n"
        "- **Suggested next check** — one practical follow-up for the reviewer."
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _compare_rows_for_project(conn, project_id: str) -> list[dict[str, Any]]:
    stmt = (
        select(compare_runs)
        .where(compare_runs.c.project_id == project_id)
        .order_by(compare_runs.c.created_at.desc())
        .limit(50)
    )
    return [dict(m) for m in conn.execute(stmt).mappings().all()]


def _project_source(row: Mapping[str, Any]) -> KnowledgeSource:
    text = _kv_text(
        {
            "Project ID": row.get("project_id"),
            "Name": row.get("name"),
            "Base path": row.get("base_path"),
            "Client": row.get("client"),
            "Head contractor": row.get("head_contractor"),
            "Package code": row.get("package_code"),
            "Created": row.get("created_at"),
            "Updated": row.get("updated_at"),
        }
    )
    return KnowledgeSource(
        source_id=f"project:{row['project_id']}",
        source_type="project",
        title=str(row.get("name") or row["project_id"]),
        citation=f"Project record {row.get('name') or row['project_id']}",
        text=text,
        path=str(row.get("base_path") or ""),
    )


def _document_sources(rows: Sequence[Mapping[str, Any]]) -> list[KnowledgeSource]:
    sources: list[KnowledgeSource] = []
    for row in rows:
        stored_path = str(row.get("stored_path") or "")
        text = _kv_text(
            {
                "Document ID": row.get("document_id"),
                "Filename": row.get("filename"),
                "Title": row.get("title"),
                "Family": row.get("family_id"),
                "Revision": row.get("current_rev"),
                "Status": row.get("status"),
                "Level": row.get("level"),
                "Discipline": row.get("discipline"),
                "Manual override": row.get("manual_override"),
                "Updated": row.get("updated_at"),
            }
        )
        extracted = _read_supported_file(Path(stored_path))
        if extracted:
            text += "\n\nExtracted document text:\n" + extracted
        sources.append(
            KnowledgeSource(
                source_id=f"document:{row['document_id']}",
                source_type="document",
                title=str(row.get("title") or row.get("filename")),
                citation=(
                    f"Document Register > {row.get('filename')} "
                    f"({row.get('current_rev') or 'rev TBD'})"
                ),
                text=_limit_text(text),
                path=stored_path or None,
                metadata={"document_id": row.get("document_id")},
            )
        )
    return sources


def _compare_sources(rows: Sequence[Mapping[str, Any]]) -> list[KnowledgeSource]:
    sources: list[KnowledgeSource] = []
    for row in rows:
        summary = _safe_read_summary(row.get("summary_path"))
        # Build a human-readable preamble so `_excerpt()` can extract a meaningful
        # snippet. The raw JSON dump still follows for keyword searches.
        prose_parts: list[str] = []
        left_name = (
            (summary or {}).get("left_filename")
            or row.get("left_filename")
            or "previous revision"
        )
        right_name = (
            (summary or {}).get("right_filename")
            or row.get("right_filename")
            or "current revision"
        )
        left_rev = (summary or {}).get("left_revision") or row.get("left_revision") or "?"
        right_rev = (summary or {}).get("right_revision") or row.get("right_revision") or "?"
        prose_parts.append(
            f"Revision comparison of {left_name} (rev {left_rev}) versus "
            f"{right_name} (rev {right_rev})."
        )
        diff_status = row.get("text_diff_status")
        if diff_status:
            prose_parts.append(f"Text diff status: {diff_status}.")
        if summary and isinstance(summary, Mapping):
            preview = summary.get("text_diff_preview")
            if isinstance(preview, str) and preview.strip():
                prose_parts.append("Diff preview:\n" + preview[:2000])
        text = "\n\n".join(prose_parts)
        text += "\n\n" + _kv_text(
            {
                "Compare ID": row.get("compare_id"),
                "Text diff status": row.get("text_diff_status"),
                "Created": row.get("created_at"),
                "Exported": row.get("exported_flag"),
            }
        )
        if summary:
            text += "\n\nCompare summary:\n" + json.dumps(
                _compact_compare_summary(summary),
                indent=2,
                default=str,
            )
        sources.append(
            KnowledgeSource(
                source_id=f"compare:{row['compare_id']}",
                source_type="compare",
                title=f"Revision compare {row['compare_id']}",
                citation=f"Revision Compare > {row['compare_id']}",
                text=_limit_text(text),
                path=row.get("summary_path"),
                metadata={"compare_id": row.get("compare_id")},
            )
        )
    return sources


def _tag_sources(rows: Sequence[Mapping[str, Any]]) -> list[KnowledgeSource]:
    return [
        KnowledgeSource(
            source_id=f"tag_run:{row['tag_run_id']}",
            source_type="tag_reconciliation",
            title=f"Tag reconciliation {row['tag_run_id']}",
            citation=f"Tag Reconciliation > {row['tag_run_id']}",
            text=_kv_text(row),
            path=row.get("mapping_path"),
            metadata={"tag_run_id": row.get("tag_run_id")},
        )
        for row in rows
    ]


def _pack_sources(rows: Sequence[Mapping[str, Any]]) -> list[KnowledgeSource]:
    return [
        KnowledgeSource(
            source_id=f"pack:{row['pack_id']}",
            source_type="commissioning_pack",
            title=f"Commissioning pack {row['area_or_system']}",
            citation=f"Commissioning Pack > {row['pack_id']}",
            text=_kv_text(row),
            path=row.get("output_path"),
            metadata={"pack_id": row.get("pack_id")},
        )
        for row in rows
    ]


def _equipment_sources(rows: Sequence[Mapping[str, Any]]) -> list[KnowledgeSource]:
    return [
        KnowledgeSource(
            source_id=f"equipment:{row['tag']}",
            source_type="equipment",
            title=f"Equipment {row['tag']}",
            citation=f"Equipment Schedule > {row['tag']}",
            text=_kv_text(row),
            metadata={"tag": row.get("tag")},
        )
        for row in rows
    ]


def _rfi_sources(rows: Sequence[Mapping[str, Any]]) -> list[KnowledgeSource]:
    sources = []
    for row in rows:
        number = row.get("number") or row.get("rfi_id")
        status = row.get("status", "")
        status_label = (
            "RESOLVED" if status in ("Closed", "Answered") else "OPEN QUESTION"
        )
        sources.append(
            KnowledgeSource(
                source_id=f"rfi:{row['rfi_id']}",
                source_type="rfi",
                title=f"[{status_label}] RFI {number}: {row.get('title')} — {status}",
                citation=f"RFIs > {number}",
                text=_kv_text(row),
                metadata={"rfi_id": row.get("rfi_id"), "number": row.get("number")},
            )
        )
    return sources


def _defect_sources(rows: Sequence[Mapping[str, Any]]) -> list[KnowledgeSource]:
    return [
        KnowledgeSource(
            source_id=f"defect:{row['defect_id']}",
            source_type="defect",
            title=f"Defect {row['defect_id']}: {row.get('description')}",
            citation=f"Defects > {row['defect_id']}",
            text=_kv_text(row),
            path=row.get("photo_path"),
            metadata={"defect_id": row.get("defect_id")},
        )
        for row in rows
    ]


def _audit_sources(events: Sequence[Any]) -> list[KnowledgeSource]:
    sources = []
    for event in events:
        payload = event.payload or {}
        text = _kv_text(
            {
                "Audit ID": event.audit_id,
                "Event type": event.event_type,
                "Actor": event.actor,
                "Occurred at": event.occurred_at,
                "Correlation ID": event.correlation_id,
                "Payload": json.dumps(payload, default=str),
            }
        )
        sources.append(
            KnowledgeSource(
                source_id=f"audit:{event.audit_id}",
                source_type="audit",
                title=f"Audit {event.event_type}",
                citation=f"Audit Log > {event.event_type} at {event.occurred_at}",
                text=text,
                metadata={"audit_id": event.audit_id, "event_type": event.event_type},
            )
        )
    return sources


def _project_file_sources(project: Mapping[str, Any]) -> list[KnowledgeSource]:
    base = Path(str(project.get("base_path") or ""))
    if not base.exists() or not base.is_dir():
        return []
    sources: list[KnowledgeSource] = []
    for path in _iter_supported_files(base):
        text = _read_supported_file(path)
        if not text:
            continue
        rel = _relative_to(path, base)
        sources.append(
            KnowledgeSource(
                source_id=f"project_file:{rel}",
                source_type="project_file",
                title=path.name,
                citation=f"Project folder > {rel}",
                text=_limit_text(text),
                path=path.as_posix(),
            )
        )
        if len(sources) >= _MAX_PROJECT_FILES:
            break
    return sources


def _iter_supported_files(base: Path):
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        if any(part.startswith(".") for part in path.relative_to(base).parts):
            continue
        if path.suffix.lower() not in _SUPPORTED_FOLDER_EXTENSIONS:
            continue
        try:
            if path.stat().st_size > _MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        yield path


def _read_supported_file(path: Path) -> str:
    if not path or not path.exists() or not path.is_file():
        return ""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        text, status, reason = pdf_tools.extract_text(path)
        if status == TextDiffStatus.COMPLETED:
            return _limit_text(text)
        return f"[PDF text unavailable: {reason}]"
    if suffix == ".docx":
        return _limit_text(_read_docx_text(path))
    if suffix in _TEXT_EXTENSIONS:
        return _limit_text(_read_text_file(path))
    return ""


def _read_text_file(path: Path) -> str:
    try:
        raw = path.read_bytes()[:_MAX_FILE_BYTES]
    except OSError:
        return ""
    return raw.decode("utf-8", errors="replace").strip()


def _read_docx_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            raw = archive.read("word/document.xml")
    except (KeyError, OSError, zipfile.BadZipFile):
        return ""
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        return ""
    texts = [
        node.text.strip()
        for node in root.iter()
        if node.tag.endswith("}t") and node.text and node.text.strip()
    ]
    return "\n".join(texts)


def _safe_read_summary(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    try:
        return read_summary_json(Path(path))
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        return {}


def _compact_compare_summary(summary: Mapping[str, Any]) -> dict[str, Any]:
    out = {
        "left": summary.get("left"),
        "right": summary.get("right"),
        "metadata_changes": summary.get("metadata_changes", []),
        "text_diff_status": summary.get("text_diff_status"),
        "text_diff_reason": summary.get("text_diff_reason"),
        "likely_changed_sections": summary.get("likely_changed_sections"),
    }
    preview = str(summary.get("text_diff_preview") or "")
    if preview:
        out["text_diff_preview"] = _limit_text(preview, limit=4000)
    return out


def _weekly_checkin_sources(project_id: str) -> list[KnowledgeSource]:
    from src.services import weekly_checkin_service

    out = []
    for note in weekly_checkin_service.list_notes(project_id):
        out.append(
            KnowledgeSource(
                source_id=f"weekly:{note.note_date.isoformat()}",
                source_type="weekly_checkin",
                title=note.title,
                citation=f"Weekly Check-In > {note.note_date.isoformat()}",
                text=note.content,
                path=note.path,
                metadata={"note_date": note.note_date.isoformat()},
            )
        )
    return out


# Map query keywords to the `source_type` they should boost. Surfaces RFI /
# Defect / etc. records ahead of unrelated Revision Compare records when the
# user asks an entity-specific question like "Which RFIs are open?".
_ENTITY_BOOST_MAP: dict[str, str] = {
    "rfi": "rfi", "rfis": "rfi",
    "defect": "defect", "defects": "defect", "punch": "defect",
    "compare": "compare", "comparison": "compare", "revision": "compare",
    "tag": "tag_reconciliation", "tags": "tag_reconciliation",
    "equipment": "equipment", "ahu": "equipment", "fcu": "equipment",
    "audit": "audit",
    "document": "document", "documents": "document", "drawing": "document",
    "commissioning": "commissioning_pack", "itp": "commissioning_pack",
    "checkin": "weekly_checkin", "weekly": "weekly_checkin",
}


@lru_cache(maxsize=512)
def _word_boundary_re(token: str) -> re.Pattern[str]:
    return re.compile(rf"\b{re.escape(token)}\b")


def _score_source(
    source: KnowledgeSource,
    haystack: str,
    tokens: Sequence[str],
    phrase: str,
) -> float:
    score = 0.0
    title = source.title.lower()
    citation = source.citation.lower()
    boosted_types: set[str] = {
        _ENTITY_BOOST_MAP[t] for t in tokens if t in _ENTITY_BOOST_MAP
    }
    if source.source_type in boosted_types:
        score += 20
    for token in tokens:
        pat = _word_boundary_re(token)
        if pat.search(title):
            score += 8
        if pat.search(citation):
            score += 4
        # Body still uses substring count — it's the bulk indicator and a single
        # accidental substring hit is dampened by the cap of 12.
        score += min(haystack.count(token), 12)
    if len(phrase) >= 4 and phrase in haystack:
        score += 20
    return score


def _excerpt(text: str, tokens: Sequence[str]) -> str:
    clean = " ".join(text.split())
    if not clean:
        return ""
    lower = clean.lower()
    positions = [lower.find(token) for token in tokens if lower.find(token) >= 0]
    if not positions:
        return clean[:_MAX_EXCERPT_CHARS]
    start = max(0, min(positions) - 120)
    end = min(len(clean), start + _MAX_EXCERPT_CHARS)
    prefix = "..." if start else ""
    suffix = "..." if end < len(clean) else ""
    return prefix + clean[start:end] + suffix


def _query_tokens(question: str) -> list[str]:
    tokens = [m.group(0).lower() for m in _TOKEN_RE.finditer(question)]
    stop = {
        "about",
        "after",
        "are",
        "be",
        "before",
        "does",
        "from",
        "have",
        "how",
        "into",
        "is",
        "many",
        "that",
        "the",
        "this",
        "what",
        "when",
        "where",
        "which",
        "with",
    }
    return [token for token in tokens if token not in stop]


def _clean_question(question: str) -> str:
    cleaned = " ".join((question or "").split())
    if not cleaned:
        raise ValidationError("Question must not be blank.", {"field": "question"})
    if len(cleaned) > 800:
        raise ValidationError(
            "Question must be 800 characters or fewer.",
            {"field": "question", "max_length": 800},
        )
    return cleaned


def _kv_text(row: Mapping[str, Any]) -> str:
    lines = []
    for key, value in row.items():
        if value is None or value == "":
            continue
        lines.append(f"{_human_key(str(key))}: {value}")
    return "\n".join(lines)


def _human_key(key: str) -> str:
    return key.replace("_", " ").strip().title()


def _limit_text(text: str, *, limit: int = _MAX_TEXT_CHARS) -> str:
    clean = (text or "").strip()
    if len(clean) <= limit:
        return clean
    return clean[:limit] + "\n[truncated]"


def _relative_to(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.name


def _source_type_counts(evidence: Sequence[KnowledgeHit]) -> dict[str, int]:
    counts = Counter(hit.source.source_type for hit in evidence)
    return {f"source_type_{key}": value for key, value in sorted(counts.items())}
