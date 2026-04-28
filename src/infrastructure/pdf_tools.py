"""PDF helpers. Wraps pypdf with a crash-proof contract (FR-4.4, FR-7.6, AT-10).

`extract_text` must never raise on bad input — it returns a status enum plus a
human-readable reason so `compare_service` can degrade gracefully.

`merge_pdfs` is the commissioning module's PDF concatenation routine. Same
contract: never raise; non-PDF or unreadable inputs are skipped with a note.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

from src.domain.enums import TextDiffStatus


@dataclass
class MergeResult:
    """Outcome of `merge_pdfs`. `output_path` is None if nothing was merged."""

    output_path: str | None
    merged_count: int
    skipped: list[dict[str, str]] = field(default_factory=list)


def extract_text(path: str | Path) -> tuple[str, TextDiffStatus, str | None]:
    """Best-effort text extraction for compare (FR-4.3).

    Returns (text, status, reason). Never raises:
      - path missing or unreadable → ('', SKIPPED, reason)
      - pypdf error → ('', SKIPPED, reason)
      - zero characters on every page → ('', SKIPPED, 'likely scanned')
      - otherwise → (joined_text, COMPLETED, None)
    """
    p = Path(path)
    if not p.exists():
        return "", TextDiffStatus.SKIPPED, f"File not found: {p.name}"
    if not p.is_file():
        return "", TextDiffStatus.SKIPPED, f"Not a file: {p.name}"

    try:
        reader = PdfReader(str(p))
    except (PdfReadError, OSError, ValueError) as exc:
        return "", TextDiffStatus.SKIPPED, f"Could not read PDF: {exc}"
    except Exception as exc:  # defensive — pypdf raises varied types on malformed input
        return "", TextDiffStatus.SKIPPED, f"Could not read PDF: {exc}"

    pages: list[str] = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception as exc:  # defensive per-page; we skip one bad page, keep going
            pages.append(f"[page extraction failed: {exc}]")

    full_text = "\n".join(pages).strip()
    if not full_text:
        return (
            "",
            TextDiffStatus.SKIPPED,
            "PDF appears to contain no extractable text (likely scanned).",
        )
    return full_text, TextDiffStatus.COMPLETED, None


def merge_pdfs(paths: list[str | Path], out_path: str | Path) -> MergeResult:
    """Concatenate PDF inputs into a single PDF (FR-7.6). Never raises.

    Behaviour:
      * Missing files → skipped with reason 'file not found'.
      * Non-PDF extensions (.docx, .xlsx, .png …) → skipped with reason
        'not a PDF (.<ext>)'.
      * pypdf read errors → skipped with reason 'could not read: <exc>'.
      * If at least one PDF merged successfully, the output file is written
        and `output_path` returned. Otherwise `output_path` is None.
    """
    writer = PdfWriter()
    skipped: list[dict[str, str]] = []
    merged_count = 0

    for raw in paths:
        p = Path(raw)
        if not p.exists() or not p.is_file():
            skipped.append({"file": p.name or str(raw), "reason": "file not found"})
            continue
        if p.suffix.lower() != ".pdf":
            ext = p.suffix or "no extension"
            skipped.append({"file": p.name, "reason": f"not a PDF ({ext})"})
            continue
        try:
            reader = PdfReader(str(p))
            for page in reader.pages:
                writer.add_page(page)
            merged_count += 1
        except (PdfReadError, OSError, ValueError) as exc:
            skipped.append({"file": p.name, "reason": f"could not read: {exc}"})
        except Exception as exc:  # defensive — malformed PDFs raise odd types
            skipped.append({"file": p.name, "reason": f"could not read: {exc}"})

    if merged_count == 0:
        return MergeResult(output_path=None, merged_count=0, skipped=skipped)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with out.open("wb") as fh:
            writer.write(fh)
    except OSError as exc:
        return MergeResult(
            output_path=None,
            merged_count=0,
            skipped=skipped + [{"file": out.name, "reason": f"write failed: {exc}"}],
        )
    return MergeResult(
        output_path=out.as_posix(), merged_count=merged_count, skipped=skipped
    )
