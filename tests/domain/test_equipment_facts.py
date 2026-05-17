from __future__ import annotations

from src.domain.equipment_facts import extract_equipment_facts


def test_multiple_same_line_tags_get_nearest_flow_values():
    facts = extract_equipment_facts(
        "AHU-01 300 L/s FCU-02 80 L/s",
        document_kind="air_schematic",
    )

    flows = {(f.equipment_tag, f.attribute, f.value, f.unit) for f in facts}

    assert ("AHU-01", "airflow", "300", "L/S") in flows
    assert ("FCU-02", "airflow", "80", "L/S") in flows
    assert ("AHU-01", "airflow", "80", "L/S") not in flows
    assert ("FCU-02", "airflow", "300", "L/S") not in flows


def test_single_adjacent_flow_line_can_attach_to_equipment_tag():
    facts = extract_equipment_facts(
        "CHWP-01\n2.4 L/s",
        document_kind="water_schematic",
    )

    flows = {(f.equipment_tag, f.attribute, f.value, f.unit) for f in facts}

    assert ("CHWP-01", "water_flow", "2.4", "L/S") in flows


def test_ambiguous_adjacent_flow_lines_are_not_attached():
    facts = extract_equipment_facts(
        "1.0 L/s\nCHWP-01\n2.4 L/s",
        document_kind="water_schematic",
    )

    assert all(f.attribute == "mentioned" for f in facts)
