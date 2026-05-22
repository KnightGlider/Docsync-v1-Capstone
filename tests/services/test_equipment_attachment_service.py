"""Tests for equipment_attachment_service — project-level calibration certs."""

from __future__ import annotations

import pytest

from src.domain.models import ProjectCreate
from src.services import equipment_attachment_service, project_service


@pytest.fixture
def project_id(tmp_env) -> str:
    base = tmp_env["root"] / "proj"
    base.mkdir(parents=True, exist_ok=True)
    project = project_service.create_project(
        ProjectCreate(name="AttachTest", base_path=str(base)),
        actor="tester",
    )
    return project.project_id


def test_list_empty_initially(project_id):
    assert equipment_attachment_service.list(project_id) == []


def test_add_and_list(project_id, tmp_path):
    attachment_id = equipment_attachment_service.add(
        project_id=project_id,
        instrument_name="Shortridge FlowHood ADM-860C",
        category="calibration_cert",
        cert_number="CAL-2026-1042",
        valid_from="2026-01-01",
        expiry_date="2027-01-01",
        filename="cert.pdf",
        file_bytes=b"%PDF-1.4 fake cert content",
        notes="NATA accredited annual calibration",
        actor="tester",
    )
    assert attachment_id.startswith("eatt")

    items = equipment_attachment_service.list(project_id)
    assert len(items) == 1
    item = items[0]
    assert item["instrument_name"] == "Shortridge FlowHood ADM-860C"
    assert item["category"] == "calibration_cert"
    assert item["cert_number"] == "CAL-2026-1042"
    assert item["expiry_date"] == "2027-01-01"
    assert item["notes"] == "NATA accredited annual calibration"


def test_get_returns_record(project_id):
    attachment_id = equipment_attachment_service.add(
        project_id=project_id,
        instrument_name="Testo 435 Multifunctional Meter",
        category="calibration_cert",
        filename="testo_cert.pdf",
        file_bytes=b"cert bytes",
        actor="tester",
    )
    rec = equipment_attachment_service.get(attachment_id)
    assert rec is not None
    assert rec["attachment_id"] == attachment_id
    assert rec["instrument_name"] == "Testo 435 Multifunctional Meter"


def test_get_nonexistent_returns_none(project_id):
    assert equipment_attachment_service.get("eatt_nonexistent") is None


def test_get_file_bytes_returns_content(project_id):
    file_content = b"%PDF-1.4 calibration data"
    attachment_id = equipment_attachment_service.add(
        project_id=project_id,
        instrument_name="Balometer",
        category="calibration_cert",
        filename="balometer.pdf",
        file_bytes=file_content,
        actor="tester",
    )
    result = equipment_attachment_service.get_file_bytes(attachment_id)
    assert result == file_content


def test_delete_removes_record_and_file(project_id):
    attachment_id = equipment_attachment_service.add(
        project_id=project_id,
        instrument_name="Manometer",
        category="calibration_cert",
        filename="manometer_cert.pdf",
        file_bytes=b"cert",
        actor="tester",
    )
    assert len(equipment_attachment_service.list(project_id)) == 1

    # Get stored path before deletion
    rec = equipment_attachment_service.get(attachment_id)
    from pathlib import Path

    stored_path = Path(rec["stored_path"])
    assert stored_path.exists()

    equipment_attachment_service.delete(attachment_id)

    assert equipment_attachment_service.list(project_id) == []
    assert not stored_path.exists()


def test_invalid_category_raises(project_id):
    with pytest.raises(ValueError, match="category"):
        equipment_attachment_service.add(
            project_id=project_id,
            instrument_name="X",
            category="invalid_category",
            filename="x.pdf",
            file_bytes=b"x",
            actor="tester",
        )


def test_empty_instrument_name_raises(project_id):
    with pytest.raises(ValueError, match="instrument_name"):
        equipment_attachment_service.add(
            project_id=project_id,
            instrument_name="   ",
            category="calibration_cert",
            filename="x.pdf",
            file_bytes=b"x",
            actor="tester",
        )


def test_multiple_projects_isolated(project_id, tmp_env):
    other_base = tmp_env["root"] / "other"
    other_base.mkdir(parents=True, exist_ok=True)
    other = project_service.create_project(
        ProjectCreate(name="OtherProj", base_path=str(other_base)),
        actor="tester",
    )
    equipment_attachment_service.add(
        project_id=project_id,
        instrument_name="Instrument A",
        category="calibration_cert",
        filename="a.pdf",
        file_bytes=b"a",
        actor="tester",
    )
    equipment_attachment_service.add(
        project_id=other.project_id,
        instrument_name="Instrument B",
        category="calibration_cert",
        filename="b.pdf",
        file_bytes=b"b",
        actor="tester",
    )
    assert len(equipment_attachment_service.list(project_id)) == 1
    assert len(equipment_attachment_service.list(other.project_id)) == 1
