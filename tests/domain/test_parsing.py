"""Unit tests for the filename parser (SRS §5.2, FR-2.3, FR-3.2)."""

from __future__ import annotations

from datetime import date

from src.domain.parsing import parse_filename


def test_spec_example_l3_hvac_plan_revb():
    """Canonical example from FR-2.3 acceptance row."""
    parsed, conf = parse_filename("L3-HVAC-Plan-RevB.pdf")
    assert parsed.level == "L3"
    assert parsed.discipline == "HVAC"
    assert parsed.revision == "RevB"
    assert parsed.title == "Plan"
    assert parsed.family_id_suggested == "L3-HVAC-Plan"  # FR-3.2
    assert conf == "high"


def test_underscore_separator():
    parsed, conf = parse_filename("L2_ELEC_Schedule_RevA.pdf")
    assert parsed.level == "L2"
    assert parsed.discipline == "ELEC"
    assert parsed.revision == "RevA"
    assert conf == "high"


def test_rev_short_form_rb_parses():
    parsed, _ = parse_filename("L1-HVAC-Layout-RB.pdf")
    assert parsed.revision == "RevB"


def test_spaced_revision_parses_and_is_removed_from_family():
    parsed, _ = parse_filename("L3-HVAC-Plan-Rev B.pdf")
    assert parsed.revision == "RevB"
    assert parsed.family_id_suggested == "L3-HVAC-Plan"


def test_numeric_revision():
    parsed, _ = parse_filename("L1-HVAC-Plan-Rev01.pdf")
    assert parsed.revision == "Rev01"


def test_bracket_revision_after_drawing_number_parses():
    parsed, _ = parse_filename(
        "ECJ-ME-11011[L] - CHILLED WATER PIPING SCHEMATIC SHEET 1.pdf"
    )
    assert parsed.revision == "RevL"
    assert "[L]" not in (parsed.family_id_suggested or "")


def test_issue_date_token():
    parsed, _ = parse_filename("L3-MECH-Plan-2026-03-15-RevA.pdf")
    assert parsed.issue_date == date(2026, 3, 15)


def test_equipment_tag_token():
    parsed, _ = parse_filename("AHU-L03-01-Detail-RevA.pdf")
    assert parsed.equipment_tag == "AHU-L03-01"


def test_no_revision_yields_medium_or_low():
    parsed, conf = parse_filename("L2-HVAC-Layout.pdf")
    assert parsed.level == "L2"
    assert parsed.discipline == "HVAC"
    assert parsed.revision is None
    assert conf == "medium"


def test_only_title_yields_low():
    parsed, conf = parse_filename("MyDrawing.pdf")
    assert parsed.title == "MyDrawing"
    assert conf == "low"


def test_empty_name_returns_none():
    parsed, conf = parse_filename("")
    assert conf == "none"
    assert parsed.level is None


def test_family_id_strips_revision_only():
    parsed, _ = parse_filename("L3-HVAC-Plan-RevC.pdf")
    assert parsed.family_id_suggested == "L3-HVAC-Plan"
    # the revision token is absent from the suggestion
    assert "Rev" not in (parsed.family_id_suggested or "")
