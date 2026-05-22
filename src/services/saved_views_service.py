"""Saved Views service — P1 persisted filter views.

Allows users to save and restore filter combinations for list pages.
No audit event emitted (preference data, not project data).

Surface:
    save_view(project_id, page_key, label, filters, actor) -> SavedView
    list_views(project_id, page_key) -> list[SavedView]
    delete_view(view_id) -> None
"""
from __future__ import annotations

import json
from datetime import UTC, datetime

import sqlalchemy as sa

from src.domain.ids import new_id
from src.domain.models import SavedView
from src.infrastructure.logging_utils import get_logger
from src.persistence.db import get_conn
from src.persistence.schema import saved_views

log = get_logger(__name__)

_MAX_VIEWS_PER_PAGE = 10


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _row_to_view(row: dict) -> SavedView:
    return SavedView(
        view_id=row["view_id"],
        project_id=row["project_id"],
        page_key=row["page_key"],
        label=row["label"],
        filters=json.loads(row["filters"]),
        created_by=row["created_by"],
        created_at=row["created_at"],
    )


def save_view(
    project_id: str,
    page_key: str,
    label: str,
    filters: dict,
    *,
    actor: str,
) -> SavedView:
    """Persist a named filter view. Raises ValueError if the 10-view cap is reached."""
    with get_conn() as conn:
        count = conn.execute(
            sa.select(sa.func.count()).select_from(saved_views).where(
                saved_views.c.project_id == project_id,
                saved_views.c.page_key == page_key,
            )
        ).scalar() or 0
        if count >= _MAX_VIEWS_PER_PAGE:
            raise ValueError(
                f"Cannot save more than {_MAX_VIEWS_PER_PAGE} views for page '{page_key}'."
            )
        view_id = new_id("sv")
        now = _now_iso()
        conn.execute(
            saved_views.insert().values(
                view_id=view_id,
                project_id=project_id,
                page_key=page_key,
                label=label,
                filters=json.dumps(filters),
                created_by=actor,
                created_at=now,
            )
        )
        row = conn.execute(
            sa.select(saved_views).where(saved_views.c.view_id == view_id)
        ).mappings().fetchone()
    return _row_to_view(dict(row))


def list_views(project_id: str, page_key: str) -> list[SavedView]:
    """Return all saved views for a project+page, ordered by created_at."""
    with get_conn() as conn:
        rows = conn.execute(
            sa.select(saved_views)
            .where(
                saved_views.c.project_id == project_id,
                saved_views.c.page_key == page_key,
            )
            .order_by(saved_views.c.created_at.asc())
        ).mappings().fetchall()
    return [_row_to_view(dict(r)) for r in rows]


def delete_view(view_id: str) -> None:
    """Hard-delete a saved view by ID."""
    with get_conn() as conn:
        conn.execute(saved_views.delete().where(saved_views.c.view_id == view_id))
