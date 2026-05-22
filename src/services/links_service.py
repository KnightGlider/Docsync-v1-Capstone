"""Links service — G1 Related-items panel.

Read-only cross-entity query. Returns related records for a given
entity without requiring new schema FKs — uses existing FKs and
LIKE token matching. Never raises; returns empty slots on error.

Surface:
    related_items(project_id, entity_type, entity_id) -> dict[str, list[dict]]
"""
from __future__ import annotations

from typing import Any

import sqlalchemy as sa

from src.infrastructure.logging_utils import get_logger
from src.persistence.db import get_conn

log = get_logger(__name__)

_EMPTY: dict[str, list] = {
    "rfis": [],
    "defects": [],
    "actions": [],
    "documents": [],
    "equipment_tags": [],
}
_LIMIT = 10


def related_items(
    project_id: str,
    entity_type: str,
    entity_id: str,
) -> dict[str, list[dict]]:
    """Return up to 10 related records per slot for the given entity.

    entity_type: "rfi" | "defect" | "action" | "document" | "equipment_tag"
    Never raises — returns all-empty dict on unexpected error.
    """
    try:
        with get_conn() as conn:
            return _dispatch(conn, project_id, entity_type, entity_id)
    except Exception:
        log.warning(
            "links_service.related_items failed",
            exc_info=True,
            extra={"project_id": project_id, "entity_type": entity_type},
        )
        return dict(_EMPTY)


def _dispatch(
    conn: Any, project_id: str, entity_type: str, entity_id: str
) -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = {k: [] for k in _EMPTY}

    if entity_type == "rfi":
        result["defects"] = _defects_mentioning(conn, project_id, entity_id)
        result["actions"] = _actions_mentioning(conn, project_id, entity_id)

    elif entity_type == "defect":
        result["rfis"] = _rfis_mentioning(conn, project_id, entity_id)
        result["actions"] = _actions_mentioning(conn, project_id, entity_id)

    elif entity_type == "action":
        result["documents"] = _docs_for_action(conn, project_id, entity_id)
        result["rfis"] = _rfis_mentioning(conn, project_id, entity_id)
        result["defects"] = _defects_mentioning(conn, project_id, entity_id)

    elif entity_type == "document":
        result["equipment_tags"] = _tags_for_document(conn, project_id, entity_id)
        result["actions"] = _actions_for_document(conn, project_id, entity_id)

    elif entity_type == "equipment_tag":
        result["documents"] = _docs_for_tag(conn, project_id, entity_id)

    return result


def _rfis_mentioning(conn: Any, project_id: str, token: str) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT rfi_id, title, status FROM rfis "
            "WHERE project_id = :pid AND (title LIKE :tok OR query_text LIKE :tok) "
            f"LIMIT {_LIMIT}"
        ),
        {"pid": project_id, "tok": f"%{token}%"},
    ).fetchall()
    return [{"rfi_id": r[0], "title": r[1], "status": r[2]} for r in rows]


def _defects_mentioning(conn: Any, project_id: str, token: str) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT defect_id, description, status FROM defects "
            "WHERE project_id = :pid AND description LIKE :tok "
            f"LIMIT {_LIMIT}"
        ),
        {"pid": project_id, "tok": f"%{token}%"},
    ).fetchall()
    return [{"defect_id": r[0], "description": r[1], "status": r[2]} for r in rows]


def _actions_mentioning(conn: Any, project_id: str, token: str) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT action_id, title, status FROM action_items "
            "WHERE project_id = :pid AND (title LIKE :tok OR description LIKE :tok) "
            f"LIMIT {_LIMIT}"
        ),
        {"pid": project_id, "tok": f"%{token}%"},
    ).fetchall()
    return [{"action_id": r[0], "title": r[1], "status": r[2]} for r in rows]


def _docs_for_action(conn: Any, project_id: str, action_id: str) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT d.document_id, d.filename, d.status "
            "FROM action_items a "
            "JOIN documents d ON d.document_id = a.source_document_id "
            "WHERE a.action_id = :aid AND d.project_id = :pid "
            f"LIMIT {_LIMIT}"
        ),
        {"aid": action_id, "pid": project_id},
    ).fetchall()
    return [{"document_id": r[0], "filename": r[1], "status": r[2]} for r in rows]


def _actions_for_document(conn: Any, project_id: str, document_id: str) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT action_id, title, status FROM action_items "
            "WHERE project_id = :pid AND source_document_id = :did "
            f"LIMIT {_LIMIT}"
        ),
        {"pid": project_id, "did": document_id},
    ).fetchall()
    return [{"action_id": r[0], "title": r[1], "status": r[2]} for r in rows]


def _tags_for_document(conn: Any, project_id: str, document_id: str) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT DISTINCT equipment_tag FROM equipment_document_facts "
            "WHERE project_id = :pid AND document_id = :did "
            f"LIMIT {_LIMIT}"
        ),
        {"pid": project_id, "did": document_id},
    ).fetchall()
    return [{"equipment_tag": r[0]} for r in rows]


def _docs_for_tag(conn: Any, project_id: str, equipment_tag: str) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT DISTINCT d.document_id, d.filename, d.status "
            "FROM equipment_document_facts edf "
            "JOIN documents d ON d.document_id = edf.document_id "
            "WHERE edf.project_id = :pid AND edf.equipment_tag = :tag "
            f"LIMIT {_LIMIT}"
        ),
        {"pid": project_id, "tag": equipment_tag.upper()},
    ).fetchall()
    return [{"document_id": r[0], "filename": r[1], "status": r[2]} for r in rows]
