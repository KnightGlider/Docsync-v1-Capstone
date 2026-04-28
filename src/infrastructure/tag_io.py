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
from datetime import datetime
from pathlib import Path
from typing import Any

from src.domain.errors import CsvMissingColumnError, CsvParseError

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


def write_reconciled_csv(
    path: Path, mapping_rows: list[dict[str, Any]]
) -> None:
    """One row per approved mapping. UTF-8 with BOM for Excel (FR-10.2)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(CSV_BOM)
        writer = csv.writer(fh)
        writer.writerow(
            ["from_tag", "to_tag", "rule_applied", "confidence"]
        )
        for r in mapping_rows:
            writer.writerow(
                [
                    r.get("from_tag", ""),
                    r.get("to_tag", ""),
                    r.get("rule_applied", ""),
                    f"{float(r.get('confidence', 0.0)):.2f}",
                ]
            )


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
    path.parent.mkdir(parents=True, exist_ok=True)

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
    path.write_text(doc, encoding="utf-8")
