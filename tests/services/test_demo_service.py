"""Service-layer tests for the opt-in demo data seed."""

from __future__ import annotations

from src.domain.enums import EventType
from src.services import (
    audit_service,
    defect_service,
    demo_service,
    rfi_service,
)


def test_seed_project_creates_then_reuses(tmp_env):
    first = demo_service.seed_project()
    second = demo_service.seed_project()

    assert first.project_id == second.project_id
    assert first.name == demo_service.DEMO_PROJECT_NAME


def test_seed_register_uploads_three_demo_pdfs(tmp_env):
    project = demo_service.seed_project()
    docs = demo_service.seed_register(project.project_id)

    assert {d.filename for d in docs} == {
        "L3-HVAC-Plan-RevA.pdf",
        "L3-HVAC-Plan-RevB.pdf",
        "L2-HVAC-Plan-RevA.pdf",
    }


def test_seed_register_is_idempotent(tmp_env):
    project = demo_service.seed_project()
    demo_service.seed_register(project.project_id)
    docs = demo_service.seed_register(project.project_id)

    assert len(docs) == 3


def test_seed_tag_import_records_per_source_counts(tmp_env):
    project = demo_service.seed_project()
    res = demo_service.seed_tag_import(project.project_id)

    assert res.source_a_count == 9
    assert res.source_b_count == 10
    assert res.source_c_count == 9


def test_seed_equipment_imports_six_units(tmp_env):
    project = demo_service.seed_project()
    res = demo_service.seed_equipment(project.project_id)

    assert res.imported_count == 6
    assert res.updated_count == 0


def test_seed_tag_reconcile_and_approve_emits_approve_event(tmp_env):
    project = demo_service.seed_project()
    run_id, audit_id = demo_service.seed_tag_reconcile_and_approve(
        project.project_id
    )

    events = audit_service.list_events(
        project_id=project.project_id,
        event_types=[EventType.TAG_APPROVE.value],
    )
    assert len(events) == 1
    assert events[0].audit_id == audit_id
    assert events[0].payload["run_id"] == run_id
    assert events[0].payload["approved_count"] >= 1

    assert demo_service.seed_tag_reconcile_and_approve(project.project_id) == (
        run_id,
        audit_id,
    )
    events = audit_service.list_events(
        project_id=project.project_id,
        event_types=[EventType.TAG_APPROVE.value],
    )
    assert len(events) == 1


def test_seed_commissioning_pack_has_missing_items(tmp_env):
    project = demo_service.seed_project()
    pack = demo_service.seed_commissioning(project.project_id)

    assert pack.pack_id
    assert pack.missing_items
    assert "TAB report" not in pack.missing_items

    again = demo_service.seed_commissioning(project.project_id)
    assert again.pack_id == pack.pack_id


def test_seed_procurement_flags_at7_risk(tmp_env):
    project = demo_service.seed_project()
    result = demo_service.seed_procurement(project.project_id)

    flagged = [item for item in result.items if item.risk_flag]
    assert len(flagged) == 1
    assert flagged[0].item_name == "Ductwork package"
    assert flagged[0].risk_reason is not None
    assert "Deposit on 2026-04-03" in flagged[0].risk_reason
    assert result.negative_windows


def test_seed_rfis_and_defects_idempotent(tmp_env):
    project = demo_service.seed_project()

    first = demo_service.seed_rfis_and_defects(project.project_id)
    second = demo_service.seed_rfis_and_defects(project.project_id)

    assert first == {"rfi_count": 2, "defect_count": 2}
    assert second == first
    assert len(rfi_service.list(project.project_id)) == 2
    assert len(defect_service.list(project.project_id)) == 2


def test_seed_demo_end_to_end(tmp_env):
    summary = demo_service.seed_demo()

    assert summary["register_count"] == 3
    assert summary["equipment_imported"] == 6
    assert summary["tag_source_counts"] == {"a": 9, "b": 10, "c": 9}
    assert summary["tag_approved_count"] >= 1
    assert summary["pack_id"]
    assert summary["procurement_plan_id"]
    assert summary["rfi_count"] == 2
    assert summary["defect_count"] == 2
    assert summary["action_count"] == 3


def test_seed_demo_idempotent(tmp_env):
    first = demo_service.seed_demo()
    second = demo_service.seed_demo()

    assert first["project_id"] == second["project_id"]
    assert second["register_count"] == 3
    assert second["equipment_updated"] == 6
    assert second["rfi_count"] == 2
    assert second["defect_count"] == 2
    assert second["action_count"] == 3  # Stage-1 seed stays at 3 across reruns


def test_seed_demo_emits_full_audit_chain(tmp_env):
    summary = demo_service.seed_demo()
    events = audit_service.list_events(project_id=summary["project_id"], limit=50)
    types = {event.event_type for event in events}

    assert {
        EventType.PROJECT_CREATE.value,
        EventType.DOCUMENT_UPLOAD.value,
        EventType.EQUIPMENT_IMPORT.value,
        EventType.TAG_RECONCILE.value,
        EventType.TAG_APPROVE.value,
        EventType.PACK_GENERATE.value,
        EventType.PROCUREMENT_PLAN.value,
        EventType.RFI_CREATE.value,
        EventType.DEFECT_CREATE.value,
        EventType.ACTION_CREATE.value,
    } <= types
