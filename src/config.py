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
    local_ai_enabled: bool = False
    local_ai_base_url: str = "http://localhost:11434"
    local_ai_model: str = "gemma4:e4b"
    local_ai_timeout_seconds: float = 45.0
    # AI backend selection: "ollama" | "anthropic" | "gemini"
    ai_backend: str = "ollama"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-4-7"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-1.5-flash"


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
        local_ai_enabled=_env_bool("LOCAL_AI_ENABLED", False),
        local_ai_base_url=os.getenv(
            "LOCAL_AI_BASE_URL", "http://localhost:11434"
        ),
        local_ai_model=os.getenv("LOCAL_AI_MODEL", "gemma4:e4b"),
        local_ai_timeout_seconds=float(
            os.getenv("LOCAL_AI_TIMEOUT_SECONDS") or "45"
        ),
        ai_backend=os.getenv("AI_BACKEND", "ollama"),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
        anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-opus-4-7"),
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-1.5-flash"),
    )


settings = load_settings()


# ── User-preference persistence ───────────────────────────────────────────────

def _prefs_path(data_dir: "Path | str | None" = None) -> Path:
    d = Path(data_dir) if data_dir else settings.data_dir
    return d / "user_settings.json"


def load_user_prefs(data_dir: "Path | str | None" = None) -> dict:
    """Return the persisted user preferences dict, or {} if not yet saved."""
    import json as _json
    p = _prefs_path(data_dir)
    try:
        return _json.loads(p.read_text()) if p.exists() else {}
    except Exception:
        return {}


def save_user_pref(key: str, value: str, data_dir: "Path | str | None" = None) -> None:
    """Persist a single preference key=value and reload the global settings."""
    import json as _json
    global settings
    p = _prefs_path(data_dir)
    try:
        prefs: dict = _json.loads(p.read_text()) if p.exists() else {}
    except Exception:
        prefs = {}
    prefs[key] = value
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(_json.dumps(prefs, indent=2))
    # Apply to os.environ so load_settings() picks it up
    os.environ[key] = value
    settings = load_settings()


def apply_user_prefs(data_dir: "Path | str | None" = None) -> None:
    """Load persisted prefs and apply to os.environ + reload settings.

    Call once at app startup so model choices survive restarts without
    requiring the user to set environment variables manually.
    """
    global settings
    prefs = load_user_prefs(data_dir)
    changed = False
    for key, value in prefs.items():
        if os.environ.get(key) != str(value):
            os.environ[key] = str(value)
            changed = True
    if changed:
        settings = load_settings()
