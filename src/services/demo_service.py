"""Demo seeding for the capstone walkthrough.

The seed is intentionally opt-in: Streamlit exposes it behind a button so fresh
databases stay empty until the user asks for demo content. Each step is
idempotent by checking the smallest durable record for that slice before
writing more data.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

from pypdf import PdfWriter

from src import config
from src.domain.enums import DefectSeverity, DefectStatus, EventType, RfiStatus
from src.domain.errors import NotFoundError, ValidationError
from src.domain.models import (
    ActionCreate,
    CashflowEvent,
    CommissioningPackRequest,
    CommissioningPackResult,
    DefectCreate,
    DefectPatch,
    DocumentRead,
    PackAttachment,
    ProcurementItem,
    ProcurementPlanRequest,
    ProcurementPlanResult,
    ProjectCreate,
    ProjectRead,
    RfiCreate,
    RfiPatch,
    TagApproveRequest,
    TagImportResult,
    TagReconcileRequest,
    TagSourcePaths,
)
from src.infrastructure.equipment_io import read_equipment_csv
from src.infrastructure.logging_utils import get_logger
from src.infrastructure.tag_io import read_tag_csv
from src.persistence.db import get_conn
from src.persistence.repositories import (
    commissioning_packs_for_project,
    projects_get_by_name,
    tag_runs_for_project,
)
from src.services import (
    action_service,
    audit_service,
    commissioning_service,
    defect_service,
    equipment_service,
    procurement_service,
    project_service,
    register_service,
    rfi_service,
    tag_service,
)

log = get_logger(__name__)

DEMO_PROJECT_NAME = "Demo HVAC Project"
_DEMO_DATA_DIR = Path("data") / "demo"
_DEFAULT_CHECKLIST = (
    Path("data")
    / "templates"
    / "commissioning"
    / "commissioning_template_default.csv"
)
_HIGH_CONFIDENCE = 0.95
_DEMO_DOC_FILES: tuple[str, ...] = (
    "L3-HVAC-Plan-RevA.pdf",
    "L3-HVAC-Plan-RevB.pdf",
    "L2-HVAC-Plan-RevA.pdf",
)


@dataclass(frozen=True)
class EquipmentImportResult:
    imported_count: int
    updated_count: int
    info: dict[str, Any]


def _stub_pdf_bytes() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _ensure_demo_base_path() -> Path:
    base = Path(config.settings.data_dir) / "projects" / "_demo_base"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _tag_source_paths() -> TagSourcePaths:
    tag_dir = _DEMO_DATA_DIR / "tags"
    return TagSourcePaths(
        source_a_path=str(tag_dir / "drawing.csv"),
        source_b_path=str(tag_dir / "schedule.csv"),
        source_c_path=str(tag_dir / "schematic.csv"),
    )


def _tag_source_counts(paths: TagSourcePaths) -> tuple[int, int, int]:
    source_a, _ = read_tag_csv(paths.source_a_path)
    source_b, _ = read_tag_csv(paths.source_b_path)
    source_c, _ = read_tag_csv(paths.source_c_path)
    return len(source_a), len(source_b), len(source_c)


def _latest_audit_event(project_id: str, event_type: str):
    events = audit_service.list_events(
        project_id=project_id, limit=1, event_types=[event_type]
    )
    return events[0] if events else None


def _existing_demo_project() -> ProjectRead | None:
    with get_conn() as conn:
        row = projects_get_by_name(conn, DEMO_PROJECT_NAME)
    if row is None:
        return None
    return project_service.get_project(row["project_id"])


def _pack_result_from_row(row: dict[str, Any]) -> CommissioningPackResult:
    missing_items = json.loads(row.get("missing_items_json") or "[]")
    output_path = row.get("output_path") or ""
    manifest = (
        (Path(output_path) / "pack_manifest.json").as_posix()
        if output_path
        else ""
    )
    event = _latest_audit_event(row["project_id"], EventType.PACK_GENERATE.value)
    return CommissioningPackResult(
        pack_id=row["pack_id"],
        output_path=output_path,
        merged_pdf=None,
        manifest=manifest,
        missing_items=missing_items,
        refrigerant_record_id=None,
        audit_id=event.audit_id if event else "",
    )


def _procurement_request() -> ProcurementPlanRequest:
    return ProcurementPlanRequest(
        items=[
            ProcurementItem(
                item_name="Ductwork package",
                lead_days=28,
                buffer_days=7,
                need_date=date(2026, 5, 12),
                deposit_pct=40.0,
                delivery_pct=60.0,
                total_cost=60_000.0,
            )
        ],
        cashflow_events=[
            CashflowEvent(
                event_date=date(2026, 4, 10),
                amount=45_000.0,
                type="inflow",
                note="Progress claim 4",
            )
        ],
    )


def _procurement_result_from_event(payload: dict[str, Any]) -> ProcurementPlanResult:
    if {"items", "cashflow_series", "negative_windows"} <= payload.keys():
        return ProcurementPlanResult.model_validate(payload)
    return ProcurementPlanResult(
        plan_id=payload.get("plan_id", ""),
        items=[],
        cashflow_series=[],
        negative_windows=[],
    )


def seed_project(actor: str = "local_user") -> ProjectRead:
    """Create the demo project, or return the existing one."""
    existing = _existing_demo_project()
    if existing is not None:
        log.info("demo_seed_project_existing", extra={"project_id": existing.project_id})
        return existing

    base = _ensure_demo_base_path()
    project = project_service.create_project(
        ProjectCreate(
            name=DEMO_PROJECT_NAME,
            base_path=str(base),
            client="Demo Client Pty Ltd",
            head_contractor="Demo Head Contractor",
            package_code="HVAC-MECH",
        ),
        actor=actor,
    )
    log.info("demo_seed_project_created", extra={"project_id": project.project_id})
    return project


def seed_register(project_id: str, actor: str = "local_user") -> list[DocumentRead]:
    """Upload three stub PDFs into the register, skipping known filenames."""
    existing = {d.filename for d in register_service.list_documents(project_id)}
    pdf_bytes = _stub_pdf_bytes()
    to_upload = [
        (filename, pdf_bytes)
        for filename in _DEMO_DOC_FILES
        if filename not in existing
    ]
    if to_upload:
        register_service.upload_documents(project_id, to_upload, actor=actor)
        log.info(
            "demo_seed_register_uploaded",
            extra={"project_id": project_id, "count": len(to_upload)},
        )
    else:
        log.info("demo_seed_register_skipped", extra={"project_id": project_id})
    return register_service.list_documents(project_id)


def seed_tag_import(project_id: str, actor: str = "local_user") -> TagImportResult:
    """Record bundled tag sources once; later steps do the real reconcile."""
    paths = _tag_source_paths()
    counts = _tag_source_counts(paths)
    with get_conn() as conn:
        rows = tag_runs_for_project(conn, project_id)
    for row in rows:
        same_paths = (
            row.get("source_a_path") == paths.source_a_path
            and row.get("source_b_path") == paths.source_b_path
            and row.get("source_c_path") == paths.source_c_path
        )
        if same_paths and int(row.get("suggestion_count") or 0) == 0:
            return TagImportResult(
                run_id=row["tag_run_id"],
                source_a_count=counts[0],
                source_b_count=counts[1],
                source_c_count=counts[2],
            )

    return tag_service.import_tag_sources(project_id, paths, actor=actor)


def seed_equipment(
    project_id: str, actor: str = "local_user"
) -> EquipmentImportResult:
    """Import the bundled equipment CSV via the schedule service."""
    csv_path = _DEMO_DATA_DIR / "equipment_schedule.csv"
    if not csv_path.exists():
        raise NotFoundError(
            f"Demo equipment CSV missing: {csv_path}", {"path": str(csv_path)}
        )
    items, info = read_equipment_csv(csv_path)
    existing_tags = {item.tag for item in equipment_service.list_equipment(project_id)}
    equipment_service.import_schedule(project_id, items, actor=actor)
    imported = sum(1 for item in items if item.tag.strip() not in existing_tags)
    updated = len(items) - imported
    return EquipmentImportResult(
        imported_count=imported, updated_count=updated, info=info
    )


def seed_tag_reconcile_and_approve(
    project_id: str, actor: str = "local_user"
) -> tuple[str, str]:
    """Reconcile demo tag CSVs and approve only high-confidence suggestions."""
    existing = _latest_audit_event(project_id, EventType.TAG_APPROVE.value)
    if existing is not None:
        return existing.payload.get("run_id", ""), existing.audit_id

    paths = _tag_source_paths()
    result = tag_service.reconcile(
        project_id,
        TagReconcileRequest(
            source_a_path=paths.source_a_path,
            source_b_path=paths.source_b_path,
            source_c_path=paths.source_c_path,
        ),
        actor=actor,
    )
    approved_ids = [
        suggestion.mapping_id
        for suggestion in result.suggestions
        if suggestion.confidence >= _HIGH_CONFIDENCE
    ]
    if not approved_ids:
        raise ValidationError(
            "Demo tag reconciliation produced no high-confidence suggestions.",
            {"run_id": result.run_id, "threshold": _HIGH_CONFIDENCE},
        )

    approved = tag_service.approve(
        project_id,
        result.run_id,
        TagApproveRequest(approved_mapping_ids=approved_ids, actor=actor),
        actor=actor,
    )
    return approved.run_id, approved.audit_id


def seed_commissioning(
    project_id: str, actor: str = "local_user"
) -> CommissioningPackResult:
    """Generate the AT-6-style commissioning pack with missing items."""
    with get_conn() as conn:
        existing = commissioning_packs_for_project(conn, project_id)
    if existing:
        return _pack_result_from_row(existing[0])

    upload_dir = _ensure_demo_base_path() / "_pack_uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    tab_report = upload_dir / "AHU-L03-01-TAB-report.pdf"
    if not tab_report.exists():
        tab_report.write_bytes(_stub_pdf_bytes())

    return commissioning_service.build_pack(
        project_id,
        CommissioningPackRequest(
            area_or_system="AHU-L03-01",
            checklist_template=str(_DEFAULT_CHECKLIST),
            attachments=[
                PackAttachment(
                    source="browse",
                    path=tab_report.as_posix(),
                    checklist_item="TAB report",
                )
            ],
            merge_pdfs=True,
        ),
        actor=actor,
    )


def seed_procurement(
    project_id: str, actor: str = "local_user"
) -> ProcurementPlanResult:
    """Run the canonical AT-7 procurement scenario once per project."""
    existing = _latest_audit_event(project_id, EventType.PROCUREMENT_PLAN.value)
    if existing is not None and {
        "items",
        "cashflow_series",
        "negative_windows",
    } <= existing.payload.keys():
        return _procurement_result_from_event(existing.payload)
    return procurement_service.plan(project_id, _procurement_request(), actor=actor)


def seed_rfis_and_defects(
    project_id: str, actor: str = "local_user"
) -> dict[str, int]:
    """Create two RFIs and two defects, each guarded by natural demo labels."""
    rfis = rfi_service.list(project_id)
    rfi_titles = {row["title"] for row in rfis}
    if "Confirm AHU-L03-01 supply duty" not in rfi_titles:
        rfi_service.create(
            project_id,
            RfiCreate(
                title="Confirm AHU-L03-01 supply duty",
                raised_date=date(2026, 4, 15),
                raised_by=actor,
                query_text=(
                    "Drawing shows 200 kW; schedule shows 220 kW. "
                    "Please confirm."
                ),
                related_equipment_tag="AHU-L03-01",
                response_due_date=date(2026, 4, 22),
            ),
            actor=actor,
        )
    if "Refrigerant pipe routing through L2" not in rfi_titles:
        rfi_id = rfi_service.create(
            project_id,
            RfiCreate(
                title="Refrigerant pipe routing through L2",
                raised_date=date(2026, 3, 30),
                raised_by=actor,
            ),
            actor=actor,
        )
        rfi_service.patch(
            project_id,
            rfi_id,
            RfiPatch(
                status=RfiStatus.CLOSED.value,
                closed_date=date(2026, 4, 12),
                closed_by="local_user",
            ),
            actor=actor,
        )

    defects = defect_service.list(project_id)
    defect_descriptions = {row["description"] for row in defects}
    if "Coil leaking refrigerant" not in defect_descriptions:
        defect_service.create(
            project_id,
            DefectCreate(
                location="L2 ceiling - meeting room 12",
                equipment_tag="FCU-L02-12",
                description="Coil leaking refrigerant",
                severity=DefectSeverity.CRITICAL.value,
                raised_date=date(2026, 4, 20),
            ),
            actor=actor,
        )
    if "Bracket loose on exhaust riser" not in defect_descriptions:
        defect_id = defect_service.create(
            project_id,
            DefectCreate(
                location="Roof east",
                equipment_tag="EF-ROOF-01",
                description="Bracket loose on exhaust riser",
                severity=DefectSeverity.MEDIUM.value,
                raised_date=date(2026, 4, 10),
            ),
            actor=actor,
        )
        defect_service.patch(
            project_id,
            defect_id,
            DefectPatch(
                status=DefectStatus.CLOSED.value,
                closed_date=date(2026, 4, 18),
                resolution_notes="Re-torqued and verified.",
            ),
            actor=actor,
        )

    return {
        "rfi_count": len(rfi_service.list(project_id)),
        "defect_count": len(defect_service.list(project_id)),
    }


def seed_actions(project_id: str, actor: str = "local_user") -> int:
    """Seed three demo action items so the Action Register page has
    something to render on first load. Idempotent: skipped entirely once
    *any* action exists for the project.
    """
    existing = action_service.list(project_id)
    if existing:
        return len(existing)

    action_service.create_many(
        project_id,
        [
            ActionCreate(
                title="Confirm AHU-L03-01 supply duty against schedule",
                description=(
                    "Drawing shows 200 kW, equipment schedule shows 220 kW. "
                    "Confirm with consultant before retendering ductwork."
                ),
                trade="Mechanical",
                priority="High",
                assignee="Mechanical PM",
                due_date=date(2026, 4, 22),
            ),
            ActionCreate(
                title="Update commissioning sheet for revised AHU duty",
                description=(
                    "Once the duty is confirmed, refresh the TAB report "
                    "expectations and the commissioning checklist for L3."
                ),
                trade="Commissioning",
                priority="Medium",
                assignee="Commissioning lead",
                due_date=date(2026, 5, 1),
            ),
            ActionCreate(
                title="Re-quote ductwork following Rev C release",
                description=(
                    "Send revised drawings to the ductwork supplier and "
                    "request a quote update with revised lead time."
                ),
                trade="Procurement",
                priority="Critical",
                assignee="Commercial",
                due_date=date(2026, 4, 12),
            ),
        ],
        actor=actor,
    )
    return len(action_service.list(project_id))


def seed_demo(actor: str = "local_user") -> dict[str, Any]:
    """Run every demo seed step and return a UI-friendly summary."""
    project = seed_project(actor=actor)
    docs = seed_register(project.project_id, actor=actor)
    tag_import = seed_tag_import(project.project_id, actor=actor)
    equipment = seed_equipment(project.project_id, actor=actor)
    tag_run_id, tag_audit_id = seed_tag_reconcile_and_approve(
        project.project_id, actor=actor
    )
    pack = seed_commissioning(project.project_id, actor=actor)
    procurement = seed_procurement(project.project_id, actor=actor)
    hvac_ops = seed_rfis_and_defects(project.project_id, actor=actor)
    action_count = seed_actions(project.project_id, actor=actor)

    tag_approve_event = _latest_audit_event(
        project.project_id, EventType.TAG_APPROVE.value
    )
    approved_count = (
        int(tag_approve_event.payload.get("approved_count") or 0)
        if tag_approve_event
        else 0
    )
    return {
        "project_id": project.project_id,
        "register_count": len(docs),
        "tag_run_id": tag_import.run_id,
        "tag_reconcile_run_id": tag_run_id,
        "tag_approve_audit_id": tag_audit_id,
        "tag_approved_count": approved_count,
        "tag_source_counts": {
            "a": tag_import.source_a_count,
            "b": tag_import.source_b_count,
            "c": tag_import.source_c_count,
        },
        "equipment_imported": equipment.imported_count,
        "equipment_updated": equipment.updated_count,
        "pack_id": pack.pack_id,
        "procurement_plan_id": procurement.plan_id,
        "action_count": action_count,
        **hvac_ops,
    }
