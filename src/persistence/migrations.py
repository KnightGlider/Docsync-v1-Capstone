"""Idempotent schema application. For MVP this is a single migration step.

Architecture §7.5 — authoritative DDL lives in schema.py; this module just runs
`CREATE TABLE IF NOT EXISTS …` via SQLAlchemy metadata.create_all.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import Engine, inspect, text

from src.persistence.db import get_engine
from src.persistence.schema import metadata


def _ensure_equipment_notes(engine: Engine) -> None:
    """Create equipment_notes table if it does not exist (idempotent)."""
    if "equipment_notes" in inspect(engine).get_table_names():
        return
    with engine.begin() as conn:
        conn.execute(
            text(
                """
            CREATE TABLE IF NOT EXISTS equipment_notes (
                note_id    TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                equipment_tag TEXT NOT NULL,
                note_text  TEXT NOT NULL,
                actor      TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_equipment_notes_project_tag "
                "ON equipment_notes (project_id, equipment_tag)"
            )
        )


def apply_migrations(engine: Engine | None = None) -> None:
    engine = engine or get_engine()
    metadata.create_all(engine, checkfirst=True)
    _ensure_document_ai_priority(engine)
    _ensure_document_library_columns(engine)
    _ensure_document_series_trash_column(engine)
    _ensure_document_placeholder_trash_column(engine)
    _ensure_timeline_tables(engine)
    _ensure_comm_itp_tables(engine)
    _ensure_equipment_attachments_table(engine)
    _ensure_comm_uploads_item_id(engine)
    _ensure_action_items(engine)
    _ensure_equipment_conflict_records(engine)
    _ensure_equipment_canonical_values(engine)
    _ensure_timeline_tasks_source_action_id(engine)
    _ensure_review_queue_dismissals(engine)
    _ensure_performance_indexes(engine)
    _ensure_compare_runs_tags_mentioned(engine)
    _ensure_saved_views(engine)
    _ensure_project_last_seen(engine)
    _ensure_equipment_notes(engine)


def _ensure_document_ai_priority(engine: Engine) -> None:
    """Backfill the Stage 2 document priority column for existing SQLite DBs."""
    if engine.dialect.name != "sqlite":
        return
    columns = {col["name"] for col in inspect(engine).get_columns("documents")}
    if "ai_priority" in columns:
        return
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE documents ADD COLUMN ai_priority TEXT "
                "CHECK (ai_priority IS NULL OR ai_priority IN "
                "('Low','Medium','High','Critical'))"
            )
        )


def _ensure_document_library_columns(engine: Engine) -> None:
    """Backfill document-library pointers for existing SQLite DBs."""
    if engine.dialect.name != "sqlite":
        return
    columns = {col["name"] for col in inspect(engine).get_columns("documents")}
    statements = []
    if "series_id" not in columns:
        statements.append("ALTER TABLE documents ADD COLUMN series_id TEXT")
    if "placeholder_id" not in columns:
        statements.append("ALTER TABLE documents ADD COLUMN placeholder_id TEXT")
    if not statements:
        return
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def _ensure_document_series_trash_column(engine: Engine) -> None:
    """Backfill soft-trash support for existing document library series."""
    if engine.dialect.name != "sqlite":
        return
    columns = {col["name"] for col in inspect(engine).get_columns("document_series")}
    if "trashed_at" in columns:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE document_series ADD COLUMN trashed_at TEXT"))


def _ensure_document_placeholder_trash_column(engine: Engine) -> None:
    """Backfill soft-trash support for existing document placeholders."""
    if engine.dialect.name != "sqlite":
        return
    columns = {col["name"] for col in inspect(engine).get_columns("document_placeholders")}
    if "trashed_at" in columns:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE document_placeholders ADD COLUMN trashed_at TEXT"))


def _ensure_timeline_tables(engine: Engine) -> None:
    """Ensure timeline/task/checklist tables exist for databases created before
    this module shipped. ``metadata.create_all(checkfirst=True)`` already handles
    new databases; this migration is a belt-and-suspenders guard for edge cases
    where the schema inspection cache may differ from the live DDL.
    """
    if engine.dialect.name != "sqlite":
        return
    existing_tables = set(inspect(engine).get_table_names())
    stmts: list[str] = []
    if "timelines" not in existing_tables:
        stmts.append(
            "CREATE TABLE IF NOT EXISTS timelines ("
            "timeline_id TEXT PRIMARY KEY, "
            "project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE, "
            "name TEXT NOT NULL, "
            "description TEXT, "
            "colour TEXT NOT NULL DEFAULT '#4A90D9', "
            "created_at TEXT NOT NULL, "
            "updated_at TEXT NOT NULL)"
        )
    if "timeline_tasks" not in existing_tables:
        stmts.append(
            "CREATE TABLE IF NOT EXISTS timeline_tasks ("
            "task_id TEXT PRIMARY KEY, "
            "timeline_id TEXT NOT NULL REFERENCES timelines(timeline_id) ON DELETE CASCADE, "
            "project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE, "
            "title TEXT NOT NULL, "
            "description TEXT, "
            "trade TEXT, "
            "task_type TEXT NOT NULL DEFAULT 'task' "
            "CHECK (task_type IN ('task','milestone','delivery','bottleneck')), "
            "start_date TEXT NOT NULL, "
            "end_date TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'Not Started' "
            "CHECK (status IN ('Not Started','In Progress','Done','Blocked')), "
            "priority TEXT NOT NULL DEFAULT 'Medium' "
            "CHECK (priority IN ('Low','Medium','High','Critical')), "
            "location TEXT, "
            "blocking_note TEXT, "
            "expected_unblock_date TEXT, "
            "sort_order INTEGER NOT NULL DEFAULT 0, "
            "created_at TEXT NOT NULL, "
            "updated_at TEXT NOT NULL)"
        )
    if "task_checklist_items" not in existing_tables:
        stmts.append(
            "CREATE TABLE IF NOT EXISTS task_checklist_items ("
            "item_id TEXT PRIMARY KEY, "
            "task_id TEXT NOT NULL REFERENCES timeline_tasks(task_id) ON DELETE CASCADE, "
            "label TEXT NOT NULL, "
            "checked INTEGER NOT NULL DEFAULT 0, "
            "sort_order INTEGER NOT NULL DEFAULT 0, "
            "checked_at TEXT, "
            "created_at TEXT NOT NULL)"
        )
    if not stmts:
        return
    with engine.begin() as conn:
        for stmt in stmts:
            conn.execute(text(stmt))


def _ensure_comm_itp_tables(engine: Engine) -> None:
    """Ensure commissioning ITP template/session tables exist for older DBs."""
    if engine.dialect.name != "sqlite":
        return
    existing = set(inspect(engine).get_table_names())
    stmts: list[str] = []
    if "comm_templates" not in existing:
        stmts.append(
            "CREATE TABLE IF NOT EXISTS comm_templates ("
            "template_id TEXT PRIMARY KEY, "
            "name TEXT NOT NULL, "
            "equipment_type TEXT, "
            "description TEXT, "
            "is_builtin INTEGER NOT NULL DEFAULT 0, "
            "project_id TEXT, "
            "created_at TEXT NOT NULL)"
        )
    if "comm_template_items" not in existing:
        stmts.append(
            "CREATE TABLE IF NOT EXISTS comm_template_items ("
            "item_id TEXT PRIMARY KEY, "
            "template_id TEXT NOT NULL REFERENCES comm_templates(template_id) ON DELETE CASCADE, "
            "sort_order INTEGER NOT NULL DEFAULT 0, "
            "label TEXT NOT NULL, "
            "category TEXT NOT NULL DEFAULT 'general', "
            "required INTEGER NOT NULL DEFAULT 1, "
            "checkpoint_type TEXT NOT NULL DEFAULT 'pass_fail' "
            "CHECK (checkpoint_type IN ('pass_fail','measure','comment_only')), "
            "expected_value TEXT, "
            "notes TEXT)"
        )
    if "comm_sessions" not in existing:
        stmts.append(
            "CREATE TABLE IF NOT EXISTS comm_sessions ("
            "session_id TEXT PRIMARY KEY, "
            "project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE, "
            "template_id TEXT NOT NULL REFERENCES comm_templates(template_id), "
            "area_or_system TEXT NOT NULL, "
            "technician TEXT, "
            "status TEXT NOT NULL DEFAULT 'draft' "
            "CHECK (status IN ('draft','complete')), "
            "created_at TEXT NOT NULL, "
            "completed_at TEXT)"
        )
    if "comm_session_results" not in existing:
        stmts.append(
            "CREATE TABLE IF NOT EXISTS comm_session_results ("
            "result_id TEXT PRIMARY KEY, "
            "session_id TEXT NOT NULL REFERENCES comm_sessions(session_id) ON DELETE CASCADE, "
            "item_id TEXT NOT NULL REFERENCES comm_template_items(item_id), "
            "result_type TEXT CHECK (result_type IS NULL OR result_type IN ('Pass','Fail','N/A','Comment')), "
            "measured_value TEXT, "
            "comment TEXT, "
            "recorded_at TEXT NOT NULL)"
        )
    if "comm_session_uploads" not in existing:
        stmts.append(
            "CREATE TABLE IF NOT EXISTS comm_session_uploads ("
            "upload_id TEXT PRIMARY KEY, "
            "session_id TEXT NOT NULL REFERENCES comm_sessions(session_id) ON DELETE CASCADE, "
            "filename TEXT NOT NULL, "
            "stored_path TEXT NOT NULL, "
            "label TEXT, "
            "category TEXT NOT NULL DEFAULT 'certificates', "
            "created_at TEXT NOT NULL)"
        )
    if not stmts:
        return
    with engine.begin() as conn:
        for stmt in stmts:
            conn.execute(text(stmt))


def _ensure_equipment_attachments_table(engine: Engine) -> None:
    """Ensure equipment_attachments table exists for older databases."""
    if engine.dialect.name != "sqlite":
        return
    existing = set(inspect(engine).get_table_names())
    if "equipment_attachments" in existing:
        return
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS equipment_attachments ("
                "attachment_id TEXT PRIMARY KEY, "
                "project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE, "
                "instrument_name TEXT NOT NULL, "
                "category TEXT NOT NULL DEFAULT 'calibration_cert', "
                "cert_number TEXT, "
                "valid_from TEXT, "
                "expiry_date TEXT, "
                "filename TEXT NOT NULL, "
                "stored_path TEXT NOT NULL, "
                "notes TEXT, "
                "created_at TEXT NOT NULL, "
                "created_by TEXT)"
            )
        )


def _ensure_comm_uploads_item_id(engine: Engine) -> None:
    """Add item_id FK column to comm_session_uploads for existing SQLite DBs."""
    if engine.dialect.name != "sqlite":
        return
    columns = {col["name"] for col in inspect(engine).get_columns("comm_session_uploads")}
    if "item_id" in columns:
        return
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE comm_session_uploads ADD COLUMN item_id TEXT "
                "REFERENCES comm_template_items(item_id) ON DELETE SET NULL"
            )
        )


def _ensure_review_queue_dismissals(engine: Engine) -> None:
    """Create review_queue_dismissals table for existing SQLite DBs."""
    if engine.dialect.name != "sqlite":
        return
    existing = set(inspect(engine).get_table_names())
    if "review_queue_dismissals" in existing:
        return
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS review_queue_dismissals ("
                "dismissal_id TEXT PRIMARY KEY, "
                "project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE, "
                "entity_id TEXT NOT NULL, "
                "action TEXT NOT NULL, "
                "reason TEXT, "
                "snooze_until TEXT, "
                "created_at TEXT NOT NULL, "
                "UNIQUE(project_id, entity_id))"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_rq_dismissals_project "
                "ON review_queue_dismissals(project_id)"
            )
        )


def _ensure_action_items(engine: Engine) -> None:
    """Create action_items table if it does not exist (idempotent)."""
    if "action_items" in inspect(engine).get_table_names():
        return
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS action_items ("
            "action_id TEXT PRIMARY KEY, "
            "project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE, "
            "source_compare_id TEXT REFERENCES compare_runs(compare_id), "
            "source_document_id TEXT REFERENCES documents(document_id), "
            "title TEXT NOT NULL, description TEXT, trade TEXT, "
            "priority TEXT NOT NULL, status TEXT NOT NULL, "
            "assignee TEXT, due_date TEXT, notes TEXT, "
            "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
            "CHECK (priority IN ('Low','Medium','High','Critical')), "
            "CHECK (status IN ('Open','In Progress','Done','Cancelled')))"
        ))
        conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_action_items_project_status "
            "ON action_items (project_id, status)"
        ))


def _ensure_equipment_conflict_records(engine: Engine) -> None:
    """Create equipment_conflict_records table if it does not exist (idempotent)."""
    if "equipment_conflict_records" in inspect(engine).get_table_names():
        return
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS equipment_conflict_records ("
            "conflict_id TEXT PRIMARY KEY, "
            "project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE, "
            "equipment_tag TEXT NOT NULL, "
            "attribute TEXT NOT NULL, "
            "detected_at TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'open', "
            "resolved_at TEXT, resolved_by TEXT, resolution_note TEXT, "
            "CHECK (status IN ('open','resolved','dismissed')))"
        ))
        conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_equipment_conflict_project_tag "
            "ON equipment_conflict_records (project_id, equipment_tag)"
        ))


def _ensure_equipment_canonical_values(engine: Engine) -> None:
    """Create equipment_canonical_values table if it does not exist (idempotent)."""
    if "equipment_canonical_values" in inspect(engine).get_table_names():
        return
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS equipment_canonical_values ("
            "canonical_id TEXT PRIMARY KEY, "
            "project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE, "
            "equipment_tag TEXT NOT NULL, "
            "attribute TEXT NOT NULL, "
            "value TEXT NOT NULL, unit TEXT, "
            "source_fact_id TEXT REFERENCES equipment_document_facts(fact_id) ON DELETE SET NULL, "
            "source_note TEXT, set_by TEXT NOT NULL, set_at TEXT NOT NULL, "
            "conflict_id TEXT REFERENCES equipment_conflict_records(conflict_id) ON DELETE SET NULL, "
            "UNIQUE (project_id, equipment_tag, attribute))"
        ))
        conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_equipment_canonical_project_tag "
            "ON equipment_canonical_values (project_id, equipment_tag)"
        ))


def _ensure_timeline_tasks_source_action_id(engine: Engine) -> None:
    """Add source_action_id FK column to timeline_tasks for existing SQLite DBs."""
    if engine.dialect.name != "sqlite":
        return
    columns = {col["name"] for col in inspect(engine).get_columns("timeline_tasks")}
    if "source_action_id" in columns:
        return
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE timeline_tasks ADD COLUMN source_action_id TEXT "
                "REFERENCES action_items(action_id) ON DELETE SET NULL"
            )
        )


def _ensure_performance_indexes(engine: Engine) -> None:
    """Add covering indexes for the highest-frequency read queries."""
    indexes = [
        # Audit log — every page filter + home recent-activity query
        "CREATE INDEX IF NOT EXISTS ix_audit_events_project_occurred "
        "ON audit_events (project_id, occurred_at DESC)",
        # Audit log — ai_assist KPI count
        "CREATE INDEX IF NOT EXISTS ix_audit_events_project_type "
        "ON audit_events (project_id, event_type)",
        # Register + Equipment + Compare selectors
        "CREATE INDEX IF NOT EXISTS ix_documents_project_status "
        "ON documents (project_id, status)",
        # Home KPI open-RFI count
        "CREATE INDEX IF NOT EXISTS ix_rfis_project_status "
        "ON rfis (project_id, status)",
        # Home KPI open-defect count + review queue
        "CREATE INDEX IF NOT EXISTS ix_defects_project_status "
        "ON defects (project_id, status)",
        # Home KPI open-action count + review queue
        "CREATE INDEX IF NOT EXISTS ix_action_items_project_status "
        "ON action_items (project_id, status)",
        # Equipment conflict review queue
        "CREATE INDEX IF NOT EXISTS ix_equipment_conflicts_project_status "
        "ON equipment_conflict_records (project_id, status)",
    ]
    with engine.begin() as conn:
        for stmt in indexes:
            conn.execute(text(stmt))


def _ensure_compare_runs_tags_mentioned(engine: Engine) -> None:
    """Add tags_mentioned column to compare_runs if missing."""
    if engine.dialect.name != "sqlite":
        return
    columns = {col["name"] for col in inspect(engine).get_columns("compare_runs")}
    if "tags_mentioned" in columns:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE compare_runs ADD COLUMN tags_mentioned TEXT"))


def _ensure_saved_views(engine: Engine) -> None:
    """Create saved_views table for existing DBs that predate Wave 2."""
    existing = set(inspect(engine).get_table_names())
    if "saved_views" in existing:
        return
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS saved_views ("
                "view_id TEXT PRIMARY KEY, "
                "project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE, "
                "page_key TEXT NOT NULL, "
                "label TEXT NOT NULL, "
                "filters TEXT NOT NULL, "
                "created_by TEXT NOT NULL, "
                "created_at TEXT NOT NULL)"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_saved_views_project_page "
                "ON saved_views(project_id, page_key)"
            )
        )


def _ensure_project_last_seen(engine: Engine) -> None:
    """Create project_last_seen table for existing DBs that predate Wave 2."""
    existing = set(inspect(engine).get_table_names())
    if "project_last_seen" in existing:
        return
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS project_last_seen ("
                "project_id TEXT NOT NULL, "
                "actor TEXT NOT NULL, "
                "seen_at TEXT NOT NULL, "
                "PRIMARY KEY (project_id, actor))"
            )
        )
