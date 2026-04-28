"""Output writers for reports. Isolated so services stay logic-only.

CSV writes use UTF-8 with BOM (FR-10.2). HTML reports carry the project name,
timestamp, and actor (FR-10.3). JSON summary files are the on-disk artefact
that compare_service uses to re-generate reports without re-extracting PDFs.
"""

from __future__ import annotations

import csv
import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any

CSV_BOM = "\ufeff"


def write_summary_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, default=str, ensure_ascii=False),
        encoding="utf-8",
    )


def read_summary_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_compare_csv(
    path: Path, metadata_changes: list[dict[str, Any]]
) -> None:
    """Write metadata_changes rows. UTF-8 with BOM for Excel (FR-10.2)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(CSV_BOM)
        writer = csv.writer(fh)
        writer.writerow(["field", "before", "after"])
        for change in metadata_changes:
            writer.writerow(
                [
                    change.get("field", ""),
                    _render_cell(change.get("before")),
                    _render_cell(change.get("after")),
                ]
            )


def write_compare_html(
    path: Path,
    *,
    project_name: str,
    actor: str,
    generated_at: datetime,
    compare_id: str,
    left_label: str,
    right_label: str,
    metadata_changes: list[dict[str, Any]],
    text_diff_status: str,
    text_diff_reason: str | None,
    text_diff_preview: str | None,
    likely_changed_sections: int | None,
) -> None:
    """Standalone HTML — no external CSS, renders cleanly in Edge/Chrome."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = "\n".join(
        f"        <tr><td>{html.escape(c.get('field', ''))}</td>"
        f"<td>{html.escape(_render_cell(c.get('before')))}</td>"
        f"<td>{html.escape(_render_cell(c.get('after')))}</td></tr>"
        for c in metadata_changes
    ) or (
        '        <tr><td colspan="3" style="text-align:center;color:#556677">'
        "No metadata changes detected.</td></tr>"
    )

    if text_diff_status == "completed":
        diff_block = (
            f"<p><strong>Status:</strong> ✅ completed"
            f" &middot; likely changed sections: "
            f"{likely_changed_sections if likely_changed_sections is not None else '—'}</p>"
            f"<pre style='background:#F6F9FB;border:1px solid #B8C4D1;"
            f"padding:12px;white-space:pre-wrap;font-family:Consolas,monospace;"
            f"font-size:12px;'>{html.escape(text_diff_preview or '')}</pre>"
        )
    else:
        badge = "⚠️ skipped" if text_diff_status == "skipped" else "❌ failed"
        reason = html.escape(text_diff_reason or "")
        diff_block = (
            f"<p><strong>Status:</strong> {badge}</p>"
            f"<p style='color:#8B271B'>Reason: {reason}</p>"
        )

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Revision compare — {html.escape(compare_id)}</title>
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
</style>
</head>
<body>
  <h1>Revision compare</h1>
  <p class="meta">
    Project: <strong>{html.escape(project_name)}</strong> &middot;
    Generated: {html.escape(generated_at.strftime('%d/%m/%Y %H:%M'))} UTC &middot;
    Actor: <code>{html.escape(actor)}</code> &middot;
    Compare id: <code>{html.escape(compare_id)}</code>
  </p>

  <h2>Versions</h2>
  <ul>
    <li><strong>Left:</strong> {html.escape(left_label)}</li>
    <li><strong>Right:</strong> {html.escape(right_label)}</li>
  </ul>

  <h2>Metadata changes</h2>
  <table>
    <thead><tr><th>Field</th><th>Before</th><th>After</th></tr></thead>
    <tbody>
{rows}
    </tbody>
  </table>

  <h2>Text diff</h2>
  {diff_block}
</body>
</html>
"""
    path.write_text(doc, encoding="utf-8")


def _render_cell(value: Any) -> str:
    if value is None:
        return "—"
    return str(value)
