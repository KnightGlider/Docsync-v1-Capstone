"""Small Excel helpers without adding optional spreadsheet dependencies.

Pandas can preview Excel files when an engine such as openpyxl is installed.
The project dependency allow-list does not include openpyxl, so `.xlsx` files
also get a conservative XML fallback that reads visible cell values from the
first worksheet.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pandas as pd

# ── HVAC column-header normalisation ────────────────────────────────────────

# Map of normalised (lowercase, no units) header fragments → canonical attribute.
# Checked in insertion order; first match wins.
HVAC_CANONICAL_ATTRS: dict[str, str] = {
    "supply air flow": "supply_airflow",
    "supply airflow": "supply_airflow",
    "sa flow": "supply_airflow",
    "return air flow": "return_airflow",
    "return airflow": "return_airflow",
    "ra flow": "return_airflow",
    "cooling capacity": "cooling_capacity_kw",
    "cooling cap": "cooling_capacity_kw",
    "heating capacity": "heating_capacity_kw",
    "heating cap": "heating_capacity_kw",
    "fan motor": "motor_kw",
    "motor kw": "motor_kw",
    "refrigerant type": "refrigerant_type",
    "ref type": "refrigerant_type",
    "refrigerant": "refrigerant_type",
}

_UNITS_PAREN_RE = re.compile(r"\s*\([^)]*\)\s*$")
_MULTI_SPACE_RE = re.compile(r"\s+")


def normalise_excel_header(header: str) -> str:
    """Normalise an Excel column header to a canonical HVAC attribute name.

    Steps:
    1. Strip leading/trailing whitespace.
    2. Remove trailing units in parentheses, e.g. "(L/s)", "(kW)".
    3. Lowercase and collapse multiple spaces to one.
    4. Check against HVAC_CANONICAL_ATTRS (longest-key-first matching via dict order).
    5. Fallback: convert spaces/hyphens to underscores (snake_case).
    """
    stripped = header.strip()
    no_units = _UNITS_PAREN_RE.sub("", stripped).strip()
    lowered = _MULTI_SPACE_RE.sub(" ", no_units).lower()
    for fragment, canonical in HVAC_CANONICAL_ATTRS.items():
        if lowered == fragment or lowered.startswith(fragment + " "):
            return canonical
    return lowered.replace(" ", "_").replace("-", "_")


_NS = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

# Module-level cache keyed by (path_str, mtime_ns, size_bytes).
# Avoids re-parsing the same unchanged file on every Streamlit rerun.
_excel_cache: dict[tuple, Any] = {}


def _excel_cache_key(path: Path) -> tuple | None:
    try:
        st = path.stat()
        return (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def read_excel_preview(
    path: str | Path,
    *,
    sheet_name: str | None = None,
    nrows: int = 300,
) -> tuple[list[str], str, pd.DataFrame]:
    """Return sheet names, selected sheet, and a dataframe preview."""
    return read_excel_raw(path, sheet_name=sheet_name, nrows=nrows)


def read_excel_raw(
    path: str | Path,
    *,
    sheet_name: str | None = None,
    nrows: int = 1000,
) -> tuple[list[str], str, pd.DataFrame]:
    """Return sheet names, selected sheet, and raw visible rows.

    Raw mode is deliberate for uploaded schedules: construction spreadsheets
    often use title rows, merged-looking headings, and equipment as columns.
    Treating the first row as a pandas header can hide the actual data.

    Results are cached by (path, mtime, size) to avoid re-parsing unchanged files.
    """
    p = Path(path)
    cache_key = _excel_cache_key(p)
    if cache_key is not None and cache_key in _excel_cache:
        sheets, selected_cached, df_cached = _excel_cache[cache_key]
        selected = sheet_name if sheet_name in sheets else selected_cached
        if selected == selected_cached:
            return sheets, selected, df_cached

    try:
        workbook = pd.ExcelFile(p)
        sheets = workbook.sheet_names
        selected = sheet_name if sheet_name in sheets else sheets[0]
        df = pd.read_excel(
            workbook,
            sheet_name=selected,
            nrows=nrows,
            header=None,
            dtype=str,
        )
        result = sheets, selected, _normalise_raw_dataframe(df)
        if cache_key is not None:
            _excel_cache[cache_key] = result
            # Evict oldest entry when cache exceeds 20 items (P3-G spec)
            if len(_excel_cache) > 20:
                del _excel_cache[next(iter(_excel_cache))]
        return result
    except (ImportError, ModuleNotFoundError):
        if p.suffix.lower() != ".xlsx":
            raise
    except Exception:
        if p.suffix.lower() != ".xlsx":
            raise

    df = _xlsx_first_sheet_dataframe(p, nrows=nrows)
    result = ["Sheet1"], "Sheet1", df
    if cache_key is not None:
        _excel_cache[cache_key] = result
    return result


def excel_text(path: str | Path, *, max_rows: int = 1000) -> str:
    """Flatten workbook rows into line text suitable for deterministic parsing."""
    sheets, selected, df = read_excel_raw(path, nrows=max_rows)
    if df.empty:
        return ""
    header = "\t".join(str(col) for col in df.columns)
    rows = ["\t".join(_clean_cell(value) for value in row) for row in df.itertuples(index=False)]
    return "\n".join([f"[{selected or sheets[0]}]", header, *rows])


def _xlsx_first_sheet_dataframe(path: Path, *, nrows: int) -> pd.DataFrame:
    with zipfile.ZipFile(path) as zf:
        shared = _shared_strings(zf)
        sheet_name = "xl/worksheets/sheet1.xml"
        if sheet_name not in zf.namelist():
            return pd.DataFrame()
        sheet = ElementTree.fromstring(zf.read(sheet_name))
        table: list[list[str]] = []
        for row in sheet.findall(".//a:sheetData/a:row", _NS):
            values: list[str] = []
            for cell in row.findall("a:c", _NS):
                idx = _col_index(cell.attrib.get("r", ""))
                while len(values) <= idx:
                    values.append("")
                values[idx] = _cell_value(cell, shared)
            table.append(values)
            if len(table) > nrows:
                break
    first_non_empty = next(
        (idx for idx, row in enumerate(table) if any(cell.strip() for cell in row)),
        None,
    )
    if first_non_empty is None:
        return pd.DataFrame()
    width = max(len(row) for row in table)
    normalised = [row + [""] * (width - len(row)) for row in table]
    data_rows = [
        row for row in normalised[first_non_empty:]
        if any(cell.strip() for cell in row)
    ]
    headers = [f"Column {idx + 1}" for idx in range(width)]
    return pd.DataFrame(data_rows, columns=headers)


def _normalise_raw_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    cleaned = df.fillna("").astype(str)
    cleaned = cleaned.loc[
        cleaned.apply(lambda row: any(str(cell).strip() for cell in row), axis=1)
    ]
    cleaned = cleaned.reset_index(drop=True)
    cleaned.columns = [f"Column {idx + 1}" for idx in range(len(cleaned.columns))]
    return cleaned


def _shared_strings(zf: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ElementTree.fromstring(zf.read("xl/sharedStrings.xml"))
    return [_texts(si) for si in root.findall("a:si", _NS)]


def _cell_value(cell: ElementTree.Element, shared: list[str]) -> str:
    cell_type = cell.attrib.get("t")
    if cell_type == "inlineStr":
        return _texts(cell)
    raw = cell.findtext("a:v", default="", namespaces=_NS)
    if cell_type == "s" and raw:
        idx = int(raw)
        return shared[idx] if idx < len(shared) else ""
    return raw or ""


def _texts(node: ElementTree.Element) -> str:
    return "".join(t.text or "" for t in node.findall(".//a:t", _NS))


def _col_index(ref: str) -> int:
    letters = re.match(r"([A-Z]+)", ref.upper())
    if not letters:
        return 0
    total = 0
    for char in letters.group(1):
        total = total * 26 + (ord(char) - ord("A") + 1)
    return total - 1


def _clean_cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    return "" if text == "nan" else text
