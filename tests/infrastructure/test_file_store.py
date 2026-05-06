"""Tests for atomic-write primitives in src/infrastructure/file_store.py.

These primitives back the staged-write contract used by services to keep the
filesystem and DB consistent across a transaction. The tests cover:
- happy-path write/copy/stage
- failure-mid-write does not leave partial files at the final path
- staged_writes deletes all temps if the with-block raises
- staged_directory deletes the temp tree if the with-block raises
- temp files are siblings of the final path (so rename is same-filesystem)
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from src.infrastructure.file_store import (
    copy_file_atomic,
    staged_directory,
    staged_writes,
    write_bytes_atomic,
    write_text_atomic,
)


# --- write_bytes_atomic ----------------------------------------------------


def test_write_bytes_atomic_writes_full_payload(tmp_path: Path) -> None:
    target = tmp_path / "out" / "payload.bin"
    write_bytes_atomic(target, b"\x00\xff\x10\x20payload")
    assert target.read_bytes() == b"\x00\xff\x10\x20payload"


def test_write_bytes_atomic_overwrites_existing(tmp_path: Path) -> None:
    target = tmp_path / "out.bin"
    target.write_bytes(b"old contents")
    write_bytes_atomic(target, b"new contents")
    assert target.read_bytes() == b"new contents"


def test_write_bytes_atomic_creates_parent_dirs(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b" / "c" / "leaf.bin"
    write_bytes_atomic(target, b"x")
    assert target.exists()
    assert target.read_bytes() == b"x"


def test_write_bytes_atomic_failure_leaves_target_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If os.replace raises, the original target must survive and no .tmp
    sibling must remain."""
    target = tmp_path / "preserved.bin"
    target.write_bytes(b"original")

    def boom(*_a: object, **_kw: object) -> None:
        raise OSError("simulated rename failure")

    monkeypatch.setattr("src.infrastructure.file_store.os.replace", boom)

    with pytest.raises(OSError, match="simulated rename failure"):
        write_bytes_atomic(target, b"replacement")

    assert target.read_bytes() == b"original"
    leftover_temps = list(tmp_path.glob(".preserved.bin.*.tmp"))
    assert leftover_temps == [], f"temp files leaked: {leftover_temps}"


def test_write_bytes_atomic_temp_is_sibling_of_target(tmp_path: Path) -> None:
    """The temp file must live in target.parent so os.replace stays
    same-filesystem (atomic on Windows + Unix)."""
    target = tmp_path / "subdir" / "leaf.bin"
    target.parent.mkdir(parents=True)

    seen_dir: list[str] = []
    real_mkstemp = __import__("tempfile").mkstemp

    def spy(*args: object, **kwargs: object) -> tuple[int, str]:
        seen_dir.append(str(kwargs.get("dir", "")))
        return real_mkstemp(*args, **kwargs)  # type: ignore[arg-type]

    import tempfile as _tempfile

    original = _tempfile.mkstemp
    _tempfile.mkstemp = spy  # type: ignore[assignment]
    try:
        write_bytes_atomic(target, b"x")
    finally:
        _tempfile.mkstemp = original  # type: ignore[assignment]

    assert seen_dir == [str(target.parent)]


# --- write_text_atomic -----------------------------------------------------


def test_write_text_atomic_round_trip(tmp_path: Path) -> None:
    target = tmp_path / "note.txt"
    write_text_atomic(target, "hello — AU dollar $\n")
    assert target.read_text(encoding="utf-8") == "hello — AU dollar $\n"


def test_write_text_atomic_custom_encoding(tmp_path: Path) -> None:
    target = tmp_path / "latin.txt"
    write_text_atomic(target, "café", encoding="latin-1")
    assert target.read_bytes() == "café".encode("latin-1")


# --- copy_file_atomic ------------------------------------------------------


def test_copy_file_atomic_copies_contents(tmp_path: Path) -> None:
    source = tmp_path / "src.dat"
    source.write_bytes(b"copy me")
    dest = tmp_path / "managed" / "dst.dat"
    copy_file_atomic(source, dest)
    assert dest.read_bytes() == b"copy me"
    # source untouched
    assert source.read_bytes() == b"copy me"


def test_copy_file_atomic_failure_does_not_create_dest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "src.dat"
    source.write_bytes(b"copy me")
    dest = tmp_path / "managed" / "dst.dat"

    def boom(*_a: object, **_kw: object) -> None:
        raise OSError("simulated rename failure")

    monkeypatch.setattr("src.infrastructure.file_store.os.replace", boom)

    with pytest.raises(OSError, match="simulated rename failure"):
        copy_file_atomic(source, dest)

    assert not dest.exists()
    leftover_temps = list(dest.parent.glob(".dst.dat.*.tmp"))
    assert leftover_temps == []


# --- staged_writes ---------------------------------------------------------


def test_staged_writes_renames_all_on_clean_exit(tmp_path: Path) -> None:
    csv_path = tmp_path / "out" / "report.csv"
    html_path = tmp_path / "out" / "report.html"
    with staged_writes([csv_path, html_path]) as paths:
        paths[csv_path].write_bytes(b"csv content")
        paths[html_path].write_bytes(b"<html/>")
        # Final paths do not exist yet — only the staging temps do.
        assert not csv_path.exists()
        assert not html_path.exists()
    assert csv_path.read_bytes() == b"csv content"
    assert html_path.read_bytes() == b"<html/>"


def test_staged_writes_overwrites_existing_finals(tmp_path: Path) -> None:
    csv_path = tmp_path / "report.csv"
    csv_path.write_bytes(b"old csv")
    with staged_writes([csv_path]) as paths:
        paths[csv_path].write_bytes(b"new csv")
    assert csv_path.read_bytes() == b"new csv"


def test_staged_writes_rolls_back_temps_on_exception(tmp_path: Path) -> None:
    csv_path = tmp_path / "report.csv"
    html_path = tmp_path / "report.html"
    csv_path.write_bytes(b"old csv")  # pre-existing final must survive

    with pytest.raises(RuntimeError, match="boom"):
        with staged_writes([csv_path, html_path]) as paths:
            paths[csv_path].write_bytes(b"new csv")
            paths[html_path].write_bytes(b"<html/>")
            raise RuntimeError("boom")

    # Pre-existing final survives; new final never appears.
    assert csv_path.read_bytes() == b"old csv"
    assert not html_path.exists()
    # No temp files leaked next to either final.
    assert list(tmp_path.glob(".report.csv.*.tmp")) == []
    assert list(tmp_path.glob(".report.html.*.tmp")) == []


def test_staged_writes_creates_parent_dirs(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b" / "out.txt"
    with staged_writes([target]) as paths:
        paths[target].write_bytes(b"x")
    assert target.read_bytes() == b"x"


# --- staged_directory ------------------------------------------------------


def test_staged_directory_renames_on_clean_exit(tmp_path: Path) -> None:
    final = tmp_path / "outputs" / "pack_abc"
    with staged_directory(final) as staging:
        (staging / "manifest.json").write_text("{}")
        (staging / "drawings").mkdir()
        (staging / "drawings" / "foo.pdf").write_bytes(b"%PDF")
    assert (final / "manifest.json").read_text() == "{}"
    assert (final / "drawings" / "foo.pdf").read_bytes() == b"%PDF"


def test_staged_directory_rolls_back_on_exception(tmp_path: Path) -> None:
    final = tmp_path / "outputs" / "pack_abc"
    with pytest.raises(RuntimeError, match="boom"):
        with staged_directory(final) as staging:
            (staging / "manifest.json").write_text("{}")
            (staging / "x.bin").write_bytes(b"x")
            raise RuntimeError("boom")
    assert not final.exists()
    # No leftover temp directories next to where final would have been.
    leftovers = list((tmp_path / "outputs").glob(".pack_abc.*.tmp"))
    assert leftovers == []


def test_staged_directory_temp_is_sibling_of_final(tmp_path: Path) -> None:
    """Temp dir must live alongside final_dir so the rename is atomic."""
    final = tmp_path / "outputs" / "pack_xyz"
    captured: list[Path] = []
    with staged_directory(final) as staging:
        captured.append(staging)
    assert captured[0].parent == final.parent


def test_staged_directory_fsync_friendly_for_pack_layout(tmp_path: Path) -> None:
    """Smoke test: build a typical commissioning-pack-shaped tree."""
    final = tmp_path / "outputs" / "packs" / "pack_123"
    with staged_directory(final) as staging:
        for sub in ("drawings", "certificates", "tab_reports"):
            (staging / sub).mkdir()
        (staging / "drawings" / "ahu_1.pdf").write_bytes(b"%PDF-1")
        (staging / "certificates" / "cert.pdf").write_bytes(b"%PDF-2")
        (staging / "pack_manifest.json").write_text('{"pack_id":"pack_123"}')
    # All categories visible at final once context exits.
    assert (final / "drawings" / "ahu_1.pdf").read_bytes() == b"%PDF-1"
    assert (final / "certificates" / "cert.pdf").read_bytes() == b"%PDF-2"
    assert (final / "pack_manifest.json").read_text() == '{"pack_id":"pack_123"}'


# --- cross-cutting smoke ----------------------------------------------------


def test_atomic_writes_use_os_replace(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Spy on os.replace to confirm atomic primitives all use it (not Path.rename
    which raises on Windows when the destination exists)."""
    calls: list[tuple[str, str]] = []
    real_replace = os.replace

    def spy(src: str | Path, dst: str | Path) -> None:
        calls.append((str(src), str(dst)))
        real_replace(src, dst)

    monkeypatch.setattr("src.infrastructure.file_store.os.replace", spy)

    target = tmp_path / "x.bin"
    write_bytes_atomic(target, b"a")
    assert any(c[1] == str(target) for c in calls)

    src = tmp_path / "src.bin"
    src.write_bytes(b"b")
    dest = tmp_path / "managed" / "dst.bin"
    copy_file_atomic(src, dest)
    assert any(c[1] == str(dest) for c in calls)
