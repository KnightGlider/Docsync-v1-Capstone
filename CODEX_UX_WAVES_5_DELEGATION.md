# Codex Delegation — UX Waves 1–5 (Per-Page Ease-of-Life)

**Context:** DocSync Scheduler — Streamlit + SQLite + SQLAlchemy app. All 17 pages are already wired and working. All service-layer functions already exist. This delegation is **UI-only improvements**: no new tables, no new service contracts, no new pages, no new dependencies. Work entirely inside `src/ui/`.

The only service-layer touch allowed is:
- Reading from `audit_service.list_events(project_id, limit=N)` (already used on Home).
- `navigate_with_prefill(target_page, prefill_key, prefill)` in `src/ui/_components.py` (already exists).
- `status_badge(label, kind)` in `src/ui/_components.py` (already exists).

**DO NOT** add new columns, new tables, new service functions, or new dependencies. If a feature requires a new table, skip it and note it as deferred.

**DO NOT** touch `src/services/`, `src/persistence/`, `src/domain/`, `src/infrastructure/`, `app.py`, or any test files unless explicitly told to below.

**Commit after each wave.** Keep commits small and atomic.

---

## Pre-Work: Read These Files First

Before touching anything, read these files to understand existing patterns:

1. `src/ui/_components.py` — `status_badge()`, `navigate_with_prefill()`, `confirm_dialog()`, `_BADGE_COLORS`, `_get_sidebar_projects()`, sidebar rendering.
2. `src/ui/home.py` — `_collect_home_metrics()`, KPI tile rendering, `_get_projects_cached()`.
3. `src/ui/rfis.py` — existing filter pattern and table rendering (the model for other pages).
4. `src/ui/actions.py` — `source_compare_id` / `source_document_id` FK columns used in UI.
5. `src/ui/tags.py` — `tag_last_result_{project_id}` session state key, `_try_hydrate_from_db()`.
6. `src/ui/procurement.py` — `proc_last_result_{project_id}` session state key.

---

## Wave 1 — Quick UX Fixes

### 1A. Cross-App: Filter Persistence Helper

**File:** `src/ui/_components.py`

Add two utility functions at the module level (near `navigate_with_prefill`):

```python
def get_page_filters(page: str) -> dict:
    """Retrieve persisted filter state for a page."""
    return st.session_state.get(f"_filters_{page}", {})

def set_page_filters(page: str, filters: dict) -> None:
    """Persist filter state for a page so it survives navigation."""
    st.session_state[f"_filters_{page}"] = filters
```

Usage pattern (apply to pages listed below):
- At the top of each filter section, call `filters = get_page_filters("rfis")` to load saved state.
- Use `filters.get("status", "Open")` as the default for each filter widget.
- Immediately after building the widget dict, call `set_page_filters("rfis", {"status": status_val, ...})`.

Apply to these pages: `rfis.py`, `defects.py`, `actions.py`, `register.py`, `equipment.py`.

---

### 1B. Home — Clickable KPI Tiles + "Continue" Strip

**File:** `src/ui/home.py`

**Clickable KPI tiles:**
The 5 KPI tiles (Documents, Open RFIs, Open Defects, Open Actions, AI assists) are currently rendered with `st.metric()`. Wrap each metric in a `st.button` column pattern so the tile is clickable:

```python
# Example for Open RFIs tile
with col:
    st.metric("Open RFIs", m["open_rfis"])
    if st.button("→ View RFIs", key="home_kpi_rfis_btn", use_container_width=True):
        navigate_with_prefill("RFIs", "rfis_prefill", {"status_filter": "Open"})
```

Import: `from src.ui._components import navigate_with_prefill`

Map each tile to its target page + prefill key:
- Documents → `"Register"`, prefill key `"register_prefill"`, prefill `{}`
- Open RFIs → `"RFIs"`, prefill key `"rfis_prefill"`, prefill `{"status_filter": "Open"}`
- Open Defects → `"Defects"`, prefill key `"defects_prefill"`, prefill `{"status_filter": "Open"}`
- Open Actions → `"Actions"`, prefill key `"actions_prefill"`, prefill `{"status_filter": "Open"}`
- AI assists → `"AI Assistant"`, prefill key `""`, prefill `{}`

**"Continue where you left off" strip:**
After the KPI tiles, add a section that shows the last 3 audit events as clickable shortcuts.

```python
from src.services import audit_service

def _render_continue_strip(project_id: str) -> None:
    recent = audit_service.list_events(project_id, limit=3)
    if not recent:
        return
    st.markdown("**Continue where you left off**")
    cols = st.columns(len(recent))
    page_map = {
        "compare_run": "Compare", "compare_export": "Compare",
        "rfi_create": "RFIs", "rfi_patch": "RFIs",
        "defect_create": "Defects", "defect_patch": "Defects",
        "action_create": "Actions", "action_patch": "Actions",
        "tag_approve": "Tag Reconciliation", "tag_import": "Tag Reconciliation",
        "pack_generate": "Commissioning",
        "equipment_import": "Equipment Schedule",
        "ai_assist": "AI Assistant",
    }
    for i, event in enumerate(recent):
        page = page_map.get(event.event_type, None)
        if page is None:
            continue
        label = f"{event.event_type.replace('_', ' ').title()} → {page}"
        if cols[i].button(label, key=f"continue_strip_{i}", use_container_width=True):
            st.session_state["nav"] = page
            st.rerun()
```

Call `_render_continue_strip(project_id)` just below the KPI tiles.

---

### 1C. RFIs — Filter Chips + Quick-Add

**File:** `src/ui/rfis.py`

**Filter chips:**
Find where the status filter is currently rendered. Replace with a `st.radio` or `st.segmented_control` styled as chips:

```python
from src.ui._components import get_page_filters, set_page_filters

saved = get_page_filters("rfis")
status_filter = st.radio(
    "Filter",
    ["All", "Open", "Overdue", "This Week"],
    index=["All", "Open", "Overdue", "This Week"].index(saved.get("status_filter", "Open")),
    horizontal=True,
    key="rfis_status_chip",
)
set_page_filters("rfis", {"status_filter": status_filter})
```

For "Overdue": filter RFIs where `due_date < today` and `status == "Open"`.
For "This Week": filter RFIs where `due_date` is within 7 days.

Apply the prefill from Home: at the top of the RFI render function, check:
```python
prefill = st.session_state.pop("rfis_prefill", {})
if prefill.get("status_filter"):
    set_page_filters("rfis", {"status_filter": prefill["status_filter"]})
```

**Quick-add inline:**
Move the "Create RFI" form to the top of the page, outside of an expander, so it's immediately visible. Keep the existing form fields (`subject`, `description`, `due_date`, `trade`). The submit button should be `type="primary"`. The existing `rfi_service.create()` call is unchanged.

---

### 1D. Defects — Filter Chips + Inline Close + Group Toggle

**File:** `src/ui/defects.py`

**Filter chips** (same pattern as RFIs):
```python
from src.ui._components import get_page_filters, set_page_filters

saved = get_page_filters("defects")
filter_val = st.radio(
    "Filter",
    ["All", "Critical Open", "Past Due", "By Trade"],
    index=...,
    horizontal=True,
    key="defects_status_chip",
)
set_page_filters("defects", {"filter": filter_val})
```

For "Critical Open": `severity == "Critical"` AND `status == "Open"`.
For "Past Due": `due_date < today` AND `status == "Open"`.
For "By Trade": show a second `st.selectbox` with trade options pulled from the defects list.

Apply `defects_prefill` from Home the same way as RFIs above.

**Inline "Close with note":**
For each open defect row, add a small `st.popover("Close")` button (Streamlit 1.30+). Inside the popover, show:
- `closed_by = st.text_input("Closed by")`
- `note = st.text_area("Resolution note")`
- If `st.button("Confirm close")`: call `defect_service.patch(defect_id, DefectPatch(status="Closed", closed_by=closed_by, resolution_note=note))` then `st.rerun()`.

Import: `from src.services.defect_service import patch as patch_defect` and `from src.domain.models import DefectPatch`.

**Group toggle:**
Add `group_by = st.selectbox("Group by", ["None", "Trade", "Area", "Equipment Tag"])` at the top of the list section. When a group is selected, use `itertools.groupby` on the sorted defect list to render an `st.expander(group_name)` per group with the rows inside.

---

### 1E. Actions — Kanban View Toggle + Filter Chips + Source Badge

**File:** `src/ui/actions.py`

**View toggle:**
```python
view = st.radio("View", ["Table", "Kanban"], horizontal=True, key="actions_view_toggle")
```

**Kanban view** (when `view == "Kanban"`):
```python
col_open, col_in_progress, col_done = st.columns(3)
for action in actions:
    target_col = {"Open": col_open, "In Progress": col_in_progress, "Done": col_done}.get(action.status, col_open)
    with target_col:
        with st.container(border=True):
            st.markdown(f"**{action.title}**")
            st.caption(f"Due: {action.due_date or '—'} · {action.owner or 'Unassigned'}")
            if action.priority:
                status_badge(action.priority, "warning" if action.priority == "High" else "muted")
```

**Filter chips** (same pattern):
```python
saved = get_page_filters("actions")
source_filter = st.radio(
    "Source", ["All", "From Compare", "From Document", "Manual"],
    horizontal=True,
    key="actions_source_chip",
)
set_page_filters("actions", {"source": source_filter})
```

Apply filter:
- "From Compare": `action.source_compare_id is not None`
- "From Document": `action.source_document_id is not None`
- "Manual": both are None

Apply `actions_prefill` from Home the same way as RFIs above.

**Source link badge:**
In the table view, for each action row, if `source_compare_id` is not None, render:
```python
if st.button("📄 Compare", key=f"action_src_cmp_{action.action_id}"):
    navigate_with_prefill("Compare", "cmp_prefill", {"compare_id": action.source_compare_id})
```
If `source_document_id` is not None:
```python
if st.button("📁 Document", key=f"action_src_doc_{action.action_id}"):
    navigate_with_prefill("Register", "register_prefill", {"document_id": action.source_document_id})
```

---

### 1F. Register — Sticky Filter + "Compare to Previous" Button + Equipment Badge

**File:** `src/ui/register.py`

**Sticky filter:**
Find the discipline/status filter widgets. Apply `get_page_filters("register")` / `set_page_filters("register", {...})` to persist the user's filter choice across navigation, using the same pattern as RFIs.

Apply `register_prefill` from Home: `prefill = st.session_state.pop("register_prefill", {})`. If `prefill.get("document_id")`, scroll/highlight the row for that document by setting `st.session_state["register_selected_doc"] = prefill["document_id"]`.

**"Compare to previous revision" button:**
For each document row in the list, find where it has a `placeholder_id`. If the document has at least one previous revision (i.e., there are documents in the same placeholder with an older `uploaded_at`), add a small button:
```python
if prev_doc_id:  # the ID of the previous revision in the same placeholder
    if st.button("↔ Compare revisions", key=f"cmp_prev_{doc.document_id}", use_container_width=True):
        navigate_with_prefill(
            "Compare",
            "cmp_prefill",
            {"left_document_id": prev_doc_id, "right_document_id": doc.document_id},
        )
```
To get `prev_doc_id`: use `register_service.list_documents(project_id)`, group by `placeholder_id`, sort by `uploaded_at`, and take the second-most-recent as `prev_doc_id`. Do this computation once outside the loop (not per-row).

**"Equipment in file" badge:**
In the document list row, after the filename, show how many distinct equipment tags are in `equipment_document_facts` for that document. Use the count already available from the existing equipment facts data. Query once: `facts = register_service.search_equipment_documents(project_id)` (already called somewhere on this page) and build a `Counter(f.document_id for f in facts)` map. In the row:
```python
eq_count = eq_count_map.get(doc.document_id, 0)
if eq_count:
    status_badge(f"{eq_count} equip.", "info")
```

---

### 1G. Review Queue — Dismiss with Reason + Inline Excerpt + Snooze

**File:** `src/ui/review_queue.py`

**Dismiss with reason:**
Replace or augment the existing dismiss/navigation button with a `st.popover("Dismiss")`. Inside:
```python
reason = st.text_input("Reason (optional)", key=f"dismiss_reason_{item_id}")
if st.button("Confirm dismiss", key=f"dismiss_confirm_{item_id}"):
    # Write to session state so the item is hidden until next full reload
    dismissed = st.session_state.get("_rq_dismissed", set())
    dismissed.add(item_id)
    st.session_state["_rq_dismissed"] = dismissed
    st.rerun()
```
At the top of the item list render, filter out items whose ID is in `st.session_state.get("_rq_dismissed", set())`.

**Inline excerpt:**
For each review queue item, after the title/severity, add a short excerpt. If the item has a `description` field, show `st.caption(description[:200] + "..." if len(description) > 200 else description)` below the title. If no description, derive a one-line summary from `event_type` + `payload` fields.

**Snooze until date:**
Add a `st.popover("Snooze")` next to the dismiss button. Inside:
```python
snooze_until = st.date_input("Snooze until", key=f"snooze_{item_id}")
if st.button("Snooze", key=f"snooze_confirm_{item_id}"):
    snoozed = st.session_state.get("_rq_snoozed", {})
    snoozed[item_id] = str(snooze_until)
    st.session_state["_rq_snoozed"] = snoozed
    st.rerun()
```
At the top of the item list render, filter out items where today's date < snooze date:
```python
from datetime import date
snoozed = st.session_state.get("_rq_snoozed", {})
today_str = str(date.today())
items = [i for i in items if snoozed.get(i.item_id, "0000") <= today_str]
```
(Note: `item_id` here refers to whatever unique identifier the review queue items carry — use whatever field is the row identifier in `review_queue_service`.)

---

### 1H. Tag Reconciliation — "Resume Latest Run" Shortcut

**File:** `src/ui/tags.py`

The session state key is `f"tag_last_result_{project_id}"`. The page already calls `_try_hydrate_from_db(project_id)` to re-populate from DB on load.

Add at the top of the page render (before the upload/source selection widgets):
```python
raw = st.session_state.get(f"tag_last_result_{project_id}")
if raw and raw.get("suggestions"):
    run_id = raw.get("run_id", "unknown")
    suggestion_count = len(raw.get("suggestions", []))
    st.info(
        f"You have a previous reconcile run ({suggestion_count} suggestions, run ID: `{run_id}`). "
        "Jump to the review step without re-uploading?"
    )
    if st.button("▶ Resume latest run", key="tags_resume_btn", type="primary"):
        # The result is already in session state — just scroll to the review step
        st.session_state["tags_step"] = "review"
        st.rerun()
```

Wire `st.session_state["tags_step"]` into the page's step routing (Step 1 = upload, Step 2 = review, Step 3 = approve). The step routing likely already uses tabs or radio buttons — map `"review"` to the correct tab index and `st.session_state.get("tags_step")` should pre-select it.

---

### 1I. Procurement — "Rehydrate Last Plan" Shortcut

**File:** `src/ui/procurement.py`

The session state key is `f"proc_last_result_{project_id}"`. The result is already saved after each plan run.

Add at the top of the input form section:
```python
last = st.session_state.get(f"proc_last_result_{project_id}")
if last:
    st.info("A procurement plan was run this session. You can restore it without re-entering items.")
    if st.button("↩ Restore last plan", key="proc_restore_btn"):
        # The result is already in session state; skip re-entry and jump to results
        st.session_state["proc_show_results"] = True
        st.rerun()
```

Check `st.session_state.get("proc_show_results")` at the top of the results rendering section and render the result panel directly if True. The existing `result = st.session_state.get(f"proc_last_result_{project_id}")` guard already does this — just ensure the flow jumps past the input form.

---

## Wave 2 — Daily Triage Polish

### 2A. Review Queue — Bulk Acknowledge

**File:** `src/ui/review_queue.py`

Add a "Morning triage" mode toggle at the top:
```python
triage_mode = st.checkbox("Morning triage mode (bulk acknowledge)", key="rq_triage_mode")
```

When `triage_mode` is True:
- Add a checkbox per item: `selected = st.checkbox("", key=f"rq_sel_{item_id}")`.
- After the list, show a "Acknowledge selected" button:
  ```python
  if st.button("✅ Acknowledge selected", type="primary"):
      acked = [i for i in items if st.session_state.get(f"rq_sel_{i.item_id}")]
      dismissed = st.session_state.get("_rq_dismissed", set())
      for i in acked:
          dismissed.add(i.item_id)
      st.session_state["_rq_dismissed"] = dismissed
      st.rerun()
  ```

---

### 2B. Home — "Today's Focus" Notepad

**File:** `src/ui/home.py`

Add a collapsible notepad section below the "Continue" strip:
```python
with st.expander("📝 Today's focus", expanded=False):
    today_key = f"focus_note_{project_id}_{date.today().isoformat()}"
    note = st.text_area(
        "Notes for today (auto-saved to session)",
        value=st.session_state.get(today_key, ""),
        key=f"focus_ta_{project_id}",
        height=100,
        placeholder="What needs to happen today?",
    )
    st.session_state[today_key] = note
```

This is session-state only (no DB write). It resets each day naturally because the key includes the date.

---

## Wave 3 — Cross-Page Handoffs

### 3A. Action Register — Source Context Panel

**File:** `src/ui/actions.py`

When an action is selected (or in the detail view), if `source_compare_id` is set, show a collapsible card:
```python
if action.source_compare_id:
    with st.expander("📄 Origin: Compare result", expanded=False):
        cmp_raw = st.session_state.get(f"cmp_last_result_{project_id}")
        if cmp_raw and cmp_raw.get("compare_id") == action.source_compare_id:
            st.write(f"**Left:** {cmp_raw.get('left_label', '—')}  |  **Right:** {cmp_raw.get('right_label', '—')}")
            st.write(f"**Status:** {cmp_raw.get('diff_status', '—')}")
        else:
            st.caption(f"Compare ID: `{action.source_compare_id}` (load Compare page to see full result)")
        if st.button("Open in Compare →", key=f"action_open_cmp_{action.action_id}"):
            navigate_with_prefill("Compare", "cmp_prefill", {"compare_id": action.source_compare_id})
```

If `source_document_id` is set, show similarly:
```python
if action.source_document_id:
    with st.expander("📁 Origin: Document", expanded=False):
        st.caption(f"Document ID: `{action.source_document_id}`")
        if st.button("Open in Register →", key=f"action_open_doc_{action.action_id}"):
            navigate_with_prefill("Register", "register_prefill", {"document_id": action.source_document_id})
```

---

### 3B. Revision Compare — "Jump to Equipment" + "Compare to Previous" Pre-Fill

**File:** `src/ui/compare.py`

In the AI equipment airflow comparison table (the structured UI added recently), for each row with an equipment tag, add a small button:
```python
if st.button("→ Equipment", key=f"cmp_eq_jump_{tag}"):
    navigate_with_prefill(
        "Equipment Document Search",
        "eqdoc_prefill",
        {"equipment_tag": tag},
    )
```

**File:** `src/ui/equipment_documents.py`

At the top of the render, consume the prefill:
```python
prefill = st.session_state.pop("eqdoc_prefill", {})
if prefill.get("equipment_tag"):
    st.session_state["eqdoc_tag_filter"] = prefill["equipment_tag"]
```

Then use `st.session_state.get("eqdoc_tag_filter", "")` as the default value for the tag search input.

---

### 3C. Equipment Schedule — Conflict Indicator + Open-in-Search Button

**File:** `src/ui/equipment.py`

At the top of the Equipment Schedule render, after loading the equipment list, also load open conflicts:
```python
from src.services import canonical_equipment_service
conflicts = canonical_equipment_service.get_open_conflicts(project_id)
conflict_tags = {c.equipment_tag for c in conflicts}
```

In the equipment table row rendering, add a red dot next to the tag if it has an open conflict:
```python
tag_display = f"🔴 {eq.tag}" if eq.tag in conflict_tags else eq.tag
```

Add an "Open in Equipment Document Search" button per row:
```python
if st.button("🔍 Search docs", key=f"eq_search_{eq.tag}"):
    navigate_with_prefill(
        "Equipment Document Search",
        "eqdoc_prefill",
        {"equipment_tag": eq.tag},
    )
```

---

## Wave 4 — Equipment Trust Layer

### 4A. Equipment Document Search — Filter + Sort + Canonical Presets

**File:** `src/ui/equipment_documents.py`

**Filter by attribute:**
Add a `st.multiselect("Filter by attribute", options=all_attributes)` where `all_attributes` is derived from the facts list. Apply the filter before rendering.

**Sort by open-conflict count:**
Add `sort_by = st.radio("Sort by", ["Tag", "Conflict count"], horizontal=True)`. When "Conflict count": build `conflict_count_map = Counter(c.equipment_tag for c in open_conflicts)` and sort the grouped facts list by `conflict_count_map.get(tag, 0)` descending.

**Canonical preset buttons:**
For numeric conflict rows (where all values are parseable as floats), show two buttons next to the "Set canonical" form:
```python
nums = [float(v) for v in values if v.replace(".", "").replace("-", "").isdigit()]
if nums:
    col1, col2 = st.columns(2)
    if col1.button("Set max", key=f"preset_max_{tag}_{attr}"):
        canonical_equipment_service.set_canonical_value(project_id, tag, attr, str(max(nums)), actor=actor)
        st.rerun()
    if col2.button("Set mean", key=f"preset_mean_{tag}_{attr}"):
        mean_val = round(sum(nums) / len(nums), 2)
        canonical_equipment_service.set_canonical_value(project_id, tag, attr, str(mean_val), actor=actor)
        st.rerun()
```

**Source document link:**
The fact rows already have `document_id`. Render it as a clickable button:
```python
if st.button(f"📁 {fact.source_filename or fact.document_id[:8]}", key=f"src_link_{fact.fact_id}"):
    navigate_with_prefill("Register", "register_prefill", {"document_id": fact.document_id})
```

---

## Wave 5 — Advanced Polish (Lower Priority)

These are more involved. Implement only after Waves 1–4 are fully committed and smoke-tested.

### 5A. Action Register — One-Click Convert to RFI

**File:** `src/ui/actions.py`

For each Action in the table, add a "→ RFI" button:
```python
if st.button("→ RFI", key=f"action_to_rfi_{action.action_id}"):
    navigate_with_prefill(
        "RFIs",
        "rfis_prefill",
        {
            "subject": action.title,
            "description": action.description or "",
            "trade": action.trade or "",
        },
    )
```

**File:** `src/ui/rfis.py`

Consume the prefill at the top of the create form:
```python
prefill = st.session_state.pop("rfis_prefill", {})
default_subject = prefill.get("subject", "")
default_description = prefill.get("description", "")
default_trade = prefill.get("trade", "")
```
Use these as `value=` defaults in the form fields.

---

### 5B. RFIs — "Send to engineer" draft email

**File:** `src/ui/rfis.py`

For each open RFI with an AI summary available in session state, show a "Draft email" button:
```python
if st.button("✉ Draft email", key=f"rfi_email_{rfi.rfi_id}"):
    body = (
        f"Subject: RFI – {rfi.subject}\n\n"
        f"Dear Engineer,\n\nWe raise the following RFI for your response:\n\n"
        f"{rfi.description}\n\n"
        f"Please respond by {rfi.due_date or 'as soon as possible'}.\n\n"
        f"Regards,\n[Your name]"
    )
    st.session_state[f"rfi_email_draft_{rfi.rfi_id}"] = body
    st.rerun()

draft = st.session_state.get(f"rfi_email_draft_{rfi.rfi_id}")
if draft:
    st.text_area("Email draft (copy manually)", value=draft, height=200, key=f"rfi_email_ta_{rfi.rfi_id}")
```

---

### 5C. Defects — Photo Gallery

**File:** `src/ui/defects.py`

For defects that have a `photo_path` value (the managed copy path stored by `defect_service.create`), add a photo thumbnail in the row:
```python
if defect.photo_path and Path(defect.photo_path).exists():
    st.image(defect.photo_path, width=120)
```

Import `from pathlib import Path`.

---

### 5D. Project Knowledge — Weekly Check-In Carry-Over Card

**File:** `src/ui/project_knowledge.py`

At the top of the chat section (before the question input), show the most recent weekly check-in note if one exists:
```python
from src.services import weekly_checkin_service  # already exists

recent_note = weekly_checkin_service.get_latest(project_id)  # returns str | None
if recent_note:
    with st.expander("📋 Carry-overs from last check-in", expanded=False):
        st.markdown(recent_note)
```

If `weekly_checkin_service.get_latest` doesn't exist, check `src/services/` for the weekly check-in service — it may be named differently. The weekly check-in notes are stored as Markdown files under `data/projects/{project_id}/weekly_checkins/YYYY-MM-DD.md`. If no service method exists, read the most recent file directly:
```python
from pathlib import Path
from src import config

checkins_dir = Path(config.settings.data_dir) / "projects" / project_id / "weekly_checkins"
if checkins_dir.exists():
    notes = sorted(checkins_dir.glob("*.md"))
    if notes:
        recent_text = notes[-1].read_text(encoding="utf-8")
        with st.expander(f"📋 Last check-in ({notes[-1].stem})", expanded=False):
            st.markdown(recent_text)
```

---

## Testing Instructions

After each wave, run:
```
pytest tests/ -x -q --tb=short
```

All 467 tests must still pass. If any test fails, fix it before committing.

Also run manually:
```
python -c "import app; print('OK')"
```

Do a manual click-through of each modified page after each wave. Key regression risks:
- Sidebar project list still loads (Wave 1 doesn't touch `_components.py` sidebar code — only adds helpers).
- KPI tiles on Home still show correct counts (Wave 1B adds buttons below metrics, not replacing them).
- Equipment page still loads when there are zero equipment rows.
- Tag Reconciliation still works with fresh load (no `tag_last_result` in session state).

---

## Commit Messages

Use these prefixes:
- `feat(ui/home):` for Wave 1B changes
- `feat(ui/rfis):` for Wave 1C
- `feat(ui/defects):` for Wave 1D
- `feat(ui/actions):` for Wave 1E
- `feat(ui/register):` for Wave 1F
- `feat(ui/review_queue):` for Wave 1G + 2A
- `feat(ui/tags):` for Wave 1H
- `feat(ui/procurement):` for Wave 1I
- `feat(ui/_components):` for Wave 1A helper additions
- `feat(ui/equipment):` for Wave 3C + 4A

Commit each wave as its own commit. Do not squash all waves into one commit.

---

## What NOT to Do

- Do NOT add any new Python packages to `requirements.txt` or `pyproject.toml`.
- Do NOT add `st.cache_data` decorators (those were handled in the previous performance pass).
- Do NOT modify any file in `src/services/`, `src/persistence/`, `src/domain/`, `src/infrastructure/`.
- Do NOT create any new pages or add new entries to the `PAGES` dict in `app.py`.
- Do NOT touch test files — the suite must stay green as-is.
- Do NOT add `st.spinner()` wrappers (handled in the previous pass).
- Do NOT implement anything from the "Nice-to-have" tiers unless Waves 1–4 are fully complete and all tests pass.
- Do NOT implement Tier 1/2/3 from the HVAC Contractor Feature Roadmap (those are separate larger features: Site Daily Standup Report, QR Code scan, TAB sign-off report, etc.). Those require schema changes and are out of scope for this delegation.

If you are unsure whether something requires a schema change, **do not implement it** — leave a `# DEFERRED: needs schema change` comment and move on.
