# UX Phase 1 — Smart Pickers, Where-Used Drawer, Streaming AI, Sticky Filters

**Project:** DocSync Scheduler  
**Spec file:** `docs/superpowers/specs/2026-05-14-smart-pickers-deep-links-design.md` (foundation; this delegation expands it)  
**Date created:** 2026-05-14  
**Assigned to:** Antigravity + Codex (parallel where possible)  
**Supersedes:** `SMART_PICKERS_DEEP_LINKS_DELEGATION.md` (deleted)

---

## Why this delegation exists

The app shipped a lot of functionality fast. Three brainstorm sessions (Claude, Gemini, Codex) independently identified the same systemic gaps:

1. **Manual data entry** — engineers retype tags/people/documents instead of picking from what already exists in the project.
2. **Cross-page navigation is hostile** — to file an RFI about a tag, you leave the equipment page, open RFIs, expand the form, and re-type the tag.
3. **No 360° view of an equipment tag** — `AHU-L03-01` lives in 6 documents, 2 RFIs, 1 defect, 1 canonical row, and 3 conflicts, but there is no single view that shows all of it.
4. **AI panels feel slow** — 30-second blocking waits while Ollama generates with no progressive feedback.
5. **Filters reset on every page change** — engineers re-filter the same data five times a day.

Phase 1 fixes all five. It is a coherent UX foundation that every subsequent feature will benefit from.

---

## Scope summary

| Task | Owner | Files touched | Depends on |
|------|-------|---------------|------------|
| T1: `lookups_service.py` (read-only lookups + LRU cache) | **Antigravity** | `src/services/lookups_service.py`, tests | — |
| T2: `_pickers.py` (5 selectbox helpers + free-type escape hatch) | **Antigravity** | `src/ui/_pickers.py` | T1 |
| T3: `navigate_with_prefill()` helper | **Antigravity** | `src/ui/_components.py` | — |
| T4: Wire pickers into 6 forms | **Antigravity** | `rfis.py`, `defects.py`, `actions.py`, `equipment_documents.py`, `tags.py` | T2, T12 |
| T5: Deep-link `[+ RFI]` / `[+ Defect]` / `[+ Action]` buttons | **Antigravity** | `equipment.py`, `equipment_documents.py`, `tags.py`, `register.py`, `defects.py` | T3 |
| T6: Where-Used Drawer (`st.dialog` 360° view) | **Antigravity** | `src/ui/_drawers.py`, calls in 5 pages | T9, T3 |
| T7: Sticky filters via session state | **Antigravity** | `register.py`, `equipment_documents.py`, `audit.py`, `rfis.py`, `defects.py`, `actions.py` | — |
| T8: Auto-clear AI draft state on successful save | **Antigravity** | `src/ui/_ai.py` | — |
| T9: `tag_360_service.py` (assembles where-used data) | **Codex** | `src/services/tag_360_service.py`, tests | — |
| T10: Streaming response handler in `local_ai_service` | **Codex** | `src/services/local_ai_service.py`, tests | — |
| T11: Wire streaming into `render_ai_draft` | **Codex** | `src/ui/_ai.py` | T10 |
| T12: Prefill readers for `defects.py` + `actions.py` | **Codex** | `src/ui/defects.py`, `src/ui/actions.py` | — |

---

## Build order (parallel execution)

```
WAVE 1 (start immediately, parallel):
  Antigravity:  T1 (lookups_service)
                T3 (navigate_with_prefill)
  Codex:        T9 (tag_360_service)
                T10 (streaming handler)
                T12 (prefill readers)

WAVE 2 (after Wave 1 completes):
  Antigravity:  T2 (pickers — needs T1)
  Codex:        T11 (streaming UI wiring — needs T10)

WAVE 3 (after Wave 2):
  Antigravity:  T4 (picker wiring — needs T2 + Codex T12)
                T5 (deep-link buttons — needs T3)
                T6 (where-used drawer — needs T9 + T3)

WAVE 4 (Antigravity, parallel with Wave 3 finalisation):
  Antigravity:  T7 (sticky filters)
                T8 (auto-clear drafts)
```

**There is no file collision** between Antigravity and Codex except `_ai.py` (Codex T11 + Antigravity T8) and `defects.py`/`actions.py` (Codex T12 + Antigravity T4/T5). For collisions: **Codex's tasks finish first** in their respective files — Antigravity reads the latest version when Wave 3 starts.

---

## Universal rules (read once, apply everywhere)

1. **Stack:** Python 3.13, Streamlit ~1.38, SQLite via SQLAlchemy, Pydantic, Ollama via `local_ai_service`.
2. **No new Python dependencies.** Allow-list is in `requirements.txt`.
3. **Audit-first pattern.** Any state-changing branch emits an audit event in the same transaction as the write. (Phase 1 is mostly read-only and UI; only T10 and T11 touch a service that may write `ai_assist` rows — that audit emission already exists.)
4. **AU locale:** `dd/mm/yyyy`, `$ AUD`, AU spelling. Never invent dates, dollar values, equipment tags, or RFI numbers.
5. **AI is draft-only.** Pickers, drawers, and streaming all respect this — they show data and pre-fill forms, they do not write records.
6. **Read these before writing code:**
   - `CLAUDE.md` — project decisions and module status
   - `AGENTS.md` — workspace rules
   - `docs/superpowers/specs/2026-05-14-smart-pickers-deep-links-design.md` — original A1+A3 design
   - The file the task touches, plus its existing tests
7. **Run before and after your work:** `pytest tests/ -x -q`. Suite must stay green.
8. **Coverage target:** ≥ 80% line coverage on every new file.

---

## TASK T1 — `src/services/lookups_service.py` (Antigravity)

### Goal
Read-only service returning deduped, sorted lists for picker dropdowns. LRU-cached on `(project_id, last_audit_id)` so the cache busts automatically after any write.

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

@functools.lru_cache(maxsize=128)
def _cached_equipment_tags(project_id: str, _bust: str) -> list[dict]:
    """Internal cached implementation. Caller passes a bust key."""
    # Priority order: canonical_values > equipment_schedule > equipment_document_facts
    # Each returned dict: {tag, source, hint}
    # source = "canonical" | "schedule" | "facts"
    # hint = canonical value string if available, else schedule snippet, else fact value
    ...

def equipment_tags(project_id: str) -> list[dict]:
    return _cached_equipment_tags(project_id, _last_audit_id(project_id))
```

### Five public functions

| Function | Returns | Source tables |
|----------|---------|---------------|
| `equipment_tags(project_id)` | `list[{tag, source, hint}]` | `equipment_canonical_values`, `equipment_schedule`, `equipment_document_facts` |
| `documents_for_picker(project_id)` | `list[{document_id, filename, revision, status, family, label}]` (`status != 'Void'`) | `documents`, `placeholder_slots` (joined for `family` label) |
| `people_seen(project_id)` | `list[str]` | `rfis.raised_by`, `rfis.closed_by`, `defects.reported_by`, `defects.assigned_to`, `action_items.owner` |
| `levels_seen(project_id)` | `list[str]` | `documents.level`, `equipment_schedule.level` |
| `areas_seen(project_id)` | `list[str]` | `documents.area`, `action_items.area` (only if column exists — check schema) |

**Look up exact column names in `src/persistence/schema.py`.**

### Tests (`tests/services/test_lookups_service.py`)

Pattern: copy the fixture setup from `tests/services/test_rfi_service.py`. Use `tmp_path` + `db.init_db(...)`, monkeypatch `config.settings.db_path`. Required cases:

1. `test_equipment_tags_dedupes_across_sources` — same tag in canonical + schedule → one row, source = "canonical"
2. `test_equipment_tags_priority_order` — canonical > schedule > facts when same tag in all three
3. `test_equipment_tags_empty_project` — returns `[]`
4. `test_documents_for_picker_excludes_void` — Void document does not appear
5. `test_documents_for_picker_label_format` — label = `"{family} — {filename} ({revision})"`
6. `test_people_seen_dedupes_and_sorts` — same name in rfis + defects → one row
7. `test_cache_invalidates_after_write` — call `equipment_tags`, write an audit row, call again → fresh data returned

---

## TASK T2 — `src/ui/_pickers.py` (Antigravity, depends on T1)

### Goal
Five thin `st.selectbox` wrappers with a "— Other (type below) —" sentinel for free-type fallback.

### Reference pattern (apply to every picker)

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

    try:
        idx = options_display.index(value) if value else 0
    except ValueError:
        idx = 0

    picked = st.selectbox(label, options_display, index=idx, key=key)

    # Show hint as caption when an item with hint is selected
    selected_item = next((t for t in items if t["tag"] == picked), None)
    if selected_item and selected_item.get("hint"):
        st.caption(f"Hint: {selected_item['hint']}")

    if picked == _OTHER:
        if allow_freetype:
            free = st.text_input(f"{label} (type here)", key=f"{key}_free")
            return free or None
        return None

    return picked or None
```

### Five pickers

1. `equipment_tag_picker` — uses `lookups_service.equipment_tags()`; shows `hint` as caption
2. `document_picker` — uses `documents_for_picker()`; selectbox shows `label`, returns `document_id`. Build a `{label: document_id}` map and reverse-lookup
3. `person_picker` — uses `people_seen()`
4. `level_picker` — uses `levels_seen()`
5. `area_picker` — uses `areas_seen()`

### Constraints
- Pickers MUST work both inside and outside `st.form`. Use unique keys.
- Pickers return `str | None` — same type as the `text_input` they replace. No form-submission code changes.
- No tests required for `_pickers.py` itself (UI helpers); existing form-render smoke tests will exercise them indirectly.

---

## TASK T3 — `navigate_with_prefill()` (Antigravity)

### Goal
Add a helper to `src/ui/_components.py` that sets session state and triggers cross-page navigation.

### Find the sidebar selector key first
Open `app.py`. Find where the sidebar page selector reads from `st.session_state` (look for `st.sidebar.selectbox` or `st.sidebar.radio`). Note the **exact session state key** — that is what the helper must set.

### Add this function

```python
def navigate_with_prefill(
    target_page: str,
    prefill_key: str,
    prefill: dict,
) -> None:
    """
    Navigate to target_page and pre-populate a form via session state.

    Args:
        target_page: Sidebar page label (e.g. "RFIs", "Defects", "Actions").
                     Must match the exact string used in app.py's PAGES list.
        prefill_key: Session state key the target page reads for prefill
                     (e.g. "rfi_create_prefill", "defect_create_prefill").
        prefill:     Dict of field values to inject into the target form.
    """
    st.session_state[prefill_key] = prefill
    st.session_state["<SIDEBAR_KEY>"] = target_page  # replace with actual key from app.py
    st.rerun()
```

---

## TASK T4 — Wire pickers into forms (Antigravity, depends on T2 + Codex T12)

### Replacements

Import at the top of each file:
```python
from src.ui._pickers import equipment_tag_picker, document_picker, person_picker, level_picker, area_picker
```

| File | Form | Field replaced | Picker |
|------|------|----------------|--------|
| `src/ui/rfis.py` | `_create_form` | "Related equipment tag" | `equipment_tag_picker` |
| `src/ui/rfis.py` | `_create_form` | "Raised by" | `person_picker` |
| `src/ui/rfis.py` | `_render_close_panel` | "Closed by" | `person_picker` |
| `src/ui/defects.py` | `_create_form` | "Equipment tag" | `equipment_tag_picker` |
| `src/ui/defects.py` | `_create_form` | "Reported by" | `person_picker` |
| `src/ui/defects.py` | `_render_close_panel` | "Closed by" | `person_picker` |
| `src/ui/actions.py` | create form | "Owner" | `person_picker` |
| `src/ui/actions.py` | create form | "Area" (if present) | `area_picker` |
| `src/ui/equipment_documents.py` | search filter | "Tag filter" | `equipment_tag_picker(allow_freetype=True)` |
| `src/ui/tags.py` | source filter | "Equipment tag filter" | `equipment_tag_picker` |

The picker returns the same `str | None` the `text_input` did. Form submission code does not change.

---

## TASK T5 — Deep-link buttons (Antigravity, depends on T3)

Import at top of each file:
```python
from src.ui._components import navigate_with_prefill
```

### Equipment Schedule (`src/ui/equipment.py`)
Per-row action bar:
```python
c1, c2, c3 = st.columns(3)
if c1.button("+ RFI", key=f"equip_rfi_{tag}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"Equipment query: {tag}",
        "related_equipment_tag": tag,
    })
if c2.button("+ Defect", key=f"equip_def_{tag}"):
    navigate_with_prefill("Defects", "defect_create_prefill", {
        "title": f"Defect: {tag}", "equipment_tag": tag,
    })
if c3.button("+ Action", key=f"equip_act_{tag}"):
    navigate_with_prefill("Actions", "action_create_prefill", {
        "title": f"Action: {tag}", "source_note": f"From equipment schedule: {tag}",
    })
```

### Equipment Document Search (`src/ui/equipment_documents.py`) — conflict rows
```python
if st.button("+ RFI about conflict", key=f"eqdoc_rfi_{tag}_{attr}"):
    conflict_summary = " vs ".join(str(v) for v in conflicting_values)
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"Conflicting {attr} values for {tag}",
        "query_text": f"Documents disagree on {attr} for {tag}. Values found: {conflict_summary}. Please clarify which document governs.",
        "related_equipment_tag": tag,
    })
```

### Tag Reconciliation (`src/ui/tags.py`) — mismatch rows
```python
if st.button("+ RFI re: mismatch", key=f"tags_rfi_{tag}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"Tag mismatch: {tag}",
        "query_text": f"Tag '{tag}' has inconsistent naming or values across sources. Please confirm the correct tag and value.",
        "related_equipment_tag": tag,
    })
```

### Document Register (`src/ui/register.py`) — document detail panel
```python
if st.button("+ RFI re: this drawing", key=f"reg_rfi_{document_id}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"Query on {filename}",
        "query_text": f"Query relates to document: {filename} ({revision}).",
        "related_drawing_id": document_id,
    })
```

### Defect Detail (`src/ui/defects.py`) — `_render_detail`
```python
if st.button("+ Linked RFI", key=f"def_rfi_{row['defect_id']}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"RFI linked to defect {row.get('number') or row['defect_id']}",
        "query_text": f"Defect: {row['title']}. Reported by: {row.get('reported_by') or '—'}. Equipment: {row.get('equipment_tag') or '—'}. Please clarify design intent.",
        "related_equipment_tag": row.get("equipment_tag"),
    })
```

---

## TASK T6 — Where-Used Drawer (Antigravity, depends on T9 + T3)

### Goal
A reusable `st.dialog`-based 360° view for any equipment tag. Click a tag → modal opens showing every place that tag appears, with action buttons to create RFIs/Defects/Actions or open the canonical hub.

### Why this is the highest-value addition in Phase 1
This was Codex's strongest insight: the app detects information across many pages but never aggregates it for a single tag. The drawer makes `AHU-L03-01` a first-class entity with all its evidence in one click.

### Implement in `src/ui/_drawers.py`

Streamlit ≥ 1.31 supports `@st.dialog`. Verify by checking `requirements.txt` (currently `streamlit~=1.38`, so it is available).

```python
# src/ui/_drawers.py

from __future__ import annotations
import streamlit as st
from src.services import tag_360_service
from src.ui._components import navigate_with_prefill, status_badge

@st.dialog("Equipment 360°", width="large")
def show_tag_360(project_id: str, tag: str) -> None:
    data = tag_360_service.assemble(project_id, tag)

    # Header
    st.markdown(f"### `{tag}`")
    if data["canonical_values"]:
        st.success(f"Canonical record exists ({len(data['canonical_values'])} attribute(s) verified)")
    if data["open_conflicts"]:
        st.error(f"{len(data['open_conflicts'])} open conflict(s) — needs review")

    # Tabs to keep the drawer scannable
    tab_facts, tab_docs, tab_issues, tab_actions = st.tabs(
        ["Values", "Documents", "RFIs & Defects", "Actions & Compare"]
    )

    with tab_facts:
        # Canonical values + conflicts + raw facts
        if data["canonical_values"]:
            st.markdown("**Canonical (verified)**")
            st.dataframe(data["canonical_values"], hide_index=True, use_container_width=True)
        if data["open_conflicts"]:
            st.markdown("**Open conflicts**")
            st.dataframe(data["open_conflicts"], hide_index=True, use_container_width=True)
        if data["raw_facts"]:
            st.markdown("**Per-document facts (raw evidence)**")
            st.dataframe(data["raw_facts"], hide_index=True, use_container_width=True)

    with tab_docs:
        if data["documents"]:
            st.dataframe(data["documents"], hide_index=True, use_container_width=True)
        else:
            st.caption("No documents reference this tag.")

    with tab_issues:
        if data["rfis"]:
            st.markdown("**RFIs**")
            st.dataframe(data["rfis"], hide_index=True, use_container_width=True)
        if data["defects"]:
            st.markdown("**Defects**")
            st.dataframe(data["defects"], hide_index=True, use_container_width=True)
        if not (data["rfis"] or data["defects"]):
            st.caption("No RFIs or defects reference this tag.")

    with tab_actions:
        if data["actions"]:
            st.markdown("**Action register**")
            st.dataframe(data["actions"], hide_index=True, use_container_width=True)
        if data["compare_mentions"]:
            st.markdown("**Mentioned in revision compares**")
            st.dataframe(data["compare_mentions"], hide_index=True, use_container_width=True)

    # Action bar at the bottom — fast create + jump to canonical hub
    st.divider()
    c1, c2, c3, c4 = st.columns(4)
    if c1.button("+ RFI", key=f"drawer_rfi_{tag}"):
        navigate_with_prefill("RFIs", "rfi_create_prefill", {
            "title": f"Equipment query: {tag}", "related_equipment_tag": tag,
        })
    if c2.button("+ Defect", key=f"drawer_def_{tag}"):
        navigate_with_prefill("Defects", "defect_create_prefill", {
            "title": f"Defect: {tag}", "equipment_tag": tag,
        })
    if c3.button("+ Action", key=f"drawer_act_{tag}"):
        navigate_with_prefill("Actions", "action_create_prefill", {
            "title": f"Action: {tag}", "source_note": f"From tag drawer: {tag}",
        })
    if c4.button("Open in Equipment Hub", key=f"drawer_hub_{tag}"):
        st.session_state["eqdoc_tag_filter"] = tag
        navigate_with_prefill("Equipment Document Search", "_unused", {})
```

### Where to wire the drawer

Add a small `🔍` button next to equipment tags in:

1. `src/ui/equipment.py` — equipment schedule rows
2. `src/ui/equipment_documents.py` — search results (next to each tag)
3. `src/ui/tags.py` — value comparison matrix rows
4. `src/ui/canonical_*` if present — every canonical value row
5. `src/ui/register.py` — document detail panel's "Equipment in file" table rows

Pattern in each location:
```python
if st.button("🔍", key=f"drawer_open_{location_scope}_{tag}", help=f"Show everything about {tag}"):
    from src.ui._drawers import show_tag_360
    show_tag_360(project_id, tag)
```

`@st.dialog` opens modally; the user closes it with the X. `navigate_with_prefill` calls inside the dialog will close it and trigger navigation correctly.

---

## TASK T7 — Sticky filters (Antigravity)

### Goal
Filters survive page-rerun and page-navigation. Engineers stop re-typing the same filter five times an hour.

### Pattern
For every `st.selectbox`, `st.multiselect`, `st.text_input`, or `st.date_input` used as a filter (NOT as a form input), give it a stable key and read its initial value from session state:

```python
# Before
status_filter = st.selectbox("Status", ["All", "Open", "Closed"])

# After
key = "rfi_status_filter"
if key not in st.session_state:
    st.session_state[key] = "All"
status_filter = st.selectbox("Status", ["All", "Open", "Closed"], key=key)
```

### Apply to filters in
- `src/ui/register.py` — series filter, status filter, discipline filter, search box
- `src/ui/equipment_documents.py` — tag filter, attribute filter (after T4 picker wiring)
- `src/ui/audit.py` — event-type multiselect, date range
- `src/ui/rfis.py` — tab choice (Open/Closed/Overdue), status filter if present
- `src/ui/defects.py` — same pattern
- `src/ui/actions.py` — status filter, owner filter

### Important
- Keys must be **stable across reruns** — use the literal string, not an f-string with project_id (project_id changes when the user switches projects, which IS the right time to clear filters).
- Form fields (RFI title, defect description) are NOT filters — leave them alone.

---

## TASK T8 — Auto-clear AI draft state on save (Antigravity)

### Goal
After the user clicks "Save selected to Action Register" or "Apply pre-fill", clear the AI panel state so the next render shows a fresh slate instead of the previous draft.

### Where
Open `src/ui/_ai.py`. In `render_ai_draft`, after a successful action (the user clicks the panel's primary button and the result was saved), clear the relevant session keys:

```python
def _clear_panel_state(key: str) -> None:
    """Remove all session state entries for this AI panel after a save."""
    for k in list(st.session_state.keys()):
        if k.startswith(key) and k != key:  # keep the panel open/closed flag
            del st.session_state[k]
```

Call `_clear_panel_state(key)` from the panel's success path. Test it doesn't kill the panel itself.

---

## TASK T9 — `tag_360_service.py` (Codex)

### Goal
A read-only service that assembles the full where-used view for an equipment tag.

### Implement

```python
# src/services/tag_360_service.py

from __future__ import annotations
import functools
from src.persistence import db
from src.services import lookups_service  # for the bust key pattern

@functools.lru_cache(maxsize=256)
def _cached_assemble(project_id: str, tag: str, _bust: str) -> dict:
    """Internal cached implementation."""
    with db.get_conn() as conn:
        canonical = conn.execute(
            "SELECT attribute, value, unit, source_filename, set_by, set_at "
            "FROM equipment_canonical_values WHERE project_id = ? AND equipment_tag = ?",
            (project_id, tag),
        ).fetchall()

        conflicts = conn.execute(
            "SELECT attribute, detected_at, status "
            "FROM equipment_conflict_records "
            "WHERE project_id = ? AND equipment_tag = ? AND status = 'open'",
            (project_id, tag),
        ).fetchall()

        raw_facts = conn.execute(
            "SELECT f.attribute, f.value, f.unit, d.filename, d.revision "
            "FROM equipment_document_facts f "
            "LEFT JOIN documents d ON f.document_id = d.document_id "
            "WHERE f.project_id = ? AND f.equipment_tag = ?",
            (project_id, tag),
        ).fetchall()

        documents = conn.execute(
            "SELECT DISTINCT d.document_id, d.filename, d.revision, d.status "
            "FROM equipment_document_facts f "
            "JOIN documents d ON f.document_id = d.document_id "
            "WHERE f.project_id = ? AND f.equipment_tag = ? AND d.status != 'Void'",
            (project_id, tag),
        ).fetchall()

        rfis = conn.execute(
            "SELECT rfi_id, number, title, status, response_due_date "
            "FROM rfis WHERE project_id = ? AND related_equipment_tag = ?",
            (project_id, tag),
        ).fetchall()

        defects = conn.execute(
            "SELECT defect_id, number, title, severity, status "
            "FROM defects WHERE project_id = ? AND equipment_tag = ?",
            (project_id, tag),
        ).fetchall()

        actions = conn.execute(
            "SELECT action_id, title, owner, due_date, status "
            "FROM action_items WHERE project_id = ? AND title LIKE ?",
            (project_id, f"%{tag}%"),
        ).fetchall()

        # Compare mentions: scan compare_runs for tag in summary JSON.
        # Use a fuzzy text match — exact JSON parse not required for the drawer.
        compare_mentions = conn.execute(
            "SELECT compare_id, left_label, right_label, created_at "
            "FROM compare_runs WHERE project_id = ? AND summary_json LIKE ?",
            (project_id, f"%{tag}%"),
        ).fetchall()

    return {
        "canonical_values": [dict(r) for r in canonical],
        "open_conflicts": [dict(r) for r in conflicts],
        "raw_facts": [dict(r) for r in raw_facts],
        "documents": [dict(r) for r in documents],
        "rfis": [dict(r) for r in rfis],
        "defects": [dict(r) for r in defects],
        "actions": [dict(r) for r in actions],
        "compare_mentions": [dict(r) for r in compare_mentions],
    }

def assemble(project_id: str, tag: str) -> dict:
    bust = lookups_service._last_audit_id(project_id)
    return _cached_assemble(project_id, tag, bust)
```

**Verify column names against `src/persistence/schema.py`** — the SQL above uses likely names but they must match the schema exactly. If `compare_runs` does not have a `summary_json` column, replace with whatever stores compare summary (may be a file path, in which case skip compare_mentions for now).

### Tests (`tests/services/test_tag_360_service.py`)

1. `test_assemble_empty_tag_returns_empty_lists` — tag with no data → all lists empty
2. `test_assemble_canonical_value_present` — insert canonical row → appears in `canonical_values`
3. `test_assemble_open_conflict_present` — insert open conflict → appears, resolved/dismissed conflicts excluded
4. `test_assemble_dedupes_documents` — same document with multiple facts for the tag → appears once in `documents`
5. `test_assemble_excludes_void_documents` — Void document not in `documents`
6. `test_assemble_finds_rfis_by_related_equipment_tag` — RFI created with the tag → appears
7. `test_cache_busts_after_audit_write` — call assemble, write audit, call again → fresh data

---

## TASK T10 — Streaming response handler in `local_ai_service` (Codex)

### Goal
Add a streaming variant alongside the existing blocking call. Ollama already supports `stream: true`; we just need to consume it and yield chunks.

### Implement

Open `src/services/local_ai_service.py`. Find the existing `generate(...)` function (or whatever the blocking call is named — confirm by reading the file). Add a sibling:

```python
def generate_stream(prompt: str, system: str, model: str, options: dict | None = None) -> Iterator[str]:
    """
    Streaming variant of generate(). Yields text chunks as Ollama produces them.

    On error or unavailable Ollama, raises the same exception generate() would —
    callers should wrap in try/except and fall back to a "Local AI unavailable" message.
    """
    import json
    import urllib.request

    payload = {
        "model": model,
        "prompt": prompt,
        "system": system,
        "stream": True,
        "options": options or {},
    }
    req = urllib.request.Request(
        f"{config.settings.local_ai_base_url}/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=config.settings.local_ai_timeout_s) as resp:
        for line in resp:
            if not line:
                continue
            try:
                chunk = json.loads(line.decode("utf-8"))
            except json.JSONDecodeError:
                continue
            text = chunk.get("response", "")
            if text:
                yield text
            if chunk.get("done"):
                break
```

Use whatever HTTP path / config keys / timeout pattern the existing `generate()` uses. The point is: stream NDJSON from `/api/generate` with `stream: true` and yield the `response` field.

### Tests (`tests/services/test_local_ai_streaming.py`)

1. `test_generate_stream_yields_chunks` — mock the HTTP response with two NDJSON lines → yields both `response` strings in order
2. `test_generate_stream_stops_on_done` — mock with `{"done": true}` → iterator stops
3. `test_generate_stream_handles_invalid_json_line` — middle line is malformed → skipped, continues
4. `test_generate_stream_propagates_http_error` — mock raises `URLError` → propagates (do NOT swallow)

---

## TASK T11 — Wire streaming into `render_ai_draft` (Codex, depends on T10)

### Goal
The "Generate" button in `render_ai_draft` should call `generate_stream` and use `st.write_stream` so the user sees output appear word-by-word instead of waiting 30 seconds for a wall of text.

### What to change

Open `src/ui/_ai.py`. Find where the panel currently runs the AI generation (likely a call to `ai_workflow_service.run_task(...)` or `local_ai_service.generate(...)`). Replace with:

```python
# Old (blocking)
with st.spinner("Generating..."):
    result = ai_workflow_service.run_task(task, context)
    st.text_area("Result", value=result, height=300)

# New (streaming)
placeholder = st.empty()
collected_chunks = []

def _stream_with_collect():
    for chunk in ai_workflow_service.run_task_stream(task, context):
        collected_chunks.append(chunk)
        yield chunk

placeholder.write_stream(_stream_with_collect())
result = "".join(collected_chunks)

# Hand result to whatever the panel does with it (e.g. parser, save buttons)
```

You will need to add a `run_task_stream` method to `ai_workflow_service` that mirrors `run_task` but uses `local_ai_service.generate_stream`. The system prompt, model selection, and audit emission stay identical — only the transport changes. Audit emission should happen once at the end with the joined result, not per chunk.

### Edge cases
- If Ollama is unavailable, `generate_stream` raises immediately. Wrap in try/except and show the existing "Local AI unavailable" warning.
- Strict-JSON tasks (gap scan, priority, scope extract) should still use the blocking `run_task` — streaming partial JSON would break the parser. **Stream only freeform tasks** (project health summary, RFI draft, mismatch explainer, change summary, etc.). Add a flag on `AiWorkflowTask` (e.g. `streamable: bool`) and dispatch accordingly.

---

## TASK T12 — Prefill readers for `defects.py` + `actions.py` (Codex)

### Goal
Match the existing prefill pattern from `rfis.py` so deep-link buttons can pre-populate Defect and Action create forms.

### How `rfis.py` does it (reference)

```python
def _create_form(project_id: str) -> None:
    prefill = st.session_state.get("rfi_create_prefill") or {}
    with st.expander("Create RFI", expanded=bool(prefill)):
        ...
        title = col_b.text_input("Title *", value=prefill.get("title", ""))
        ...
        # After successful submit:
        st.session_state.pop("rfi_create_prefill", None)
```

### Apply the same to `defects.py` create form

Add at the top of the create form:
```python
prefill = st.session_state.get("defect_create_prefill") or {}
```

Pass `value=prefill.get("title", "")` to the title input and `value=prefill.get("equipment_tag", "")` to the equipment-tag picker (or text_input until T4 wires the picker).

After successful save:
```python
st.session_state.pop("defect_create_prefill", None)
```

### Same for `actions.py`

Prefill keys: `title`, `source_note`. Apply same pattern.

### Expander state
If the create form lives inside `st.expander`, set `expanded=bool(prefill)` so it auto-opens when prefill arrives.

### Verify, do not duplicate
If the pattern is already partly there (it may be — check first), only add what is missing. Do not add a duplicate `prefill = ...` line.

---

## Verification (after all waves complete)

```bash
pytest tests/services/test_lookups_service.py -v
pytest tests/services/test_tag_360_service.py -v
pytest tests/services/test_local_ai_streaming.py -v
pytest tests/ -x  # full suite
```

All green. Then manual smoke:

1. Open RFI create form → "Related equipment tag" is a selectbox. Type a new tag via "— Other —" → submits correctly.
2. Open Equipment Schedule → click `[+ RFI]` on any row → RFI page opens with form expanded and tag pre-filled.
3. Open Equipment Document Search → click `🔍` next to any tag → modal opens showing canonical + facts + RFIs + defects + documents.
4. From inside the drawer, click `[+ RFI]` → modal closes, RFI page opens with prefill.
5. Open AI panel on Home → click Generate → text streams in word-by-word.
6. Apply a filter on Register → navigate to Compare → navigate back → filter still applied.
7. Generate an AI draft → save it → AI panel auto-clears for the next generation.

---

## What is NOT in scope for Phase 1

These were considered and explicitly deferred — see `UPCOMING_ROADMAP.md` for the order they should be tackled:

- **Unified Review Queue + Project Health Inbox** — much larger feature; replaces the original C1+C6 design. Combines: open conflicts, AI suggestions awaiting review, overdue RFIs/defects, recent activity feed, stale data warnings. Single landing surface for "what needs my attention".
- **Smart Upload Preview** — preview detected facts/series/placeholder before commit on document upload.
- **Friday Afternoon Status DOCX** — one-click bundled status report (weekly check-in + open RFIs + defects + cashflow risks).
- **Floating page-aware AI chat bubble** — original C4 from the brainstorm.

Skipped entirely (low ROI vs cost):
- Bulk metadata fix on documents
- Saved Views (sticky filters cover most of the value)
- Stateful expander pass (handled per-case where needed)
- Confidence Badges Everywhere audit (semantic system already exists; let it evolve organically)
- Clickable tag links (drawer + deep-link buttons cover the same need with better UX)
