"""Service tests for equipment_service (FR-12).

Covers:
  * FR-12.1   — import_schedule from a list of EquipmentItem; same-tag rows
                upsert (no duplicate rows in the table).
  * FR-12.1   — CSV ingest helper handles missing required column,
                whitespace, BOM, and float coercion.
  * FR-12.2   — equipment tags are visible from the service surface so
                the tag reconciliation page can pick them up.
  * FR-12.3   — list_equipment is keyed by project_id (no leakage).
  * FR-9.1    — every import emits one `equipment_import` audit row.
  * FR-11.2   — empty input does not crash and emits an audit row with
                imported=0.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.domain.errors import (
    CsvMissingColumnError,
    CsvParseError,
    NotFoundError,
    ValidationError,
)
from src.domain.models import EquipmentItem, ProjectCreate
from src.infrastructure.equipment_io import read_equipment_csv
from src.services import audit_service, equipment_service, project_service

# ---------- fixtures -------------------------------------------------------


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    proj = project_service.create_project(
        ProjectCreate(name="EquipTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return proj.project_id


def _items(*tags: str) -> list[EquipmentItem]:
    return [EquipmentItem(tag=t, equipment_type="AHU") for t in tags]


def _csv(path: Path, header: str, rows: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        header + "\n" + "\n".join(rows) + "\n", encoding="utf-8"
    )
    return path


# ---------- import_schedule ------------------------------------------------


def test_import_inserts_new_rows(project_id):
    n = equipment_service.import_schedule(
        project_id, _items("AHU-L03-01", "FCU-L02-12"), actor="alice"
    )
    assert n == 2
    listed = equipment_service.list_equipment(project_id)
    tags = sorted(e.tag for e in listed)
    assert tags == ["AHU-L03-01", "FCU-L02-12"]


def test_import_upserts_on_existing_tag(project_id):
    equipment_service.import_schedule(
        project_id,
        [EquipmentItem(tag="AHU-L03-01", manufacturer="Trane")],
    )
    n = equipment_service.import_schedule(
        project_id,
        [EquipmentItem(tag="AHU-L03-01", manufacturer="Daikin")],
    )
    assert n == 1
    listed = equipment_service.list_equipment(project_id)
    assert len(listed) == 1
    assert listed[0].manufacturer == "Daikin"


def test_import_empty_list_returns_zero(project_id):
    n = equipment_service.import_schedule(project_id, [])
    assert n == 0
    assert equipment_service.list_equipment(project_id) == []


def test_import_unknown_project_raises(tmp_env):
    with pytest.raises(NotFoundError):
        equipment_service.import_schedule(
            "proj_missing", _items("AHU-1")
        )


def test_import_blank_tag_rejected(project_id):
    with pytest.raises(ValidationError):
        equipment_service.import_schedule(
            project_id, [EquipmentItem(tag="   ")]
        )


def test_audit_event_written_per_import(project_id):
    equipment_service.import_schedule(
        project_id, _items("AHU-1", "AHU-2"), actor="alice"
    )
    events = audit_service.list_events(project_id=project_id, limit=10)
    matching = [e for e in events if e.event_type == "equipment_import"]
    assert matching, "expected one equipment_import audit event"
    ev = matching[0]
    assert ev.actor == "alice"
    assert ev.payload.get("imported") == 2


def test_audit_event_for_empty_import(project_id):
    """FR-11.2: empty input still produces an audit row with imported=0."""
    equipment_service.import_schedule(project_id, [], actor="alice")
    events = audit_service.list_events(project_id=project_id, limit=10)
    matching = [e for e in events if e.event_type == "equipment_import"]
    assert matching
    assert matching[0].payload.get("imported") == 0


# ---------- list_equipment -------------------------------------------------


def test_list_returns_alphabetical_by_tag(project_id):
    equipment_service.import_schedule(
        project_id, _items("FCU-1", "AHU-1", "VRV-9")
    )
    listed = equipment_service.list_equipment(project_id)
    assert [e.tag for e in listed] == ["AHU-1", "FCU-1", "VRV-9"]


def test_list_does_not_leak_across_projects(tmp_env, project_base_path):
    p1 = project_service.create_project(
        ProjectCreate(name="P1", base_path=str(project_base_path)),
        actor="a",
    ).project_id
    p2 = project_service.create_project(
        ProjectCreate(name="P2", base_path=str(project_base_path)),
        actor="a",
    ).project_id
    equipment_service.import_schedule(p1, _items("AHU-A"))
    equipment_service.import_schedule(p2, _items("AHU-B"))
    assert [e.tag for e in equipment_service.list_equipment(p1)] == ["AHU-A"]
    assert [e.tag for e in equipment_service.list_equipment(p2)] == ["AHU-B"]


def test_list_unknown_project_raises(tmp_env):
    with pytest.raises(NotFoundError):
        equipment_service.list_equipment("proj_missing")


# ---------- read_equipment_csv (infrastructure) ----------------------------


def test_csv_reads_minimum_schema(tmp_env):
    path = Path(tmp_env["root"]) / "schedule.csv"
    _csv(
        path,
        "tag,equipment_type,manufacturer,capacity_kw",
        [
            "AHU-L03-01,AHU,Trane,18.5",
            "FCU-L02-12,FCU,Daikin,2.1",
        ],
    )
    items, info = read_equipment_csv(path)
    assert info["row_count"] == 2
    assert info["bad_rows"] == []
    assert items[0].tag == "AHU-L03-01"
    assert items[0].capacity_kw == pytest.approx(18.5)
    assert items[1].manufacturer == "Daikin"


def test_csv_header_case_insensitive_and_bom_tolerant(tmp_env):
    path = Path(tmp_env["root"]) / "ucase.csv"
    path.write_text(
        "﻿TAG,Equipment Type,Capacity_KW\nAHU-1,AHU,11.0\n",
        encoding="utf-8",
    )
    items, info = read_equipment_csv(path)
    assert len(items) == 1
    assert items[0].tag == "AHU-1"
    assert items[0].equipment_type == "AHU"
    assert items[0].capacity_kw == pytest.approx(11.0)


def test_csv_skips_empty_tag_rows(tmp_env):
    path = Path(tmp_env["root"]) / "blanks.csv"
    _csv(
        path,
        "tag,equipment_type",
        ["AHU-1,AHU", ",FCU", "   ,VRV"],
    )
    items, info = read_equipment_csv(path)
    assert [i.tag for i in items] == ["AHU-1"]
    assert info["bad_rows"] == [3, 4]


def test_csv_missing_required_column(tmp_env):
    path = Path(tmp_env["root"]) / "noheader.csv"
    _csv(path, "name,manufacturer", ["AHU-1,Trane"])
    with pytest.raises(CsvMissingColumnError):
        read_equipment_csv(path)


def test_csv_bad_float_raises(tmp_env):
    path = Path(tmp_env["root"]) / "badfloat.csv"
    _csv(path, "tag,capacity_kw", ["AHU-1,not-a-number"])
    with pytest.raises(CsvParseError):
        read_equipment_csv(path)


def test_csv_unknown_columns_recorded(tmp_env):
    path = Path(tmp_env["root"]) / "extra.csv"
    _csv(path, "tag,supplier_phone", ["AHU-1,0400000000"])
    items, info = read_equipment_csv(path)
    assert items[0].tag == "AHU-1"
    assert "supplier_phone" in info["unknown_columns"]


def test_csv_missing_file_raises(tmp_env):
    with pytest.raises(CsvParseError):
        read_equipment_csv(Path(tmp_env["root"]) / "no_such.csv")
