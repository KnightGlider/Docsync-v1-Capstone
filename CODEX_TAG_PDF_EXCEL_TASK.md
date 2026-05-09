# Codex Task: PDF & Excel Tag Extraction for Tag Reconciliation

## Context

DocSync Scheduler is a Streamlit + SQLite capstone app for an HVAC subcontractor.
The Tag Reconciliation page (`src/ui/tags.py`) lets users import three tag sources
(Drawing A, Schedule B, Schematic C), run fuzzy matching, and approve a canonical
tag list.

**Current limitation:** The backend only accepts CSV files with a `tag` column.
Users need to upload PDFs (drawing sheets) and Excel schedules directly — the UI
already shows file upload widgets but the backend crashes on non-CSV files.

**Your job:** Add PDF and Excel parsing so all three file types work seamlessly.

---

## Allowed Dependencies (do NOT add anything else)

Already in `requirements.txt` and usable:
- `pypdf` — PDF text extraction
- `pandas` — Excel/CSV reading
- `streamlit` — UI only
- stdlib only for everything else

Do NOT add `openpyxl`, `xlrd`, `pdfplumber`, or any other library.
(`pandas` bundles `openpyxl` so `pd.read_excel()` works without a separate install.)

---

## HVAC Equipment Tag Pattern

Tags follow this pattern in HVAC documents:

```
AHU-L03-01   (Air Handling Unit, Level 3, unit 01)
FCU-B01-02   (Fan Coil Unit, Basement 1, unit 02)
HWP-01       (Hot Water Pump, unit 01)
CHW-PP-01    (Chilled Water, plant, unit 01)
MSSB-01      (Main Switch Switch Board)
```

Regex that captures them from free text:
```python
import re
_TAG_RE = re.compile(
    r'\b([A-Z]{2,6}(?:-[A-Z0-9]{1,4}){1,3})\b'
)
```

This matches 2–6 uppercase letters followed by 1–3 hyphenated segments of
1–4 uppercase letters or digits. It will catch real tags and filter out
common false positives (single words, page numbers).

**Minimum tag length filter:** discard any extracted token shorter than 4
characters after normalisation.

---

## File 1: `src/infrastructure/tag_io.py`

### What to add

Add three new functions below the existing `read_tag_csv` function.
Do NOT modify `read_tag_csv` — it is tested and must stay unchanged.

#### 1. `read_tag_pdf(path) -> tuple[list[str], dict]`

```python
def read_tag_pdf(path: str | Path) -> tuple[list[str], dict[str, Any]]:
    """Extract equipment tags from a PDF drawing sheet using pypdf + regex.

    Returns (raw_tags, info) matching the same shape as read_tag_csv so
    callers are interface-compatible.
    """
    import re
    from pypdf import PdfReader  # pypdf is on the allow-list

    _TAG_RE = re.compile(r'\b([A-Z]{2,6}(?:-[A-Z0-9]{1,4}){1,3})\b')

    p = Path(path)
    if not p.exists() or not p.is_file():
        raise CsvParseError(
            f"Tag source file not found: {p.name}", {"path": str(p)}
        )

    try:
        reader = PdfReader(str(p))
        full_text = "\n".join(
            page.extract_text() or "" for page in reader.pages
        )
    except Exception as exc:
        raise CsvParseError(
            f"Could not read PDF {p.name}: {exc}", {"path": str(p)}
        ) from exc

    seen: set[str] = set()
    out: list[str] = []
    for match in _TAG_RE.finditer(full_text):
        tag = match.group(1).strip()
        if len(tag) < 4:
            continue
        if tag not in seen:
            seen.add(tag)
            out.append(tag)

    info = {
        "row_count": len(out),
        "bad_rows": [],
        "duplicate_rows": [],
        "source_type": "pdf",
        "pages_read": len(reader.pages),
    }
    return out, info
```

#### 2. `read_tag_excel(path) -> tuple[list[str], dict]`

```python
def read_tag_excel(path: str | Path) -> tuple[list[str], dict[str, Any]]:
    """Extract equipment tags from an Excel schedule using pandas.

    Looks for a column whose normalised header matches any of:
      tag, equipment_tag, tag_number, equip_tag, mark, equipment_mark
    Falls back to scanning ALL string columns with the tag regex if no
    recognised header is found.

    Returns (raw_tags, info) matching the same shape as read_tag_csv.
    """
    import re
    import pandas as pd

    _TAG_RE = re.compile(r'\b([A-Z]{2,6}(?:-[A-Z0-9]{1,4}){1,3})\b')
    _TAG_HEADERS = {
        "tag", "equipment_tag", "tag_number", "equip_tag",
        "mark", "equipment_mark", "tag_no", "equiptag",
    }

    p = Path(path)
    if not p.exists() or not p.is_file():
        raise CsvParseError(
            f"Tag source file not found: {p.name}", {"path": str(p)}
        )

    try:
        df = pd.read_excel(str(p), dtype=str)
    except Exception as exc:
        raise CsvParseError(
            f"Could not read Excel file {p.name}: {exc}", {"path": str(p)}
        ) from exc

    # Normalise column names: lowercase + strip + collapse spaces to underscore
    col_map = {
        col.strip().lower().replace(" ", "_"): col
        for col in df.columns
    }

    tag_col: str | None = None
    for normalised, original in col_map.items():
        if normalised in _TAG_HEADERS:
            tag_col = original
            break

    seen: set[str] = set()
    out: list[str] = []
    bad_rows: list[int] = []

    if tag_col:
        # Direct column extraction
        for row_idx, val in enumerate(df[tag_col], start=2):
            raw = str(val).strip() if val and str(val) != "nan" else ""
            if not raw:
                bad_rows.append(row_idx)
                continue
            # Only keep values that look like HVAC tags
            if _TAG_RE.search(raw) and raw not in seen:
                seen.add(raw)
                out.append(raw)
    else:
        # Fallback: scan all string columns for tag-shaped values
        str_cols = [c for c in df.columns if df[c].dtype == object]
        for col in str_cols:
            for val in df[col].dropna():
                for match in _TAG_RE.finditer(str(val)):
                    tag = match.group(1).strip()
                    if len(tag) >= 4 and tag not in seen:
                        seen.add(tag)
                        out.append(tag)

    info = {
        "row_count": len(out),
        "bad_rows": bad_rows,
        "duplicate_rows": [],
        "source_type": "excel",
        "tag_column_found": tag_col,
    }
    return out, info
```

#### 3. `read_tag_source(path) -> tuple[list[str], dict]`  (the router)

```python
def read_tag_source(path: str | Path) -> tuple[list[str], dict[str, Any]]:
    """Route to the correct parser based on file extension.

    Supports .csv, .pdf, .xlsx, .xls.
    Raises CsvParseError for unsupported extensions.
    """
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".csv":
        return read_tag_csv(p)
    if ext == ".pdf":
        return read_tag_pdf(p)
    if ext in {".xlsx", ".xls"}:
        return read_tag_excel(p)
    raise CsvParseError(
        f"Unsupported tag source file type: {p.suffix!r}. "
        "Use .csv, .pdf, .xlsx, or .xls.",
        {"path": str(p), "extension": p.suffix},
    )
```

---

## File 2: `src/services/tag_service.py`

### Change `_read_three_sources`

Find this existing function (around line 85):

```python
def _read_three_sources(
    paths: TagSourcePaths,
) -> tuple[dict[str, list[str]], dict[str, dict[str, Any]]]:
    """Read all three CSVs and return (tags_by_source, info_by_source)."""
    tags_a, info_a = read_tag_csv(paths.source_a_path)
    tags_b, info_b = read_tag_csv(paths.source_b_path)
    tags_c, info_c = read_tag_csv(paths.source_c_path)
    ...
```

Replace the three `read_tag_csv(...)` calls with `read_tag_source(...)`.
Also update the import at the top of the file:

**Before:**
```python
from src.infrastructure.tag_io import (
    read_tag_csv,
    write_reconciled_csv,
    write_reconciliation_html,
)
```

**After:**
```python
from src.infrastructure.tag_io import (
    read_tag_csv,
    read_tag_source,
    write_reconciled_csv,
    write_reconciliation_html,
)
```

**Updated function:**
```python
def _read_three_sources(
    paths: TagSourcePaths,
) -> tuple[dict[str, list[str]], dict[str, dict[str, Any]]]:
    """Read all three tag sources — supports CSV, PDF, and Excel."""
    tags_a, info_a = read_tag_source(paths.source_a_path)
    tags_b, info_b = read_tag_source(paths.source_b_path)
    tags_c, info_c = read_tag_source(paths.source_c_path)
    return (
        {"a": tags_a, "b": tags_b, "c": tags_c},
        {"a": info_a, "b": info_b, "c": info_c},
    )
```

The rest of `tag_service.py` does NOT change — `import_tag_sources`,
`reconcile`, and `approve` are all unaffected.

---

## File 3: `src/ui/tags.py`

### What to change

Find the `st.file_uploader` calls for the three sources. They currently
accept only CSV. Update the `type` parameter to accept PDF and Excel too.

Search for the pattern `st.file_uploader` in `tags.py`. There will be three
calls — one per source. Change each `type` argument:

**Before (each source):**
```python
uploaded = st.file_uploader(
    "Drawing tags (Source A)",
    type=["csv"],
    ...
)
```

**After (each source):**
```python
uploaded = st.file_uploader(
    "Drawing tags (Source A)",
    type=["csv", "pdf", "xlsx", "xls"],
    ...
)
```

Apply the same change to Source B and Source C uploaders.

### Add extraction preview

After the files are saved to disk and BEFORE the "Run analysis" button,
show a tag count preview for each source so the user can see how many
tags were extracted. Find where the files are saved and add:

```python
from src.infrastructure.tag_io import read_tag_source

# After saving all three files to temp paths:
try:
    preview_a, _ = read_tag_source(path_a)
    preview_b, _ = read_tag_source(path_b)
    preview_c, _ = read_tag_source(path_c)
    col1, col2, col3 = st.columns(3)
    col1.metric("Source A tags found", len(preview_a))
    col2.metric("Source B tags found", len(preview_b))
    col3.metric("Source C tags found", len(preview_c))
except Exception:
    pass  # preview is best-effort; don't block the run button
```

---

## File 4: Tests — `tests/infrastructure/test_tag_io.py`

Create this new test file (or add to existing tag_io tests if one exists).

```python
"""Tests for PDF and Excel tag extraction in tag_io."""
from __future__ import annotations

import io
from pathlib import Path

import pytest


# ── PDF extraction ───────────────────────────────────────────────────────────

def test_read_tag_pdf_extracts_hvac_tags(tmp_path):
    """pypdf text → regex finds tags."""
    from unittest.mock import MagicMock, patch

    fake_page = MagicMock()
    fake_page.extract_text.return_value = (
        "Drawing: ECJ-ME-01\n"
        "Equipment schedule:\n"
        "AHU-L03-01  Supply air unit level 3\n"
        "FCU-B01-02  Fan coil basement\n"
        "HWP-01      Hot water pump\n"
        "Page 1 of 10\n"
    )
    fake_reader = MagicMock()
    fake_reader.pages = [fake_page]

    csv_file = tmp_path / "drawing.pdf"
    csv_file.write_bytes(b"%PDF fake")  # needs to exist

    with patch("pypdf.PdfReader", return_value=fake_reader):
        from src.infrastructure.tag_io import read_tag_pdf
        tags, info = read_tag_pdf(csv_file)

    assert "AHU-L03-01" in tags
    assert "FCU-B01-02" in tags
    assert "HWP-01" in tags
    assert info["source_type"] == "pdf"
    assert info["row_count"] == len(tags)


def test_read_tag_pdf_deduplicates(tmp_path):
    from unittest.mock import MagicMock, patch

    fake_page = MagicMock()
    fake_page.extract_text.return_value = "AHU-L03-01\nAHU-L03-01\nFCU-01-01\n"
    fake_reader = MagicMock()
    fake_reader.pages = [fake_page]

    pdf = tmp_path / "dup.pdf"
    pdf.write_bytes(b"%PDF fake")

    with patch("pypdf.PdfReader", return_value=fake_reader):
        from src.infrastructure.tag_io import read_tag_pdf
        tags, _ = read_tag_pdf(pdf)

    assert tags.count("AHU-L03-01") == 1


def test_read_tag_pdf_missing_file():
    from src.domain.errors import CsvParseError
    from src.infrastructure.tag_io import read_tag_pdf
    with pytest.raises(CsvParseError):
        read_tag_pdf("/nonexistent/file.pdf")


# ── Excel extraction ─────────────────────────────────────────────────────────

def test_read_tag_excel_named_tag_column(tmp_path):
    import pandas as pd
    xl = tmp_path / "schedule.xlsx"
    df = pd.DataFrame({
        "Tag": ["AHU-L03-01", "FCU-B01-02", "HWP-01", ""],
        "Description": ["Unit A", "Unit B", "Pump", "ignore"],
    })
    df.to_excel(str(xl), index=False)

    from src.infrastructure.tag_io import read_tag_excel
    tags, info = read_tag_excel(xl)

    assert "AHU-L03-01" in tags
    assert "FCU-B01-02" in tags
    assert info["source_type"] == "excel"
    assert info["tag_column_found"] == "Tag"


def test_read_tag_excel_fallback_scan(tmp_path):
    """No recognised header — fallback scans all string columns."""
    import pandas as pd
    xl = tmp_path / "schedule.xlsx"
    df = pd.DataFrame({
        "Description": ["AHU-L03-01 supply unit", "FCU-01-01 coil"],
        "Notes": ["see drawing", "approved"],
    })
    df.to_excel(str(xl), index=False)

    from src.infrastructure.tag_io import read_tag_excel
    tags, info = read_tag_excel(xl)

    assert "AHU-L03-01" in tags
    assert "FCU-01-01" in tags
    assert info["tag_column_found"] is None


def test_read_tag_excel_missing_file():
    from src.domain.errors import CsvParseError
    from src.infrastructure.tag_io import read_tag_excel
    with pytest.raises(CsvParseError):
        read_tag_excel("/nonexistent/file.xlsx")


# ── Router ───────────────────────────────────────────────────────────────────

def test_read_tag_source_routes_csv(tmp_path):
    """Router delegates .csv to existing read_tag_csv."""
    csv_file = tmp_path / "tags.csv"
    csv_file.write_text("tag\nAHU-L03-01\nFCU-01-01\n", encoding="utf-8")

    from src.infrastructure.tag_io import read_tag_source
    tags, info = read_tag_source(csv_file)
    assert "AHU-L03-01" in tags


def test_read_tag_source_unsupported_extension(tmp_path):
    from src.domain.errors import CsvParseError
    from src.infrastructure.tag_io import read_tag_source
    bad = tmp_path / "tags.txt"
    bad.write_text("AHU-L03-01")
    with pytest.raises(CsvParseError, match="Unsupported"):
        read_tag_source(bad)
```

---

## What NOT to change

- `read_tag_csv` — tested, do not touch
- `tag_service.reconcile` — do not touch
- `tag_service.approve` — do not touch
- `tag_service.import_tag_sources` — do not touch (it calls `_read_three_sources`)
- `src/domain/matching.py` — do not touch
- All existing tests must stay green

---

## Verification checklist

1. `pytest tests/infrastructure/test_tag_io.py` — all new tests pass
2. `pytest tests/services/test_tag_service.py` — all existing tests still pass
3. Full suite: `pytest -x -q` — 325+ passed, 0 failed
4. Manual: upload a real PDF drawing to Source A in the Tag Reconciliation
   page → should show "Source A tags found: N" and run analysis successfully
5. Manual: upload a real Excel schedule to Source B → same result

---

## Project root

`C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT`

Always work from this root. Do not create worktrees.
Check `git status` before starting so you see any in-progress changes.

## Commit message to use

```
feat: extract tags from PDF drawings and Excel schedules in tag reconciliation

- tag_io: add read_tag_pdf (pypdf + regex), read_tag_excel (pandas column
  detection + fallback scan), read_tag_source router
- tag_service: _read_three_sources now calls read_tag_source instead of
  read_tag_csv — supports CSV, PDF, and Excel transparently
- ui/tags: file uploader accepts csv/pdf/xlsx/xls; shows per-source tag
  count preview before analysis runs
- tests: new test_tag_io.py covers PDF extraction (mocked pypdf), Excel
  named-column and fallback-scan paths, router, and error cases

No existing tests modified. 325+ suite green.
```
