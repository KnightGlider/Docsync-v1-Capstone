"""Maps checklist checkpoint label substrings to canonical equipment attributes.

Used by citc_service._substitute_expected_values() to replace generic
"Per schedule ± 10 %" placeholders with real project values.
"""

from __future__ import annotations

# (lowercase_label_substring, canonical_attribute_name, format_template)
# First match wins. format_template uses {value} placeholder.
CHECKPOINT_TO_ATTRIBUTE: list[tuple[str, str, str]] = [
    ("supply air total volume",    "supply_air_flow",       "{value} L/s ± 10 %"),
    ("return air total volume",    "return_air_flow",       "{value} L/s ± 10 %"),
    ("supply air volume",          "supply_air_flow",       "{value} L/s ± 10 %"),
    ("measured airflow volume",    "supply_air_flow",       "{value} L/s ± 10 %"),
    ("measured supply airflow at maximum", "supply_air_flow_max", "{value} L/s ± 10 %"),
    ("measured supply airflow at minimum", "supply_air_flow_min", "{value} L/s ± 10 %"),
    ("maximum airflow setpoint",   "supply_air_flow_max",   "{value} L/s"),
    ("minimum airflow setpoint",   "supply_air_flow_min",   "{value} L/s"),
    ("chw flow rate",              "water_flow",            "{value} L/s ± 5 %"),
    ("cw flow rate",               "water_flow",            "{value} L/s ± 5 %"),
    ("measured flow rate",         "water_flow",            "{value} L/s ± 5 %"),
    ("primary flow rate",          "water_flow",            "{value} L/s ± 5 %"),
    ("secondary flow rate",        "water_flow_secondary",  "{value} L/s ± 5 %"),
    ("chilled water supply setpoint",    "chw_supply_temp", "{value} °C"),
    ("leaving chw temperature",    "chw_supply_temp",       "{value} °C"),
    ("measured leaving chw",       "chw_supply_temp",       "{value} °C"),
    ("entering chw temperature",   "chw_return_temp",       "{value} °C"),
    ("supply air temperature",     "supply_air_temp",       "{value} °C"),
    ("moisture removal rate",      "moisture_removal",      "{value} litres/hr"),
    ("output at full demand",      "steam_output",          "{value} kg/hr"),
    ("measured leaving primary",   "hex_primary_leaving",   "{value} °C"),
    ("measured leaving secondary", "hex_secondary_leaving", "{value} °C"),
]


def get_attribute_for_label(label: str) -> tuple[str, str] | None:
    """Return (canonical_attr, format_template) for a checklist label, or None."""
    lower = label.lower()
    for fragment, attr, fmt in CHECKPOINT_TO_ATTRIBUTE:
        if fragment in lower:
            return attr, fmt
    return None
