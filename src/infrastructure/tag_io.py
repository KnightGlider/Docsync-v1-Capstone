"""CSV ingest + reconciled output writers for the tag module.

`read_tag_csv` validates the FR-5.2 minimum schema (a `tag` column) and skips
malformed rows without aborting the whole file (FR-5.4). Header matching is
case-insensitive and strips whitespace (FR-5.3).

The reconciled-output writers land alongside `compare`'s exporters so the
service layer never touches `csv` / `html` modules directly.
"""

from __future__ import annotations

import csv
import html
import io
from datetime import datetime
from pathlib import Path
from typing import Any

from src.domain.errors import CsvMissingColumnError, CsvParseError
from src.infrastructure.file_store import write_text_atomic

CSV_BOM = "﻿"

_REQUIRED_COLUMNS = ("tag",)


def read_tag_csv(path: str | Path) -> tuple[list[str], dict[str, Any]]:
    """Return (raw_tags, info) where info holds counts + skipped row numbers.

    Header matching is case-insensitive. Empty-tag and decode-error rows are
    skipped and recorded in `info["bad_rows"]` (FR-5.4). Within-file duplicates
    are dropped and counted in `info["duplicate_rows"]` (FR-5.5).
    """
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise CsvParseError(
            f"Tag source file not found: {p.name}", {"path": str(p)}
        )

    seen: set[str] = set()
    out: list[str] = []
    bad_rows: list[int] = []
    duplicate_rows: list[int] = []

    try:
        with p.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames is None:
                raise CsvParseError(
                    f"Tag source has no header row: {p.name}",
                    {"path": str(p)},
                )
            normalised_fields = {
                (f or "").strip().lower(): f for f in reader.fieldnames
            }
            for col in _REQUIRED_COLUMNS:
                if col not in normalised_fields:
                    raise CsvMissingColumnError(
                        f"Required column {col!r} missing from {p.name}.",
                        {"path": str(p), "column": col},
                    )
            tag_field = normalised_fields["tag"]

            for line_no, row in enumerate(reader, start=2):
                raw = (row.get(tag_field) or "").strip()
                if not raw:
                    bad_rows.append(line_no)
                    continue
                if raw in seen:
                    duplicate_rows.append(line_no)
                    continue
                seen.add(raw)
                out.append(raw)
    except UnicodeDecodeError as exc:
        raise CsvParseError(
            f"Could not decode {p.name} as UTF-8: {exc}",
            {"path": str(p)},
        ) from exc

    info = {
        "row_count": len(out),
        "bad_rows": bad_rows,
        "duplicate_rows": duplicate_rows,
    }
    return out, info


def read_tag_pdf(path: str | Path) -> tuple[list[str], dict[str, Any]]:
    """Extract equipment tags from a PDF drawing sheet using pypdf + regex."""
    import re

    from pypdf import PdfReader

    tag_re = re.compile(r"\b([A-Z]{2,6}(?:-[A-Z0-9]{1,4}){1,3})\b")

    p = Path(path)
    if not p.exists() or not p.is_file():
        raise CsvParseError(
            f"Tag source file not found: {p.name}", {"path": str(p)}
        )

    try:
        reader = PdfReader(str(p))
        full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception as exc:
        raise CsvParseError(
            f"Could not read PDF {p.name}: {exc}", {"path": str(p)}
        ) from exc

    seen: set[str] = set()
    out: list[str] = []
    for match in tag_re.finditer(full_text):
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


def read_tag_excel(path: str | Path) -> tuple[list[str], dict[str, Any]]:
    """Extract equipment tags from an Excel schedule using pandas."""
    import re
    import zipfile
    from xml.etree import ElementTree

    import pandas as pd

    tag_re = re.compile(r"\b([A-Z]{2,6}(?:-[A-Z0-9]{1,4}){1,3})\b")
    tag_headers = {
        "tag",
        "equipment_tag",
        "tag_number",
        "equip_tag",
        "mark",
        "equipment_mark",
        "tag_no",
        "equiptag",
    }

    p = Path(path)
    if not p.exists() or not p.is_file():
        raise CsvParseError(
            f"Tag source file not found: {p.name}", {"path": str(p)}
        )

    def _xlsx_fallback() -> pd.DataFrame:
        ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

        def _texts(node) -> str:
            return "".join(t.text or "" for t in node.findall(".//a:t", ns))

        def _col_index(ref: str) -> int:
            letters = re.match(r"([A-Z]+)", ref.upper())
            if not letters:
                return 0
            total = 0
            for char in letters.group(1):
                total = total * 26 + (ord(char) - ord("A") + 1)
            return total - 1

        with zipfile.ZipFile(p) as zf:
            shared: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = ElementTree.fromstring(zf.read("xl/sharedStrings.xml"))
                shared = [_texts(si) for si in root.findall("a:si", ns)]

            sheet_name = "xl/worksheets/sheet1.xml"
            if sheet_name not in zf.namelist():
                raise CsvParseError(
                    f"Could not read Excel file {p.name}: no first worksheet found.",
                    {"path": str(p)},
                )

            sheet = ElementTree.fromstring(zf.read(sheet_name))
            table: list[list[str]] = []
            for row in sheet.findall(".//a:sheetData/a:row", ns):
                values: list[str] = []
                for cell in row.findall("a:c", ns):
                    idx = _col_index(cell.attrib.get("r", ""))
                    while len(values) <= idx:
                        values.append("")
                    cell_type = cell.attrib.get("t")
                    if cell_type == "inlineStr":
                        values[idx] = _texts(cell)
                        continue
                    raw = cell.findtext("a:v", default="", namespaces=ns)
                    if cell_type == "s" and raw:
                        values[idx] = shared[int(raw)] if int(raw) < len(shared) else ""
                    else:
                        values[idx] = raw or ""
                table.append(values)

        if not table:
            return pd.DataFrame()
        headers = [str(h).strip() for h in table[0]]
        return pd.DataFrame(table[1:], columns=headers)

    try:
        df = pd.read_excel(str(p), dtype=str)
    except ImportError:
        if p.suffix.lower() != ".xlsx":
            raise
        df = _xlsx_fallback()
    except ModuleNotFoundError:
        if p.suffix.lower() != ".xlsx":
            raise
        df = _xlsx_fallback()
    except Exception as exc:
        raise CsvParseError(
            f"Could not read Excel file {p.name}: {exc}", {"path": str(p)}
        ) from exc

    col_map = {
        str(col).strip().lower().replace(" ", "_"): (idx, col)
        for idx, col in enumerate(df.columns)
    }

    tag_col: str | None = None
    tag_col_idx: int | None = None
    for normalised, (idx, original) in col_map.items():
        if normalised in tag_headers:
            tag_col = str(original)
            tag_col_idx = idx
            break

    seen: set[str] = set()
    out: list[str] = []
    bad_rows: list[int] = []

    if tag_col_idx is not None:
        for row_idx, val in enumerate(df.iloc[:, tag_col_idx], start=2):
            raw = str(val).strip() if val and str(val) != "nan" else ""
            if not raw:
                bad_rows.append(row_idx)
                continue
            match = tag_re.search(raw)
            if match:
                tag = match.group(1).strip()
                if len(tag) >= 4 and tag not in seen:
                    seen.add(tag)
                    out.append(tag)
    else:
        for col_idx in range(len(df.columns)):
            series = df.iloc[:, col_idx]
            if series.dtype != object and not pd.api.types.is_string_dtype(series):
                continue
            for val in series.dropna():
                for match in tag_re.finditer(str(val)):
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


def read_tag_source(path: str | Path) -> tuple[list[str], dict[str, Any]]:
    """Route to the correct parser based on file extension."""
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


def write_reconciled_csv(
    path: Path, mapping_rows: list[dict[str, Any]]
) -> None:
    """One row per approved mapping. UTF-8 with BOM for Excel (FR-10.2)."""
    buf = io.StringIO()
    buf.write(CSV_BOM)
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(["from_tag", "to_tag", "rule_applied", "confidence"])
    for r in mapping_rows:
        writer.writerow(
            [
                r.get("from_tag", ""),
                r.get("to_tag", ""),
                r.get("rule_applied", ""),
                f"{float(r.get('confidence', 0.0)):.2f}",
            ]
        )
    write_text_atomic(path, buf.getvalue())


def write_reconciliation_html(
    path: Path,
    *,
    project_name: str,
    actor: str,
    generated_at: datetime,
    run_id: str,
    summary: dict[str, Any],
    approved_mappings: list[dict[str, Any]],
    rejected_mappings: list[dict[str, Any]],
) -> None:
    """Standalone reconciliation report (FR-6.6)."""

    def _row(r: dict[str, Any]) -> str:
        srcs = r.get("sources_present") or {}
        present = ", ".join(k.upper() for k, v in sorted(srcs.items()) if v) or "—"
        return (
            f"        <tr><td>{html.escape(str(r.get('from_tag', '')))}</td>"
            f"<td>{html.escape(str(r.get('to_tag', '')))}</td>"
            f"<td>{html.escape(str(r.get('rule_applied', '')))}</td>"
            f"<td>{float(r.get('confidence', 0.0)):.2f}</td>"
            f"<td>{html.escape(present)}</td></tr>"
        )

    approved_rows = "\n".join(_row(r) for r in approved_mappings) or (
        '        <tr><td colspan="5" style="text-align:center;color:#556677">'
        "No mappings were approved.</td></tr>"
    )
    rejected_rows = "\n".join(_row(r) for r in rejected_mappings) or (
        '        <tr><td colspan="5" style="text-align:center;color:#556677">'
        "No suggestions were rejected.</td></tr>"
    )

    summary_items = "".join(
        f"<li><strong>{html.escape(k)}:</strong> {html.escape(str(v))}</li>"
        for k, v in summary.items()
    )

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Tag reconciliation — {html.escape(run_id)}</title>
<style>
  body {{ font-family: Arial, sans-serif; color:#1F2A37; margin:24px; }}
  h1 {{ color:#1C3C62; font-size:22px; }}
  h2 {{ color:#1C3C62; font-size:17px; margin-top:24px; }}
  table {{ border-collapse: collapse; width:100%; margin-top:8px; }}
  th, td {{ border:1px solid #B8C4D1; padding:6px 10px; text-align:left;
           font-size:13px; }}
  th {{ background:#1C3C62; color:#FFFFFF; }}
  tr:nth-child(even) td {{ background:#F6F9FB; }}
  .meta {{ color:#556677; font-size:12px; }}
  ul.summary {{ margin:6px 0 0 16px; }}
</style>
</head>
<body>
  <h1>Tag reconciliation</h1>
  <p class="meta">
    Project: <strong>{html.escape(project_name)}</strong> &middot;
    Generated: {html.escape(generated_at.strftime('%d/%m/%Y %H:%M'))} UTC &middot;
    Actor: <code>{html.escape(actor)}</code> &middot;
    Run id: <code>{html.escape(run_id)}</code>
  </p>

  <h2>Summary</h2>
  <ul class="summary">{summary_items}</ul>

  <h2>Approved mappings</h2>
  <table>
    <thead><tr><th>From</th><th>To</th><th>Rule</th><th>Confidence</th><th>Sources</th></tr></thead>
    <tbody>
{approved_rows}
    </tbody>
  </table>

  <h2>Rejected suggestions</h2>
  <table>
    <thead><tr><th>From</th><th>To</th><th>Rule</th><th>Confidence</th><th>Sources</th></tr></thead>
    <tbody>
{rejected_rows}
    </tbody>
  </table>
</body>
</html>
"""
    write_text_atomic(path, doc)
