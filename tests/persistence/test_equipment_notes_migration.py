"""Tests for equipment_notes table migration."""

from sqlalchemy import inspect

from src.persistence.db import get_engine
from src.persistence.migrations import apply_migrations


def test_equipment_notes_table_exists_after_migration(tmp_env):
    engine = get_engine()
    apply_migrations(engine)
    tables = inspect(engine).get_table_names()
    assert "equipment_notes" in tables


def test_equipment_notes_migration_is_idempotent(tmp_env):
    engine = get_engine()
    apply_migrations(engine)
    apply_migrations(engine)
    tables = inspect(engine).get_table_names()
    assert "equipment_notes" in tables


def test_equipment_notes_has_required_columns(tmp_env):
    engine = get_engine()
    apply_migrations(engine)
    cols = {c["name"] for c in inspect(engine).get_columns("equipment_notes")}
    assert {"note_id", "project_id", "equipment_tag", "note_text", "actor", "created_at"} <= cols
