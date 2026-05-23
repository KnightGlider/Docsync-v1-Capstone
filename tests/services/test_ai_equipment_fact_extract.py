"""Tests for equipment_fact_extract AI task parser."""
from __future__ import annotations
import pytest
from src.services.ai_workflow_service import parse_equipment_facts_extract


def test_parse_valid_json_array():
    raw = '[{"tag":"AHU-01","attribute":"supply_airflow","value":"2700","unit":"L/S","confidence":"high"}]'
    result = parse_equipment_facts_extract(raw)
    assert len(result) == 1
    assert result[0]["tag"] == "AHU-01"
    assert result[0]["confidence"] == "high"
    assert result[0]["source"] == "ai"


def test_parse_strips_markdown_fences():
    raw = '```json\n[{"tag":"FCU-01","attribute":"cooling_capacity_kw","value":"7.5","unit":"kW","confidence":"medium"}]\n```'
    result = parse_equipment_facts_extract(raw)
    assert len(result) == 1
    assert result[0]["tag"] == "FCU-01"


def test_parse_malformed_json_returns_empty():
    result = parse_equipment_facts_extract("not json at all")
    assert result == []


def test_parse_empty_response_returns_empty():
    assert parse_equipment_facts_extract("") == []
    assert parse_equipment_facts_extract("   ") == []


def test_parse_non_array_response_returns_empty():
    result = parse_equipment_facts_extract('{"tag":"AHU-01"}')
    assert result == []


def test_parse_ignores_rows_without_tag():
    raw = '[{"tag":"","attribute":"supply_airflow","value":"1200","unit":"L/S","confidence":"low"},{"tag":"AHU-02","attribute":"supply_airflow","value":"800","unit":"L/S","confidence":"high"}]'
    result = parse_equipment_facts_extract(raw)
    assert len(result) == 1
    assert result[0]["tag"] == "AHU-02"


def test_parse_fills_missing_unit_with_none():
    raw = '[{"tag":"AHU-01","attribute":"refrigerant_type","value":"R410A","confidence":"high"}]'
    result = parse_equipment_facts_extract(raw)
    assert result[0]["unit"] is None


def test_parse_normalises_confidence_to_allowed_values():
    raw = '[{"tag":"AHU-01","attribute":"motor_kw","value":"5.5","unit":"kW","confidence":"VERY HIGH"}]'
    result = parse_equipment_facts_extract(raw)
    assert result[0]["confidence"] == "medium"
