"""Deterministic HVAC equipment evidence extraction from document text.

This is intentionally conservative. It indexes only real HVAC equipment tags and
values that appear on the same extracted-text line as the tag, or within a small
window below it (drawings often render as tag → model number → airflow over
three lines after PDF text extraction).
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ExtractedEquipmentFact:
    equipment_tag: str
    equipment_type: str
    attribute: str
    value: str
    unit: str | None
    evidence: str
    confidence: float


# Equipment tag prefixes — covers the full range of common Australian HVAC tags.
# Keep sorted by token length (longest first) so the alternation matches greedily.
_EQUIPMENT_TAG_RE = re.compile(
    r"\b(?:"
    # AHU variants
    r"CAHU|FAHU|DOAS|MAU|AHU|PAU|"
    # Fan / exhaust
    r"KMUF|KMU|KEF|GEF|FAHU|SAF|CAF|PAF|"
    r"OAF|RAF|SF|EF|FAN|ERV|HRV|"
    # Terminal / coil units
    r"FCU|PAC|CUH|FWC|PTAC|PTHP|WSHP|ASHP|"
    # Volume boxes
    r"VAV|CAV|"
    # Refrigerant / split systems
    r"VRF|IDU|ODU|RTU|SC|SS|DX|"
    # Chillers / cooling towers / pumps
    r"CHILLER|CHLR|CT|CWP|CHWP|HHWP|PUMP|PMP|"
    # Heat exchange / evaporators
    r"EVAPORATOR|EVAP|HEX|HX|"
    # Humidity / dehumidify
    r"HUMIDIFIER|HUM|DHU|"
    # General
    r"AC|CU"
    r")(?=[A-Z0-9_/-]*\d)[A-Z0-9]*"
    r"(?:[-_/][A-Z0-9]+)*\b",
    re.IGNORECASE,
)

_AIRFLOW_RE = re.compile(
    r"\b((?:\d{1,4}(?:,\d{3})*|\d{5,6})(?:\.\d+)?)\s*(L/S|LPS|M3/S|M³/S|CFM)\b",
    re.IGNORECASE,
)

# Model/catalogue number pattern: 1-5 letters + 3+ digits + optional alphanumeric
# suffix + optional /digits.  Matches AP0804CP6/20, BFA0632GP6/11, etc.
# Must NOT match things that look like equipment tags (caught by _EQUIPMENT_TAG_RE).
_MODEL_RE = re.compile(
    r"\b([A-Z]{1,5}\d{3,}[A-Z0-9]{0,10}(?:/\d{1,4})?)\b",
    re.IGNORECASE,
)


def extract_equipment_facts(
    text: str, *, document_kind: str | None = None
) -> list[ExtractedEquipmentFact]:
    """Return visible equipment facts from extracted document text."""
    if not text:
        return []
    kind = document_kind or "generic"
    lines = [line.strip() for line in text.splitlines()]
    facts: list[ExtractedEquipmentFact] = []
    seen: set[tuple[str, str, str, str | None]] = set()
    for idx, line in enumerate(lines):
        if not line:
            continue
        tag_matches = list(_EQUIPMENT_TAG_RE.finditer(line))
        if not tag_matches:
            continue
        evidence = " ".join(line.split())[:320]
        flows = list(_AIRFLOW_RE.finditer(line))
        for tag_match in tag_matches:
            tag = _clean_tag(tag_match.group(0))
            _append_fact(
                facts,
                seen,
                ExtractedEquipmentFact(
                    equipment_tag=tag,
                    equipment_type=_equipment_type(tag),
                    attribute="mentioned",
                    value="present",
                    unit=None,
                    evidence=evidence,
                    confidence=0.94,
                ),
            )
            for value, unit, flow_evidence, confidence in _nearest_flows(
                lines,
                idx,
                tag_match,
                flows,
                tag_matches,
            ):
                _append_fact(
                    facts,
                    seen,
                    ExtractedEquipmentFact(
                        equipment_tag=tag,
                        equipment_type=_equipment_type(tag),
                        attribute=_flow_attribute(kind),
                        value=value,
                        unit=unit,
                        evidence=flow_evidence,
                        confidence=confidence,
                    ),
                )
            # Model number: same line first, then adjacent lines (before the
            # next tag or airflow line — drawings often put model on line+1).
            _extract_model_numbers(facts, seen, lines, idx, tag, evidence)
    return facts


def _extract_model_numbers(
    facts: list[ExtractedEquipmentFact],
    seen: set[tuple[str, str, str, str | None]],
    lines: list[str],
    tag_line_idx: int,
    tag: str,
    tag_line_evidence: str,
) -> None:
    """Extract model/catalogue numbers from the tag line or the next 2 lines."""
    equip_type = _equipment_type(tag)
    search_range = [(tag_line_idx, tag_line_evidence)]
    for offset in (1, 2):
        adj_idx = tag_line_idx + offset
        if adj_idx >= len(lines):
            break
        adj = lines[adj_idx].strip()
        if not adj or _EQUIPMENT_TAG_RE.search(adj) or _AIRFLOW_RE.search(adj):
            break
        search_range.append((adj_idx, adj[:120]))

    for line_idx, evid in search_range:
        for model_match in _MODEL_RE.finditer(lines[line_idx]):
            model_str = model_match.group(1).upper()
            # Skip strings that are themselves equipment tags
            if _EQUIPMENT_TAG_RE.fullmatch(model_str):
                continue
            # Skip very short strings (e.g. "L03", "01") — they're tag segments
            if len(model_str) < 6:
                continue
            _append_fact(
                facts,
                seen,
                ExtractedEquipmentFact(
                    equipment_tag=tag,
                    equipment_type=equip_type,
                    attribute="model_no",
                    value=model_str,
                    unit=None,
                    evidence=evid,
                    confidence=0.72,
                ),
            )


def _append_fact(
    facts: list[ExtractedEquipmentFact],
    seen: set[tuple[str, str, str, str | None]],
    fact: ExtractedEquipmentFact,
) -> None:
    key = (fact.equipment_tag, fact.attribute, fact.value, fact.unit)
    if key in seen:
        return
    seen.add(key)
    facts.append(fact)


def _clean_tag(raw: str) -> str:
    return raw.strip(".,;:()[]{}").upper().replace("_", "-")


def _equipment_type(tag: str) -> str:
    token = tag.split("-", 1)[0].upper()
    _type_map = {
        "AHU": "AHU", "CAHU": "AHU", "FAHU": "AHU", "MAU": "AHU",
        "DOAS": "AHU", "PAU": "AHU",
        "FCU": "FCU", "FWC": "FCU", "CUH": "Cabinet Unit Heater",
        "PTAC": "PTAC", "PTHP": "PTHP",
        "VAV": "VAV box", "CAV": "CAV box",
        "EF": "Fan", "GEF": "Fan", "KEF": "Fan", "KMUF": "Fan",
        "KMU": "Fan", "SAF": "Fan", "CAF": "Fan", "PAF": "Fan",
        "SF": "Fan", "RAF": "Fan", "OAF": "Fan", "FAN": "Fan",
        "ERV": "ERV", "HRV": "HRV",
        "RTU": "Rooftop Unit",
        "VRF": "VRF", "IDU": "VRF Indoor", "ODU": "VRF Outdoor",
        "SC": "Split System", "SS": "Split System", "DX": "DX Unit",
        "WSHP": "Water Source HP", "ASHP": "Air Source HP",
        "PMP": "Pump", "PUMP": "Pump", "CHWP": "Pump",
        "CWP": "Pump", "HHWP": "Pump",
        "HUM": "Humidifier", "HUMIDIFIER": "Humidifier", "DHU": "Dehumidifier",
        "HEX": "Heat Exchanger", "HX": "Heat Exchanger",
        "CH": "Chiller", "CHLR": "Chiller", "CHILLER": "Chiller",
        "CT": "Cooling Tower",
        "EVAP": "Evaporator", "EVAPORATOR": "Evaporator",
        "PAC": "Package AC", "AC": "Air Conditioner", "CU": "Condensing Unit",
    }
    return _type_map.get(token, token)


def _nearest_flows(
    lines: list[str],
    line_idx: int,
    tag_match: re.Match[str],
    same_line_flows: list[re.Match[str]],
    same_line_tags: list[re.Match[str]],
) -> list[tuple[str, str, str, float]]:
    """Find the airflow value closest to this tag.

    Strategy:
    1. Same line — best case, high confidence.
    2. Ambiguity check: if flows exist on BOTH the line before AND the line
       immediately after the tag, we cannot confidently attribute either →
       return nothing (preserves the original conservative guarantee).
    3. Forward +1 — standard adjacent attribution (≤30 char residual, same
       limit as before so "350 L/s on the next line ..." still fails).
    4. Forward +2, +3 — extended for schematic drawings where PDF extraction
       yields tag → model-number → airflow over three lines.  Uses a tighter
       50-char residual; by the time we reach +2 the intermediate line was
       already model-number-only (no airflow match), so this only fires for
       genuinely standalone flow lines.
    5. Backward −1 — for schedules where the flow label sits above the tag.
    """
    if same_line_flows:
        chosen = _choose_same_line_flow(tag_match, same_line_flows, same_line_tags)
        if chosen is not None:
            return [_flow_tuple(chosen, lines[line_idx], 0.9)]

    def _flow_on_line(candidate_line: str, max_residual: int) -> re.Match[str] | None:
        """Return first airflow match on a line if its residual text is short enough."""
        if not candidate_line or _EQUIPMENT_TAG_RE.search(candidate_line):
            return None
        for m in _AIRFLOW_RE.finditer(candidate_line):
            if len(candidate_line.replace(m.group(0), "", 1).strip()) <= max_residual:
                return m
        return None

    # Gather backward −1 and forward +1 candidates for ambiguity detection
    back_line = lines[line_idx - 1].strip() if line_idx > 0 else ""
    fwd1_line = lines[line_idx + 1].strip() if line_idx + 1 < len(lines) else ""

    back_match = _flow_on_line(back_line, 30)
    fwd1_match = _flow_on_line(fwd1_line, 30)

    # Ambiguous: flows bracket the tag on both immediately adjacent lines
    if back_match is not None and fwd1_match is not None:
        return []

    # Unambiguous forward +1
    if fwd1_match is not None:
        evidence = " ".join(f"{lines[line_idx]} {fwd1_line}".split())[:320]
        return [_flow_tuple(fwd1_match, evidence, 0.82)]

    # Extended forward +2, +3 — schematic drawing layout:
    # tag line → model-number line → airflow line
    for offset in range(2, 4):
        candidate_idx = line_idx + offset
        if candidate_idx >= len(lines):
            break
        candidate = lines[candidate_idx].strip()
        if not candidate:
            continue
        if _EQUIPMENT_TAG_RE.search(candidate):
            break  # entered the next tag's territory
        m = _flow_on_line(candidate, 50)
        if m is not None:
            evidence = " ".join(f"{lines[line_idx]} {candidate}".split())[:320]
            return [_flow_tuple(m, evidence, 0.68)]

    # Unambiguous backward −1
    if back_match is not None:
        evidence = " ".join(f"{back_line} {lines[line_idx]}".split())[:320]
        return [_flow_tuple(back_match, evidence, 0.78)]

    return []


def _choose_same_line_flow(
    tag_match: re.Match[str],
    flows: list[re.Match[str]],
    tags: list[re.Match[str]],
) -> re.Match[str] | None:
    if len(tags) == len(flows) and len(tags) > 1:
        ordered_tags = sorted(tags, key=lambda match: match.start())
        ordered_flows = sorted(flows, key=lambda match: match.start())
        for idx, candidate in enumerate(ordered_tags):
            if candidate.start() == tag_match.start() and candidate.end() == tag_match.end():
                return ordered_flows[idx]
    nearby = [
        (
            0 if flow.start() >= tag_match.end() else 1,
            min(abs(flow.start() - tag_match.end()), abs(tag_match.start() - flow.end())),
            flow,
        )
        for flow in flows
        if min(abs(flow.start() - tag_match.end()), abs(tag_match.start() - flow.end())) <= 90
    ]
    if not nearby:
        return None
    return sorted(nearby, key=lambda item: (item[0], item[1]))[0][2]


def _flow_tuple(match: re.Match[str], evidence: str, confidence: float) -> tuple[str, str, str, float]:
    unit = match.group(2).upper().replace("LPS", "L/S")
    return (_normalise_number(match.group(1)), unit, " ".join(evidence.split())[:320], confidence)


def _flow_attribute(document_kind: str) -> str:
    if document_kind == "water_schematic":
        return "water_flow"
    return "airflow"


def _normalise_number(raw: str) -> str:
    return raw.replace(",", "")
