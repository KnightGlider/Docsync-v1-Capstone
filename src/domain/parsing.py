"""Filename parser — SRS §5.2, FR-2.3.

Best-effort extraction of level / discipline / revision / title / issue-date /
equipment-tag from construction-drawing filenames. Token-order-tolerant: the
parser splits on `-`, `_`, `.`, or whitespace, classifies each token against
ordered regex patterns (first match wins), and returns everything left over as
the joined title.

`meta_confidence`:
    high    — revision + (level OR discipline) recognised.
    medium  — at least one structured field recognised.
    low     — only a title could be derived.
    none    — empty / unparseable input.

`family_id_suggested` is the filename stem minus any recognised revision token
(FR-3.2).
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import PurePath
from typing import Literal

from src.domain.models import ParsedFilename

Confidence = Literal["high", "medium", "low", "none"]


_LEVEL_RE = re.compile(r"^(?:L|LVL|LEVEL)[- ]?(\d{1,2}|G|GF|B\d?|M|R|RF)$", re.IGNORECASE)
_REV_RE = re.compile(
    r"^REV(?:ISION)?[- ]?([A-Z0-9]{1,3})$|^R([A-Z]|\d{1,2})$",
    re.IGNORECASE,
)
_DISCIPLINES = {
    "HVAC", "MECH", "MECHANICAL", "ELEC", "ELECTRICAL", "HYD", "HYDRAULIC",
    "FIRE", "FP", "ARCH", "ARCHITECTURAL", "STRUCT", "STRUCTURAL",
    "CIVIL", "COMMS", "BMS", "CTRL", "PLUMB", "PLUMBING",
}
# Pre-split patterns: applied to the whole stem before tokenisation so that
# hyphen-containing values (ISO dates, equipment tags) survive intact.
_DATE_STEM_RE = re.compile(r"(?<![A-Za-z0-9])(\d{4})-(\d{2})-(\d{2})(?![A-Za-z0-9])")
_TAG_STEM_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Z]{2,5}-L?\d{1,3}-\d{1,3})(?![A-Za-z0-9])"
)
_BRACKET_REV_STEM_RE = re.compile(
    r"(?:(?<=[\d\s._-])|^)[\[(]([A-Z0-9]{1,3})[\])](?=(?:[\s._-]|$))",
    re.IGNORECASE,
)


def _normalise_rev(token: str) -> str:
    """'revB' → 'RevB', 'revision01' → 'Rev01', 'rB' → 'RevB'."""
    m = re.match(r"^REV(?:ISION)?[- ]?([A-Z0-9]{1,3})$", token, re.IGNORECASE)
    if m:
        return f"Rev{m.group(1).upper()}"
    m = re.match(r"^R([A-Z]|\d{1,2})$", token, re.IGNORECASE)
    if m:
        return f"Rev{m.group(1).upper()}"
    return token


def _normalise_level(token: str) -> str:
    m = _LEVEL_RE.match(token)
    if not m:
        return token
    suffix = m.group(1).upper()
    if suffix.isdigit():
        return f"L{int(suffix)}"
    return f"L{suffix}"


def parse_filename(name: str) -> tuple[ParsedFilename, Confidence]:
    """Parse a construction-drawing filename.

    Returns (ParsedFilename, confidence). Unknown fields are `None`.
    """
    if not name or not name.strip():
        return ParsedFilename(), "none"

    stem = PurePath(name).stem

    # Pre-extract hyphen-containing patterns so the split doesn't shred them.
    issue_date: date | None = None
    equipment_tag: str | None = None

    if dm := _DATE_STEM_RE.search(stem):
        try:
            issue_date = date(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)))
            stem = stem[: dm.start()] + stem[dm.end() :]
        except ValueError:
            pass

    if tm := _TAG_STEM_RE.search(stem.upper()):
        # Use upper-cased stem for the search but preserve positional slice in original.
        start, end = tm.span()
        equipment_tag = stem[start:end].upper()
        stem = stem[:start] + stem[end:]

    revision: str | None = None
    if rm := _BRACKET_REV_STEM_RE.search(stem):
        revision = f"Rev{rm.group(1).upper()}"
        stem = stem[: rm.start()] + stem[rm.end() :]

    # Clean up stranded separators left by removals.
    stem = re.sub(r"[-_. ]{2,}", "-", stem).strip("-_. ")

    tokens = [t for t in re.split(r"[-_. ]+", stem) if t]
    if not tokens and not (issue_date or equipment_tag):
        return ParsedFilename(), "none"

    level: str | None = None
    discipline: str | None = None
    title_tokens: list[str] = []
    non_rev_tokens: list[str] = []  # drives family_id suggestion

    skip_next = False
    for idx, tok in enumerate(tokens):
        if skip_next:
            skip_next = False
            continue
        if revision is None and _REV_RE.match(tok):
            revision = _normalise_rev(tok)
            continue
        if (
            revision is None
            and tok.upper() in {"REV", "REVISION"}
            and len(tokens) > idx + 1
        ):
            nxt = tokens[idx + 1]
            if re.fullmatch(r"[A-Z0-9]{1,3}", nxt, re.IGNORECASE):
                revision = f"Rev{nxt.upper()}"
                skip_next = True
                continue

        non_rev_tokens.append(tok)

        if level is None and _LEVEL_RE.match(tok):
            level = _normalise_level(tok)
            continue
        if discipline is None and tok.upper() in _DISCIPLINES:
            discipline = tok.upper()
            continue

        title_tokens.append(tok)

    title = " ".join(title_tokens) if title_tokens else None
    family_id_suggested = "-".join(non_rev_tokens) if non_rev_tokens else None

    parsed = ParsedFilename(
        level=level,
        discipline=discipline,
        revision=revision,
        title=title,
        family_id_suggested=family_id_suggested,
        issue_date=issue_date,
        equipment_tag=equipment_tag,
    )

    if revision and (level or discipline):
        confidence: Confidence = "high"
    elif revision or level or discipline or issue_date or equipment_tag:
        confidence = "medium"
    elif title:
        confidence = "low"
    else:
        confidence = "none"

    return parsed, confidence
