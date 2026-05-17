"""Service for generating functional commissioning (CITC) and installation (ITP) sheets."""

from __future__ import annotations

import uuid
from typing import Any

from src.domain.enums import EventType
from src.domain.errors import NotFoundError
from src.domain.models import CitcSheetResult, ItpResult, TagCoverageInfo
from src.infrastructure.citc_attribute_map import get_attribute_for_label
from src.infrastructure.docx_builder import build_citc_docx, build_itp_docx
from src.infrastructure.file_store import output_dir
from src.persistence.db import get_conn
from src.persistence.repositories import projects_get
from src.services import audit_service, canonical_equipment_service


_TAG_PREFIX_TO_TYPE: dict[str, str] = {
    "AHU": "AHU", "FCU": "FCU",
    "EF": "Fan", "SF": "Fan", "RF": "Fan", "FAN": "Fan",
    "CH": "Chiller", "CHR": "Chiller",
    "CT": "CoolingTower", "CWT": "CoolingTower",
    "HEX": "HEX", "LPHW": "HEX",
    "DHU": "DHU", "HUM": "HUM",
    "VAV": "VAV",
    "VRF": "VRF", "VRV": "VRF",
    "P": "Pump",
}


def _match_template(tag: str, sheet_type: str = "CITC") -> dict:
    """Return the BUILTIN_TEMPLATE entry for this tag and sheet type.

    sheet_type: "CITC" returns functional commissioning template.
                "ITP"  returns installation ITP template.
    Falls back to generic ITP template if no specific match found.
    """
    from src.infrastructure.comm_templates_builtin import BUILTIN_TEMPLATES
    tag_upper = tag.upper()
    for prefix in sorted(_TAG_PREFIX_TO_TYPE, key=len, reverse=True):
        if tag_upper.startswith(prefix):
            equip_type = _TAG_PREFIX_TO_TYPE[prefix]
            for tmpl in BUILTIN_TEMPLATES:
                if (
                    tmpl["equipment_type"] == equip_type
                    and tmpl.get("template_type", "CITC") == sheet_type
                ):
                    return tmpl
    # fallback to generic ITP template
    for tmpl in BUILTIN_TEMPLATES:
        if tmpl["equipment_type"] == "ITP":
            return tmpl
    return BUILTIN_TEMPLATES[-1]


def _assign_hold_point(item: dict) -> str:
    """Deterministic hold point per (category, label_keywords)
    Returns one of: "H", "W", "R", "C"
    """
    category = item.get("category", "")
    label_lower = item.get("label", "").lower()
    # Safety interlocks and pressure tests → H (work stops without sign-off)
    if category == "safety":
        if any(k in label_lower for k in ("fire", "smoke", "fdas", "trip")):
            return "H"
        return "W"
    if category == "performance" and any(
        k in label_lower for k in ("volume", "flow", "tab", "pressure test", "leak test")
    ):
        return "H"
    if category == "mechanical" and any(
        k in label_lower for k in ("pressure test", "leak test", "hydraulic", "charged", "evacuated")
    ):
        return "H"
    if category == "certificates":
        return "R"
    if category in ("electrical",):
        return "W" if "ir test" in label_lower else "C"
    if category in ("controls",):
        return "W"
    if category == "performance":
        return "W"
    return "C"


def _get_design_values(project_id: str, tag: str) -> dict[str, str]:
    """Return {attribute: value_string} from canonical values (primary)
    or majority document fact (fallback). Values are raw strings."""
    from src.persistence.repositories import equipment_facts_for_tag
    
    canonical = {
        row.attribute: row.value
        for row in canonical_equipment_service.get_canonical_values(project_id)
        if row.equipment_tag == tag
    }
    if canonical:
        return canonical

    # fallback: majority value from equipment_document_facts
    with get_conn() as conn:
        facts = equipment_facts_for_tag(conn, project_id, tag)
    if not facts:
        return {}
    
    # group by attribute, pick most-common value
    from collections import Counter
    by_attr: dict[str, list[str]] = {}
    for f in facts:
        by_attr.setdefault(f["attribute"], []).append(str(f["value"]))
    return {attr: Counter(vals).most_common(1)[0][0] for attr, vals in by_attr.items()}


def _substitute_expected_values(
    items: list[dict],
    design_values: dict[str, str],
) -> tuple[list[dict], list[str]]:
    """Return (enriched_items, gap_labels).

    Each item dict gets 'expected_value' replaced with the real value where found.
    gap_labels = list of checkpoint labels for measure-type items still missing a value.
    """
    enriched, gaps = [], []
    for item in items:
        item = dict(item)  # shallow copy
        if item.get("checkpoint_type") == "measure":
            match = get_attribute_for_label(item["label"])
            if match:
                attr, fmt = match
                if attr in design_values:
                    item["expected_value"] = fmt.format(value=design_values[attr])
                else:
                    gaps.append(item["label"])
        enriched.append(item)
    return enriched, gaps


def generate_citc_sheets(
    project_id: str,
    equipment_tags: list[str],
    actor: str = "local_user",
) -> CitcSheetResult:
    """Pre-fill CITC commissioning sheets for the selected equipment tags."""
    with get_conn() as conn:
        project = projects_get(conn, project_id)
        if not project:
            raise NotFoundError(f"Project '{project_id}' not found.")
            
    correlation_id = str(uuid.uuid4())
    sheets_data = []
    coverage_infos = []
    total_filled = 0
    total_missing = 0
    
    for tag in equipment_tags:
        template = _match_template(tag, "CITC")
        design_values = _get_design_values(project_id, tag)
        enriched_items, gap_labels = _substitute_expected_values(
            template.get("checkpoints", []), 
            design_values
        )
        
        filled = len([i for i in enriched_items if i.get("checkpoint_type") == "measure" and "expected_value" in i and i["label"] not in gap_labels])
        missing = len(gap_labels)
        
        total_filled += filled
        total_missing += missing
        
        coverage_infos.append(
            TagCoverageInfo(
                tag=tag,
                template_used=template.get("equipment_type", "Unknown"),
                values_filled=filled,
                values_missing=missing,
                gap_labels=gap_labels,
            )
        )
        
        sheets_data.append({
            "tag": tag,
            "template_name": template.get("name", "CITC"),
            "equipment_type": template.get("equipment_type", "Unknown"),
            "header_info": {
                "description": "",
                "manufacturer": "",
                "model": "",
                "location": "",
                "level": "",
            },
            "items": enriched_items,
            "gap_labels": gap_labels,
        })
        
    out_path = output_dir("citc", f"{correlation_id}.docx")
    build_citc_docx(project["name"], sheets_data, out_path)
    
    with get_conn() as conn:
        audit_service.record(
            event_type=EventType.CITC_SHEETS_GENERATE.value,
            project_id=project_id,
            actor=actor,
            payload={
                "tags": equipment_tags,
                "tags_count": len(equipment_tags),
                "total_filled": total_filled,
                "total_missing": total_missing,
            },
            correlation_id=correlation_id,
            conn=conn,
        )
        
    return CitcSheetResult(
        docx_path=str(out_path),
        tags_covered=equipment_tags,
        coverage=coverage_infos,
        total_values_filled=total_filled,
        total_values_missing=total_missing,
    )


def generate_itp(
    project_id: str,
    equipment_tags: list[str],
    actor: str = "local_user",
) -> ItpResult:
    """Generate an ITP document for the selected equipment tags."""
    with get_conn() as conn:
        project = projects_get(conn, project_id)
        if not project:
            raise NotFoundError(f"Project '{project_id}' not found.")
            
    correlation_id = str(uuid.uuid4())
    
    import datetime
    
    itp_data: dict[str, Any] = {
        "project_name": project["name"],
        "generated_at": datetime.datetime.now().isoformat(),
        "tags": []
    }
    
    for tag in equipment_tags:
        template = _match_template(tag, "ITP")
        items = []
        for chk in template.get("checkpoints", []):
            item = dict(chk)
            item["hold_point"] = _assign_hold_point(item)
            items.append(item)
            
        itp_data["tags"].append({
            "tag": tag,
            "template_name": template.get("name", "ITP"),
            "equipment_type": template.get("equipment_type", "Unknown"),
            "items": items,
        })
        
    out_path = output_dir("citc", f"{correlation_id}.docx")
    build_itp_docx(itp_data, out_path)
    
    with get_conn() as conn:
        audit_service.record(
            event_type=EventType.ITP_GENERATE.value,
            project_id=project_id,
            actor=actor,
            payload={
                "tags": equipment_tags,
                "tags_count": len(equipment_tags),
            },
            correlation_id=correlation_id,
            conn=conn,
        )
        
    return ItpResult(
        docx_path=str(out_path),
        tags_covered=equipment_tags,
    )
