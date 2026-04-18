"""Safe path resolution under data/ and outputs/. All path construction flows here.

Rule (Playbook §2): no writes outside `data/projects/{project_id}/` or `outputs/`.
"""

from __future__ import annotations

from pathlib import Path

from src import config


def data_root() -> Path:
    return Path(config.settings.data_dir)


def outputs_root() -> Path:
    return Path(config.settings.outputs_dir)


def project_dir(project_id: str) -> Path:
    """Folder that holds managed copies of files for a project."""
    return data_root() / "projects" / project_id


def uploads_dir(project_id: str) -> Path:
    return project_dir(project_id) / "uploads"


def archive_dir(project_id: str) -> Path:
    """Rule: never delete user-supplied files; move them here instead."""
    return project_dir(project_id) / "_archive"


def output_dir(kind: str, run_id: str) -> Path:
    """Run-scoped output folder, e.g. outputs/tags/tag_01HZX.../"""
    return outputs_root() / kind / run_id


def snapshot_dir(kind: str, run_id: str, iso_timestamp: str) -> Path:
    """Snapshot taken before overwriting an output, per Playbook rule 8."""
    return output_dir(kind, run_id) / "snapshots" / iso_timestamp


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path
