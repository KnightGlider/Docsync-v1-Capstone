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


class EventType(StrEnum):
    """Audit event vocabulary. Extend as modules ship."""

    PROJECT_CREATE = "project_create"
    DOCUMENT_UPLOAD = "document_upload"
    DOCUMENT_PATCH = "document_patch"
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
    AI_ASSIST = "ai_assist"
    ROLLBACK = "rollback"
