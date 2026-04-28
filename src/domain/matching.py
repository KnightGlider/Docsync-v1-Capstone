"""Tag normalisation pipeline + rapidfuzz scoring (SRS §5.3, FR-6.3).

Pure deterministic transforms first. rapidfuzz only kicks in for residual
suggestions. Every emitted Mapping carries a `rule_applied` string so the user
can see WHY a suggestion was made (FR-6.8 / NFR-13).

The pipeline is fully isolated from I/O — service code passes dicts of raw
tags in, gets dataclass Mappings out, and decides what to persist.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from rapidfuzz import fuzz

# Sources are referenced by stable short keys throughout the system.
SOURCE_KEYS: tuple[str, ...] = ("a", "b", "c")

# --- normalisation rules ----------------------------------------------------

_RULE_TRIM = "trim"
_RULE_COLLAPSE_WS = "collapse_whitespace"
_RULE_NORMALIZE_SEP = "normalize_separator"
_RULE_UPPER = "upper"
_RULE_ZERO_PAD = "zero_pad_numeric"
_RULE_STRIP_PUNCT = "strip_trailing_punct"
_RULE_EXACT = "exact_match"


@dataclass(frozen=True)
class NormOpts:
    zero_pad: bool = True
    pad_width: int = 2


@dataclass(frozen=True)
class Mapping:
    from_tag: str
    to_tag: str
    rule_applied: str
    confidence: float
    sources_present: dict[str, bool] = field(default_factory=dict)


def normalise(
    tag: str, opts: NormOpts | None = None
) -> tuple[str, list[str]]:
    """Run the deterministic pipeline. Returns (normalised, rules_applied)."""
    o = opts or NormOpts()
    rules: list[str] = []
    s = tag

    # 1) trim
    trimmed = s.strip()
    if trimmed != s:
        rules.append(_RULE_TRIM)
    s = trimmed

    # 2) collapse internal whitespace to single space
    collapsed = re.sub(r"\s+", " ", s)
    if collapsed != s:
        rules.append(_RULE_COLLAPSE_WS)
    s = collapsed

    # 3) normalise separators: _, internal ., and whitespace runs between
    #    tokens → -. Trailing `.` is left for step 6 to strip.
    converted = re.sub(r"_+|\s+|\.(?=\S)", "-", s)
    converted = re.sub(r"-+", "-", converted).strip("-")
    if converted != s:
        rules.append(_RULE_NORMALIZE_SEP)
    s = converted

    # 4) upper-case
    upped = s.upper()
    if upped != s:
        rules.append(_RULE_UPPER)
    s = upped

    # 5) zero-pad short numeric suffixes per token (configurable; default on)
    if o.zero_pad and s:
        tokens = s.split("-")
        new_tokens = []
        any_padded = False
        for tok in tokens:
            m = re.match(r"^(.*?)(\d+)$", tok)
            if m and 0 < len(m.group(2)) < o.pad_width:
                new_tokens.append(m.group(1) + m.group(2).zfill(o.pad_width))
                any_padded = True
            else:
                new_tokens.append(tok)
        s = "-".join(new_tokens)
        if any_padded:
            rules.append(_RULE_ZERO_PAD)

    # 6) strip trailing punctuation
    stripped = re.sub(r"[.,;:!?]+$", "", s)
    if stripped != s:
        rules.append(_RULE_STRIP_PUNCT)
    s = stripped

    return s, rules


# --- mapping suggestion -----------------------------------------------------


def _build_raw_index(
    tags_by_source: dict[str, Iterable[str]]
) -> dict[str, dict[str, bool]]:
    """Distinct raw tags across all sources; track source presence flags."""
    index: dict[str, dict[str, bool]] = {}
    for source, tags in tags_by_source.items():
        for raw in tags:
            if not raw:
                continue
            if raw not in index:
                index[raw] = {s: False for s in tags_by_source}
            index[raw][source] = True
    return index


def suggest_mappings(
    tags_by_source: dict[str, Iterable[str]],
    threshold: float = 0.88,
    opts: NormOpts | None = None,
) -> list[Mapping]:
    """Generate one suggested mapping per raw tag that needs reconciliation.

    Two passes per FR-6.3:
      * Deterministic — raw → normalised when the pipeline changed anything.
      * Fuzzy — pairs of distinct normalised forms with rapidfuzz
        `token_set_ratio` ≥ threshold (× 100) collapse onto a single canonical.
    """
    raw_index = _build_raw_index(tags_by_source)
    if not raw_index:
        return []

    # Compute (normalised, rules) for every raw tag once.
    normalised: dict[str, tuple[str, list[str]]] = {
        raw: normalise(raw, opts) for raw in raw_index
    }
    norm_to_raws: dict[str, list[str]] = {}
    for raw, (norm, _rules) in normalised.items():
        norm_to_raws.setdefault(norm, []).append(raw)

    seen_pairs: set[tuple[str, str]] = set()
    mappings: list[Mapping] = []

    # Deterministic pass: raw tags that don't equal their normalised form.
    for raw, (norm, rules) in normalised.items():
        if raw == norm:
            continue
        rule = ",".join(rules) if rules else _RULE_EXACT
        mappings.append(
            Mapping(
                from_tag=raw,
                to_tag=norm,
                rule_applied=rule,
                confidence=1.0,
                sources_present=dict(raw_index[raw]),
            )
        )
        seen_pairs.add((raw, norm))

    # Fuzzy pass: distinct normalised forms with high similarity collapse onto
    # the lexicographically-larger canonical (stable, easy to test).
    norm_keys = sorted(norm_to_raws.keys())
    for i, a in enumerate(norm_keys):
        for b in norm_keys[i + 1 :]:
            score = fuzz.token_set_ratio(a, b) / 100.0
            if score < threshold:
                continue
            canonical, source_norm = (b, a) if a < b else (a, b)
            for raw in norm_to_raws[source_norm]:
                if (raw, canonical) in seen_pairs:
                    continue
                if raw == canonical:
                    continue
                rule = f"similarity={score:.2f}"
                mappings.append(
                    Mapping(
                        from_tag=raw,
                        to_tag=canonical,
                        rule_applied=rule,
                        confidence=score,
                        sources_present=dict(raw_index[raw]),
                    )
                )
                seen_pairs.add((raw, canonical))

    return mappings


def count_missing(tags_by_source: dict[str, Iterable[str]]) -> int:
    """Tags that appear in some sources but not others (FR-6.1).

    Counted on normalised forms so case/pad differences are reconciled first.
    """
    norm_index: dict[str, set[str]] = {}
    for source, tags in tags_by_source.items():
        for raw in tags:
            if not raw:
                continue
            norm, _ = normalise(raw)
            norm_index.setdefault(norm, set()).add(source)
    sources = set(tags_by_source.keys())
    return sum(1 for present in norm_index.values() if present != sources)


def count_duplicates(tags_by_source: dict[str, Iterable[str]]) -> int:
    """Distinct raw forms that collapse to the same normalised tag (FR-6.2)."""
    norm_index: dict[str, set[str]] = {}
    for tags in tags_by_source.values():
        for raw in tags:
            if not raw:
                continue
            norm, _ = normalise(raw)
            norm_index.setdefault(norm, set()).add(raw)
    return sum(1 for variants in norm_index.values() if len(variants) > 1)
