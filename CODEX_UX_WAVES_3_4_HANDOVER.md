# Codex Handover — UX Phases 1-5 Waves 3 & 4

**Date:** 2026-05-16  
**Root path:** `C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT`  
**Test count at handover:** 467 real tests (460 pass in full suite due to 7 pre-existing flaky UI
tests that fail only due to SQLite state contamination across the 30-min full run — all 7 pass in
isolation. Run `python -m pytest tests/services/ tests/domain/ -q --tb=no` for a fast clean check.)

> Run health check before starting:
> ```
> cd "C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT"
> git status --short
> python -m pytest tests/ -q --tb=no 2>$null | tail -3
> python -c "import app; print('app imports OK')"
> ```

---

## What Is Already Done (Waves 1 & 2)

These files exist and are working — **DO NOT recreate them, only read and use them:**

### New service files (Wave 1)
- `src/services/lookups_service.py` — LRU-cached pickers: `equipment_tags()`, `documents_for_picker()`, `people_seen()`, `levels_seen()`, `areas_seen()`
- `src/services/tag_360_service.py` — `assemble(project_id, tag)` → 360° dict
- `src/services/review_queue_service.py` — `get_attention_items()`, `count_attention_items()`

### New domain additions (Wave 1)
- `src/domain/models.py` — `StagedUpload` class added
- `src/domain/enums.py` — `EventType.STATUS_REPORT_EXPORT` added

### New UI files (Wave 1 & 2)
- `src/ui/_chat_bubble.py` — `render_chat_bubble(project_id)` sidebar AI panel
- `src/ui/_pickers.py` — `equipment_tag_picker`, `document_picker`, `person_picker`, `level_picker`, `area_picker`
- `src/ui/_drawers.py` — `show_tag_360(project_id, tag)` @st.dialog modal
- `src/ui/review_queue.py` — Review Queue page with `render()` function

### Service additions (Wave 2)
- `src/services/local_ai_service.py` — `chat_stream()` function added (streaming Ollama)
- `src/services/ai_workflow_service.py` — `run_task_stream()` + `_STREAMABLE_TASKS` set added
- `src/services/weekly_checkin_service.py` — `export_status_docx(project_id, actor)` added
- `src/services/register_service.py` — `analyze_upload()` + `commit_staged_upload()` added

### UI additions (Wave 2)
- `src/ui/_ai.py` — `_clear_panel_state(key)` + streaming wiring in `render_ai_draft()` added
- `src/ui/defects.py` — `defect_create_prefill` reader added to create form
- `src/ui/project_knowledge.py` — "Generate weekly status DOCX" button added to Weekly Check-In tab

### Tests (Wave 1 & 2)
- `tests/services/test_review_queue_service.py` (11 tests)
- `tests/services/test_local_ai_streaming.py` (8 tests)
- `tests/services/test_register_service_preview.py` (6 tests)
- 5 new tests added to `tests/services/test_weekly_checkin_service.py`

---

## What You Need to Do (Waves 3 & 4)

Work in this order. Each group has no file conflicts within the group — run them sequentially or in parallel if careful.

---

## WAVE 3 — Wiring & Navigation (do these first)

### W3-A: `src/ui/_components.py` — Add navigate_with_prefill + wire chat bubble + project switch clear

READ `src/ui/_components.py` first. Find `render_sidebar()`.

**Task 1: Add `navigate_with_prefill`** (Phase 1 T3)

Read `app.py` to find the exact session state key used by the sidebar nav selector (look for `st.sidebar.selectbox` or `st.sidebar.radio` — note the `key=` argument). Then add this function to `_components.py`:

```python
def navigate_with_prefill(
    target_page: str,
    prefill_key: str,
    prefill: dict,
) -> None:
    """Navigate to target_page and pre-populate a form via session state."""
    import streamlit as st
    st.session_state[prefill_key] = prefill
    st.session_state["<EXACT_NAV_KEY_FROM_APP_PY>"] = target_page  # fill in exact key
    st.rerun()
```

**Task 2: Wire `render_chat_bubble` at bottom of `render_sidebar`** (Phase 5 T2)

At the very end of `render_sidebar()`, just before the `return` or closing, add:

```python
from src.ui._chat_bubble import render_chat_bubble
render_chat_bubble(st.session_state.get("sel_project_id"))
```

**Task 3: Clear chat history on project switch** (Phase 5 T3)

In `render_sidebar()`, find where `st.session_state["sel_project_id"]` is set (project selector). Immediately after that line add:

```python
st.session_state.pop("bubble_history", None)
```

---

### W3-B: `app.py` + `src/ui/home.py` — Review Queue wiring (Phase 2 T3 + T4)

**In `app.py`:**

Read `app.py` first to understand the PAGES dict structure. Add the review_queue page:

```python
from src.ui import review_queue  # add with other imports
```

In the PAGES dict, add between "Action Register" and "Project Timeline":
```python
"Review Queue": review_queue.render,
```

For the sidebar badge: find where the page selector renders. The badge logic adds `🔴 Review Queue (N)` to the sidebar label when there are attention items. Read `UX_PHASE_2_DELEGATION.md` Task T3 for the full badge implementation — it involves replacing the page label in the selectbox options and stripping the badge prefix before dispatching.

**In `src/ui/home.py`:**

Read `home.py` to find where KPI metrics are queried and displayed. Find `metrics = {...}` or similar. Add:

```python
from src.services import review_queue_service
metrics["attention_count"] = review_queue_service.count_attention_items(selected)
```

Then in the KPI display section, find the last row of metric tiles (currently 2 columns) and add a third:
```python
col_attention.metric("Needs Attention", metrics.get("attention_count", 0))
```

Read `UX_PHASE_2_DELEGATION.md` Task T4 for the exact implementation.

---

## WAVE 4 — Form Pages & Register UI (do after Wave 3)

### W4-A: `src/ui/rfis.py` — Picker wiring + deep-link button (Phase 1 T4 + T5)

READ `src/ui/rfis.py` first.

Add import at top:
```python
from src.ui._pickers import equipment_tag_picker, person_picker
```

In `_create_form` (or whatever the create form function is named):
- Replace the "Related equipment tag" `st.text_input` with `equipment_tag_picker(project_id, key="rfi_equip_tag_picker", value=prefill.get("related_equipment_tag", ""))`
- Replace "Raised by" `st.text_input` with `person_picker(project_id, key="rfi_raised_by_picker", value=prefill.get("raised_by", ""))`

In `_render_close_panel` (if it exists):
- Replace "Closed by" `st.text_input` with `person_picker(project_id, key="rfi_closed_by_picker")`

Sticky filters (T7): Give these filter widgets stable keys initialized from session state:
- Status filter (Open/Closed/Overdue tabs or selectbox): key `"rfi_status_filter"`
- Any other filter controls

---

### W4-B: `src/ui/defects.py` — Picker wiring (Phase 1 T4)

READ `src/ui/defects.py` first (prefill reader already added in Wave 2).

Add import:
```python
from src.ui._pickers import equipment_tag_picker, person_picker
```

In the create form:
- Replace "Equipment tag" `st.text_input` with `equipment_tag_picker(project_id, key="def_equip_tag_picker", value=prefill.get("equipment_tag", ""))`
- Replace "Reported by" with `person_picker(project_id, key="def_reported_by_picker")`

In close panel (if present):
- Replace "Closed by" with `person_picker(project_id, key="def_closed_by_picker")`

Deep-link button (T5) in the defect detail panel:
```python
from src.ui._components import navigate_with_prefill
if st.button("+ Linked RFI", key=f"def_rfi_{row['defect_id']}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"RFI linked to defect {row.get('defect_id')}",
        "query_text": f"Defect: {row.get('title', '')}. Equipment: {row.get('equipment_tag', '—')}.",
        "related_equipment_tag": row.get("equipment_tag"),
    })
```

Sticky filters (T7): `"def_status_filter"` key on any filter controls.

---

### W4-C: `src/ui/actions.py` — Picker wiring (Phase 1 T4)

READ `src/ui/actions.py` first (prefill reader already present).

Add import:
```python
from src.ui._pickers import person_picker, area_picker
```

In the create form:
- Replace "Owner" `st.text_input` with `person_picker(project_id, key="act_owner_picker", value=prefill.get("owner", ""))`
- Replace "Area" `st.text_input` (if present) with `area_picker(project_id, key="act_area_picker")`

Sticky filters (T7): `"act_status_filter"`, `"act_owner_filter"` keys.

---

### W4-D: `src/ui/equipment.py` — Deep-link buttons + drawer button (Phase 1 T5 + T6)

READ `src/ui/equipment.py` first.

Add imports:
```python
from src.ui._components import navigate_with_prefill
from src.ui._drawers import show_tag_360
```

Per equipment row (find where individual equipment rows are rendered), add action buttons:
```python
c1, c2, c3, c4 = st.columns(4)
if c1.button("+ RFI", key=f"equip_rfi_{tag}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {"title": f"Equipment query: {tag}", "related_equipment_tag": tag})
if c2.button("+ Defect", key=f"equip_def_{tag}"):
    navigate_with_prefill("Defects", "defect_create_prefill", {"title": f"Defect: {tag}", "equipment_tag": tag})
if c3.button("+ Action", key=f"equip_act_{tag}"):
    navigate_with_prefill("Actions", "action_create_prefill", {"title": f"Action: {tag}"})
if c4.button("🔍", key=f"equip_drawer_{tag}", help=f"Show everything about {tag}"):
    show_tag_360(project_id, tag)
```

---

### W4-E: `src/ui/equipment_documents.py` — Picker, deep-link, drawer, sticky filters (Phase 1 T4+T5+T6+T7)

READ `src/ui/equipment_documents.py` first.

Add imports:
```python
from src.ui._pickers import equipment_tag_picker
from src.ui._components import navigate_with_prefill
from src.ui._drawers import show_tag_360
```

- Replace tag search filter `st.text_input` with `equipment_tag_picker(project_id, key="eqdoc_tag_filter", allow_freetype=True)`
- Sticky filter key: `"eqdoc_tag_filter"` (already named above), `"eqdoc_attr_filter"` for any attribute filter

On conflict rows, add deep-link button:
```python
if st.button("+ RFI about conflict", key=f"eqdoc_rfi_{tag}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {
        "title": f"Conflicting values for {tag}",
        "related_equipment_tag": tag,
    })
```

Next to each tag in search results, add drawer button:
```python
if st.button("🔍", key=f"eqdoc_drawer_{tag}_{row_idx}", help=f"Show everything about {tag}"):
    show_tag_360(project_id, tag)
```

---

### W4-F: `src/ui/tags.py` — Picker, deep-link, drawer (Phase 1 T4+T5+T6)

READ `src/ui/tags.py` first.

Add imports:
```python
from src.ui._pickers import equipment_tag_picker
from src.ui._components import navigate_with_prefill
from src.ui._drawers import show_tag_360
```

- Replace tag filter `st.text_input` with `equipment_tag_picker(project_id, key="tags_tag_filter", allow_freetype=True)`

On mismatch rows:
```python
if st.button("+ RFI re: mismatch", key=f"tags_rfi_{tag}"):
    navigate_with_prefill("RFIs", "rfi_create_prefill", {"title": f"Tag mismatch: {tag}", "related_equipment_tag": tag})
if st.button("🔍", key=f"tags_drawer_{tag}"):
    show_tag_360(project_id, tag)
```

---

### W4-G: `src/ui/register.py` — Phase 3 preview UI + sticky filters (Phase 3 T3 + Phase 1 T7)

READ `src/ui/register.py` first (it is large and complex — read it fully before editing).

**Phase 3 T3 — Upload Preview UI:**

Find the file upload section (likely `st.file_uploader`). Replace the current direct-upload flow with a 2-step preview flow:

Step 1: After file is selected, call `register_service.analyze_upload()` to get `StagedUpload`.
Step 2: Show a preview form with the staged data. Let user edit detected fields (series, placeholder, revision, status).
Step 3: On confirm, call `register_service.commit_staged_upload()`.

Key code pattern:
```python
uploaded = st.file_uploader("Upload document", type=["pdf","docx","xlsx","csv","png","jpg"])
if uploaded:
    staged_key = f"staged_{uploaded.name}"
    if staged_key not in st.session_state:
        with st.spinner("Analysing…"):
            staged = register_service.analyze_upload(
                project_id=selected,
                filename=uploaded.name,
                file_bytes=uploaded.read(),
            )
        st.session_state[staged_key] = staged
    staged = st.session_state[staged_key]

    with st.expander("Preview & confirm upload", expanded=True):
        # Show detected fields, allow edits
        series_name = st.text_input("Series", value=staged.detected_series_name or "")
        revision = st.text_input("Revision", value=staged.detected_revision or "")
        status = st.selectbox("Status", ["Draft","IFC","Approved"], 
                              index=["Draft","IFC","Approved"].index(staged.detected_status) if staged.detected_status in ["Draft","IFC","Approved"] else 0)
        # Show equipment facts preview
        if staged.equipment_facts:
            st.caption(f"Detected {len(staged.equipment_facts)} equipment facts")
        
        if st.button("✅ Confirm upload", key="confirm_staged_upload"):
            staged.detected_series_name = series_name
            staged.detected_revision = revision
            staged.detected_status = status
            doc_id = register_service.commit_staged_upload(selected, staged, actor="local_user")
            st.success(f"Uploaded — document ID: {doc_id}")
            del st.session_state[staged_key]
            st.rerun()
```

Read the delegation file `UX_PHASE_3_DELEGATION.md` Task T3 for the full detailed implementation.

**Phase 1 T7 — Sticky filters in register.py:**

For each filter widget (series filter, status filter, discipline filter, search box), add a stable key and initialize from session state:
```python
key = "reg_series_filter"
if key not in st.session_state:
    st.session_state[key] = "All"
series_filter = st.selectbox("Series", ["All", ...], key=key)
```

Apply to: `"reg_series_filter"`, `"reg_status_filter"`, `"reg_discipline_filter"`, `"reg_search_box"`

---

### W4-H: `src/ui/audit.py` — Sticky filters (Phase 1 T7)

READ `src/ui/audit.py` first. Apply sticky filter keys to:
- Event type multiselect: key `"audit_event_type_filter"`
- Date range inputs: keys `"audit_date_from"`, `"audit_date_to"`

---

## UX Phase 3 Delegation File

The full Phase 3 spec is at: `C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT\UX_PHASE_3_DELEGATION.md`

Read it before doing W4-G register.py work.

---

## Final Verification (run after all waves complete)

```powershell
cd "C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT"
python -c "import app; print('app imports OK')"
python -m pytest tests/ -q --tb=no 2>$null | tail -3
python -m ruff check src tests app.py
```

The suite should be ≥ 476 tests (current count) — no regressions.

Then manual smoke:
1. Navigate to Review Queue — items appear, "Go to" buttons navigate correctly
2. Open RFI create form — Equipment tag is a selectbox, not text_input
3. Open Equipment Schedule — click `🔍` on a tag — modal opens with 4 tabs
4. From Equipment drawer, click `+ RFI` — navigates to RFIs with form pre-filled
5. Upload a document in Register — preview form appears before commit
6. Apply filter in Register — navigate away and back — filter persists
7. Sidebar shows "🔴 Review Queue (N)" badge when items exist
8. "Ask the AI" panel appears at bottom of sidebar (when Ollama running)

---

## Update CLAUDE_HANDOVER.md When Done

After all waves complete, update `CLAUDE_HANDOVER.md`:
- Section 5 Module Status: change all UX Phase rows from "⏳ NOT implemented" to "✅ done"
- Section 8 What To Do Next: replace UX phases with "PERFORMANCE_REVIEW.md P1 fixes"
- Section 11 Delegation Files: update status to "✅ Implemented"

Also update `CLAUDE.md` decision log bottom entries to reflect UX Phases 1-5 complete.
