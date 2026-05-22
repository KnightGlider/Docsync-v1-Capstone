"""Tests for the airflow regex in equipment_facts — 4-digit values must be captured."""

from __future__ import annotations

import pytest

from src.domain.equipment_facts import extract_equipment_facts


@pytest.mark.parametrize(
    "text, expected_value, expected_unit",
    [
        # 4-digit unformatted (the original bug — silently skipped)
        ("AHU-L03-01 2700 L/S total supply air", "2700", "L/S"),
        ("FCU-01 3000 L/S supply", "3000", "L/S"),
        # 5-digit value
        ("AHU-01 10000 L/S", "10000", "L/S"),
        # 6-digit value
        ("AHU-01 100000 L/S", "100000", "L/S"),
        # Comma-grouped thousands (was already working)
        ("AHU-01 2,700 L/S", "2700", "L/S"),
        # Mixed: 4-digit with decimal
        ("AHU-02 1500.5 L/S", "1500.5", "L/S"),
        # 1-3 digit still works
        ("EF-01 850 L/S", "850", "L/S"),
        ("EF-02 75 LPS", "75", "L/S"),
        # CFM unit
        ("AHU-B1 5000 CFM supply air", "5000", "CFM"),
    ],
)
def test_airflow_regex_captures_value(text, expected_value, expected_unit):
    facts = extract_equipment_facts(text)
    flow_facts = [f for f in facts if f.attribute == "airflow"]
    assert flow_facts, f"No airflow fact extracted from: {text!r}"
    values = [(f.value, f.unit) for f in flow_facts]
    assert (expected_value, expected_unit) in values, (
        f"Expected ({expected_value!r}, {expected_unit!r}) not in {values} "
        f"for input: {text!r}"
    )


def test_7_digit_value_not_extracted():
    """Values > 6 digits are not plausible HVAC airflows and must be rejected."""
    facts = extract_equipment_facts("AHU-01 1000000 L/S")
    flow_facts = [f for f in facts if f.attribute == "airflow"]
    assert not flow_facts, (
        "7-digit airflow value should NOT be extracted as it is implausible for HVAC"
    )
