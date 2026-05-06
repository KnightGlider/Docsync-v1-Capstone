"""Idempotent schema application. For MVP this is a single migration step.

Architecture §7.5 — authoritative DDL lives in schema.py; this module just runs
`CREATE TABLE IF NOT EXISTS …` via SQLAlchemy metadata.create_all.
"""

from __future__ import annotations

from sqlalchemy import Engine, inspect, text

from src.persistence.db import get_engine
from src.persistence.schema import metadata


def apply_migrations(engine: Engine | None = None) -> None:
    engine = engine or get_engine()
    metadata.create_all(engine, checkfirst=True)
    _ensure_document_ai_priority(engine)


def _ensure_document_ai_priority(engine: Engine) -> None:
    """Backfill the Stage 2 document priority column for existing SQLite DBs."""
    if engine.dialect.name != "sqlite":
        return
    columns = {col["name"] for col in inspect(engine).get_columns("documents")}
    if "ai_priority" in columns:
        return
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE documents ADD COLUMN ai_priority TEXT "
                "CHECK (ai_priority IS NULL OR ai_priority IN "
                "('Low','Medium','High','Critical'))"
            )
        )
