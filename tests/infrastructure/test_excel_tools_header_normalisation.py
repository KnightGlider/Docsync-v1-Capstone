"""Tests for HVAC column-header normalisation in excel_tools."""
from src.infrastructure.excel_tools import normalise_excel_header, HVAC_CANONICAL_ATTRS


def test_lowercase_and_strip():
    assert normalise_excel_header("  Supply Airflow  ") == "supply_airflow"


def test_strips_units_in_parentheses():
    assert normalise_excel_header("Supply Air Flow (L/s)") == "supply_airflow"
    assert normalise_excel_header("Cooling Cap (kW)") == "cooling_capacity_kw"


def test_supply_airflow_variants():
    for header in ["supply air flow", "supply airflow", "SA flow", "SA flow (l/s)"]:
        assert normalise_excel_header(header) == "supply_airflow", f"failed for {header!r}"


def test_return_airflow_variants():
    for header in ["return air flow", "RA flow", "return airflow"]:
        assert normalise_excel_header(header) == "return_airflow", f"failed for {header!r}"


def test_cooling_capacity_variants():
    for header in ["cooling capacity", "cooling cap", "cooling cap (kW)"]:
        assert normalise_excel_header(header) == "cooling_capacity_kw", f"failed for {header!r}"


def test_heating_capacity_variants():
    for header in ["heating capacity", "heating cap", "heating cap (kW)"]:
        assert normalise_excel_header(header) == "heating_capacity_kw", f"failed for {header!r}"


def test_motor_kw_variants():
    for header in ["fan motor (kW)", "motor kW", "motor kw"]:
        assert normalise_excel_header(header) == "motor_kw", f"failed for {header!r}"


def test_refrigerant_variants():
    for header in ["refrigerant", "ref type", "refrigerant type"]:
        assert normalise_excel_header(header) == "refrigerant_type", f"failed for {header!r}"


def test_unknown_header_returns_snake_case():
    result = normalise_excel_header("Custom Header")
    assert result == "custom_header"


def test_hvac_canonical_attrs_dict_exported():
    assert "supply_airflow" in HVAC_CANONICAL_ATTRS.values()
