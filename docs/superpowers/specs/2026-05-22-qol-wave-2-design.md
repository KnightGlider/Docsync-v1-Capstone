# QoL Wave 2 — Balanced Sampler Design

**Date:** 2026-05-22  
**Constraint:** Improve existing pages, no brand-new sidebar pages. Chrome (app.py + shared components) is in scope.  
**Themes:** Cross-page glue · Power-user shortcuts · Guidance & trust · Field/site usability  

---

## Context

DocSync HVAC has a solid service layer and 17 completed modules. Wave 2 targets the **day-to-day feel** experienced by an HVAC contractor using the app on-site or in the office. The 11 features below were selected to span four UX themes without duplicating anything already shipped in Wave 1 / the parallel perf pass (May 2026).

Already shipped and out of scope: Home KPI shortcuts, Review Queue deep links, Action↔Timeline bidirectional nav, Commissioning prefill flow, Export preflight warning, quick status chips on RFIs, "show only mine" filter, success-message next-step buttons, W1-T1 through W1-T7 and W3-T1 through W3-T6.

---

## Feature Catalogue

### Theme G — Cross-Page Glue

#### G1 · Related-items panel

**Problem:** A contractor opens an RFI detail, then manually navigates to the Action Register to check if there is a follow-up action, then back to defects to see the related fault. There is no automatic "join the dots" surface.

**Design:**  
New module `src/services/links_service.py`. Single public function:

```python
def related_items(
    project_id: str,
    entity_type: str,   # "rfi" | "defect" | "action" | "document" | "equipment_tag"
    entity_id: str,
) -> dict[str, list[dict]]
```

Returns up to five slots: `rfis`, `defects`, `actions`, `documents`, `equipment_tags`. Each slot is at most 10 rows. No new schema table — the function queries existing FKs and shared text tokens:

- **rfi → defects**: `defects` rows whose `description` or `location` contains the RFI number (uses `LIKE '%<rfi_id>%'`).
- **rfi → actions**: `action_items.source_compare_id` or `action_items.title LIKE '%<rfi_id>%'`.
- **defect → rfis / actions**: same reverse pattern.
- **action → documents**: `action_items.source_document_id` FK.
- **document → equipment_tags**: `equipment_document_facts.equipment_tag` for that document.
- **equipment_tag → documents**: `equipment_document_facts.document_id` → join `documents`.

UI: `src/ui/_components.py` gets a new `render_related_items(entity_type, entity_id, project_id)` helper. Each of the five pages (rfis.py, defects.py, actions.py, register.py, equipment_documents.py) calls it inside its detail panel. Renders as a collapsible `st.expander("🔗 Related items")` with one sub-section per non-empty slot, each row as a one-line chip with a `navigate_with_prefill` button.

**Boundaries:**  
- Read-only. No writes, no audit event.  
- Gracefully returns empty slots on error (try/except with log.warning).  
- `links_service` does not import any UI module (no circular dependency).

---

#### G2 · Reversible deep-link breadcrumb

**Problem:** `navigate_with_prefill` is one-way. The user jumps from Review Queue → Equipment Document Search and has no "back" button.

**Design:**  
`src/ui/_components.py` gains two tiny helpers:

```python
def push_nav_origin(label: str, page: str, prefill_key: str | None, prefill_data: dict | None) -> None:
    """Push the current location onto a session-state stack before navigating away."""

def render_back_breadcrumb() -> None:
    """If a nav-origin stack entry exists, render a '← Back to <label>' button."""
```

`push_nav_origin` stores up to 3 hops in `st.session_state["_nav_stack"]` (list of dicts). Oldest hop is discarded when the list would exceed 3.

`render_back_breadcrumb` is called at the top of pages that are common jump targets: `equipment_documents.py`, `actions.py`, `rfis.py`, `defects.py`, `timeline.py`. It pops the last entry and calls `navigate_with_prefill` in reverse.

All callers of `navigate_with_prefill` that currently exist can stay unchanged; `push_nav_origin` is only called explicitly at explicit jump points (Review Queue "Go to" buttons, Home KPI tiles, Related-items chip buttons). No global monkey-patching.

**Boundaries:**  
- Pure session-state. No DB read/write.  
- Max 3-hop stack — prevents infinite back chains.

---

### Theme P — Power-User Shortcuts

#### P1 · Saved filter views

**Problem:** The contractor always opens Action Register filtered to "High + Critical, Incomplete, assigned to me". They re-key this every visit.

**Design:**  
New schema table `saved_views`:

```sql
saved_views (
    view_id    TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    page_key   TEXT NOT NULL,   -- e.g. "actions", "rfis", "defects"
    label      TEXT NOT NULL,
    filters    TEXT NOT NULL,   -- JSON blob
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
)
-- Index: ix_saved_views_project_page (project_id, page_key)
```

New `src/services/saved_views_service.py`:

```python
save_view(project_id, page_key, label, filters: dict, actor) -> SavedView
list_views(project_id, page_key) -> list[SavedView]
delete_view(view_id) -> None
```

`save_view` emits no audit event (UI preference, not project data). `delete_view` is hard-delete (no soft-delete; views are easily recreated).

Migration guard: `_ensure_saved_views(engine)` — `CREATE TABLE IF NOT EXISTS`. Called from `apply_migrations()`.

UI: `src/ui/_components.py` gets `render_saved_views_toolbar(page_key, project_id, current_filters: dict, on_load: Callable)`. Pages that have filter toolbars (actions.py, rfis.py, defects.py, register.py) call this at the top of their filter section. The toolbar shows a "💾 Save current filters" button that opens an inline name input + Save, and a "Load saved view" selectbox. Selecting a view calls `on_load(filters)` which the page uses to set its widget state and call `st.rerun()`.

**Boundaries:**  
- No audit event on save/delete (preference data, not project data).  
- Max 10 saved views per project per page (enforced in `save_view`; raises `ValueError` if exceeded).  
- JSON blob is opaque to the service — the UI owns serialisation.

---

#### P2 · Bulk multi-select actions

**Problem:** Contractor has 12 defects to mark Closed after a site walk. They click into each one individually.

**Design:**  
Service additions (no schema changes):

```python
# defect_service.py
def patch_many_defects(project_id: str, defect_ids: list[str], patch: DefectPatch, actor: str) -> int

# rfi_service.py  
def patch_many_rfis(project_id: str, rfi_ids: list[str], patch: RfiPatch, actor: str) -> int

# action_service.py
def patch_many_actions(project_id: str, action_ids: list[str], patch: ActionPatch, actor: str) -> int
```

Each runs a single `UPDATE ... WHERE id IN (...)` and emits one audit event with `count` in the payload (not N individual events — keeps audit log readable). Uses same transaction guard pattern.

UI: `rfis.py`, `defects.py`, `actions.py` list views get a checkbox column via `st.data_editor` (already used in several pages) or a `st.checkbox` per row. A sticky footer bar appears when ≥1 row is selected, offering the most common bulk transitions:
- Defects: "Mark Closed", "Mark In Progress"
- RFIs: "Mark In Progress", "Mark Closed"
- Actions: "Mark Done", "Mark In Progress"

Footer uses `st.container` with a `st.columns([..., 1])` layout so action buttons are right-aligned. On confirm, calls `patch_many_*`, shows `st.toast(f"{n} items updated.")`, clears selection, reruns.

**Boundaries:**  
- Bulk patch is a subset of existing single-item patch (same field validation).  
- One audit event per bulk operation (payload: `count`, `field_changed`, `new_value`).  
- Selection state lives in `st.session_state` and is cleared on page nav.

---

#### P3 · Undo last action

**Problem:** Contractor accidentally marks an RFI closed. They must re-open it manually knowing the original state.

**Design:**  
This is a lightweight "undo buffer" in session state — not a database rollback.

`src/ui/_components.py` gains:

```python
def push_undo(label: str, undo_fn: Callable[[], None]) -> None:
    """Store one undo callback in session_state. Overwrites any previous undo."""

def render_undo_toast() -> None:
    """If undo is pending, show a dismissable 'Undo: <label>' st.toast-style banner."""
```

`push_undo` stores `{"label": str, "fn": Callable, "expires_at": float}` (60-second TTL) in `st.session_state["_undo_buffer"]`. `render_undo_toast` is called once at the top of each page that supports undo. If the TTL has expired, the entry is cleared silently.

Pages that call `push_undo` after a destructive action:
- `rfis.py`: after "Mark Closed" — undo calls `rfi_service.patch_rfi(..., RfiPatch(status="Open", closed_date=None, closed_by=None), actor)`.
- `defects.py`: after "Mark Closed".
- `actions.py`: after "Mark Done".

The undo banner renders as a one-line `st.info` with an "↩ Undo" button. Clicking it invokes `fn()`, pops the buffer, and reruns.

**Boundaries:**  
- One undo slot only (not a stack). Newer action overwrites older.  
- 60-second TTL. Expired undo = silently cleared.  
- Session-state only — undo does not survive page refresh.  
- Only supported on status-close actions initially (not deletes or canonical value sets).

---

### Theme T — Guidance & Trust

#### T1 · "What changed since last visit" bell

**Problem:** Contractor comes back after two days away. Nothing signals what happened on the project.

**Design:**  
New `src/services/whatsnew_service.py`:

```python
def get_whats_new(project_id: str, since_iso: str) -> dict[str, list[dict]]
```

Queries `audit_events` for rows where `created_at > since_iso` and groups them by `event_type` → friendly bucket labels ("New RFIs", "Closed defects", "Documents uploaded", "Actions updated", "Canonical values set"). Returns up to 5 items per bucket, max 6 buckets. Pure read, no schema changes, no audit event emitted.

Last-seen timestamp is persisted in a new single-row `project_last_seen` table:

```sql
project_last_seen (
    project_id TEXT NOT NULL,
    actor      TEXT NOT NULL,
    seen_at    TEXT NOT NULL,
    PRIMARY KEY (project_id, actor)
)
```

Migration guard: `_ensure_project_last_seen(engine)`.

`whatsnew_service.mark_seen(project_id, actor)` upserts `seen_at = now()`.

UI: `app.py` sidebar gets a 🔔 bell button next to the project selector. If any new events exist since last visit, the bell shows a red dot badge (using CSS injection — same approach as any existing badge). Clicking opens a `st.expander` or `st.dialog` listing the grouped summary. Visiting any page automatically calls `mark_seen` so the bell resets.

**Boundaries:**  
- No new audit event for `mark_seen` (preference/session data).  
- Bell only appears when a project is selected.  
- "Since last visit" defaults to 7 days ago if `project_last_seen` has no row for the actor (first visit).

---

#### T2 · Smart empty states

**Problem:** New project → Defects page shows a blank table with no context. Contractor doesn't know if something is broken or there's just no data.

**Design:**  
`src/ui/_components.py` gets:

```python
def empty_state(
    icon: str,
    heading: str,
    body: str,
    action_label: str | None = None,
    action_fn: Callable | None = None,
) -> None
```

Renders a centred block: large emoji/icon, bold heading, muted body text, optional primary button.

Applied in seven pages — only when the data query returns an empty list:

| Page | Icon | Heading | Body | Action |
|------|------|---------|------|--------|
| defects.py | 🛠️ | No defects logged yet | Log defects on-site as you find them | "Log first defect" (scroll to create form) |
| rfis.py | 📋 | No RFIs yet | Raise a Request for Information when a drawing is unclear | "Raise first RFI" |
| actions.py | ✅ | No actions | Actions are created from AI change analysis or manually | "Add action" |
| timeline.py | 📅 | No timeline yet | Create a project timeline to track team milestones | "Create timeline" |
| review_queue.py | 🎉 | Nothing needs attention | All RFIs, defects, and conflicts are resolved | (none) |
| equipment_documents.py | 🔍 | No equipment facts indexed | Upload documents in the Register to index equipment data | "Go to Register" (navigate_with_prefill) |
| commissioning.py | 📝 | No sessions yet | Start from a built-in or custom ITP template | "Browse templates" (scroll to template list) |

**Boundaries:**  
- Pure UI. No service changes.  
- Existing pages that already show `st.info("No results.")` are upgraded to `empty_state()` instead — not added as a second layer.

---

#### T3 · Confirmation summary before high-impact saves

**Problem:** Contractor presses "Save canonical value" after reviewing 12 equipment rows. No preview of what's about to be written.

**Design:**  
Pure UI change. Three pages get a pre-save summary expander:

**equipment_documents.py** — before calling `set_canonical_value`:  
Show `st.expander("Review before saving", expanded=True)` listing each tag/attribute/value that will be written. "Confirm and save" button proceeds; "Cancel" closes the expander.

**register.py** — before calling `save_equipment_facts_for_document`:  
Show count of rows being saved + how many differ from current indexed values. "Save N reviewed facts" button confirms.

**commissioning.py** — before calling `complete_session`:  
Show count of answered vs total items, list of unanswered required items (if any). "Complete session" confirms; warning if required items missing (non-blocking, same as export preflight already shipped).

**Boundaries:**  
- Pure UI (no service changes).  
- Summary is derived from data already in session_state — no extra DB call.  
- Each pre-save expander is keyed to avoid Streamlit duplicate-key errors.

---

### Theme F — Field / Site Usability

#### F1 · Photo-first defect capture

**Problem:** On-site, contractor takes a photo first, then fills in text. The form always starts with text fields.

**Design:**  
`src/ui/defects.py` create form reorganised:

1. Photo upload widget moved to top (currently it's below all text fields).
2. If a photo is attached, `st.image(photo, width=300)` thumbnail renders immediately in the form.
3. AI draft panel (already exists) moves to appear just after the photo, before the text fields — so the draft can pre-populate description from the image context (future: today it just reorders, no new AI capability added).
4. Description, severity, location fields follow.

No service changes. No schema changes. The managed-copy logic in `defect_service` is unchanged.

**Boundaries:**  
- Layout reorder only. All existing fields and validation preserved.  
- The thumbnail uses Streamlit's built-in `st.image` — no new dependency.

---

#### F2 · Site/compact density toggle

**Problem:** On a tablet or phone browser, the default Streamlit layout has too much white space. Standard desktop view wastes vertical space with wide padding.

**Design:**  
`src/ui/_components.py` gains:

```python
def render_density_toggle() -> None:
    """Render a small 'Compact view' checkbox in the sidebar footer."""

def inject_compact_css() -> None:
    """Inject CSS to reduce padding/margins when compact mode is active."""
```

`render_density_toggle` adds a checkbox to `st.sidebar` (below the page navigation, in the footer area). State stored in `st.session_state["_compact_mode"]`.

`inject_compact_css` is called once at the top of every page render (gated on `st.session_state.get("_compact_mode")`). Injects a `st.markdown(<style>...</style>, unsafe_allow_html=True)` block that reduces:
- `.block-container` padding from `1rem 1rem` to `0.5rem 0.75rem`
- `.stMetric` label font-size by ~15%
- `[data-testid="stVerticalBlock"] > div` gap from `1rem` to `0.5rem`

The toggle is stored per-session only (not persisted). Refreshing the page resets to normal.

**Boundaries:**  
- CSS injection only — no layout restructure.  
- Compact mode does not change any data, navigation, or business logic.  
- Tested by checking `_compact_mode` state and CSS string presence in rendered output.  
- Risk: Streamlit internal class names can change across versions. The CSS targets data-testid attributes where possible (more stable) and falls back gracefully if classes are absent.

---

### Theme C — Chrome

#### C1 · Global search

**Problem:** Contractor remembers "there was an RFI about the AHU-L03 supply air, and an action from it, and a defect nearby" but doesn't know which page to visit.

**Design:**  
New `src/services/global_search_service.py`:

```python
def search(project_id: str, query: str, *, limit: int = 5) -> list[GlobalSearchResult]
```

`GlobalSearchResult` is a simple dataclass: `entity_type`, `entity_id`, `title`, `snippet`, `page`, `prefill_key`, `prefill_data`.

The function runs parallel LIKE queries (single connection, one CTE or UNION ALL) across:
- `rfis`: match `subject`, `description`, `raised_by`
- `defects`: match `description`, `location`
- `action_items`: match `title`, `description`, `assignee`
- `documents`: match `filename`, `title`
- `equipment_schedule`: match `tag`, `description`
- `equipment_document_facts`: match `equipment_tag`, `attribute`, `value`

Query: `WHERE field LIKE '%<query>%'` (case-insensitive via SQLite's default LIKE behaviour). Results ranked by entity type priority (rfis/defects first, then actions, documents, equipment). Total LIMIT 30 before deduplication to the per-type cap of 5.

`app.py` gets a search text input in the sidebar header area (above the page nav links), rendered for all pages when a project is selected. On submit (`on_change` + Enter), results are stored in `st.session_state["_global_search_results"]` and displayed in a `st.container` overlay (or expander immediately below the search bar). Each result shows entity type badge + title + snippet. Clicking navigates via `navigate_with_prefill`.

**Boundaries:**  
- LIKE queries only (no FTS5, no new index required beyond existing ones).  
- Empty query returns nothing (no search performed).  
- Results are ephemeral session state — cleared when a new search is run or the user navigates.  
- `global_search_service` is read-only. No audit event.  
- Minimum query length: 3 characters (enforced in UI before calling service).

---

## Architecture Summary

### New files

| File | Purpose |
|------|---------|
| `src/services/links_service.py` | Related-items cross-query (G1) |
| `src/services/saved_views_service.py` | Saved filter persistence (P1) |
| `src/services/whatsnew_service.py` | What's-new bell query + mark-seen (T1) |
| `src/services/global_search_service.py` | Global LIKE search (C1) |

### Schema additions

| Table | For |
|-------|-----|
| `saved_views` | P1 |
| `project_last_seen` | T1 |

Both tables get migration guards in `src/persistence/migrations.py` and `apply_migrations()` calls.

### Modified files

| File | Changes |
|------|---------|
| `src/ui/_components.py` | G2, P1, P3, T1, T2 helpers |
| `src/ui/rfis.py` | G1, G2, P2, P3 |
| `src/ui/defects.py` | G1, G2, F1, P2, P3, T2 |
| `src/ui/actions.py` | G1, G2, P2, P3, T2 |
| `src/ui/register.py` | G1, G2, T3 |
| `src/ui/equipment_documents.py` | G1, G2, T2, T3 |
| `src/ui/timeline.py` | G2, T2 |
| `src/ui/review_queue.py` | T2 |
| `src/ui/commissioning.py` | T2, T3 |
| `src/ui/equipment_documents.py` | G2, T2, T3 |
| `src/persistence/schema.py` | P1, T1 tables |
| `src/persistence/migrations.py` | P1, T1 migration guards |
| `app.py` | T1 bell, C1 search bar |

### Domain model additions

```python
# src/domain/models.py
@dataclass
class SavedView:
    view_id: str
    project_id: str
    page_key: str
    label: str
    filters: dict
    created_by: str
    created_at: str

@dataclass
class GlobalSearchResult:
    entity_type: str
    entity_id: str
    title: str
    snippet: str
    page: str
    prefill_key: str | None
    prefill_data: dict
```

---

## Test plan

| Test file | Covers |
|-----------|--------|
| `tests/services/test_links_service.py` | G1: related items returned per FK, empty slots graceful |
| `tests/services/test_saved_views_service.py` | P1: save, list, delete, 10-view cap enforced |
| `tests/services/test_whatsnew_service.py` | T1: bucketed results since ISO date, mark_seen upsert |
| `tests/services/test_global_search_service.py` | C1: LIKE match across 6 tables, min-length guard, result structure |
| `tests/ui/test_empty_states.py` | T2: `empty_state()` renders icon+heading+body, action button optional |
| `tests/ui/test_density_toggle.py` | F2: compact CSS injected when `_compact_mode=True`, not when False |

UI smoke tests (render-level) for G2, P2, P3, T3 are embedded in existing page smoke tests rather than new files, since they are shallow UI interactions with no new service calls.

---

## Sequencing

**Wave 2 is broken into two tracks:**

**Track A — Service + schema (can start immediately):**  
G1 (links_service) → P1 (saved_views) → P2 service helpers (`patch_many_defects`, `patch_many_rfis`, `patch_many_actions`) → T1 (whatsnew + project_last_seen) → C1 (global_search)

**Track B — Pure UI (can start after Track A P2 service helpers land):**  
G2 (breadcrumb) → P2 UI (bulk selection + footer bar, wires to Track A helpers) → P3 (undo buffer) → T2 (empty states) → T3 (confirm summaries) → F1 (photo reorder) → F2 (density toggle)

Track A must complete P2 service helpers before Track B wires up the bulk-action UI. All other Track B items (G2, P3, T2, T3, F1, F2) have no service dependency and can start in parallel with Track A.
