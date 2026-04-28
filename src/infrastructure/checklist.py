"""Commissioning checklist CSV reader + pack manifest writer.

Checklist CSV schema (VR-C1): `item`, `required` (Y/N), `category` are
mandatory columns; an optional `notes` column is allowed. Header matching is
case-insensitive and tolerant of surrounding whitespace.

The manifest writer lives here (rather than in `exporters.py`) because pack
generation is its own pipeline and the JSON layout is shaped by FR-7.8.
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.domain.errors import CsvMissingColumnError, CsvParseError

REQUIRED_COLUMNS: tuple[str, ...] = ("item", "required", "category")

PACK_CATEGORIES: tuple[str, ...] = (
    "drawings",
    "certificates",
    "tab_reports",
    "refrigerant",
    "om_manuals",
    "other",
)


@dataclass(frozen=True)
class ChecklistItem:
    item: str
    required: bool
    category: str
    notes: str | None = None


def read_checklist(path: str | Path) -> list[ChecklistItem]:
    """Validate header (FR-7.2 / VR-C1) and read rows. Skips blank-item rows."""
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise CsvParseError(
            f"Checklist template not found: {p.name}", {"path": str(p)}
        )
    try:
        with p.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames is None:
                raise CsvParseError(
                    f"Checklist has no header row: {p.name}",
                    {"path": str(p)},
                )
            normalised = {
                (f or "").strip().lower(): f for f in reader.fieldnames
            }
            for col in REQUIRED_COLUMNS:
                if col not in normalised:
                    raise CsvMissingColumnError(
                        f"Required column {col!r} missing from {p.name}.",
                        {"path": str(p), "column": col},
                    )

            item_col = normalised["item"]
            req_col = normalised["required"]
            cat_col = normalised["category"]
            notes_col = normalised.get("notes")

            out: list[ChecklistItem] = []
            for row in reader:
                item = (row.get(item_col) or "").strip()
                if not item:
                    continue
                required_raw = (row.get(req_col) or "").strip().upper()
                required = required_raw in {"Y", "YES", "TRUE", "1"}
                category = (row.get(cat_col) or "").strip().lower() or "other"
                if category not in PACK_CATEGORIES:
                    category = "other"
                notes = (
                    (row.get(notes_col) or "").strip()
                    if notes_col
                    else ""
                )
                out.append(
                    ChecklistItem(
                        item=item,
                        required=required,
                        category=category,
                        notes=notes or None,
                    )
                )
            return out
    except UnicodeDecodeError as exc:
        raise CsvParseError(
            f"Could not decode {p.name} as UTF-8: {exc}",
            {"path": str(p)},
        ) from exc


def sha256_hex(path: str | Path) -> str:
    """Streaming SHA-256 — used in pack manifests so big PDFs don't blow RAM."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_pack_manifest(path: Path, payload: dict[str, Any]) -> None:
    """Write `pack_manifest.json` (FR-7.8). UTF-8, no BOM."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, default=str, ensure_ascii=False),
        encoding="utf-8",
    )
