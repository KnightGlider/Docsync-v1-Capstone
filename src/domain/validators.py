"""Stateless validators used by services. Each raises an AppError subclass on failure.

Rules are authoritative per SRS §5.4 (VR-*).
"""

from __future__ import annotations

from pathlib import Path

from src.domain.errors import InvalidPathError, ValidationError

MAX_PROJECT_NAME_LEN = 120


def validate_project_name(name: str) -> str:
    """VR-P1 — non-empty, ≤ 120 chars. Trims surrounding whitespace."""
    if name is None:
        raise ValidationError("Project name is required.", {"field": "name"})
    cleaned = name.strip()
    if not cleaned:
        raise ValidationError("Project name cannot be blank.", {"field": "name"})
    if len(cleaned) > MAX_PROJECT_NAME_LEN:
        raise ValidationError(
            f"Project name must be {MAX_PROJECT_NAME_LEN} characters or fewer.",
            {"field": "name"},
        )
    return cleaned


def validate_base_path(raw: str) -> Path:
    """VR-P2 — base_path exists and is a directory."""
    if not raw or not raw.strip():
        raise ValidationError("Base path is required.", {"field": "base_path"})
    path = Path(raw).expanduser()
    if not path.exists():
        raise InvalidPathError(
            f"Base path does not exist: {raw}",
            {"field": "base_path"},
        )
    if not path.is_dir():
        raise InvalidPathError(
            f"Base path is not a directory: {raw}",
            {"field": "base_path"},
        )
    return path
