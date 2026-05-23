"""Controlled vocabularies used across the app.

Enums are authoritative for CHECK constraints in src/persistence/schema.py.
"""

from __future__ import annotations

from enum import StrEnum


class DocStatus(StrEnum):
    DRAFT = "Draft"
    FOR_REVIEW = "For Review"
    ISSUED = "Issued"
    FOR_CONSTRUCTION = "For Construction"
    SUPERSEDED = "Superseded"
    VOID = "Void"


class TextDiffStatus(StrEnum):
    COMPLETED = "completed"
    SKIPPED = "skipped"
    FAILED = "failed"


class RfiStatus(StrEnum):
    OPEN = "Open"
    IN_PROGRESS = "In Progress"
    ANSWERED = "Answered"
    CLOSED = "Closed"


class DefectSeverity(StrEnum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"


class DefectStatus(StrEnum):
    OPEN = "Open"
    IN_PROGRESS = "In Progress"
    CLOSED = "Closed"


class ActionPriority(StrEnum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"


class ActionStatus(StrEnum):
    OPEN = "Open"
    IN_PROGRESS = "In Progress"
    DONE = "Done"
    CANCELLED = "Cancelled"


class CashflowType(StrEnum):
    INFLOW = "inflow"
    OUTFLOW = "outflow"


class TaskType(StrEnum):
    TASK = "task"
    MILESTONE = "milestone"
    DELIVERY = "delivery"
    BOTTLENECK = "bottleneck"


class TaskStatus(StrEnum):
    NOT_STARTED = "Not Started"
    IN_PROGRESS = "In Progress"
    DONE = "Done"
    BLOCKED = "Blocked"


class EventType(StrEnum):
    """Audit event vocabulary. Extend as modules ship."""

    PROJECT_CREATE = "project_create"
    DOCUMENT_UPLOAD = "document_upload"
    DOCUMENT_PATCH = "document_patch"
    DOCUMENT_SERIES_CREATE = "document_series_create"
    DOCUMENT_SERIES_TRASH = "document_series_trash"
    DOCUMENT_PLACEHOLDER_CREATE = "document_placeholder_create"
    DOCUMENT_PLACEHOLDER_UPDATE = "document_placeholder_update"
    DOCUMENT_PLACEHOLDER_TRASH = "document_placeholder_trash"
    DOCUMENT_EQUIPMENT_INDEX = "document_equipment_index"
    COMPARE_RUN = "compare_run"
    COMPARE_EXPORT = "compare_export"
    TAG_IMPORT = "tag_import"
    TAG_RECONCILE = "tag_reconcile"
    TAG_APPROVE = "tag_approve"
    PACK_GENERATE = "pack_generate"
    PACK_REFRIGERANT_RECORD = "pack_refrigerant_record"
    PROCUREMENT_PLAN = "procurement_plan"
    EQUIPMENT_IMPORT = "equipment_import"
    RFI_CREATE = "rfi_create"
    RFI_PATCH = "rfi_patch"
    DEFECT_CREATE = "defect_create"
    DEFECT_PATCH = "defect_patch"
    ACTION_CREATE = "action_create"
    ACTION_PATCH = "action_patch"
    TIMELINE_CREATE = "timeline_create"
    TIMELINE_DELETE = "timeline_delete"
    TIMELINE_TASK_CREATE = "timeline_task_create"
    TIMELINE_TASK_PATCH = "timeline_task_patch"
    TIMELINE_TASK_DELETE = "timeline_task_delete"
    TIMELINE_CHECKLIST_UPDATE = "timeline_checklist_update"
    COMM_TEMPLATE_CREATE = "comm_template_create"
    COMM_SESSION_CREATE = "comm_session_create"
    COMM_SESSION_COMPLETE = "comm_session_complete"
    COMM_SESSION_UPLOAD = "comm_session_upload"
    WEEKLY_CHECKIN_SAVE = "weekly_checkin_save"
    EQUIPMENT_CONFLICT_SCAN = "equipment_conflict_scan"
    EQUIPMENT_CANONICAL_SET = "equipment_canonical_set"
    CITC_SHEETS_GENERATE = "citc_sheets_generate"
    ITP_GENERATE = "itp_generate"
    AI_ASSIST = "ai_assist"
    ROLLBACK = "rollback"
    STATUS_REPORT_EXPORT = "status_report_export"
    EQUIPMENT_NOTE_ADD = "equipment_note_add"
    EQUIPMENT_NOTE_DELETE = "equipment_note_delete"
