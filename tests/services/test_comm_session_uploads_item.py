"""Tests for item_id FK on comm_session_uploads."""

from __future__ import annotations

import pytest

from src.domain.models import ProjectCreate
from src.services import comm_session_service, project_service


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    req = ProjectCreate(name="CommUploadItemTest", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


@pytest.fixture
def template_and_session(project_id):
    """Create a template with one item and an open session."""
    tid = comm_session_service.create_template(
        project_id=project_id,
        name="Test Template",
        equipment_type="AHU",
        items=[{"label": "Supply air flow check", "required": True}],
    )
    # Retrieve the item_id from the created template
    tpl = comm_session_service.get_template(tid)
    item_id = tpl["items"][0]["item_id"]

    session_id = comm_session_service.create_session(
        project_id=project_id,
        template_id=tid,
        area_or_system="AHU-01",
        actor="tester",
    )
    return tid, item_id, session_id


def test_upload_with_item_id_appears_in_list_for_item(project_id, template_and_session):
    _tid, item_id, session_id = template_and_session

    upload_id = comm_session_service.upload_attachment(
        session_id=session_id,
        filename="photo.jpg",
        file_bytes=b"fake image",
        label="Balometer reading",
        item_id=item_id,
        actor="tester",
    )

    results = comm_session_service.list_attachments_for_item(session_id, item_id)
    assert len(results) == 1
    assert results[0]["upload_id"] == upload_id
    assert results[0]["item_id"] == item_id


def test_upload_without_item_id_not_in_item_list(project_id, template_and_session):
    _tid, item_id, session_id = template_and_session

    comm_session_service.upload_attachment(
        session_id=session_id,
        filename="general.pdf",
        file_bytes=b"cert",
        label="General cert",
        # item_id intentionally omitted
        actor="tester",
    )

    results = comm_session_service.list_attachments_for_item(session_id, item_id)
    assert results == []


def test_upload_linked_to_different_item_not_returned(project_id, template_and_session):
    _tid, item_id, session_id = template_and_session

    # Add a second item to the template
    item_id_2 = comm_session_service.add_template_item(
        _tid,
        {"label": "Return air flow check", "required": False},
    )

    # Upload against item 1 only
    comm_session_service.upload_attachment(
        session_id=session_id,
        filename="item1.jpg",
        file_bytes=b"img1",
        item_id=item_id,
        actor="tester",
    )

    # list for item 2 should be empty
    results = comm_session_service.list_attachments_for_item(session_id, item_id_2)
    assert results == []
    # list for item 1 should have one
    results1 = comm_session_service.list_attachments_for_item(session_id, item_id)
    assert len(results1) == 1
