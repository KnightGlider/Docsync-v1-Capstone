# Smart Autocomplete Pickers + Context-Carrying Deep Links

**Date:** 2026-05-14  
**Status:** Approved — ready for implementation  
**Feature ref:** A1 (smart pickers) + A3 (deep links)

---

## 1. Problem

Engineers using DocSync Scheduler must type free-text equipment tags, document IDs, person names, levels, and areas across RFIs, Defects, Actions, Equipment Document Search, and Tag Reconciliation. There is no validation and no discovery — a user does not know what tags exist without opening the Equipment Schedule page first. Deep links between pages do not exist: an engineer who spots a conflict in Equipment Document Search must navigate to RFIs, remember the document ID, and type it in manually.

---

## 2. Goals

- Replace seven isolated `st.text_input` fields with autocomplete pickers backed by live project data.
- Add "deep link" buttons on five pages that navigate to a target page and pre-populate a form with context extracted from the current row.
- Provide a fallback escape hatch so engineers can still type values not yet in the system.
- Zero new Python dependencies (no autocomplete libraries — Streamlit `st.selectbox` with an "Other…" option is sufficient).

---

## 3. Architecture

### 3.1 New file: `src/services/lookups_service.py`

A read-only service that returns deduplicated, sorted lists suitable for picker dropdowns. Every function is LRU-cached keyed on `(project_id, last_audit_id)` so the cache auto-invalidates whenever any write happens.

```python
from functools import lru_cache

def _cache_key(project_id: str) -> tuple[str, str]:
    """Returns (project_id, last_audit_id) — forces cache miss on any write."""
    ...

def equipment_tags(project_id: str) -> list[dict]:
    """
    Returns list of {tag, source, hint} dicts.
    Sources in priority order:
      1. equipment_canonical_values  → source = "canonical"
      2. equipment_schedule          → source = "schedule"
      3. equipment_document_facts    → source = "facts"
    Deduped: if a tag appears in multiple sources, keep the highest-priority row.
    hint = canonical value string if available, else schedule entry, else fact value.
    """

def documents_for_picker(project_id: str) -> list[dict]:
    """
    Returns list of {document_id, filename, revision, status, family, label} dicts.
    Excludes Void documents.
    label = "{family} — {filename} ({revision})" for display in selectbox.
    """

def people_seen(project_id: str) -> list[str]:
    """
    Deduped sorted list of person names from:
      rfis.raised_by, rfis.closed_by, defects.reported_by,
      defects.assigned_to, action_items.owner
    Excludes None / empty strings.
    """

def levels_seen(project_id: str) -> list[str]:
    """
    Deduped sorted list of level strings from:
      documents.level, equipment_schedule.level
    """

def areas_seen(project_id: str) -> list[str]:
    """
    Deduped sorted list of area strings from:
      documents.area, action_items.area (if column exists)
    """
```

**Cache invalidation pattern:**

```python
import functools

@functools.lru_cache(maxsize=128)
def _cached_equipment_tags(project_id: str, _bust: str) -> list[dict]:
    # actual DB query
    ...

def equipment_tags(project_id: str) -> list[dict]:
    bust = _last_audit_id(project_id)
    return _cached_equipment_tags(project_id, bust)
```

`_last_audit_id` does `SELECT MAX(audit_id) FROM audit_log WHERE project_id = ?` — one cheap row lookup that makes cache misses automatic after any write.

---

### 3.2 New file: `src/ui/_pickers.py`

Thin UI helpers that wrap `st.selectbox`. Each picker:
1. Calls the relevant `lookups_service` function.
2. Builds an options list: sorted items + `"— Other (type below) —"` sentinel at the bottom.
3. Renders a `st.selectbox`.
4. If sentinel is selected AND `allow_freetype=True`, renders a `st.text_input` below it.
5. Returns the final string value (or `None` if nothing selected).

```python
def equipment_tag_picker(
    project_id: str,
    key: str,
    label: str = "Equipment tag",
    value: str | None = None,
    allow_freetype: bool = True,
    required: bool = False,
) -> str | None:
    """
    Selectbox pre-populated with known tags from lookups_service.equipment_tags().
    If `value` is set and is not in the list, appends it to the top as a
    pre-selected item so existing form prefill works.
    Shows a dimmed hint next to each tag when available.
    """

def document_picker(
    project_id: str,
    key: str,
    label: str = "Related document",
    value: str | None = None,  # document_id
) -> str | None:
    """
    Selectbox of non-Void registered documents.
    Displays label = "{family} — {filename} ({revision})".
    Returns document_id.
    """

def person_picker(
    project_id: str,
    key: str,
    label: str = "Person",
    value: str | None = None,
    allow_freetype: bool = True,
) -> str | None:
    """Selectbox of people_seen() + Other escape hatch."""

def level_picker(
    project_id: str,
    key: str,
    label: str = "Level",
    value: str | None = None,
    allow_freetype: bool = True,
) -> str | None:
    """Selectbox of levels_seen() + Other escape hatch."""

def area_picker(
    project_id: str,
    key: str,
    label: str = "Area",
    value: str | None = None,
    allow_freetype: bool = True,
) -> str | None:
    """Selectbox of areas_seen() + Other escape hatch."""
```

**`allow_freetype` pattern (implement the same way in every picker):**

```python
OTHER_SENTINEL = "— Other (type below) —"

items = lookups_service.equipment_tags(project_id)
options = [t["tag"] for t in items]

# If a prefill value exists and is not in the list, insert at top so it pre-selects
if value and value not in options:
    options = [value] + options

options_display = options + [OTHER_SENTINEL]
default_idx = options_display.index(value) if value in options_display else 0
picked = st.selectbox(label, options_display, index=default_idx, key=key)

if picked == OTHER_SENTINEL and allow_freetype:
    picked = st.text_input(f"{label} (free text)", key=f"{key}_freetext") or None
    return picked

return picked if picked != OTHER_SENTINEL else None
```

---

### 3.3 Change to `src/ui/_components.py`: `navigate_with_prefill()`

Add a new helper function:

```python
def navigate_with_prefill(
    target_page: str,
    prefill_key: str,
    prefill: dict,
) -> None:
    """
    Navigate to target_page and pre-populate a form via session state.

    Args:
        target_page: The label string of the sidebar page (must match the key
                     used in app.py's PAGES dict, e.g. "RFIs", "Defects").
        prefill_key: The session_state key the target page reads for prefill
                     (e.g. "rfi_create_prefill", "defect_create_prefill",
                     "action_create_prefill").
        prefill:     Dict of field values to inject into the target form.
    """
    st.session_state[prefill_key] = prefill
    st.session_state["sel_page"] = target_page   # sidebar page selector key
    st.rerun()
```

The sidebar page selector in `app.py` already reads `st.session_state["sel_page"]` (or equivalent). Verify the exact session state key name in `app.py` before wiring — the key must match exactly.

---

## 4. Integration Map

### 4.1 Picker replacements

Replace the following `st.text_input` calls with their picker equivalents. Each replacement is a drop-in: the picker returns the same `str | None` the text_input did.

| File | Form | Field | Picker to use | Key suffix |
|------|------|-------|---------------|------------|
| `src/ui/rfis.py` | `rfi_create_form` | "Related equipment tag" | `equipment_tag_picker` | `rfi_equip_{project_id}` |
| `src/ui/rfis.py` | `rfi_create_form` | "Raised by" | `person_picker` | `rfi_raised_by_{project_id}` |
| `src/ui/rfis.py` | `_render_close_panel` | "Closed by" | `person_picker` | `rfi_closed_by_{key_scope}_{rfi_id}` |
| `src/ui/defects.py` | `_create_form` | "Equipment tag" | `equipment_tag_picker` | `def_equip_{project_id}` |
| `src/ui/defects.py` | `_create_form` | "Reported by" | `person_picker` | `def_rep_by_{project_id}` |
| `src/ui/defects.py` | `_render_close_panel` | "Closed by" | `person_picker` | `def_closed_{key_scope}_{defect_id}` |
| `src/ui/actions.py` | `_create_form` | "Owner" | `person_picker` | `act_owner_{project_id}` |
| `src/ui/actions.py` | `_create_form` | "Area" | `area_picker` | `act_area_{project_id}` |
| `src/ui/equipment_documents.py` | search bar | "Tag filter" | `equipment_tag_picker` | `eqdoc_tag_{project_id}` |
| `src/ui/tags.py` | source selection | "Equipment tag filter" | `equipment_tag_picker` | `tags_equip_{project_id}` |

### 4.2 Deep link buttons

Add small `st.button` calls at row level. On click, call `navigate_with_prefill(...)`.

#### Equipment Schedule (`src/ui/equipment.py`)
Below each row's tag display (in the row detail expander or action bar):

```
[+ RFI]   → navigate_with_prefill("RFIs", "rfi_create_prefill", {
                "title": f"Equipment query: {tag}",
                "related_equipment_tag": tag,
            })

[+ Defect] → navigate_with_prefill("Defects", "defect_create_prefill", {
                "title": f"Defect: {tag}",
                "equipment_tag": tag,
            })

[+ Action] → navigate_with_prefill("Actions", "action_create_prefill", {
                "title": f"Action: {tag}",
                "source_note": f"From equipment schedule: {tag}",
            })
```

#### Equipment Document Search (`src/ui/equipment_documents.py`)
On each conflict row (where multiple documents disagree on a value):

```
[+ RFI about conflict] → navigate_with_prefill("RFIs", "rfi_create_prefill", {
    "title": f"Conflicting {attribute} values for {tag}",
    "query_text": f"Documents disagree on {attribute} for {tag}. "
                  f"Values found: {conflict_summary}. "
                  f"Please clarify which source document governs.",
    "related_equipment_tag": tag,
})
```

#### Tag Reconciliation (`src/ui/tags.py`)
On each mismatch row in the value comparison matrix:

```
[+ RFI re: tag mismatch] → navigate_with_prefill("RFIs", "rfi_create_prefill", {
    "title": f"Tag mismatch: {tag}",
    "query_text": f"Tag '{tag}' found with inconsistent naming across sources. "
                  f"Please confirm the correct tag format for the project register.",
    "related_equipment_tag": tag,
})
```

#### Document Register (`src/ui/register.py`)
In the document row detail / inspector panel:

```
[+ RFI re: this drawing] → navigate_with_prefill("RFIs", "rfi_create_prefill", {
    "title": f"Query on {filename}",
    "query_text": f"Query relates to document: {filename} ({revision}).",
    "related_drawing_id": document_id,
})
```

#### Defect Detail (`src/ui/defects.py`)
In the defect inspector (below defect description):

```
[+ Linked RFI] → navigate_with_prefill("RFIs", "rfi_create_prefill", {
    "title": f"RFI linked to defect {defect_number or defect_id}",
    "query_text": f"Defect: {defect_title}. "
                  f"Raised by: {reported_by}. "
                  f"Equipment: {equipment_tag or '—'}. "
                  f"Please clarify design intent to resolve this defect.",
    "related_equipment_tag": equipment_tag,
})
```

---

## 5. Prefill contract

Each target page already reads a prefill dict from session state on render. The existing keys for `rfis.py` are `title`, `query_text`, `related_drawing_id`, `related_equipment_tag`. For `defects.py` and `actions.py`, the same pattern must be added if not already present.

**How to check:** In `rfis.py::_create_form`, look for:
```python
prefill = st.session_state.get("rfi_create_prefill") or {}
```
And then `value=prefill.get("title", "")` on each field. That is the existing pattern. Defects and Actions must follow the same pattern if they do not have it yet.

---

## 6. What to NOT change

- Do not change any service layer (`rfi_service`, `defect_service`, etc.) — pickers are UI-only.
- Do not change form submission logic — pickers return the same types as text_inputs.
- Do not add any new Python packages.
- Do not modify `st.form` submit buttons or validation.
- `lookups_service.py` must be **read-only** — no writes, no side effects.

---

## 7. File manifest

**Create:**
- `src/services/lookups_service.py`
- `src/ui/_pickers.py`
- `tests/services/test_lookups_service.py`

**Modify:**
- `src/ui/_components.py` — add `navigate_with_prefill()`
- `src/ui/rfis.py` — replace 3 text_inputs with pickers; add no deep link buttons (RFIs is a destination, not a source)
- `src/ui/defects.py` — replace 3 text_inputs with pickers; add prefill reader if absent; add `[+ Linked RFI]` button in detail panel; add prefill reader for `defect_create_prefill`
- `src/ui/actions.py` — replace 2 text_inputs with pickers; add prefill reader for `action_create_prefill`
- `src/ui/equipment.py` — add `[+ RFI]`, `[+ Defect]`, `[+ Action]` buttons per tag row
- `src/ui/equipment_documents.py` — replace tag filter text_input with picker; add `[+ RFI about conflict]` on conflict rows
- `src/ui/tags.py` — replace equipment tag filter with picker; add `[+ RFI re: tag mismatch]` on mismatch rows
- `src/ui/register.py` — add `[+ RFI re: this drawing]` in document detail panel

---

## 8. Tests

### `tests/services/test_lookups_service.py`

Target ≥80% line coverage. Key test cases:

1. `test_equipment_tags_dedupes_across_sources` — same tag in canonical + schedule returns one row, source = "canonical"
2. `test_equipment_tags_empty_project` — returns `[]` for a project with no equipment
3. `test_documents_for_picker_excludes_void` — Void documents do not appear
4. `test_people_seen_dedupes_and_sorts` — multiple people across rfis/defects/actions dedupe correctly
5. `test_cache_invalidates_after_write` — call `equipment_tags` twice; in between, write an RFI; second call returns fresh data (bust key changes because `last_audit_id` changed)

### Smoke tests (optional, add to existing UI test files)

- In `tests/ui/test_rfis_ai_panel.py`: after the existing smoke test passes, assert that the "Related equipment tag" field is a selectbox (check rendered markdown for `selectbox` widget) rather than a text_input. This confirms the picker wired.

---

## 9. Build order (for parallel execution)

```
Step 1 (Antigravity):  src/services/lookups_service.py
                        + tests/services/test_lookups_service.py

Step 2 (Antigravity):  src/ui/_pickers.py
                        (depends on Step 1)

Step 3a (Antigravity): src/ui/_components.py → navigate_with_prefill()
                        (independent of Steps 1-2, can run in parallel with Step 2)

Step 4 (Antigravity):  Wire pickers into rfis.py, defects.py, actions.py,
                        equipment_documents.py, tags.py
                        (depends on Step 2)

Step 5 (Antigravity):  Wire deep link buttons into equipment.py,
                        equipment_documents.py, tags.py, register.py, defects.py
                        (depends on Step 3a)

Step 6 (Codex):        Add prefill reader block to defects.py and actions.py
                        if absent (independent, can run in parallel with Steps 4-5)
```

Codex's only task is Step 6 — checking whether `defects.py` and `actions.py` already implement the `st.session_state.get("defect_create_prefill")` pattern (modelled on `rfis.py`), and adding it if missing. Everything else is Antigravity's.

---

## 10. Acceptance criteria

1. On the RFIs create form, the "Related equipment tag" field is a selectbox showing tags from the project. Typing a new tag via "Other" still works.
2. On Equipment Schedule, clicking `[+ RFI]` navigates to the RFIs page with the form expanded and the tag pre-filled.
3. On Equipment Document Search, a conflict row shows `[+ RFI about conflict]`; clicking it navigates to RFIs with a pre-filled title and query text describing the conflict.
4. On Tag Reconciliation, a mismatch row shows `[+ RFI re: tag mismatch]`; clicking it navigates to RFIs with the tag pre-filled.
5. `pytest tests/services/test_lookups_service.py` — all green, ≥80% coverage.
6. `pytest tests/ -x` — full suite stays green (no regressions).
