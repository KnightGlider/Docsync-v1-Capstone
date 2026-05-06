"""Safe path resolution under data/ and outputs/. All path construction flows here.

Rule (Playbook §2): no writes outside `data/projects/{project_id}/` or `outputs/`.

Atomic-write primitives (this module) implement the staged-write contract:
files become observable at their final path only after a successful temp+rename
on the same filesystem. Services use these to defer FS mutations until after a
DB transaction commits, so a rolled-back transaction never leaves orphan files
(closes B3/B4/B5 from AUDIT_AND_REMEDIATION.md).
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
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


# ---------------------------------------------------------------------------
# Atomic-write primitives
# ---------------------------------------------------------------------------


def write_bytes_atomic(path: Path, data: bytes) -> None:
    """Write `data` to `path` atomically via temp+rename in the same directory.

    The temp file is created in `path.parent` so `os.replace` is atomic on the
    same filesystem. `os.fsync` is called before rename for power-loss
    durability. If any step fails the temp file is removed and the original
    `path` (if any) is left untouched.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_str = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    tmp = Path(tmp_str)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_text_atomic(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Encode `text` and write atomically. Newlines are not translated."""
    write_bytes_atomic(path, text.encode(encoding))


def copy_file_atomic(source: Path, dest: Path) -> None:
    """Copy `source` to `dest` atomically via copy-to-temp + rename.

    Used for promoting a user-supplied file (e.g. defect photo) into the
    managed tree without exposing `dest` to a partial state if the copy
    fails midway.
    """
    source = Path(source)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_str = tempfile.mkstemp(
        prefix=f".{dest.name}.", suffix=".tmp", dir=str(dest.parent)
    )
    os.close(fd)
    tmp = Path(tmp_str)
    try:
        shutil.copy2(source, tmp)
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


@contextmanager
def staged_writes(final_paths: Sequence[Path]) -> Iterator[dict[Path, Path]]:
    """Allocate one temp sibling per final path; commit all on clean exit.

    Yields a mapping `{final_path: temp_path}`. The caller writes to each
    temp_path. On clean context exit every temp is renamed atomically to its
    final path. On exception every temp is removed.

    Use when several files must become observable as a consistent set
    (e.g. tag-approve writes both a CSV and an HTML report — neither one
    alone reflects a coherent state).

    The renames are sequential, so a partial-batch failure during commit can
    still leave a mixed state (some final paths updated, others not). The
    pre-allocation phase (`mkstemp`) catches disk-full / permissions issues
    before the caller does any DB work.
    """
    paths = [Path(p) for p in final_paths]
    mapping: dict[Path, Path] = {}
    try:
        for fp in paths:
            fp.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_str = tempfile.mkstemp(
                prefix=f".{fp.name}.", suffix=".tmp", dir=str(fp.parent)
            )
            os.close(fd)
            mapping[fp] = Path(tmp_str)
        yield mapping
        for final, tmp in mapping.items():
            os.replace(tmp, final)
    except BaseException:
        for tmp in mapping.values():
            tmp.unlink(missing_ok=True)
        raise


@contextmanager
def staged_directory(final_dir: Path) -> Iterator[Path]:
    """Build a directory in a temp sibling; rename to `final_dir` on success.

    Use when a multi-file output should appear atomically (e.g. commissioning
    pack folder, compare export). `final_dir` MUST NOT already exist —
    `os.replace` on directories does not overwrite on Windows.

    On exception the temp directory is removed and `final_dir` is never
    created.
    """
    final_dir = Path(final_dir)
    final_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(
        tempfile.mkdtemp(
            prefix=f".{final_dir.name}.", suffix=".tmp", dir=str(final_dir.parent)
        )
    )
    try:
        yield tmp
        os.replace(tmp, final_dir)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
