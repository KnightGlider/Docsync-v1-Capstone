"""SQLAlchemy Core Table definitions. Mirrors Architecture §6 DDL exactly.

CHECK constraints carry the controlled vocabularies in src/domain/enums.py.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import (
    CheckConstraint,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
)

metadata = MetaData()


projects = Table(
    "projects",
    metadata,
    Column("project_id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("base_path", Text, nullable=False),
    Column("client", Text),
    Column("head_contractor", Text),
    Column("package_code", Text),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    UniqueConstraint("name", name="uq_projects_name"),
)


document_series = Table(
    "document_series",
    metadata,
    Column("series_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "parent_series_id",
        Text,
        ForeignKey("document_series.series_id", ondelete="CASCADE"),
    ),
    Column("name", Text, nullable=False),
    Column("code", Text, nullable=False),
    Column("is_preset", Integer, nullable=False, server_default="0"),
    Column("trashed_at", Text),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    Index("ix_document_series_project", "project_id"),
    Index("ix_document_series_parent", "parent_series_id"),
)


documents = Table(
    "documents",
    metadata,
    Column("document_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("series_id", Text, ForeignKey("document_series.series_id")),
    Column("placeholder_id", Text),
    Column("family_id", Text),
    Column("title", Text),
    Column("filename", Text, nullable=False),
    Column("stored_path", Text, nullable=False),
    Column("level", Text),
    Column("discipline", Text),
    Column("status", Text, nullable=False),
    Column("current_rev", Text),
    Column("ai_priority", Text),
    Column("manual_override", Integer, nullable=False, server_default="0"),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    CheckConstraint(
        "status IN ('Draft','For Review','Issued','For Construction','Superseded','Void')",
        name="ck_documents_status",
    ),
    CheckConstraint(
        "ai_priority IS NULL OR ai_priority IN ('Low','Medium','High','Critical')",
        name="ck_documents_ai_priority",
    ),
    Index("ix_documents_project", "project_id"),
    Index("ix_documents_family", "family_id"),
    Index("ix_documents_project_discipline", "project_id", "discipline"),
    Index("ix_documents_project_status", "project_id", "status"),
)


document_placeholders = Table(
    "document_placeholders",
    metadata,
    Column("placeholder_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "series_id",
        Text,
        ForeignKey("document_series.series_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("title", Text, nullable=False),
    Column("family_id", Text),
    Column("current_document_id", Text, ForeignKey("documents.document_id")),
    Column("trashed_at", Text),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    Index("ix_document_placeholders_project", "project_id"),
    Index("ix_document_placeholders_series", "series_id"),
    Index("ix_document_placeholders_current", "current_document_id"),
)


document_versions = Table(
    "document_versions",
    metadata,
    Column("version_id", Text, primary_key=True),
    Column(
        "document_id",
        Text,
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("revision", Text),
    Column("issue_date", Text),
    Column("upload_date", Text, nullable=False),
    Column("checksum", Text, nullable=False),
    Column("notes", Text),
    Index("ix_versions_document", "document_id"),
)


equipment_document_facts = Table(
    "equipment_document_facts",
    metadata,
    Column("fact_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "document_id",
        Text,
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("equipment_tag", Text, nullable=False),
    Column("equipment_type", Text),
    Column("attribute", Text, nullable=False),
    Column("value", Text, nullable=False),
    Column("unit", Text),
    Column("evidence", Text),
    Column("source", Text, nullable=False),
    Column("confidence", Float, nullable=False),
    Column("created_at", Text, nullable=False),
    Index("ix_equipment_document_facts_project_tag", "project_id", "equipment_tag"),
    Index("ix_equipment_document_facts_document", "document_id"),
    Index("ix_equipment_document_facts_tag_document", "equipment_tag", "document_id"),
)


compare_runs = Table(
    "compare_runs",
    metadata,
    Column("compare_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "left_version_id",
        Text,
        ForeignKey("document_versions.version_id"),
        nullable=False,
    ),
    Column(
        "right_version_id",
        Text,
        ForeignKey("document_versions.version_id"),
        nullable=False,
    ),
    Column("summary_path", Text),
    Column("text_diff_status", Text, nullable=False),
    Column("exported_flag", Integer, nullable=False, server_default="0"),
    Column("tags_mentioned", Text),
    Column("created_at", Text, nullable=False),
    CheckConstraint(
        "text_diff_status IN ('completed','skipped','failed')",
        name="ck_compare_runs_diff_status",
    ),
)


tag_runs = Table(
    "tag_runs",
    metadata,
    Column("tag_run_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("source_a_path", Text),
    Column("source_b_path", Text),
    Column("source_c_path", Text),
    Column("suggestion_count", Integer, server_default="0"),
    Column("missing_count", Integer, server_default="0"),
    Column("duplicate_count", Integer, server_default="0"),
    Column("mapping_path", Text),
    Column("approved_flag", Integer, nullable=False, server_default="0"),
    Column("approved_at", Text),
    Column("approved_by", Text),
    Column("created_at", Text, nullable=False),
)


tag_mappings = Table(
    "tag_mappings",
    metadata,
    Column("mapping_id", Text, primary_key=True),
    Column(
        "tag_run_id",
        Text,
        ForeignKey("tag_runs.tag_run_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("from_tag", Text, nullable=False),
    Column("to_tag", Text, nullable=False),
    Column("rule_applied", Text, nullable=False),
    Column("confidence", Float, nullable=False),
    Column("approved_flag", Integer, nullable=False, server_default="0"),
)


commissioning_packs = Table(
    "commissioning_packs",
    metadata,
    Column("pack_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("area_or_system", Text, nullable=False),
    Column("checklist_path", Text, nullable=False),
    Column("output_path", Text),
    Column("missing_items_json", Text),
    Column("generated_at", Text),
)


commissioning_refrigerant_records = Table(
    "commissioning_refrigerant_records",
    metadata,
    Column("record_id", Text, primary_key=True),
    Column(
        "pack_id",
        Text,
        ForeignKey("commissioning_packs.pack_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("refrigerant_type", Text, nullable=False),
    Column("charge_kg", Float, nullable=False),
    Column("arc_licence_no", Text, nullable=False),
    Column("technician_name", Text, nullable=False),
    Column("record_date", Text, nullable=False),
)


procurement_items = Table(
    "procurement_items",
    metadata,
    Column("item_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("item_name", Text, nullable=False),
    Column("lead_days", Integer, nullable=False),
    Column("need_date", Text, nullable=False),
    Column("deposit_pct", Float, nullable=False),
    Column("delivery_pct", Float, nullable=False),
    Column("buffer_days", Integer, nullable=False, server_default="0"),
    Column("total_cost", Float, nullable=False),
    Column("order_by_date", Text),
    Column("risk_flag", Integer, nullable=False, server_default="0"),
    Column("risk_reason", Text),
)


cashflow_events = Table(
    "cashflow_events",
    metadata,
    Column("event_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("event_date", Text, nullable=False),
    Column("amount", Float, nullable=False),
    Column("type", Text, nullable=False),
    Column("note", Text),
    CheckConstraint("type IN ('inflow','outflow')", name="ck_cashflow_events_type"),
)


equipment_schedule = Table(
    "equipment_schedule",
    metadata,
    Column("equipment_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("tag", Text, nullable=False),
    Column("equipment_type", Text),
    Column("manufacturer", Text),
    Column("model", Text),
    Column("serial_no", Text),
    Column("location", Text),
    Column("duty_description", Text),
    Column("capacity_kw", Float),
    Column("refrigerant_type", Text),
    Column("refrigerant_charge_kg", Float),
    Index("ix_equip_project_tag", "project_id", "tag"),
)


rfis = Table(
    "rfis",
    metadata,
    Column("rfi_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("number", Text),
    Column("title", Text, nullable=False),
    Column("raised_date", Text, nullable=False),
    Column("raised_by", Text),
    Column("query_text", Text),
    Column("related_drawing_id", Text, ForeignKey("documents.document_id")),
    Column("related_equipment_tag", Text),
    Column("status", Text, nullable=False),
    Column("response_due_date", Text),
    Column("closed_date", Text),
    Column("closed_by", Text),
    CheckConstraint(
        "status IN ('Open','In Progress','Answered','Closed')",
        name="ck_rfis_status",
    ),
)


defects = Table(
    "defects",
    metadata,
    Column("defect_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("location", Text),
    Column("equipment_tag", Text),
    Column("description", Text, nullable=False),
    Column("severity", Text, nullable=False),
    Column("raised_date", Text, nullable=False),
    Column("target_close_date", Text),
    Column("status", Text, nullable=False),
    Column("photo_path", Text),
    Column("closed_date", Text),
    Column("resolution_notes", Text),
    CheckConstraint(
        "severity IN ('Low','Medium','High','Critical')",
        name="ck_defects_severity",
    ),
    CheckConstraint(
        "status IN ('Open','In Progress','Closed')",
        name="ck_defects_status",
    ),
)


audit_events = Table(
    "audit_events",
    metadata,
    Column("audit_id", Text, primary_key=True),
    Column("project_id", Text, ForeignKey("projects.project_id")),
    Column("event_type", Text, nullable=False),
    Column("actor", Text, nullable=False),
    Column("occurred_at", Text, nullable=False),
    Column("payload_json", Text),
    Column("correlation_id", Text),
    Index("ix_audit_project_time", "project_id", "occurred_at"),
    Index("ix_audit_events_project_type", "project_id", "event_type"),
)


# Project Timelines — multi-team Gantt scheduling with checklists and bottleneck tracking.
timelines = Table(
    "timelines",
    metadata,
    Column("timeline_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("name", Text, nullable=False),
    Column("description", Text),
    Column("colour", Text, nullable=False, server_default="'#4A90D9'"),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    UniqueConstraint("project_id", "name", name="uq_timelines_project_name"),
    Index("ix_timelines_project", "project_id"),
)


timeline_tasks = Table(
    "timeline_tasks",
    metadata,
    Column("task_id", Text, primary_key=True),
    Column(
        "timeline_id",
        Text,
        ForeignKey("timelines.timeline_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("title", Text, nullable=False),
    Column("description", Text),
    Column("trade", Text),
    Column("task_type", Text, nullable=False, server_default="'task'"),
    Column("start_date", Text, nullable=False),
    Column("end_date", Text, nullable=False),
    Column("status", Text, nullable=False, server_default="'Not Started'"),
    Column("priority", Text, nullable=False, server_default="'Medium'"),
    Column("location", Text),
    Column("blocking_note", Text),
    Column("expected_unblock_date", Text),
    Column("sort_order", Integer, nullable=False, server_default="0"),
    Column(
        "source_action_id",
        Text,
        ForeignKey("action_items.action_id", ondelete="SET NULL"),
        nullable=True,
    ),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    CheckConstraint(
        "task_type IN ('task','milestone','delivery','bottleneck')",
        name="ck_timeline_tasks_type",
    ),
    CheckConstraint(
        "status IN ('Not Started','In Progress','Done','Blocked')",
        name="ck_timeline_tasks_status",
    ),
    CheckConstraint(
        "priority IN ('Low','Medium','High','Critical')",
        name="ck_timeline_tasks_priority",
    ),
    Index("ix_timeline_tasks_project", "project_id"),
    Index("ix_timeline_tasks_timeline", "timeline_id"),
    Index("ix_timeline_tasks_source_action", "source_action_id"),
)


task_checklist_items = Table(
    "task_checklist_items",
    metadata,
    Column("item_id", Text, primary_key=True),
    Column(
        "task_id",
        Text,
        ForeignKey("timeline_tasks.task_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("label", Text, nullable=False),
    Column("checked", Integer, nullable=False, server_default="0"),
    Column("sort_order", Integer, nullable=False, server_default="0"),
    Column("checked_at", Text),
    Column("created_at", Text, nullable=False),
    Index("ix_task_checklist_task", "task_id"),
)


# Action register — bridges document control to scheduling. AI-drafted tasks
# from compare results land here as drafts; the user must review and save
# them through the existing UI form (draft-only contract per Gemma feature
# brief §3 Action Register / Construction Task Generator).
# Commissioning / ITP template library + fill sessions.
# Templates (builtin or user-created) define checkpoint items.
# Sessions record filled results per-item plus uploaded supporting docs.
comm_templates = Table(
    "comm_templates",
    metadata,
    Column("template_id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("equipment_type", Text),
    Column("description", Text),
    Column("is_builtin", Integer, nullable=False, server_default="0"),
    Column("project_id", Text),  # NULL = global builtin
    Column("created_at", Text, nullable=False),
    Index("ix_comm_templates_project", "project_id"),
)

comm_template_items = Table(
    "comm_template_items",
    metadata,
    Column("item_id", Text, primary_key=True),
    Column(
        "template_id",
        Text,
        ForeignKey("comm_templates.template_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("sort_order", Integer, nullable=False, server_default="0"),
    Column("label", Text, nullable=False),
    # category: general | pre_commissioning | electrical | mechanical |
    #           controls | performance | safety | certificates
    Column("category", Text, nullable=False, server_default="'general'"),
    Column("required", Integer, nullable=False, server_default="1"),
    # checkpoint_type: pass_fail | measure | comment_only
    Column("checkpoint_type", Text, nullable=False, server_default="'pass_fail'"),
    Column("expected_value", Text),  # e.g. "< 0.5 A", "3 000 RPM"
    Column("notes", Text),
    Index("ix_comm_template_items_template", "template_id"),
    CheckConstraint(
        "checkpoint_type IN ('pass_fail','measure','comment_only')",
        name="ck_comm_template_items_type",
    ),
)

comm_sessions = Table(
    "comm_sessions",
    metadata,
    Column("session_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "template_id",
        Text,
        ForeignKey("comm_templates.template_id"),
        nullable=False,
    ),
    Column("area_or_system", Text, nullable=False),
    Column("technician", Text),
    Column("status", Text, nullable=False, server_default="'draft'"),
    Column("created_at", Text, nullable=False),
    Column("completed_at", Text),
    Index("ix_comm_sessions_project", "project_id"),
    CheckConstraint(
        "status IN ('draft','complete')",
        name="ck_comm_sessions_status",
    ),
)

comm_session_results = Table(
    "comm_session_results",
    metadata,
    Column("result_id", Text, primary_key=True),
    Column(
        "session_id",
        Text,
        ForeignKey("comm_sessions.session_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("item_id", Text, ForeignKey("comm_template_items.item_id"), nullable=False),
    Column("result_type", Text),  # Pass | Fail | N/A | Comment
    Column("measured_value", Text),
    Column("comment", Text),
    Column("recorded_at", Text, nullable=False),
    Index("ix_comm_results_session", "session_id"),
    CheckConstraint(
        "result_type IS NULL OR result_type IN ('Pass','Fail','N/A','Comment')",
        name="ck_comm_results_type",
    ),
)

comm_session_uploads = Table(
    "comm_session_uploads",
    metadata,
    Column("upload_id", Text, primary_key=True),
    Column(
        "session_id",
        Text,
        ForeignKey("comm_sessions.session_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("filename", Text, nullable=False),
    Column("stored_path", Text, nullable=False),
    Column("label", Text),
    Column("category", Text, nullable=False, server_default="'certificates'"),
    Column(
        "item_id",
        Text,
        ForeignKey("comm_template_items.item_id", ondelete="SET NULL"),
        nullable=True,
    ),
    Column("created_at", Text, nullable=False),
    Index("ix_comm_uploads_session", "session_id"),
)


equipment_conflict_records = Table(
    "equipment_conflict_records",
    metadata,
    Column("conflict_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("equipment_tag", Text, nullable=False),
    Column("attribute", Text, nullable=False),
    Column("detected_at", Text, nullable=False),
    Column(
        "status",
        Text,
        nullable=False,
        server_default="'open'",
    ),
    Column("resolved_at", Text),
    Column("resolved_by", Text),
    Column("resolution_note", Text),
    CheckConstraint(
        "status IN ('open','resolved','dismissed')",
        name="ck_equipment_conflict_records_status",
    ),
    Index("ix_equipment_conflict_project_tag", "project_id", "equipment_tag"),
    Index("ix_equipment_conflict_project_attr", "project_id", "attribute"),
)


equipment_canonical_values = Table(
    "equipment_canonical_values",
    metadata,
    Column("canonical_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("equipment_tag", Text, nullable=False),
    Column("attribute", Text, nullable=False),
    Column("value", Text, nullable=False),
    Column("unit", Text),
    Column(
        "source_fact_id",
        Text,
        ForeignKey("equipment_document_facts.fact_id", ondelete="SET NULL"),
    ),
    Column("source_note", Text),
    Column("set_by", Text, nullable=False),
    Column("set_at", Text, nullable=False),
    Column(
        "conflict_id",
        Text,
        ForeignKey("equipment_conflict_records.conflict_id", ondelete="SET NULL"),
    ),
    UniqueConstraint(
        "project_id",
        "equipment_tag",
        "attribute",
        name="uq_equipment_canonical_project_tag_attr",
    ),
    Index("ix_equipment_canonical_project_tag", "project_id", "equipment_tag"),
)


review_queue_dismissals = Table(
    "review_queue_dismissals",
    metadata,
    Column("dismissal_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("entity_id", Text, nullable=False),
    Column("action", Text, nullable=False),        # "dismiss" | "snooze"
    Column("reason", Text),
    Column("snooze_until", Text),                  # ISO date string
    Column("created_at", Text, nullable=False),
    UniqueConstraint("project_id", "entity_id", name="uq_rq_dismissals_project_entity"),
    Index("ix_rq_dismissals_project", "project_id"),
)


equipment_attachments = Table(
    "equipment_attachments",
    metadata,
    Column("attachment_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("instrument_name", Text, nullable=False),
    Column(
        "category",
        Text,
        nullable=False,
        server_default="'calibration_cert'",
    ),
    Column("cert_number", Text),
    Column("valid_from", Text),
    Column("expiry_date", Text),
    Column("filename", Text, nullable=False),
    Column("stored_path", Text, nullable=False),
    Column("notes", Text),
    Column("created_at", Text, nullable=False),
    Column("created_by", Text),
    Index("ix_equipment_attachments_project", "project_id"),
)


action_items = Table(
    "action_items",
    metadata,
    Column("action_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "source_compare_id",
        Text,
        ForeignKey("compare_runs.compare_id"),
    ),
    Column(
        "source_document_id",
        Text,
        ForeignKey("documents.document_id"),
    ),
    Column("title", Text, nullable=False),
    Column("description", Text),
    Column("trade", Text),
    Column("priority", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("assignee", Text),
    Column("due_date", Text),
    Column("notes", Text),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    CheckConstraint(
        "priority IN ('Low','Medium','High','Critical')",
        name="ck_action_items_priority",
    ),
    CheckConstraint(
        "status IN ('Open','In Progress','Done','Cancelled')",
        name="ck_action_items_status",
    ),
    Index("ix_action_items_project_status", "project_id", "status"),
    Index("ix_action_items_source_compare", "source_compare_id"),
)


equipment_notes = Table(
    "equipment_notes",
    metadata,
    Column("note_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("equipment_tag", Text, nullable=False),
    Column("note_text", Text, nullable=False),
    Column("actor", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Index("ix_equipment_notes_project_tag", "project_id", "equipment_tag"),
)

# --- saved_views -----------------------------------------------------------

saved_views = Table(
    "saved_views",
    metadata,
    Column("view_id", Text, primary_key=True),
    Column(
        "project_id",
        Text,
        ForeignKey("projects.project_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("page_key", Text, nullable=False),
    Column("label", Text, nullable=False),
    Column("filters", Text, nullable=False),  # JSON blob
    Column("created_by", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Index("ix_saved_views_project_page", "project_id", "page_key"),
)

# --- project_last_seen -----------------------------------------------------

project_last_seen = Table(
    "project_last_seen",
    metadata,
    Column("project_id", Text, nullable=False),
    Column("actor", Text, nullable=False),
    Column("seen_at", Text, nullable=False),
    sa.PrimaryKeyConstraint("project_id", "actor"),
)
