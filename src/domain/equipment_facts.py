"""Deterministic HVAC equipment evidence extraction from document text.

This is intentionally conservative. It indexes only real HVAC equipment tags and
values that appear on the same extracted-text line as the tag, so upload-time
indexing does not turn unrelated schematic notes into equipment facts.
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


_EQUIPMENT_TAG_RE = re.compile(
    r"\b(?:AHU|FCU|VAV|CAV|FAN|EF|SF|RAF|OAF|FAHU|MAU|PAC|AC|CU|CHLR|CHILLER|"
    r"CT|PMP|PUMP|CHWP|CWP|HHWP|HEX|HX|EVAP|EVAPORATOR|ERV|HRV|DHU|HUM|"
    r"HUMIDIFIER)(?=[A-Z0-9_/-]*\d)[A-Z0-9]*"
    r"(?:[-_/][A-Z0-9]+)*\b",
    re.IGNORECASE,
)
_AIRFLOW_RE = re.compile(
    r"\b(\d{1,3}(?:,\d{3})*(?:\.\d+)?)\s*(L/S|LPS|M3/S|M³/S|CFM)\b",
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
    return facts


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
    if token in {"EF", "SF", "RAF", "OAF", "FAN"}:
        return "Fan"
    if token in {"PMP", "PUMP", "CHWP", "CWP", "HHWP"}:
        return "Pump"
    if token in {"HUM", "HUMIDIFIER"}:
        return "Humidifier"
    if token in {"HEX", "HX"}:
        return "Heat Exchanger"
    if token in {"CH", "CHLR", "CHILLER"}:
        return "Chiller"
    if token in {"EVAP", "EVAPORATOR"}:
        return "Evaporator"
    return token


def _nearest_flows(
    lines: list[str],
    line_idx: int,
    tag_match: re.Match[str],
    same_line_flows: list[re.Match[str]],
    same_line_tags: list[re.Match[str]],
) -> list[tuple[str, str, str, float]]:
    if same_line_flows:
        chosen = _choose_same_line_flow(tag_match, same_line_flows, same_line_tags)
        if chosen is not None:
            return [_flow_tuple(chosen, lines[line_idx], 0.9)]

    adjacent: list[tuple[int, re.Match[str]]] = []
    for offset in (-1, 1):
        candidate_idx = line_idx + offset
        if candidate_idx < 0 or candidate_idx >= len(lines):
            continue
        candidate = lines[candidate_idx]
        if _EQUIPMENT_TAG_RE.search(candidate):
            continue
        for match in _AIRFLOW_RE.finditer(candidate):
            # Only accept adjacent-line flows that look like a simple
            # tag/value PDF-split continuation. Lines with substantial
            # surrounding text (> 30 chars after removing the flow) are
            # standalone measurements and should not be attributed here.
            remaining = candidate.replace(match.group(0), "", 1).strip()
            if len(remaining) <= 30:
                adjacent.append((candidate_idx, match))
    if len(adjacent) == 1:
        candidate_idx, flow_match = adjacent[0]
        evidence = " ".join(f"{lines[line_idx]} {lines[candidate_idx]}".split())[:320]
        return [_flow_tuple(flow_match, evidence, 0.78)]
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
