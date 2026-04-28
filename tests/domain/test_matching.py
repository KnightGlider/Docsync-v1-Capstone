"""Tag normalisation pipeline + suggest_mappings (FR-6.2, FR-6.3, AT-4)."""

from __future__ import annotations

from src.domain.matching import (
    Mapping,
    NormOpts,
    count_duplicates,
    count_missing,
    normalise,
    suggest_mappings,
)

# --- normalise --------------------------------------------------------------


def test_normalise_zero_pad_example_from_spec():
    """SRS §5.3 example: GR-A1 → GR-A01 with rule zero_pad_numeric."""
    out, rules = normalise("GR-A1")
    assert out == "GR-A01"
    assert "zero_pad_numeric" in rules


def test_normalise_uppercases_and_records_rule():
    out, rules = normalise("ahu-l03-01")
    assert out == "AHU-L03-01"
    assert "upper" in rules


def test_normalise_converts_underscore_dot_space_to_dash():
    out, rules = normalise("AHU_L03 01.A")
    assert out == "AHU-L03-01-A"
    assert "normalize_separator" in rules


def test_normalise_strips_trailing_punctuation():
    out, rules = normalise("AHU-L03-01.")
    assert out == "AHU-L03-01"
    assert "strip_trailing_punct" in rules


def test_normalise_collapses_internal_whitespace():
    out, rules = normalise("AHU   L03  01")
    # Spaces normalise to single dashes.
    assert out == "AHU-L03-01"
    assert "collapse_whitespace" in rules or "normalize_separator" in rules


def test_normalise_preserves_already_canonical():
    out, rules = normalise("AHU-L03-01")
    assert out == "AHU-L03-01"
    assert rules == []


def test_normalise_zero_pad_disabled():
    out, rules = normalise("GR-A1", NormOpts(zero_pad=False))
    assert out == "GR-A1"
    assert "zero_pad_numeric" not in rules


def test_normalise_trims_leading_trailing_whitespace():
    out, rules = normalise("  AHU-L03-01  ")
    assert out == "AHU-L03-01"
    assert "trim" in rules


def test_normalise_handles_empty_string():
    out, rules = normalise("")
    assert out == ""
    assert rules == []


# --- suggest_mappings -------------------------------------------------------


def test_suggest_mapping_emits_zero_pad_for_GR_A1_vs_GR_A01():
    """FR-6.2: GR-A1 in schedule vs GR-A01 in drawing → suggest mapping."""
    mappings = suggest_mappings({"a": ["GR-A01"], "b": ["GR-A1"], "c": []})
    # Either direction is fine, but GR-A1 must appear as a from_tag mapping
    # to GR-A01 with rule including zero_pad.
    found = next((m for m in mappings if m.from_tag == "GR-A1"), None)
    assert found is not None
    assert found.to_tag == "GR-A01"
    assert "zero_pad_numeric" in found.rule_applied
    assert found.confidence == 1.0


def test_suggest_mapping_records_source_presence():
    mappings = suggest_mappings(
        {"a": ["GR-A1"], "b": ["GR-A1"], "c": []}
    )
    m = mappings[0]
    assert m.sources_present == {"a": True, "b": True, "c": False}


def test_suggest_mapping_no_changes_means_no_suggestions():
    mappings = suggest_mappings(
        {"a": ["AHU-L03-01"], "b": ["AHU-L03-01"], "c": ["AHU-L03-01"]}
    )
    assert mappings == []


def test_suggest_mapping_fuzzy_above_threshold():
    """Two distinct canonicals close enough by token_set_ratio are reconciled."""
    mappings = suggest_mappings(
        {
            "a": ["AHU-L03-01"],
            "b": ["AHU-L03-001"],  # extra digit makes them differ but very close
            "c": [],
        },
        threshold=0.85,
    )
    assert mappings, "expected at least one suggestion from the fuzzy pass"


def test_suggest_mapping_fuzzy_below_threshold_returns_nothing():
    mappings = suggest_mappings(
        {"a": ["GRD-A1"], "b": ["VAV-Z9"], "c": []},
        threshold=0.95,
    )
    # Two completely different canonicals should not match at 0.95 threshold.
    fuzzy = [m for m in mappings if "similarity" in m.rule_applied]
    assert fuzzy == []


def test_suggest_mapping_returns_dataclass():
    mappings = suggest_mappings({"a": ["GR-A1"], "b": ["GR-A01"], "c": []})
    assert all(isinstance(m, Mapping) for m in mappings)


# --- count helpers ----------------------------------------------------------


def test_count_missing_when_tag_only_in_one_source():
    n = count_missing({"a": ["AHU-L03-01"], "b": [], "c": []})
    assert n == 1


def test_count_missing_when_all_sources_share_a_tag():
    n = count_missing(
        {"a": ["AHU-L03-01"], "b": ["AHU-L03-01"], "c": ["AHU-L03-01"]}
    )
    assert n == 0


def test_count_duplicates_collapses_normalised_variants():
    n = count_duplicates({"a": ["GR-A1"], "b": ["GR-A01"], "c": []})
    assert n == 1


def test_count_duplicates_zero_when_all_identical():
    n = count_duplicates(
        {"a": ["AHU-L03-01"], "b": ["AHU-L03-01"], "c": []}
    )
    assert n == 0
