"""Tests verifying that _extract_text_cached deduplicates PDF extraction calls.

The compare service wraps pdf_tools.extract_text in an LRU-cached function
keyed on (path_str, mtime).  A second call for the same unchanged file should
return the cached result without invoking pdf_tools.extract_text again.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.services.compare_service import _cached_extract, _extract_text_cached


@pytest.fixture(autouse=True)
def clear_lru_cache():
    """Clear the LRU cache before each test so state does not bleed across tests."""
    _cached_extract.cache_clear()
    yield
    _cached_extract.cache_clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_dummy_pdf(tmp_path: Path, name: str = "test.pdf") -> Path:
    """Write a tiny fake PDF so os.path.getmtime works on a real file."""
    p = tmp_path / name
    p.write_bytes(b"%PDF-1.4 fake pdf content")
    return p


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_first_call_invokes_pdf_tools(tmp_path):
    """The very first call for a file must invoke pdf_tools.extract_text."""
    pdf = _make_dummy_pdf(tmp_path)
    fake_result = (["page1 text"], {})

    with patch("src.services.compare_service.pdf_tools.extract_text", return_value=fake_result) as mock_extract:
        result = _extract_text_cached(pdf)

    assert mock_extract.call_count == 1
    assert result == fake_result


def test_second_call_for_same_file_uses_cache(tmp_path):
    """A second call for the same unchanged file must NOT re-invoke extraction."""
    pdf = _make_dummy_pdf(tmp_path)
    fake_result = (["cached page"], {})

    with patch("src.services.compare_service.pdf_tools.extract_text", return_value=fake_result) as mock_extract:
        result1 = _extract_text_cached(pdf)
        result2 = _extract_text_cached(pdf)

    assert mock_extract.call_count == 1, (
        f"Expected 1 extraction call (cache hit on second), got {mock_extract.call_count}"
    )
    assert result1 == result2


def test_different_files_each_invoke_extraction(tmp_path):
    """Two different files must each trigger their own extraction."""
    pdf_a = _make_dummy_pdf(tmp_path, "a.pdf")
    pdf_b = _make_dummy_pdf(tmp_path, "b.pdf")
    fake_a = (["page_a"], {})
    fake_b = (["page_b"], {})

    call_count = 0

    def side_effect(path):
        nonlocal call_count
        call_count += 1
        return fake_a if "a.pdf" in str(path) else fake_b

    with patch("src.services.compare_service.pdf_tools.extract_text", side_effect=side_effect):
        result_a = _extract_text_cached(pdf_a)
        result_b = _extract_text_cached(pdf_b)

    assert call_count == 2, f"Expected 2 extraction calls (one per file), got {call_count}"
    assert result_a == fake_a
    assert result_b == fake_b


def test_cache_invalidated_after_file_modification(tmp_path):
    """If the file's mtime changes, a fresh extraction must be triggered."""
    pdf = _make_dummy_pdf(tmp_path)
    first_result = (["old content"], {})
    second_result = (["new content"], {})
    call_count = 0

    def side_effect(path):
        nonlocal call_count
        call_count += 1
        return first_result if call_count == 1 else second_result

    with patch("src.services.compare_service.pdf_tools.extract_text", side_effect=side_effect):
        r1 = _extract_text_cached(pdf)

        # Simulate a file update by writing new content (changes mtime)
        import time
        time.sleep(0.01)  # ensure mtime differs on fast filesystems
        pdf.write_bytes(b"%PDF-1.4 updated content")

        r2 = _extract_text_cached(pdf)

    assert call_count == 2, "Expected re-extraction after file modification"
    assert r1 == first_result
    assert r2 == second_result


def test_missing_file_does_not_crash(tmp_path):
    """Calling _extract_text_cached on a non-existent file must not raise."""
    missing = tmp_path / "does_not_exist.pdf"
    fake_result = ([], {"status": "missing"})

    with patch("src.services.compare_service.pdf_tools.extract_text", return_value=fake_result):
        result = _extract_text_cached(missing)  # should not raise

    assert result == fake_result


def test_accepts_string_path(tmp_path):
    """_extract_text_cached should accept a plain string path, not just Path."""
    pdf = _make_dummy_pdf(tmp_path)
    fake_result = (["from string path"], {})

    with patch("src.services.compare_service.pdf_tools.extract_text", return_value=fake_result) as mock_extract:
        result = _extract_text_cached(str(pdf))

    assert result == fake_result
    assert mock_extract.call_count == 1


def test_cache_info_reports_hits(tmp_path):
    """lru_cache.cache_info() must report hits after repeated calls for the same file."""
    pdf = _make_dummy_pdf(tmp_path)
    fake_result = (["cached"], {})

    with patch("src.services.compare_service.pdf_tools.extract_text", return_value=fake_result):
        _extract_text_cached(pdf)
        _extract_text_cached(pdf)
        _extract_text_cached(pdf)

    info = _cached_extract.cache_info()
    assert info.hits >= 2, f"Expected ≥2 cache hits, got {info.hits}"
    assert info.misses == 1, f"Expected exactly 1 miss (first call), got {info.misses}"
