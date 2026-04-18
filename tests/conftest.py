"""Canonical fixtures for every test. Modelled on Playbook §7.3.

`tmp_env` swaps `src.config.settings` to a per-test tmp dir, resets the engine,
and runs migrations. Tests never touch the real `data/` or `outputs/`.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src import config
from src.config import Settings
from src.persistence.db import reset_engine
from src.persistence.migrations import apply_migrations


@pytest.fixture
def tmp_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data = tmp_path / "data"
    outputs = tmp_path / "outputs"
    (data / "db").mkdir(parents=True)
    (data / "logs").mkdir(parents=True)
    (data / "projects").mkdir(parents=True)
    outputs.mkdir()
    new_settings = Settings(
        app_env="test",
        data_dir=data,
        db_path=data / "db" / "docsync.sqlite",
        outputs_dir=outputs,
        demo_mode=False,
        default_actor="test_actor",
        log_level="INFO",
        business_calendar_country="AU",
    )
    monkeypatch.setattr(config, "settings", new_settings)
    reset_engine()
    apply_migrations()
    yield {"data_dir": data, "outputs_dir": outputs, "root": tmp_path}
    reset_engine()


@pytest.fixture
def project_base_path(tmp_env) -> Path:
    """A valid (existing) directory to use as ProjectCreate.base_path."""
    base = tmp_env["root"] / "site" / "DemoHVAC"
    base.mkdir(parents=True, exist_ok=True)
    return base
