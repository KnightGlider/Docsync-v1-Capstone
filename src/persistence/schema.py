"""SQLAlchemy Core Table definitions. Mirrors Architecture §6 DDL exactly.

CHECK constraints carry the controlled vocabularies in src/domain/enums.py.
"""

from __future__ import annotations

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
)


# Action register — bridges document control to scheduling. AI-drafted tasks
# from compare results land here as drafts; the user must review and save
# them through the existing UI form (draft-only contract per Gemma feature
# brief §3 Action Register / Construction Task Generator).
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
