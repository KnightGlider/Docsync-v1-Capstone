"""Idempotent schema application. For MVP this is a single migration step.

Architecture §7.5 — authoritative DDL lives in schema.py; this module just runs
`CREATE TABLE IF NOT EXISTS …` via SQLAlchemy metadata.create_all.
"""

from __future__ import annotations

from sqlalchemy import Engine

from src.persistence.db import get_engine
from src.persistence.schema import metadata


def apply_migrations(engine: Engine | None = None) -> None:
    engine = engine or get_engine()
    metadata.create_all(engine, checkfirst=True)
