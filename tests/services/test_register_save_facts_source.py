"""Verify save_equipment_facts_for_document passes through source and confidence."""
from src.domain.models import ProjectCreate
from src.services import project_service, register_service


def test_save_facts_passes_through_source_and_confidence(tmp_env, project_base_path):
    pid = project_service.create_project(
        ProjectCreate(name="FactSourceTest", base_path=str(project_base_path))
    ).project_id
    docs = register_service.upload_documents(
        pid, [("test.txt", b"AHU-01 supply air 1200 L/s")], actor="tester"
    )
    doc_id = docs[0].document_id
    rows = [
        {
            "equipment_tag": "AHU-01",
            "attribute": "supply_airflow",
            "value": "1200",
            "unit": "L/S",
            "source": "ai_reviewed",
            "confidence": 0.85,
        }
    ]
    saved = register_service.save_equipment_facts_for_document(pid, doc_id, rows)
    assert len(saved) == 1
    assert saved[0].source == "ai_reviewed"
    assert abs(saved[0].confidence - 0.85) < 0.01


def test_save_facts_defaults_source_to_manual_review_when_missing(tmp_env, project_base_path):
    pid = project_service.create_project(
        ProjectCreate(name="FactSourceDefault", base_path=str(project_base_path))
    ).project_id
    docs = register_service.upload_documents(
        pid, [("test.txt", b"AHU-01 supply air 1200 L/s")], actor="tester"
    )
    doc_id = docs[0].document_id
    rows = [{"equipment_tag": "AHU-01", "attribute": "supply_airflow", "value": "1200"}]
    saved = register_service.save_equipment_facts_for_document(pid, doc_id, rows)
    assert saved[0].source == "manual_review"
    assert saved[0].confidence == 1.0
