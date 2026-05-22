"""Global search service — C1.

LIKE-based search across RFIs, defects, actions, documents, and
equipment_schedule. Read-only. No audit event. Minimum 3 characters.

Surface:
    search(project_id, query, *, limit) -> list[GlobalSearchResult]
"""
from __future__ import annotations

import sqlalchemy as sa

from src.domain.models import GlobalSearchResult
from src.infrastructure.logging_utils import get_logger
from src.persistence.db import get_conn

log = get_logger(__name__)

_PER_TYPE_LIMIT = 5
_MIN_QUERY_LEN = 3


def search(
    project_id: str,
    query: str,
    *,
    limit: int = _PER_TYPE_LIMIT,
) -> list[GlobalSearchResult]:
    """Return up to `limit` results per entity type matching `query`.

    Returns empty list if query is shorter than 3 characters.
    """
    if len(query.strip()) < _MIN_QUERY_LEN:
        return []
    tok = f"%{query.strip()}%"
    try:
        with get_conn() as conn:
            return _run_search(conn, project_id, tok, limit)
    except Exception:
        log.warning("global_search_service.search failed", exc_info=True)
        return []


def _run_search(conn, project_id: str, tok: str, limit: int) -> list[GlobalSearchResult]:
    results: list[GlobalSearchResult] = []

    # --- RFIs ---
    rows = conn.execute(
        sa.text("""
        SELECT rfi_id, title, number, query_text
        FROM rfis
        WHERE project_id = :pid
          AND (title LIKE :tok OR query_text LIKE :tok)
        LIMIT :lim
        """),
        {"pid": project_id, "tok": tok, "lim": limit},
    ).mappings().fetchall()
    for r in rows:
        snippet = (r["query_text"] or "")[:120] or r["title"]
        results.append(
            GlobalSearchResult(
                entity_type="rfi",
                entity_id=r["rfi_id"],
                title=r["title"],
                snippet=snippet,
                page="RFIs",
                prefill_key="rfis_prefill",
                prefill_data={"entity_id": r["rfi_id"]},
            )
        )

    # --- Defects ---
    rows = conn.execute(
        sa.text("""
        SELECT defect_id, description, location
        FROM defects
        WHERE project_id = :pid
          AND (description LIKE :tok OR location LIKE :tok)
        LIMIT :lim
        """),
        {"pid": project_id, "tok": tok, "lim": limit},
    ).mappings().fetchall()
    for r in rows:
        snippet = (r["description"] or "")[:120]
        results.append(
            GlobalSearchResult(
                entity_type="defect",
                entity_id=r["defect_id"],
                title=r["description"][:80],
                snippet=snippet,
                page="Defects",
                prefill_key="defects_prefill",
                prefill_data={"entity_id": r["defect_id"]},
            )
        )

    # --- Actions ---
    rows = conn.execute(
        sa.text("""
        SELECT action_id, title, description
        FROM action_items
        WHERE project_id = :pid
          AND (title LIKE :tok OR description LIKE :tok)
        LIMIT :lim
        """),
        {"pid": project_id, "tok": tok, "lim": limit},
    ).mappings().fetchall()
    for r in rows:
        snippet = (r["description"] or r["title"] or "")[:120]
        results.append(
            GlobalSearchResult(
                entity_type="action",
                entity_id=r["action_id"],
                title=r["title"],
                snippet=snippet,
                page="Action Register",
                prefill_key="actions_prefill",
                prefill_data={"entity_id": r["action_id"]},
            )
        )

    # --- Documents (exclude Void) ---
    rows = conn.execute(
        sa.text("""
        SELECT document_id, filename, title, status
        FROM documents
        WHERE project_id = :pid
          AND status != 'Void'
          AND (filename LIKE :tok OR title LIKE :tok)
        LIMIT :lim
        """),
        {"pid": project_id, "tok": tok, "lim": limit},
    ).mappings().fetchall()
    for r in rows:
        display_title = r["title"] or r["filename"]
        snippet = f"{r['filename']} — {r['status']}"
        results.append(
            GlobalSearchResult(
                entity_type="document",
                entity_id=r["document_id"],
                title=display_title,
                snippet=snippet,
                page="Document Register",
                prefill_key="register_prefill",
                prefill_data={"document_id": r["document_id"]},
            )
        )

    # --- Equipment tags ---
    rows = conn.execute(
        sa.text("""
        SELECT equipment_id, tag, duty_description, equipment_type
        FROM equipment_schedule
        WHERE project_id = :pid
          AND (tag LIKE :tok OR duty_description LIKE :tok)
        LIMIT :lim
        """),
        {"pid": project_id, "tok": tok, "lim": limit},
    ).mappings().fetchall()
    for r in rows:
        snippet = r["duty_description"] or r["equipment_type"] or r["tag"]
        results.append(
            GlobalSearchResult(
                entity_type="equipment_tag",
                entity_id=r["equipment_id"],
                title=r["tag"],
                snippet=(snippet or "")[:120],
                page="Equipment Schedule",
                prefill_key="equipment_prefill",
                prefill_data={"equipment_tag": r["tag"]},
            )
        )

    return results
