"""Pydantic DTOs and internal dataclasses. Authoritative per API Contract §6.

Exposed here so every layer shares the same shapes. Services accept and return
these models; the UI never constructs raw dicts for cross-layer calls.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.domain.enums import DocStatus, TextDiffStatus

# --- Projects ---------------------------------------------------------------


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    base_path: str
    client: str | None = None
    head_contractor: str | None = None
    package_code: str | None = None


class ProjectRead(BaseModel):
    project_id: str
    name: str
    base_path: str
    client: str | None = None
    head_contractor: str | None = None
    package_code: str | None = None
    created_at: datetime
    updated_at: datetime


# --- Register ---------------------------------------------------------------


class DocumentPatch(BaseModel):
    title: str | None = None
    family_id: str | None = None
    revision: str | None = Field(default=None, max_length=6)
    status: DocStatus | None = None
    level: str | None = None
    discipline: str | None = None
    series_id: str | None = None
    placeholder_id: str | None = None
    ai_priority: Literal["Low", "Medium", "High", "Critical"] | None = None


class ParsedFilename(BaseModel):
    level: str | None = None
    discipline: str | None = None
    revision: str | None = None
    title: str | None = None
    family_id_suggested: str | None = None
    issue_date: date | None = None
    equipment_tag: str | None = None


class DocumentRead(BaseModel):
    document_id: str
    project_id: str
    series_id: str | None = None
    placeholder_id: str | None = None
    family_id: str | None = None
    title: str | None = None
    filename: str
    stored_path: str
    level: str | None = None
    discipline: str | None = None
    status: DocStatus
    current_rev: str | None = None
    ai_priority: Literal["Low", "Medium", "High", "Critical"] | None = None
    manual_override: bool = False
    created_at: datetime
    updated_at: datetime


class DocumentFilters(BaseModel):
    discipline: str | None = None
    status: DocStatus | None = None
    family_id: str | None = None
    series_id: str | None = None
    placeholder_id: str | None = None
    search: str | None = None
    ai_priority: str | None = None
    limit: int = 50
    cursor: str | None = None


class DocumentSeriesCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    code: str | None = Field(default=None, max_length=32)
    parent_series_id: str | None = None


class DocumentSeriesRead(BaseModel):
    series_id: str
    project_id: str
    parent_series_id: str | None = None
    name: str
    code: str
    is_preset: bool = False
    trashed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DocumentPlaceholderCreate(BaseModel):
    series_id: str
    title: str = Field(min_length=1, max_length=160)
    family_id: str | None = Field(default=None, max_length=160)


class DocumentPlaceholderRead(BaseModel):
    placeholder_id: str
    project_id: str
    series_id: str
    title: str
    family_id: str | None = None
    current_document_id: str | None = None
    trashed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class EquipmentDocumentFactRead(BaseModel):
    fact_id: str
    project_id: str
    document_id: str
    equipment_tag: str
    equipment_type: str | None = None
    attribute: str
    value: str
    unit: str | None = None
    evidence: str | None = None
    source: str
    confidence: float
    created_at: datetime
    filename: str | None = None
    document_title: str | None = None
    revision: str | None = None
    series_name: str | None = None
    placeholder_title: str | None = None
    document_status: str | None = None


class EquipmentConflictRecord(BaseModel):
    """A cross-document equipment value conflict detected for a project."""

    conflict_id: str
    project_id: str
    equipment_tag: str
    attribute: str
    detected_at: datetime
    status: str  # "open" | "resolved" | "dismissed"
    resolved_at: datetime | None = None
    resolved_by: str | None = None
    resolution_note: str | None = None


class EquipmentCanonicalValueRead(BaseModel):
    """Engineer-approved project truth for a tag+attribute pair."""

    canonical_id: str
    project_id: str
    equipment_tag: str
    attribute: str
    value: str
    unit: str | None = None
    source_fact_id: str | None = None
    source_note: str | None = None
    set_by: str
    set_at: datetime
    conflict_id: str | None = None
    # Joined from equipment_document_facts / documents when source_fact_id is set
    source_filename: str | None = None
    source_revision: str | None = None


class VersionSummary(BaseModel):
    """Lightweight row for compare pickers. Joins documents + document_versions."""

    version_id: str
    document_id: str
    family_id: str | None = None
    filename: str
    revision: str | None = None
    issue_date: date | None = None
    upload_date: datetime


# --- Compare ----------------------------------------------------------------


class CompareRequest(BaseModel):
    left_version_id: str
    right_version_id: str
    include_text_diff: bool = True


class MetadataChange(BaseModel):
    field: str
    before: str | None = None
    after: str | None = None


class CompareSummary(BaseModel):
    metadata_changes: list[MetadataChange]
    text_diff_status: TextDiffStatus
    text_diff_reason: str | None = None
    likely_changed_sections: int | None = None


class CompareResult(BaseModel):
    compare_id: str
    summary: CompareSummary
    report_path: str | None = None


class ExportResult(BaseModel):
    compare_id: str
    report_path: str
    csv_path: str


# --- Tags -------------------------------------------------------------------


class TagSourcePaths(BaseModel):
    source_a_path: str
    source_b_path: str
    source_c_path: str


class TagImportResult(BaseModel):
    run_id: str
    source_a_count: int
    source_b_count: int
    source_c_count: int


class TagReconcileRequest(BaseModel):
    source_a_path: str
    source_b_path: str
    source_c_path: str
    similarity_threshold: float = Field(default=0.88, ge=0.0, le=1.0)


class TagSuggestion(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    mapping_id: str
    from_tag: str = Field(alias="from")
    to_tag: str = Field(alias="to")
    rule_applied: str
    confidence: float = Field(ge=0.0, le=1.0)
    sources_present: dict[str, bool]


class TagReconcileResult(BaseModel):
    run_id: str
    summary: dict
    suggestions: list[TagSuggestion]


class TagApproveRequest(BaseModel):
    approved_mapping_ids: list[str]
    actor: str


class TagApproveResult(BaseModel):
    run_id: str
    approved: bool
    approved_at: datetime
    outputs: dict[str, str]
    audit_id: str


# --- Commissioning ----------------------------------------------------------


class PackAttachment(BaseModel):
    """A file attached to a commissioning pack.

    `checklist_item` binds this attachment to a checklist row so FR-7.4
    (missing-item detection) is computable. The base API spec (§6) omits this
    field; we add it locally because the spec is silent on how the service
    knows which item an attachment satisfies. Flagged in CLAUDE.md.
    """

    source: Literal["register", "browse"]
    document_id: str | None = None
    path: str | None = None
    checklist_item: str | None = None


class RefrigerantRecord(BaseModel):
    refrigerant_type: str
    charge_kg: float = Field(gt=0)
    arc_licence_no: str
    technician_name: str
    record_date: date


class CommissioningPackRequest(BaseModel):
    area_or_system: str
    checklist_template: str
    attachments: list[PackAttachment]
    merge_pdfs: bool = False
    refrigerant_record: RefrigerantRecord | None = None


class CommissioningPackResult(BaseModel):
    pack_id: str
    output_path: str
    merged_pdf: str | None = None
    manifest: str
    missing_items: list[str]
    refrigerant_record_id: str | None = None
    audit_id: str


# --- Procurement ------------------------------------------------------------


class ProcurementItem(BaseModel):
    item_name: str
    lead_days: int = Field(ge=0, le=365)
    need_date: date
    deposit_pct: float = Field(ge=0, le=100)
    delivery_pct: float = Field(ge=0, le=100)
    buffer_days: int = Field(ge=0, le=90, default=0)
    total_cost: float = Field(ge=0)


class CashflowEvent(BaseModel):
    event_date: date
    amount: float
    type: Literal["inflow", "outflow"]
    note: str | None = None


class ProcurementPlanRequest(BaseModel):
    items: list[ProcurementItem]
    cashflow_events: list[CashflowEvent] = []
    window_start: date | None = None
    window_end: date | None = None


class ProcurementItemResult(BaseModel):
    item_name: str
    order_by_date: date
    deposit_outflow: dict
    delivery_outflow: dict
    risk_flag: bool
    risk_reason: str | None = None
    mitigation_prompt: str | None = None


class NegativeWindow(BaseModel):
    start: date
    end: date
    duration_days: int
    max_shortfall: float


class ProcurementPlanResult(BaseModel):
    plan_id: str
    items: list[ProcurementItemResult]
    cashflow_series: list[dict]
    negative_windows: list[NegativeWindow]


# --- Audit & rollback -------------------------------------------------------


class RollbackRequest(BaseModel):
    workflow_type: Literal["tag_reconciliation", "commissioning_pack"]
    target_run_id: str


class RollbackResult(BaseModel):
    rolled_back: bool
    restored_snapshot: str
    audit_id: str


class AuditEventRead(BaseModel):
    audit_id: str
    project_id: str | None = None
    event_type: str
    actor: str
    occurred_at: datetime
    payload: dict
    correlation_id: str | None = None


# --- HVAC extensions (P1) ---------------------------------------------------


class EquipmentItem(BaseModel):
    tag: str
    equipment_type: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    serial_no: str | None = None
    location: str | None = None
    duty_description: str | None = None
    capacity_kw: float | None = None
    refrigerant_type: str | None = None
    refrigerant_charge_kg: float | None = None


class RfiCreate(BaseModel):
    number: str | None = None
    title: str
    raised_date: date
    raised_by: str | None = None
    query_text: str | None = None
    related_drawing_id: str | None = None
    related_equipment_tag: str | None = None
    response_due_date: date | None = None


class RfiPatch(BaseModel):
    status: Literal["Open", "In Progress", "Answered", "Closed"] | None = None
    closed_date: date | None = None
    closed_by: str | None = None


class DefectCreate(BaseModel):
    location: str | None = None
    equipment_tag: str | None = None
    description: str
    severity: Literal["Low", "Medium", "High", "Critical"]
    raised_date: date
    target_close_date: date | None = None
    photo_path: str | None = None


class DefectPatch(BaseModel):
    status: Literal["Open", "In Progress", "Closed"] | None = None
    closed_date: date | None = None
    resolution_notes: str | None = None


# --- Action register (Stage 1, Gemma feature brief §3 #2) ------------------
#
# Bridges document control to scheduling: a Compare result feeds the
# `tasks_from_change` AI workflow, which proposes draft action items the
# user can review and batch-save through the existing form. Schema is
# permissive — `assignee` is free text (no User entity in the MVP) and
# `due_date` is optional.


class ActionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    trade: str | None = None
    priority: Literal["Low", "Medium", "High", "Critical"] = "Medium"
    status: Literal["Open", "In Progress", "Done", "Cancelled"] = "Open"
    assignee: str | None = None
    due_date: date | None = None
    notes: str | None = None
    source_compare_id: str | None = None
    source_document_id: str | None = None


class ActionPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    trade: str | None = None
    priority: Literal["Low", "Medium", "High", "Critical"] | None = None
    status: Literal["Open", "In Progress", "Done", "Cancelled"] | None = None
    assignee: str | None = None
    due_date: date | None = None
    notes: str | None = None


class ActionRead(BaseModel):
    action_id: str
    project_id: str
    source_compare_id: str | None = None
    source_document_id: str | None = None
    title: str
    description: str | None = None
    trade: str | None = None
    priority: Literal["Low", "Medium", "High", "Critical"]
    status: Literal["Open", "In Progress", "Done", "Cancelled"]
    assignee: str | None = None
    due_date: date | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


# --- Project Timeline (multi-team Gantt + checklists) ----------------------


class TimelineCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    colour: str = "#4A90D9"


class TimelineTaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    trade: str | None = None
    task_type: Literal["task", "milestone", "delivery", "bottleneck"] = "task"
    start_date: date
    end_date: date
    status: Literal["Not Started", "In Progress", "Done", "Blocked"] = "Not Started"
    priority: Literal["Low", "Medium", "High", "Critical"] = "Medium"
    location: str | None = None
    blocking_note: str | None = None
    expected_unblock_date: date | None = None
    sort_order: int = 0
    source_action_id: str | None = None


class TimelineTaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    trade: str | None = None
    task_type: Literal["task", "milestone", "delivery", "bottleneck"] | None = None
    start_date: date | None = None
    end_date: date | None = None
    status: Literal["Not Started", "In Progress", "Done", "Blocked"] | None = None
    priority: Literal["Low", "Medium", "High", "Critical"] | None = None
    location: str | None = None
    blocking_note: str | None = None
    expected_unblock_date: date | None = None
    sort_order: int | None = None


class ChecklistItemCreate(BaseModel):
    label: str = Field(min_length=1, max_length=300)
    sort_order: int = 0


# --- Commissioning Sheets (CITC / ITP) --------------------------------------


class TagCoverageInfo(BaseModel):
    tag: str
    template_used: str        # e.g. "AHU"
    values_filled: int
    values_missing: int
    gap_labels: list[str]     # checkpoint labels where design value not found


class CitcSheetResult(BaseModel):
    docx_path: str
    tags_covered: list[str]
    coverage: list[TagCoverageInfo]
    total_values_filled: int
    total_values_missing: int


class ItpResult(BaseModel):
    docx_path: str
    tags_covered: list[str]


# --- Smart Upload Preview ---------------------------------------------------


class StagedUpload(BaseModel):
    """Parsed preview of a document before it is committed to the database.

    Populated by ``register_service.analyze_upload()``.
    Passed (possibly with user edits) to ``register_service.commit_staged_upload()``.
    """

    # File identity
    filename: str
    file_bytes: bytes

    # Detected from filename parser
    detected_title: str | None = None
    detected_family: str | None = None
    detected_series_name: str | None = None
    detected_placeholder_name: str | None = None
    detected_revision: str | None = None
    detected_status: str = "Draft"
    detected_discipline: str | None = None
    detected_level: str | None = None
    detected_area: str | None = None

    # Matched from DB read-only lookups
    matched_series_id: str | None = None
    matched_placeholder_id: str | None = None
    supersede_document_id: str | None = None
    supersede_filename: str | None = None

    # Extracted equipment facts
    equipment_facts: list[dict] = Field(default_factory=list)

    # Optional pre-extracted text (passed through to commit to avoid double extraction)
    extracted_text: str | None = None


# --- Wave 2 models ---------------------------------------------------------


@dataclass
class SavedView:
    view_id: str
    project_id: str
    page_key: str
    label: str
    filters: dict
    created_by: str
    created_at: str


@dataclass
class GlobalSearchResult:
    entity_type: str   # "rfi" | "defect" | "action" | "document" | "equipment_tag"
    entity_id: str
    title: str
    snippet: str
    page: str          # Sidebar page name, e.g. "RFIs"
    prefill_key: str | None
    prefill_data: dict
