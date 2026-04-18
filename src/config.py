"""Settings loader. Reads from process env with sensible defaults.

Environment variables override values from .env.example. No secret handling here.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_path(name: str, default: str) -> Path:
    return Path(os.getenv(name, default))


@dataclass(frozen=True)
class Settings:
    app_env: str
    data_dir: Path
    db_path: Path
    outputs_dir: Path
    demo_mode: bool
    default_actor: str
    log_level: str
    business_calendar_country: str


def load_settings() -> Settings:
    return Settings(
        app_env=os.getenv("APP_ENV", "local"),
        data_dir=_env_path("DATA_DIR", "data"),
        db_path=_env_path("DB_PATH", "data/db/docsync.sqlite"),
        outputs_dir=_env_path("OUTPUTS_DIR", "outputs"),
        demo_mode=_env_bool("DEMO_MODE", False),
        default_actor=os.getenv("DEFAULT_ACTOR", "local_user"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        business_calendar_country=os.getenv("BUSINESS_CALENDAR_COUNTRY", "AU"),
    )


settings = load_settings()
