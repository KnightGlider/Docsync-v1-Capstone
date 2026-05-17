"""Tests for CITC and ITP sheet generation."""

import uuid

import pytest

from src.domain.enums import EventType
from src.domain.errors import NotFoundError
from src.services import audit_service
from src.services.citc_service import (
    _assign_hold_point,
    _match_template,
    _substitute_expected_values,
    generate_citc_sheets,
    generate_itp,
)
from src.domain.models import ProjectCreate
from src.services import project_service

@pytest.fixture
def project_id(tmp_env, project_base_path):
    req = ProjectCreate(name="Comm Test", base_path=str(project_base_path))
    return project_service.create_project(req).project_id


def test_template_matching_ahu_tag():
    tmpl = _match_template("AHU-L03-01", "CITC")
    assert tmpl["equipment_type"] == "AHU"
    assert tmpl.get("template_type", "CITC") == "CITC"


def test_template_matching_unknown_tag_falls_back_to_itp():
    tmpl = _match_template("XYZ-01", "CITC")
    # Falls back to generic ITP template which has type "ITP"
    assert tmpl["equipment_type"] == "ITP"


def test_substitute_expected_values_uses_canonical():
    items = [
        {"label": "Measured airflow volume", "checkpoint_type": "measure"}
    ]
    design_values = {"supply_air_flow": "1500"}
    enriched, gaps = _substitute_expected_values(items, design_values)
    
    assert len(gaps) == 0
    assert enriched[0]["expected_value"] == "1500 L/s ± 10 %"


def test_substitute_expected_values_flags_gap_when_no_canonical():
    items = [
        {"label": "Measured airflow volume", "checkpoint_type": "measure"}
    ]
    design_values = {}
    enriched, gaps = _substitute_expected_values(items, design_values)
    
    assert len(gaps) == 1
    assert gaps[0] == "Measured airflow volume"
    assert "expected_value" not in enriched[0]


def test_generate_citc_sheets_requires_existing_project(tmp_env):
    with pytest.raises(NotFoundError):
        generate_citc_sheets("fake_project", ["AHU-01"])


def test_generate_citc_sheets_writes_docx_and_emits_audit(tmp_env, project_id):
    pid = project_id
    result = generate_citc_sheets(pid, ["AHU-L03-01"])
    
    assert result.docx_path.endswith(".docx")
    import os
    assert os.path.exists(result.docx_path)
    
    assert "AHU-L03-01" in result.tags_covered
    
    events = audit_service.list_events(project_id=pid)
        
    citc_events = [e for e in events if e.event_type == EventType.CITC_SHEETS_GENERATE.value]
    assert len(citc_events) == 1
    assert citc_events[0].payload["tags_count"] == 1


def test_generate_itp_writes_docx_and_emits_audit(tmp_env, project_id):
    pid = project_id
    result = generate_itp(pid, ["AHU-L03-01"])
    
    assert result.docx_path.endswith(".docx")
    import os
    assert os.path.exists(result.docx_path)
    
    events = audit_service.list_events(project_id=pid)
        
    itp_events = [e for e in events if e.event_type == EventType.ITP_GENERATE.value]
    assert len(itp_events) == 1
    assert itp_events[0].payload["tags_count"] == 1


def test_hold_point_assignment_fire_trip_is_H():
    item = {"category": "safety", "label": "Test fire trip interlock"}
    assert _assign_hold_point(item) == "H"


def test_hold_point_assignment_certificate_is_R():
    item = {"category": "certificates", "label": "Review fan curve"}
    assert _assign_hold_point(item) == "R"
