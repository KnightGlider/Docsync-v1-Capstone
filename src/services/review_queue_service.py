"""Review Queue Service — aggregates attention items across the project.

Provides a read-only service that collects "needs attention" items from
multiple sources and returns them as a prioritised list. No writes. No audit.

Surface:
    get_attention_items(project_id) -> list[dict]
    count_attention_items(project_id) -> int
"""

from __future__ import annotations

from datetime import date
import time

from sqlalchemy import insert, text
from sqlalchemy.dialects.sqlite import insert as sqlite_upsert

from src import config
from src.domain.ids import new_id
from src.persistence.db import get_conn
from src.persistence.schema import review_queue_dismissals

# In-process cache for count_attention_items with 30-second TTL
_count_cache: dict[str, tuple[int, float]] = {}


def get_attention_items(project_id: str) -> list[dict]:
    """
    Returns all items needing engineer attention, sorted by severity descending.

    Each item dict has these keys:
        category   str  — "Conflict" | "RFI" | "Defect" | "Action"
        severity   str  — "critical" | "high" | "medium" | "low"
        title      str  — one-line human description
        entity_id  str  — the primary key of the source record
        jump_page  str  — exact PAGES key to navigate to
                          e.g. "Equipment Document Search", "RFIs", "Defects",
                               "Action Register"
    """
    today = date.today().isoformat()

    # Wrap UNION ALL in a subquery so ORDER BY lives in the outer SELECT.
    # SQLite rejects ORDER BY against a column inside a compound SELECT when
    # the ordering expression isn't trivially identical across all branches.
    with get_conn() as conn:
        rows = conn.execute(
            text("""
                SELECT category, severity, title, entity_id, jump_page, inclusion_rule FROM (
                    SELECT 'Conflict' AS category, 'high' AS severity,
                           'Conflicting ' || attribute || ' values for ' || equipment_tag AS title,
                           conflict_id AS entity_id, 'Equipment Document Search' AS jump_page,
                           'Open equipment value conflict' AS inclusion_rule
                      FROM equipment_conflict_records
                     WHERE project_id = :pid AND status = 'open'

                    UNION ALL

                    SELECT 'RFI', 'high',
                           'Overdue RFI: ' || title || ' (due ' || response_due_date || ')',
                           rfi_id, 'RFIs',
                           'Response due date has passed'
                      FROM rfis
                     WHERE project_id = :pid
                       AND status NOT IN ('Closed', 'Answered')
                       AND response_due_date IS NOT NULL
                       AND response_due_date < :today

                    UNION ALL

                    SELECT 'Defect',
                           CASE WHEN severity = 'Critical' THEN 'critical' ELSE 'high' END,
                           '[' || severity || '] Defect: ' || SUBSTR(description, 1, 80),
                           defect_id, 'Defects',
                           'High or Critical severity, not yet closed'
                      FROM defects
                     WHERE project_id = :pid
                       AND status != 'Closed'
                       AND severity IN ('High', 'Critical')

                    UNION ALL

                    SELECT 'Action',
                           CASE WHEN priority = 'Critical' THEN 'critical' ELSE 'high' END,
                           CASE
                               WHEN due_date IS NOT NULL AND due_date < :today
                                   THEN 'Overdue ' || priority || ' action: ' || title || ' (due ' || due_date || ')'
                               ELSE priority || ' action: ' || title
                           END,
                           action_id, 'Action Register',
                           'Critical or High priority action, not done'
                      FROM action_items
                     WHERE project_id = :pid
                       AND status NOT IN ('Done', 'Cancelled')
                       AND priority IN ('Critical', 'High')

                    UNION ALL

                    SELECT 'Action', 'medium',
                           'Past-due action: ' || title || ' (due ' || due_date || ')',
                           action_id, 'Action Register',
                           'Medium priority action past due date'
                      FROM action_items
                     WHERE project_id = :pid
                       AND status NOT IN ('Done', 'Cancelled')
                       AND (priority NOT IN ('Critical', 'High') OR priority IS NULL)
                       AND due_date IS NOT NULL
                       AND due_date < :today
                )
                ORDER BY CASE severity
                    WHEN 'critical' THEN 0
                    WHEN 'high'     THEN 1
                    WHEN 'medium'   THEN 2
                    ELSE 3
                END
            """),
            {"pid": project_id, "today": today},
        ).fetchall()

    return [
        {
            "category": row[0],
            "severity": row[1],
            "title": row[2],
            "entity_id": row[3],
            "jump_page": row[4],
            "inclusion_rule": row[5],
        }
        for row in rows
    ]


def count_attention_items(project_id: str) -> int:
    """Quick count using direct SQL — used by the Home KPI tile and sidebar badge.

    Uses a 30-second in-process cache to avoid repeated DB hits.
    """
    now = time.monotonic()
    cached = _count_cache.get(project_id)
    if cached and now - cached[1] < 30:
        return cached[0]

    today = date.today().isoformat()
    with get_conn() as conn:
        row = conn.execute(
            text(
                """
                SELECT
                  (SELECT COUNT(*) FROM equipment_conflict_records
                   WHERE project_id = :pid AND status = 'open')
                + (SELECT COUNT(*) FROM rfis
                   WHERE project_id = :pid AND status NOT IN ('Closed','Answered')
                     AND response_due_date IS NOT NULL AND response_due_date < :today)
                + (SELECT COUNT(*) FROM defects
                   WHERE project_id = :pid AND status != 'Closed'
                     AND severity IN ('High','Critical'))
                + (SELECT COUNT(*) FROM action_items
                   WHERE project_id = :pid AND status NOT IN ('Done','Cancelled')
                     AND (
                         priority IN ('Critical','High')
                         OR (due_date IS NOT NULL AND due_date < :today)
                     ))
                """
            ),
            {"pid": project_id, "today": today},
        ).fetchone()
        result = row[0] if row else 0

    _count_cache[project_id] = (result, now)
    return result


# ---------------------------------------------------------------------------
# Dismiss / snooze persistence
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    from datetime import timezone
    from datetime import datetime
    return datetime.now(timezone.utc).isoformat()


def dismiss_item(
    project_id: str,
    entity_id: str,
    reason: str | None = None,
) -> None:
    """Persistently dismiss a Review Queue item (survives page refresh).

    Uses an upsert so re-dismissing an already-dismissed item is idempotent.
    No audit event is emitted — this is a UI preference only.
    """
    now = _now_iso()
    dismissal_id = new_id("rqd")
    with get_conn() as conn:
        conn.execute(
            sqlite_upsert(review_queue_dismissals).values(
                dismissal_id=dismissal_id,
                project_id=project_id,
                entity_id=entity_id,
                action="dismiss",
                reason=reason or None,
                snooze_until=None,
                created_at=now,
            ).on_conflict_do_update(
                index_elements=["project_id", "entity_id"],
                set_={
                    "action": "dismiss",
                    "reason": reason or None,
                    "snooze_until": None,
                    "created_at": now,
                },
            )
        )


def snooze_item(
    project_id: str,
    entity_id: str,
    snooze_until_iso: str,
) -> None:
    """Snooze a Review Queue item until a given ISO date (survives page refresh)."""
    now = _now_iso()
    dismissal_id = new_id("rqd")
    with get_conn() as conn:
        conn.execute(
            sqlite_upsert(review_queue_dismissals).values(
                dismissal_id=dismissal_id,
                project_id=project_id,
                entity_id=entity_id,
                action="snooze",
                reason=None,
                snooze_until=snooze_until_iso,
                created_at=now,
            ).on_conflict_do_update(
                index_elements=["project_id", "entity_id"],
                set_={
                    "action": "snooze",
                    "snooze_until": snooze_until_iso,
                    "created_at": now,
                },
            )
        )


def get_hidden_entity_ids(project_id: str) -> dict[str, dict]:
    """Return {entity_id: row_dict} for all dismissed/snoozed items in the project."""
    from sqlalchemy import select
    today = date.today().isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            select(review_queue_dismissals).where(
                review_queue_dismissals.c.project_id == project_id,
            )
        ).fetchall()
    result = {}
    for row in rows:
        d = dict(row._mapping)
        # For snoozed items: only hide if snooze_until is in the future
        if d["action"] == "snooze" and d.get("snooze_until"):
            if d["snooze_until"] <= today:
                continue  # snooze has expired — let it show again
        result[d["entity_id"]] = d
    return result
