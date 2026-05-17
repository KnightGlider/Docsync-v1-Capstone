# CITC / ITP AI Sheet Generator — Task Delegation

**Project:** DocSync Scheduler (HVAC commissioning document management app)  
**Feature:** AI-assisted pre-filling of CITC (functional commissioning) and ITP (installation test plan) sheets  
**Assigned to:** Antigravity + Codex  
**Date created:** 2026-05-12  

---

## Context for all agents

This is a Python/Streamlit app for HVAC project document control. The stack is:

- **Backend:** Python 3.13, SQLite via SQLAlchemy, Pydantic, `python-docx`
- **Frontend:** Streamlit (all UI in `src/ui/`)
- **AI:** Local Ollama (Gemma model) via `src/services/ai_workflow_service.py`
- **Existing patterns to follow:**
  - Services use `get_conn()` context manager + `audit_service.record(..., conn=conn)` in the same transaction
  - AI tasks are in `AiWorkflowTask` StrEnum → strict JSON prompt → tolerant parser function
  - Domain models are Pydantic `BaseModel` in `src/domain/models.py`
  - New event types added to `src/domain/enums.py` `EventType` StrEnum
  - No new Python dependencies — `python-docx` is already in `requirements.txt`

**Read these files before starting:**
- `CLAUDE.md` — project decisions and module status
- `src/infrastructure/comm_templates_builtin.py` — all CITC/ITP template data (AHU, FCU, Chiller, VAV, etc.)
- `src/services/commissioning_service.py` — existing commissioning service (do not break)
- `src/services/canonical_equipment_service.py` — `get_canonical_values()`, `get_open_conflicts()`
- `src/services/ai_workflow_service.py` — existing AI task pattern to follow exactly
- `src/domain/models.py` — existing Pydantic models
- `src/domain/enums.py` — existing EventType values

**Run before and after your changes:**
```bash
pytest tests/ -x -q
```
All 407 tests must stay green. Add new tests targeting ≥ 80% line coverage on new files.

---

## Document types clarification

| Document | What it is | Who fills it |
|----------|-----------|--------------|
| **ITP** (Inspection & Test Plan) | Installation checklist — *was it physically installed correctly?* E.g.: seismic restraint fitted, ductwork connected, pipework pressure tested, system charged | Contractor during installation |
| **CITC** (Commissioning, Inspection, Testing & Commissioning) | Functional checklist — *does it work as designed?* E.g.: fire trip operates, measured airflow = design value, BMS points respond, safety interlocks trip | Commissioning engineer on-site |

The built-in templates in `comm_templates_builtin.py` encode this distinction via `checkpoint_type`:
- `"pass_fail"` → install/functional binary check
- `"measure"` → functional test with a design value and a measured value to record
- `"comment_only"` → certificate/document attachment record

---

## Task A: Antigravity — Core service + DOCX infrastructure

### A1 — New file: `src/infrastructure/citc_attribute_map.py`

Create a mapping from checkpoint label fragments to canonical attribute names. This is the bridge between the built-in template checklist items and the `equipment_canonical_values` table.

```python
"""Maps checklist checkpoint label substrings to canonical equipment attributes.

Used by citc_service._substitute_expected_values() to replace generic
"Per schedule ± 10 %" placeholders with real project values.
"""

from __future__ import annotations

# (lowercase_label_substring, canonical_attribute_name, format_template)
# First match wins. format_template uses {value} placeholder.
CHECKPOINT_TO_ATTRIBUTE: list[tuple[str, str, str]] = [
    ("supply air total volume",    "supply_air_flow",       "{value} L/s ± 10 %"),
    ("return air total volume",    "return_air_flow",       "{value} L/s ± 10 %"),
    ("supply air volume",          "supply_air_flow",       "{value} L/s ± 10 %"),
    ("measured airflow volume",    "supply_air_flow",       "{value} L/s ± 10 %"),
    ("measured supply airflow at maximum", "supply_air_flow_max", "{value} L/s ± 10 %"),
    ("measured supply airflow at minimum", "supply_air_flow_min", "{value} L/s ± 10 %"),
    ("maximum airflow setpoint",   "supply_air_flow_max",   "{value} L/s"),
    ("minimum airflow setpoint",   "supply_air_flow_min",   "{value} L/s"),
    ("chw flow rate",              "water_flow",            "{value} L/s ± 5 %"),
    ("cw flow rate",               "water_flow",            "{value} L/s ± 5 %"),
    ("measured flow rate",         "water_flow",            "{value} L/s ± 5 %"),
    ("primary flow rate",          "water_flow",            "{value} L/s ± 5 %"),
    ("secondary flow rate",        "water_flow_secondary",  "{value} L/s ± 5 %"),
    ("chilled water supply setpoint",    "chw_supply_temp", "{value} °C"),
    ("leaving chw temperature",    "chw_supply_temp",       "{value} °C"),
    ("measured leaving chw",       "chw_supply_temp",       "{value} °C"),
    ("entering chw temperature",   "chw_return_temp",       "{value} °C"),
    ("supply air temperature",     "supply_air_temp",       "{value} °C"),
    ("moisture removal rate",      "moisture_removal",      "{value} litres/hr"),
    ("output at full demand",      "steam_output",          "{value} kg/hr"),
    ("measured leaving primary",   "hex_primary_leaving",   "{value} °C"),
    ("measured leaving secondary", "hex_secondary_leaving", "{value} °C"),
]


def get_attribute_for_label(label: str) -> tuple[str, str] | None:
    """Return (canonical_attr, format_template) for a checklist label, or None."""
    lower = label.lower()
    for fragment, attr, fmt in CHECKPOINT_TO_ATTRIBUTE:
        if fragment in lower:
            return attr, fmt
    return None
```

### A2 — New file: `src/services/citc_service.py`

Implement these public functions:

```python
def generate_citc_sheets(
    project_id: str,
    equipment_tags: list[str],
    actor: str = "local_user",
) -> CitcSheetResult:
    """Pre-fill CITC commissioning sheets for the selected equipment tags.

    For each tag:
      1. Match tag prefix to built-in template (AHU-* → AHU template, etc.)
      2. Pull canonical design values for that tag from canonical_equipment_service
      3. Substitute real values into template `expected_value` fields
      4. Flag any measure-type checkpoints where no value was found (gap)
      5. Generate a DOCX with one section per tag
      6. Emit CITC_SHEETS_GENERATE audit event

    Returns CitcSheetResult with DOCX path + per-tag coverage stats.
    Draft-only — never writes to equipment or commissioning tables.
    """
```

```python
def generate_itp(
    project_id: str,
    equipment_tags: list[str],
    actor: str = "local_user",
) -> ItpResult:
    """Generate an ITP document for the selected equipment tags.

    For each tag:
      1. Match tag prefix to built-in template
      2. Apply deterministic hold point rules per checkpoint category
      3. Generate DOCX with ITP activity table per tag + sign-off columns
      4. Emit ITP_GENERATE audit event

    Returns ItpResult with DOCX path.
    """
```

**Important — `template_type` field:**

All ITP templates in `comm_templates_builtin.py` now have `"template_type": "ITP"`.
CITC templates do NOT have this field (absence = CITC). Use `.get("template_type", "CITC")`
to distinguish them. This is already baked into the template data — no schema change needed.

**Tag → template matching logic:**

```python
# At the top of citc_service.py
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
```

Call `_match_template(tag, "CITC")` in `generate_citc_sheets()` and
`_match_template(tag, "ITP")` in `generate_itp()`.

**Hold point assignment rules for ITP:**

```python
# Deterministic hold point per (category, label_keywords)
# Returns one of: "H", "W", "R", "C"
def _assign_hold_point(item: dict) -> str:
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
```

**Design value lookup:**

```python
def _get_design_values(project_id: str, tag: str) -> dict[str, str]:
    """Return {attribute: value_string} from canonical values (primary)
    or majority document fact (fallback). Values are raw strings."""
    from src.services import canonical_equipment_service
    from src.persistence.repositories import equipment_facts_for_tag  # already exists
    from src.persistence.db import get_conn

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
```

Check whether `equipment_facts_for_tag` exists in `src/persistence/repositories.py` — if not, write a simple query:
```sql
SELECT attribute, value FROM equipment_document_facts
WHERE project_id = ? AND equipment_tag = ?
```

**Value substitution:**

```python
from src.infrastructure.citc_attribute_map import get_attribute_for_label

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
```

**Domain models to add in `src/domain/models.py`:**

```python
class TagCoverageInfo(BaseModel):
    tag: str
    template_used: str        # e.g. "AHU"
    values_filled: int
    values_missing: int
    gap_labels: list[str]     # checkpoint labels where design value not found

class CitcSheetResult(BaseModel):
    docx_path: str
    tags_covered: list[str]
    coverage: list[TagCoverageInfo]
    total_values_filled: int
    total_values_missing: int

class ItpResult(BaseModel):
    docx_path: str
    tags_covered: list[str]
```

**EventType values to add in `src/domain/enums.py`:**

```python
CITC_SHEETS_GENERATE = "citc_sheets_generate"
ITP_GENERATE = "itp_generate"
```

**Audit pattern (follow existing services exactly):**

```python
audit_service.record(
    event_type=EventType.CITC_SHEETS_GENERATE.value,
    project_id=project_id,
    actor=actor,
    payload={
        "tags": equipment_tags,
        "tags_count": len(equipment_tags),
        "total_filled": result.total_values_filled,
        "total_missing": result.total_values_missing,
    },
    correlation_id=correlation_id,
    conn=conn,
)
```

Output path: `output_dir("citc", f"{correlation_id}.docx")` — use the existing `output_dir()` helper from `src/infrastructure/file_store.py`.

### A3 — New file: `src/infrastructure/docx_builder.py`

Use `python-docx` (already in requirements). Build two functions:

#### `build_citc_docx(sheets_data, output_path) -> Path`

`sheets_data` is a list of per-tag dicts:
```python
{
    "tag": "AHU-L03-01",
    "template_name": "Air Handling Unit (AHU) — Full Commissioning",
    "equipment_type": "AHU",
    "header_info": {          # from doc facts / equipment schedule — may be empty strings
        "description": str,
        "manufacturer": str,
        "model": str,
        "location": str,
        "level": str,
    },
    "items": [...],           # enriched items from _substitute_expected_values
    "gap_labels": [...],      # labels where design value is missing
}
```

DOCX structure per tag section:
1. Section heading: `[Tag] — CITC Sheet`
2. 2-column header table (field name | value) with a blue top border
3. Signature line row inside header table: Contract No / Date / Commissioning Co / Witness
4. Checklist table columns: `#` | `Checkpoint` | `Category` | `Design Value` | `Measured Value` | `Result` | `Sign-off`
5. For `comment_only` rows: merge Design Value + Measured Value columns → "Document reference / comments:"
6. Gap rows (label in `gap_labels`): shade `Design Value` cell amber (`FFC000`) and insert "⚠ Check schedule"
7. Page break after each tag (except last)

Footer on every page: `[Project Name]  ·  CITC  ·  [Tag]  ·  Page X of Y  ·  Draft — not for sign-off`

#### `build_itp_docx(itp_data, output_path) -> Path`

`itp_data`:
```python
{
    "project_name": str,
    "generated_at": str,
    "tags": [
        {
            "tag": str,
            "template_name": str,
            "items": [
                {
                    "label": str,
                    "category": str,
                    "checkpoint_type": str,
                    "hold_point": str,   # "H" | "W" | "R" | "C"
                    "notes": str | None,
                }
            ]
        }
    ]
}
```

DOCX structure:
1. Cover page: Project name, ITP title, generated date, legend (H/W/R/C definitions)
2. Summary table: Tag | Equipment Type | Template | # Hold Points | # Witness Points
3. Per-tag section:
   - Heading: `[Tag] — ITP`
   - Table: `#` | `Activity / Checkpoint` | `Category` | `Hold Point` | `Contractor ✓` | `Subcon ✓` | `Engineer ✓` | `Client ✓` | `Date`
   - Rows shaded: H=pink (`FFD7D7`), W=yellow (`FFFBCC`), R=light blue (`D7E8FF`), C=white
4. Page break between tags

### A4 — Modify: `src/ui/commissioning.py`

Add a new section **above** the existing "Build Commissioning Pack" area:

```
═══════════════════════════════════════
 AI Sheet Generator  (new section)
═══════════════════════════════════════

Select equipment for commissioning sheets:
  [x] AHU-L03-01  Supply air: 1 450 L/s  ✓ Canonical
  [x] AHU-L03-02  Supply air: 980 L/s    ✓ Canonical
  [ ] AHU-L04-01  Supply air: —          ⚠ No canonical value
  [x] FCU-L03-07  Capacity: 3.5 kW       ✓ From drawing

  col1                          col2
  [Generate CITC Sheets (DOCX)] [Generate ITP (DOCX)]

After generation:
  Coverage summary table (tag | template | filled | missing | gaps)
  Download button for DOCX
  ⚠ Gap warning if any tags have missing design values
```

**Equipment tag source:** Query `equipment_canonical_values` + `equipment_schedule` for the project. Combine to unique tag list. Show canonical coverage inline.

**UI pattern to follow:**
- Use `st.multiselect()` for tag selection
- Show a `st.dataframe()` of canonical coverage before generating
- After generation: `st.download_button(label="Download CITC Sheets", data=open(result.docx_path, "rb").read(), file_name=f"{project_id}_citc.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")`
- Error handling: wrap in try/except, show `st.error()` on failure

### A5 — Tests: `tests/services/test_citc_service.py`

Write tests covering:
- `test_template_matching_ahu_tag` — AHU-L03-01 → AHU template
- `test_template_matching_unknown_tag_falls_back_to_itp` — XYZ-01 → ITP template
- `test_substitute_expected_values_uses_canonical` — canonical value replaces placeholder
- `test_substitute_expected_values_flags_gap_when_no_canonical` — returns label in gap list
- `test_generate_citc_sheets_writes_docx` — temp project with canonical value → file created at expected path
- `test_generate_citc_sheets_emits_audit_event` — `CITC_SHEETS_GENERATE` row in DB
- `test_generate_itp_writes_docx` — temp project → file created
- `test_generate_itp_emits_audit_event` — `ITP_GENERATE` row in DB
- `test_hold_point_assignment_fire_trip_is_H` — safety/fire → H
- `test_hold_point_assignment_certificate_is_R`
- `test_generate_citc_sheets_requires_existing_project` — raises `NotFoundError` for unknown project_id

Use the same fixture pattern as `tests/services/test_commissioning_service.py` — `tmp_path`, real SQLite DB, `demo_service` or direct table inserts.

---

## Task B: Codex — AI prompt design + JSON schema validation

Codex's role is to add intelligence on top of Antigravity's deterministic layer. Two new AI tasks need to be added to `src/services/ai_workflow_service.py`. Follow the exact pattern of existing tasks (e.g. `DOCUMENT_GAP_SCAN`, `COMMISSIONING_MISSING_ITEMS_SUMMARY`).

### B1 — New AI task: `CITC_GAP_FILL`

Add to `AiWorkflowTask` StrEnum:
```python
CITC_GAP_FILL = "citc_gap_fill"
```

**Prompt builder `_build_citc_gap_fill_prompt(context: dict) -> str`:**

The context dict has:
- `equipment_tag: str`
- `equipment_type: str`  (AHU / FCU / Chiller / etc.)
- `design_values_found: dict[str, str]`  (already resolved)
- `missing_attributes: list[str]`  (attributes with no canonical or doc value)
- `document_facts_excerpt: list[dict]`  (raw extracted facts from register documents)
- `project_knowledge_excerpt: str`  (capped text from project_knowledge_service)

Prompt rails to enforce (must be in the system prompt):
- Output ONLY valid JSON — no preamble, no markdown fences, no explanation
- `suggested_value` must be a number or measurement extracted from source text — do not invent values
- If the value cannot be found in the provided context, omit it from suggestions and add its attribute to `"unresolvable"`
- Use AU locale: `L/s`, `kPa`, `°C`, `kW`, `kg/hr`
- Do not invent equipment tags, drawing numbers, revision letters, or document names
- The output is a draft only — it will be reviewed by an engineer before use

**Required JSON output schema:**
```json
{
  "suggestions": [
    {
      "attribute": "supply_air_temp",
      "suggested_value": "12",
      "unit": "°C",
      "confidence": "high|medium|low",
      "source": "Text excerpt or document reference where value was found",
      "flag": "Optional note for engineer to verify"
    }
  ],
  "unresolvable": ["list", "of", "attribute", "names"],
  "notes": "Optional single sentence summary"
}
```

**Parser `parse_citc_gap_fill(raw: str) -> dict`:**

Follow the tolerant parser pattern from existing tasks:
- Strip markdown code fences if present
- `json.loads()` in try/except — on failure return `{"suggestions": [], "unresolvable": [], "notes": "Parse error"}`
- Validate `suggestions` is a list; filter out items without `attribute` or `suggested_value`
- Validate `confidence` is one of `high|medium|low`; default to `"low"` if invalid/missing
- Cap `source` and `flag` at 200 chars each

**Public function `citc_gap_fill(project_id, equipment_tag, missing_attributes, actor) -> dict`:**

Builds context from:
1. `canonical_equipment_service.get_canonical_values(project_id)` filtered to this tag
2. Equipment document facts from `register_service.equipment_document_facts(project_id)` filtered to this tag
3. `project_knowledge_service.collect_evidence(project_id)` capped at 1500 chars

Calls `local_ai_service.generate(prompt)` — wrap in try/except, return empty result if Ollama unavailable.

Emits `ai_assist` audit event with `task="citc_gap_fill"`, `context_keys`, `context_counts` — same pattern as every other AI task, no prompts/responses stored.

### B2 — New AI task: `ITP_DRAFT`

Add to `AiWorkflowTask`:
```python
ITP_DRAFT = "itp_draft"
```

**What Codex does here:** Reviews the deterministic hold point assignments and suggests overrides for project-specific risk factors. Also drafts additional custom ITP items if project knowledge suggests they are needed (e.g. seismic zone, specific client requirements from project knowledge).

**Prompt builder `_build_itp_draft_prompt(context: dict) -> str`:**

Context dict:
- `equipment_list: list[dict]` — `{tag, template_name, hold_point_summary: {H: N, W: N, R: N, C: N}}`
- `project_name: str`
- `compare_summary_excerpt: str`  (recent compare summary flags — signals elevated risk items)
- `defect_summary_excerpt: str`  (open defects — may indicate installation issues worth adding to ITP)
- `project_knowledge_excerpt: str`

Prompt rails:
- Output ONLY valid JSON
- Only suggest hold point upgrades (H > W > R > C) — never downgrade a hold point already set to H
- Custom ITP items must come from evidence in the provided context — do not invent requirements
- Each custom item must have a `source` referencing the context excerpt it came from
- Checkpoint categories must be one of: `pre_commissioning`, `mechanical`, `electrical`, `controls`, `performance`, `safety`, `certificates`
- Output is a draft — the engineer will review and approve before use

**Required JSON output schema:**
```json
{
  "hold_point_overrides": [
    {
      "tag": "AHU-L03-01",
      "checkpoint_label": "exact label text from template",
      "current_hold_point": "W",
      "recommended_hold_point": "H",
      "reason": "Evidence for upgrade"
    }
  ],
  "custom_items": [
    {
      "tag": "AHU-L03-01",
      "label": "Seismic restraint installation inspected",
      "category": "mechanical",
      "checkpoint_type": "pass_fail",
      "recommended_hold_point": "H",
      "source": "Project spec clause or compare summary excerpt",
      "notes": "Optional note"
    }
  ],
  "notes": "Optional summary sentence"
}
```

**Parser `parse_itp_draft(raw: str) -> dict`:**

Tolerant pattern:
- Strip markdown fences
- `json.loads()` in try/except → return `{"hold_point_overrides": [], "custom_items": [], "notes": "Parse error"}` on failure
- Filter `hold_point_overrides` to items where `recommended_hold_point` is strictly stronger than `current_hold_point` (H > W > R > C)
- Filter `custom_items` to items with non-empty `label`, `category`, and `source`
- Cap `reason` and `notes` at 300 chars each

**Public function `itp_draft(project_id, equipment_tags, actor) -> dict`:**

Context sources:
1. Equipment list from `citc_service._match_template()` for each tag + hold point counts
2. Most recent compare result for the project (from `compare_service.list_compares()` + read summary.json)
3. Open defects from `defect_service.list(project_id, status_filter="Open")`
4. `project_knowledge_service.collect_evidence(project_id)` capped at 2000 chars

Emits `ai_assist` event. Never writes to any equipment, ITP, or commissioning tables.

### B3 — Tests: `tests/services/test_ai_workflow_service.py` (add to existing file)

Add test functions:
- `test_parse_citc_gap_fill_valid_json` — valid JSON → suggestions parsed correctly
- `test_parse_citc_gap_fill_strips_markdown_fences` — ```json ... ``` → parsed
- `test_parse_citc_gap_fill_invalid_json_returns_empty` — garbage input → `{"suggestions": [], "unresolvable": [], "notes": "Parse error"}`
- `test_parse_citc_gap_fill_filters_items_without_attribute` — missing field → filtered out
- `test_parse_itp_draft_valid_json` — valid JSON → hold_point_overrides and custom_items parsed
- `test_parse_itp_draft_only_upgrades_hold_points` — W→H allowed, H→W filtered out
- `test_parse_itp_draft_invalid_json_returns_empty`
- `test_parse_itp_draft_filters_custom_items_without_source`

---

## Build order — Antigravity and Codex can work in parallel

Antigravity (Task A) and Codex (Task B) touch almost entirely different files, so they
can start at the same time. The only sequential gate is the UI wiring (A4), which needs
Codex's AI functions to exist before Antigravity wires them into the commissioning page.

```
ANTIGRAVITY                          CODEX
───────────────────────────────      ───────────────────────────────
A1  citc_attribute_map.py       ║    B1  CITC_GAP_FILL task +
A2  models.py + enums.py        ║        parser in ai_workflow_service.py
A3  docx_builder.py             ║
A2  citc_service.py             ║    B2  ITP_DRAFT task +
A5  test_citc_service.py        ║        parser in ai_workflow_service.py
                                ║    B3  tests in test_ai_workflow_service.py
        ↓ both done ↓                        ↓ both done ↓
────────────────────────────────────────────────────────────────────
A4  commissioning.py UI  ← needs B1+B2 functions to exist first
    (Antigravity does this after Codex finishes B1+B2)
────────────────────────────────────────────────────────────────────
Final: pytest tests/ -x -q  (both agents' work tested together)
```

**Files each agent owns — no overlap:**

| File | Owner |
|------|-------|
| `src/infrastructure/citc_attribute_map.py` | Antigravity (new) |
| `src/infrastructure/docx_builder.py` | Antigravity (new) |
| `src/services/citc_service.py` | Antigravity (new) |
| `src/domain/models.py` | Antigravity (adds 3 models) |
| `src/domain/enums.py` | Antigravity (adds 2 EventType values) |
| `tests/services/test_citc_service.py` | Antigravity (new) |
| `src/services/ai_workflow_service.py` | Codex (adds 2 tasks + parsers) |
| `tests/services/test_ai_workflow_service.py` | Codex (appends to existing) |
| `src/ui/commissioning.py` | Antigravity (after Codex finishes B1+B2) |

---

## Verification checklist

- [ ] `pytest tests/ -x -q` — all 407+ tests green
- [ ] `pytest tests/services/test_citc_service.py -v` — ≥ 80% line coverage
- [ ] Manual: Load demo project → Commissioning page → select AHU-L03-01 → Generate CITC → DOCX downloads and opens in Word with design values pre-filled
- [ ] Manual: Generate ITP → DOCX has correct hold points (fire trip = H, certificates = R)
- [ ] Manual: Ollama absent → AI gap fill panel shows "Local AI unavailable" gracefully, deterministic generation still works
- [ ] Manual: Audit Log filtered to `citc_sheets_generate` → row appears with correct tag count and fill stats
