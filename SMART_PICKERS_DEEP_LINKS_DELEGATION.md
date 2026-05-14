# Smart Autocomplete Pickers + Deep Links — Delegation

**Feature:** A1 + A3 ease-of-life improvements  
**Spec file:** `docs/superpowers/specs/2026-05-14-smart-pickers-deep-links-design.md`  
**Read the spec first.** This file tells you who builds what and in which order.
It assumes you have already read and understood the spec.

---

## Who does what

| Task | Owner | Files touched |
|------|-------|---------------|
| T1: `lookups_service.py` + tests | **Antigravity** | `src/services/lookups_service.py`, `tests/services/test_lookups_service.py` |
| T2: `_pickers.py` | **Antigravity** | `src/ui/_pickers.py` |
| T3: `navigate_with_prefill()` | **Antigravity** | `src/ui/_components.py` |
| T4: Wire pickers into forms | **Antigravity** | `rfis.py`, `defects.py`, `actions.py`, `equipment_documents.py`, `tags.py` |
| T5: Add deep link buttons | **Antigravity** | `equipment.py`, `equipment_documents.py`, `tags.py`, `register.py`, `defects.py` |
| T6: Prefill readers for defects + actions | **Codex** | `src/ui/defects.py`, `src/ui/actions.py` |

There is **zero file overlap** between Antigravity and Codex except that Codex's T6 touches `defects.py` and `actions.py` for a **read-only check** — Codex only adds a prefill reader block if it is missing. Antigravity's T4 also touches those files for picker wiring. To avoid conflicts, Codex must complete T6 **before** Antigravity starts T4. See the build order below.

---

## Build order

```
[Antigravity]           [Codex]
    T1                    T6 ← start here (check defects.py + actions.py)
    ↓                     ↓
    T2                  (done — Codex finished)
    ↓
    T3 (parallel with T2)
    ↓
    T4 (wait for Codex T6 to finish first)
    ↓
    T5
```

Antigravity and Codex work **simultaneously** until T4, where Antigravity must wait for Codex to confirm T6 is done.

---

## Task T1 — `src/services/lookups_service.py` (Antigravity)

### Goal
A read-only service returning deduplicated, sorted lists for picker dropdowns.
LRU-cached on `(project_id, last_audit_id)` so the cache auto-invalidates whenever any write happens.

### What to implement

```python
# src/services/lookups_service.py

from __future__ import annotations
import functools
from src.persistence import db

def _last_audit_id(project_id: str) -> str:
    """One cheap SELECT to bust the LRU cache after any write."""
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT MAX(audit_id) FROM audit_log WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    return row[0] or ""

# Each public function calls its _cached_* inner with the bust key.
# Pattern (repeat for each function):

@functools.lru_cache(maxsize=128)
def _cached_equipment_tags(project_id: str, _bust: str) -> list[dict]:
    with db.get_conn() as conn:
        # Priority order: canonical_values > equipment_schedule > equipment_document_facts
        # See spec §3.1 for the exact query logic.
        ...

def equipment_tags(project_id: str) -> list[dict]:
    return _cached_equipment_tags(project_id, _last_audit_id(project_id))
```

**Five functions to implement:**
1. `equipment_tags(project_id)` → `list[dict]` with keys `tag`, `source`, `hint`
2. `documents_for_picker(project_id)` → `list[dict]` with keys `document_id`, `filename`, `revision`, `status`, `family`, `label`
3. `people_seen(project_id)` → `list[str]`
4. `levels_seen(project_id)` → `list[str]`
5. `areas_seen(project_id)` → `list[str]`

**Database tables to query (read-only):**
- `audit_log` — for bust key
- `equipment_canonical_values` — canonical equipment tags
- `equipment_schedule` — imported schedule tags (columns: `tag`, `level` etc.)
- `equipment_document_facts` — indexed document tags
- `documents` — for `documents_for_picker` (exclude `status = 'Void'`)
- `placeholder_slots` — for `family` label in `documents_for_picker`
- `rfis` — `raised_by`, `closed_by` for `people_seen`
- `defects` — `reported_by`, `assigned_to` for `people_seen`
- `action_items` — `owner` for `people_seen`

**How to look up table column names:** Read `src/persistence/schema.py` — all tables and columns are declared there.

### Tests to write (`tests/services/test_lookups_service.py`)

Use the same test pattern as `tests/services/test_rfi_service.py` or `test_equipment_service.py`:
- `tmp_path` fixture + `db.init_db(tmp_path / "test.db")`
- Monkeypatch `config.settings.db_path` to the temp DB
- Create a project via `project_service.create(...)` before each test

Five required test cases (minimum):
1. `test_equipment_tags_dedupes_across_sources` — insert same tag in both `equipment_schedule` and `equipment_document_facts`; result has one row with `source = "schedule"` (higher priority)
2. `test_equipment_tags_empty_project` — new project with no equipment → returns `[]`
3. `test_documents_for_picker_excludes_void` — insert two documents, one Void; picker returns only the non-Void one
4. `test_people_seen_dedupes_and_sorts` — insert same person name in rfis and defects; `people_seen` returns it once
5. `test_cache_invalidates_after_write` — call `equipment_tags` twice; between calls, create an RFI (which writes an audit row); the second call must return fresh data (verify by checking that a new tag inserted between calls is visible)

---

## Task T2 — `src/ui/_pickers.py` (Antigravity)

### Goal
Thin UI helpers wrapping `st.selectbox` with a free-type escape hatch.

### Implement this pattern for every picker

```python
# src/ui/_pickers.py

from __future__ import annotations
import streamlit as st
from src.services import lookups_service

_OTHER = "— Other (type below) —"

def equipment_tag_picker(
    project_id: str,
    key: str,
    label: str = "Equipment tag",
    value: str | None = None,
    allow_freetype: bool = True,
    required: bool = False,
) -> str | None:
    items = lookups_service.equipment_tags(project_id)
    options: list[str] = [t["tag"] for t in items]

    # Inject a prefill value that is not yet in the system
    if value and value not in options:
        options = [value] + options

    options_display = options + ([_OTHER] if allow_freetype else [])

    # Pre-select based on prefill value
    try:
        idx = options_display.index(value) if value else 0
    except ValueError:
        idx = 0

    picked = st.selectbox(label, options_display, index=idx, key=key)

    if picked == _OTHER:
        if allow_freetype:
            free = st.text_input(f"{label} (type here)", key=f"{key}_free")
            return free or None
        return None

    return picked or None
```

**Five pickers to implement** (same pattern, different `lookups_service` call):
1. `equipment_tag_picker` — calls `lookups_service.equipment_tags()`; shows `hint` as a `st.caption` when an item is selected
2. `document_picker` — calls `lookups_service.documents_for_picker()`; selectbox displays `label` field, returns `document_id`
3. `person_picker` — calls `lookups_service.people_seen()`
4. `level_picker` — calls `lookups_service.levels_seen()`
5. `area_picker` — calls `lookups_service.areas_seen()`

**Note for `document_picker`:** The selectbox shows the `label` string (human-readable) but returns the `document_id`. Build a mapping dict `{label: document_id}` and look up the return value from it.

**Outside a `st.form`:** Pickers work fine outside forms. Inside a `st.form`, `st.selectbox` is already supported by Streamlit — no special handling needed.

---

## Task T3 — `navigate_with_prefill()` (Antigravity)

### Goal
A helper in `src/ui/_components.py` that sets session state and triggers a page navigation.

### How page navigation works in this app

Open `app.py`. Find the sidebar page selector — it uses `st.selectbox` or `st.radio` with a list of page names. Find the session state key it reads from (e.g. `st.session_state.get("sel_page")` or similar). **Use that exact key** in `navigate_with_prefill`.

### Function to add

```python
# Add to src/ui/_components.py

def navigate_with_prefill(
    target_page: str,
    prefill_key: str,
    prefill: dict,
) -> None:
    """
    Set session state prefill data and navigate to a target page.

    Args:
        target_page: Sidebar page label (e.g. "RFIs", "Defects", "Actions").
                     Must match the exact string used in app.py's page list.
        prefill_key: Session state key the target page reads for prefill
                     (e.g. "rfi_create_prefill", "defect_create_prefill").
        prefill:     Dict of field values to inject into the target form.
    """
    st.session_state[prefill_key] = prefill
    st.session_state["<SIDEBAR_KEY>"] = target_page  # replace with actual key from app.py
    st.rerun()
```

Find the actual sidebar key by reading `app.py` — look for `st.session_state` being read to decide which page renders.

---

## Task T4 — Wire pickers into forms (Antigravity)

**Prerequisite: T6 (Codex) must be done before starting T4.**

### What to do in each file

Import at top:
```python
from src.ui._pickers import equipment_tag_picker, document_picker, person_picker, level_picker, area_picker
```

Replace each `st.text_input` with its picker equivalent. The picker returns the same type (`str | None`), so the rest of the form submission code is unchanged.

### Exact replacements

**`src/ui/rfis.py` — `_create_form`:**
- `related_equipment_tag = col_g.text_input(...)` → `related_equipment_tag = equipment_tag_picker(project_id, key="rfi_equip_create", ...)`
- `raised_by = col_e.text_input(...)` → `raised_by = person_picker(project_id, key="rfi_raised_by_create", ...)`

**`src/ui/rfis.py` — `_render_close_panel`:**
- `closed_by = col_b.text_input(...)` → `closed_by = person_picker(project_id, key=f"rfi_closed_by_{key_scope}_{row['rfi_id']}", value=config.settings.default_actor, ...)`

**`src/ui/defects.py` — `_create_form`:**
- Equipment tag text_input → `equipment_tag_picker`
- Reported by text_input → `person_picker`

**`src/ui/defects.py` — `_render_close_panel`:**
- Closed by text_input → `person_picker`

**`src/ui/actions.py` — create form:**
- Owner text_input → `person_picker`
- Area text_input (if present) → `area_picker`

**`src/ui/equipment_documents.py` — search filter:**
- Tag filter text_input → `equipment_tag_picker` (with `allow_freetype=True` so searching new tags still works)

**`src/ui/tags.py` — equipment tag filter:**
- Tag filter text_input (if present in registered-document mode) → `equipment_tag_picker`

### Important: pickers cannot live inside `st.form` with `key` collision

Streamlit `st.form` does not allow dynamic keys for nested widgets. If the form uses a static key like `"rfi_create_form"`, all picker keys inside it must be unique — suffix with `project_id` or a stable discriminator. Check existing key patterns in the file and match them.

---

## Task T5 — Deep link buttons (Antigravity)

**Prerequisite: T3 must be done.**

Import at top of each file:
```python
from src.ui._components import navigate_with_prefill
```

### Equipment Schedule (`src/ui/equipment.py`)

Find the per-row detail area (the expander or detail column that shows tag info). Add three small buttons in a `st.columns([1,1,1])` row:

```python
c1, c2, c3 = st.columns(3)
if c1.button("+ RFI", key=f"equip_rfi_{tag}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"Equipment query: {tag}",
        "related_equipment_tag": tag,
    })
if c2.button("+ Defect", key=f"equip_def_{tag}"):
    navigate_with_prefill("Defects", "defect_create_prefill", {
        "title": f"Defect: {tag}",
        "equipment_tag": tag,
    })
if c3.button("+ Action", key=f"equip_act_{tag}"):
    navigate_with_prefill("Actions", "action_create_prefill", {
        "title": f"Action: {tag}",
        "source_note": f"From equipment schedule: {tag}",
    })
```

### Equipment Document Search (`src/ui/equipment_documents.py`)

On each conflict row (where the register shows conflicting values for the same tag+attribute), add a button. Look for where conflicts are rendered (likely a loop over conflict dicts). Inside that loop:

```python
if st.button("+ RFI about conflict", key=f"eqdoc_rfi_{tag}_{attr}_{doc_id}"):
    conflict_summary = " vs ".join(str(v) for v in conflicting_values)
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"Conflicting {attr} values for {tag}",
        "query_text": (
            f"Documents disagree on {attr} for {tag}. "
            f"Values found: {conflict_summary}. "
            f"Please clarify which document governs."
        ),
        "related_equipment_tag": tag,
    })
```

Variables `tag`, `attr`, `doc_id`, `conflicting_values` must come from the conflict row data already present in that loop.

### Tag Reconciliation (`src/ui/tags.py`)

In `_render_value_comparison()`, on each row where status is `"conflict"` or `"mismatch"`, add:

```python
if st.button("+ RFI re: mismatch", key=f"tags_rfi_{tag}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"Tag mismatch: {tag}",
        "query_text": (
            f"Tag '{tag}' has inconsistent naming or values across sources. "
            f"Please confirm the correct tag and value for the project register."
        ),
        "related_equipment_tag": tag,
    })
```

### Document Register (`src/ui/register.py`)

In the document detail / inspector panel (where filename, revision, status are shown), add:

```python
if st.button("+ RFI re: this drawing", key=f"reg_rfi_{document_id}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"Query on {filename}",
        "query_text": f"Query relates to document: {filename} ({revision}).",
        "related_drawing_id": document_id,
    })
```

### Defect Detail (`src/ui/defects.py`)

In `_render_detail()`, below the defect description, add:

```python
if st.button("+ Linked RFI", key=f"def_rfi_{row['defect_id']}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"RFI linked to defect {row.get('number') or row['defect_id']}",
        "query_text": (
            f"Defect: {row['title']}. "
            f"Reported by: {row.get('reported_by') or '—'}. "
            f"Equipment: {row.get('equipment_tag') or '—'}. "
            f"Please clarify design intent to resolve this defect."
        ),
        "related_equipment_tag": row.get("equipment_tag"),
    })
```

---

## Task T6 — Prefill readers for defects + actions (Codex)

### Goal
Confirm or add the session-state prefill pattern to `defects.py` and `actions.py`, modelled on the existing pattern in `rfis.py`.

### How to check

Open `src/ui/rfis.py`. In `_create_form`, find:
```python
prefill = st.session_state.get("rfi_create_prefill") or {}
```
And then each form field reads `value=prefill.get("field_name", "")`.

Now open `src/ui/defects.py` and `src/ui/actions.py`. Check their create form functions for the same pattern.

### If the pattern is already there

Leave the files unchanged. Report "prefill already present" in your completion note.

### If the pattern is missing — add it

**`src/ui/defects.py` — add to `_create_form`:**

```python
prefill = st.session_state.get("defect_create_prefill") or {}

# Then on each field:
title = st.text_input("Title *", value=prefill.get("title", ""))
equipment_tag_val = prefill.get("equipment_tag", "")  # passed as `value=` to picker

# After submit, clear prefill:
if submitted:
    st.session_state.pop("defect_create_prefill", None)
    ...
```

**`src/ui/actions.py` — add to the create form function:**

```python
prefill = st.session_state.get("action_create_prefill") or {}

# Then on each field:
title = st.text_input("Title *", value=prefill.get("title", ""))
source_note = prefill.get("source_note", "")  # optional, pass to any relevant field

# After submit, clear prefill:
if submitted:
    st.session_state.pop("action_create_prefill", None)
    ...
```

**Required prefill keys Antigravity's deep link buttons will inject:**

| Page | Key | Fields |
|------|-----|--------|
| Defects | `defect_create_prefill` | `title`, `equipment_tag` |
| Actions | `action_create_prefill` | `title`, `source_note` |

Map these to your form fields however makes sense for the existing form structure — you are just pre-populating `value=` on existing `st.text_input` widgets.

### Expander behaviour

If the create form lives inside an `st.expander`, set `expanded=bool(prefill)` so the form auto-opens when a prefill arrives (same as `rfis.py` does).

---

## Verification

After both Antigravity and Codex finish:

```bash
pytest tests/services/test_lookups_service.py -v
pytest tests/ -x
```

Both must be fully green. Then manually test:

1. Open Equipment Schedule. Click `[+ RFI]` on any tag. Confirm RFI page opens with tag pre-filled and form expanded.
2. Open Equipment Document Search. Find a conflict row. Click `[+ RFI about conflict]`. Confirm title and query text are pre-populated.
3. Open RFI create form. Confirm "Related equipment tag" is now a selectbox with project tags.
4. Type a new tag via "Other" escape hatch. Confirm it passes through to form submission correctly.
5. Open Defect create form. Confirm "Reported by" and "Equipment tag" are now selectboxes.

---

## How the existing prefill pattern works (background for both agents)

This is already established in `rfis.py`. Read it to understand the full flow before you start.

1. A deep link button on Page A calls `navigate_with_prefill("RFIs", "rfi_create_prefill", {...})`.
2. This sets `st.session_state["rfi_create_prefill"] = {...}` and `st.session_state["sel_page"] = "RFIs"`, then calls `st.rerun()`.
3. Streamlit reruns. The sidebar sees the updated page selector and renders the RFIs page.
4. `_create_form` reads `prefill = st.session_state.get("rfi_create_prefill") or {}` and passes each value into `value=prefill.get("field_name", "")` on the form widgets.
5. The form renders expanded (because `bool(prefill)` is truthy) with pre-filled fields.
6. After the user submits (or clears), `st.session_state.pop("rfi_create_prefill", None)` cleans up.

This pattern is already working for RFI prefill from the Stage 2 document analysis feature (`register.py` sets `rfi_create_prefill` when the engineer clicks "Pre-fill RFI from gap"). You are extending the same mechanism to more sources (deep link buttons) and more target pages (Defects, Actions).
