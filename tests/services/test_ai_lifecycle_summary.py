"""Tests for parse_lifecycle_summary."""
from src.services.ai_workflow_service import parse_lifecycle_summary


def test_parse_returns_string():
    result = parse_lifecycle_summary("DRAFT — review before using\n\nAHU-01 is confirmed at 2700 L/s.")
    assert isinstance(result, str)
    assert "AHU-01" in result


def test_parse_empty_returns_fallback():
    assert parse_lifecycle_summary("") == "No summary generated."
    assert parse_lifecycle_summary("   ") == "No summary generated."


def test_parse_returns_raw_on_non_empty():
    text = "Any narrative string."
    assert parse_lifecycle_summary(text) == text
