"""CSV ingest for equipment_schedule (FR-12.1).

Mirrors the conventions used in ``tag_io.py``:
  * UTF-8 + BOM tolerated on read.
  * Header matching is case-insensitive and whitespace-tolerant.
  * Required column: ``tag`` only — every other column is optional.
  * Empty-tag rows are skipped (recorded in ``info["bad_rows"]``).
  * Within-file duplicate tags are kept; the LAST occurrence wins (callers
    can detect this by comparing input row count vs unique tag count).

The reader returns ``EquipmentItem`` Pydantic instances so the caller never
deals with raw dicts.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from src.domain.errors import CsvMissingColumnError, CsvParseError
from src.domain.models import EquipmentItem

_REQUIRED_COLUMNS = ("tag",)
_KNOWN_COLUMNS = (
    "tag",
    "equipment_type",
    "manufacturer",
    "model",
    "serial_no",
    "location",
    "duty_description",
    "capacity_kw",
    "refrigerant_type",
    "refrigerant_charge_kg",
)
_FLOAT_COLUMNS = ("capacity_kw", "refrigerant_charge_kg")


def _normalise_header(value: str | None) -> str:
    return (value or "").strip().lower().replace(" ", "_")


def _coerce_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise CsvParseError(
            f"Expected a number, got {raw!r}.", {"value": raw}
        ) from exc


def read_equipment_csv(path: str | Path) -> tuple[list[EquipmentItem], dict[str, Any]]:
    """Return (items, info). Raises CsvMissingColumnError / CsvParseError.

    ``info`` keys:
      * ``row_count`` — number of data rows scanned.
      * ``bad_rows`` — line numbers of rows skipped (empty tag).
      * ``unknown_columns`` — header names that aren't in ``_KNOWN_COLUMNS``.
    """
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise CsvParseError(
            f"Equipment CSV file not found: {p.name}", {"path": str(p)}
        )

    items: list[EquipmentItem] = []
    bad_rows: list[int] = []
    unknown_cols: list[str] = []

    try:
        with p.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames is None:
                raise CsvMissingColumnError(
                    f"Equipment CSV {p.name!r} has no header row.",
                    {"path": str(p)},
                )
            header_map: dict[str, str] = {}
            for original in reader.fieldnames:
                norm = _normalise_header(original)
                header_map[norm] = original
                if norm and norm not in _KNOWN_COLUMNS:
                    unknown_cols.append(original)
            for col in _REQUIRED_COLUMNS:
                if col not in header_map:
                    raise CsvMissingColumnError(
                        f"Required column {col!r} missing from {p.name}.",
                        {"path": str(p), "column": col},
                    )

            for line_no, raw_row in enumerate(reader, start=2):
                tag_value = (raw_row.get(header_map["tag"]) or "").strip()
                if not tag_value:
                    bad_rows.append(line_no)
                    continue
                payload: dict[str, Any] = {"tag": tag_value}
                for col in _KNOWN_COLUMNS[1:]:
                    src_key = header_map.get(col)
                    if src_key is None:
                        continue
                    raw_value = raw_row.get(src_key)
                    if raw_value is None or str(raw_value).strip() == "":
                        continue
                    if col in _FLOAT_COLUMNS:
                        payload[col] = _coerce_float(raw_value)
                    else:
                        payload[col] = str(raw_value).strip()
                items.append(EquipmentItem(**payload))
    except UnicodeDecodeError as exc:
        raise CsvParseError(
            f"Equipment CSV {p.name!r} is not valid UTF-8.",
            {"path": str(p)},
        ) from exc

    info = {
        "row_count": len(items) + len(bad_rows),
        "bad_rows": bad_rows,
        "unknown_columns": unknown_cols,
    }
    return items, info
