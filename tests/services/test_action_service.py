"""Service tests for action_service (Stage 1 of the Gemma feature brief).

Covers:
  * single-action create + audit row
  * batch create_many + atomic rollback on bad input
  * patch lifecycle and validation
  * list filters (status / trade / priority / assignee / source_compare_id)
  * source-reference validation against compare_runs and documents
  * draft-only invariants — service is the only writer; no auto-AI path
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from pypdf import PdfWriter

from src.domain.errors import NotFoundError, ValidationError
from src.domain.models import (
    ActionCreate,
    ActionPatch,
    CompareRequest,
    DocumentPatch,
    ProjectCreate,
)
from src.services import (
    action_service,
    audit_service,
    compare_service,
    project_service,
    register_service,
)


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="ActionTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return project.project_id


def _action(
    title: str = "Confirm revised AHU duty",
    *,
    description: str | None = "Pricing impact: ductwork + electrical.",
    trade: str | None = "Mechanical",
    priority: str = "High",
    status: str = "Open",
    assignee: str | None = "Doc controller",
    due_date: date | None = None,
    notes: str | None = None,
    source_compare_id: str | None = None,
    source_document_id: str | None = None,
) -> ActionCreate:
    return ActionCreate(
        title=title,
        description=description,
        trade=trade,
        priority=priority,
        status=status,
        assignee=assignee,
        due_date=due_date,
        notes=notes,
        source_compare_id=source_compare_id,
        source_document_id=source_document_id,
    )


# ---------- create ---------------------------------------------------------


def test_create_persists_open_action_and_audit(project_id):
    action_id = action_service.create(
        project_id, _action(due_date=date(2026, 4, 12)), "alice"
    )

    rows = action_service.list(project_id)
    assert len(rows) == 1
    assert rows[0]["action_id"] == action_id
    assert rows[0]["status"] == "Open"
    assert rows[0]["priority"] == "High"
    assert rows[0]["due_date"] == "2026-04-12"
    assert rows[0]["assignee"] == "Doc controller"

    events = audit_service.list_events(project_id=project_id, limit=10)
    created = [e for e in events if e.event_type == "action_create"]
    assert len(created) == 1
    assert created[0].actor == "alice"
    assert created[0].payload["action_id"] == action_id
    assert created[0].payload["priority"] == "High"


def test_create_strips_whitespace_only_optionals(project_id):
    action_id = action_service.create(
        project_id,
        _action(description="   ", assignee="\t", notes=""),
    )
    row = action_service.get(project_id, action_id)
    assert row is not None
    assert row["description"] is None
    assert row["assignee"] is None
    assert row["notes"] is None


def test_create_rejects_blank_title(project_id):
    with pytest.raises(ValidationError):
        action_service.create(project_id, _action(title="   "))


def test_create_rejects_unknown_priority(project_id):
    """Defence-in-depth: even if the DTO layer is bypassed (e.g. by a
    misconfigured caller using ``model_construct``), the service still
    rejects priorities outside the controlled vocabulary.
    """
    bad = ActionCreate.model_construct(
        title="Confirm revised AHU duty",
        priority="Urgent",
        status="Open",
    )
    with pytest.raises(ValidationError):
        action_service.create(project_id, bad)


def test_create_rejects_unknown_status(project_id):
    bad = ActionCreate.model_construct(
        title="Confirm revised AHU duty",
        priority="High",
        status="Started",
    )
    with pytest.raises(ValidationError):
        action_service.create(project_id, bad)


def test_create_unknown_project_raises(tmp_env):
    with pytest.raises(NotFoundError):
        action_service.create("proj_missing", _action())


def test_create_rejects_compare_id_from_other_project(tmp_env, project_base_path):
    """A draft-batch must not be able to point at another project's data."""
    project_a = project_service.create_project(
        ProjectCreate(name="ProjA", base_path=str(project_base_path)),
        actor="t",
    )
    project_b = project_service.create_project(
        ProjectCreate(name="ProjB", base_path=str(project_base_path)),
        actor="t",
    )

    compare_id = _seed_compare(tmp_env, project_a.project_id)
    with pytest.raises(NotFoundError):
        action_service.create(
            project_b.project_id,
            _action(source_compare_id=compare_id),
        )


def test_create_accepts_valid_source_compare_id(tmp_env, project_id):
    compare_id = _seed_compare(tmp_env, project_id)
    action_id = action_service.create(
        project_id, _action(source_compare_id=compare_id)
    )
    row = action_service.get(project_id, action_id)
    assert row is not None
    assert row["source_compare_id"] == compare_id


# ---------- create_many (batch) -------------------------------------------


def test_create_many_persists_all_items_under_one_correlation(project_id):
    items = [
        _action(title="Confirm revised AHU duty", priority="High"),
        _action(title="Update commissioning sheet", priority="Medium"),
        _action(title="Request supplier requote", priority="Critical"),
    ]
    ids = action_service.create_many(project_id, items, actor="reviewer")
    assert len(ids) == 3
    assert len(action_service.list(project_id)) == 3

    events = audit_service.list_events(project_id=project_id, limit=20)
    creates = [e for e in events if e.event_type == "action_create"]
    assert len(creates) == 3
    # All three creates share one correlation id (single batch).
    correlation_ids = {e.correlation_id for e in creates}
    assert len(correlation_ids) == 1
    # Each create payload records the batch size.
    assert all(e.payload["batch_size"] == 3 for e in creates)


def test_create_many_empty_list_raises(project_id):
    with pytest.raises(ValidationError):
        action_service.create_many(project_id, [])


def test_create_many_rolls_back_on_bad_item(project_id):
    """If any item references a non-existent compare run, the entire batch
    must roll back — none of the rows should appear in the table.
    """
    items = [
        _action(title="Good action 1"),
        _action(title="Good action 2"),
        _action(title="Bad action", source_compare_id="cmp_does_not_exist"),
    ]
    with pytest.raises(NotFoundError):
        action_service.create_many(project_id, items)
    assert action_service.list(project_id) == []
    events = audit_service.list_events(
        project_id=project_id, event_types=["action_create"]
    )
    assert events == []


def test_create_many_rolls_back_on_blank_title(project_id):
    items = [
        _action(title="Good action"),
        _action(title="   "),  # invalid
    ]
    with pytest.raises(ValidationError):
        action_service.create_many(project_id, items)
    assert action_service.list(project_id) == []


# ---------- patch ----------------------------------------------------------


def test_patch_updates_status_and_audits(project_id):
    action_id = action_service.create(project_id, _action())
    action_service.patch(
        project_id,
        action_id,
        ActionPatch(status="Done", notes="Closed after supplier confirmation."),
        actor="bob",
    )
    row = action_service.get(project_id, action_id)
    assert row is not None
    assert row["status"] == "Done"
    assert row["notes"] == "Closed after supplier confirmation."

    events = audit_service.list_events(
        project_id=project_id, event_types=["action_patch"]
    )
    assert len(events) == 1
    assert events[0].actor == "bob"
    assert events[0].payload["previous_status"] == "Open"
    assert events[0].payload["new_status"] == "Done"
    assert "status" in events[0].payload["changes"]
    assert "notes" in events[0].payload["changes"]


def test_patch_explicit_none_clears_nullable_fields(project_id):
    action_id = action_service.create(
        project_id,
        _action(
            description="Check architectural addendum.",
            trade="Mechanical",
            assignee="Site engineer",
            due_date=date(2026, 5, 20),
            notes="Needs review.",
        ),
    )

    action_service.patch(
        project_id,
        action_id,
        ActionPatch(
            description=None,
            trade=None,
            assignee=None,
            due_date=None,
            notes=None,
        ),
        actor="bob",
    )

    row = action_service.get(project_id, action_id)
    assert row is not None
    assert row["description"] is None
    assert row["trade"] is None
    assert row["assignee"] is None
    assert row["due_date"] is None
    assert row["notes"] is None

    events = audit_service.list_events(
        project_id=project_id, event_types=["action_patch"]
    )
    assert len(events) == 1
    assert events[0].actor == "bob"
    assert set(events[0].payload["changes"]) >= {
        "description",
        "trade",
        "assignee",
        "due_date",
        "notes",
    }


def test_patch_rejects_empty_request(project_id):
    action_id = action_service.create(project_id, _action())
    with pytest.raises(ValidationError):
        action_service.patch(project_id, action_id, ActionPatch())


def test_patch_rejects_blank_title(project_id):
    action_id = action_service.create(project_id, _action())
    with pytest.raises(ValidationError):
        action_service.patch(
            project_id, action_id, ActionPatch(title="   ")
        )


def test_patch_unknown_action_raises(project_id):
    with pytest.raises(NotFoundError):
        action_service.patch(
            project_id, "action_missing", ActionPatch(status="Done")
        )


def test_patch_unknown_priority_raises(project_id):
    action_id = action_service.create(project_id, _action())
    bad = ActionPatch.model_construct(priority="Urgent")
    with pytest.raises(ValidationError):
        action_service.patch(project_id, action_id, bad)


# ---------- list filters ---------------------------------------------------


def test_list_filters_by_status_trade_priority_assignee(project_id):
    a = action_service.create(
        project_id, _action(title="A", priority="Critical", trade="Mechanical")
    )
    b = action_service.create(
        project_id,
        _action(
            title="B",
            priority="Medium",
            trade="Electrical",
            assignee="electrician",
        ),
    )
    c = action_service.create(
        project_id,
        _action(title="C", priority="Low", trade="Mechanical", status="Done"),
    )

    crits = action_service.list(project_id, priority_filter="Critical")
    assert {row["action_id"] for row in crits} == {a}

    mech = action_service.list(project_id, trade_filter="Mechanical")
    assert {row["action_id"] for row in mech} == {a, c}

    open_only = action_service.list(project_id, status_filter="Open")
    assert {row["action_id"] for row in open_only} == {a, b}

    by_assignee = action_service.list(project_id, assignee_filter="electrician")
    assert {row["action_id"] for row in by_assignee} == {b}


def test_list_filters_by_source_compare_id(tmp_env, project_id):
    compare_id = _seed_compare(tmp_env, project_id)
    bound = action_service.create(
        project_id,
        _action(title="From compare", source_compare_id=compare_id),
    )
    action_service.create(project_id, _action(title="Standalone"))

    rows = action_service.list(project_id, source_compare_id=compare_id)
    assert {r["action_id"] for r in rows} == {bound}


# ---------- get ------------------------------------------------------------


def test_get_returns_none_when_action_belongs_to_another_project(
    tmp_env, project_base_path
):
    project_a = project_service.create_project(
        ProjectCreate(name="PA", base_path=str(project_base_path)),
        actor="t",
    )
    project_b = project_service.create_project(
        ProjectCreate(name="PB", base_path=str(project_base_path)),
        actor="t",
    )
    action_id = action_service.create(project_a.project_id, _action())

    assert action_service.get(project_a.project_id, action_id) is not None
    assert action_service.get(project_b.project_id, action_id) is None


# ---------- helpers --------------------------------------------------------


def _make_pdf(path: Path) -> Path:
    """Write a minimal one-page PDF parseable by pypdf."""
    path.parent.mkdir(parents=True, exist_ok=True)
    w = PdfWriter()
    w.add_blank_page(width=612, height=792)
    with path.open("wb") as fh:
        w.write(fh)
    return path


def _seed_compare(tmp_env, project_id: str) -> str:
    """Upload two PDFs in one family and run a compare. Returns compare_id."""
    src = Path(tmp_env["root"]) / "ext" / "L3-HVAC-Plan-RevA.pdf"
    _make_pdf(src)
    register_service.upload_documents(
        project_id, [("L3-HVAC-Plan-RevA.pdf", src.read_bytes())]
    )
    src_b = Path(tmp_env["root"]) / "ext" / "L3-HVAC-Plan-RevB.pdf"
    _make_pdf(src_b)
    register_service.upload_documents(
        project_id, [("L3-HVAC-Plan-RevB.pdf", src_b.read_bytes())]
    )
    docs = register_service.list_documents(project_id)
    # Force same family + revisions A/B so the compare picker resolves.
    family_id = "fam_action_test"
    for doc in docs:
        register_service.patch_document(
            project_id,
            doc.document_id,
            DocumentPatch(family_id=family_id),
        )
    families = compare_service.list_families(project_id)
    assert family_id in families
    versions = compare_service.list_versions_for_family(project_id, family_id)
    assert len(versions) == 2
    left, right = versions[0], versions[1]
    result = compare_service.compare_versions(
        project_id,
        CompareRequest(
            left_version_id=left.version_id,
            right_version_id=right.version_id,
            include_text_diff=False,
        ),
    )
    return result.compare_id
