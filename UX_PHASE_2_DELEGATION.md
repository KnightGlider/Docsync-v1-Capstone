# UX Phase 2 — Unified Review Queue + Project Health Inbox

**Project:** DocSync Scheduler  
**Date created:** 2026-05-14  
**Suite baseline:** 453 passed, 0 failed (verified before this delegation was written)  
**Assigned to:** Codex (T1–T3) + Antigravity (T4 — one small task, fully scripted)

---

## Why Phase 2

Engineers currently hunt across 6 pages to find what needs their attention.
Phase 2 gives them one surface: a Review Queue page that aggregates every open
conflict, overdue RFI, critical defect, and past-due action in one sorted list
with one-click navigation to the source record.

---

## Scope

| Task | Owner | Depends on |
|------|-------|------------|
| T1: `review_queue_service.py` + tests | **Codex** | — |
| T2: `src/ui/review_queue.py` page | **Codex** | T1 |
| T3: Wire into `app.py` + sidebar badge | **Codex** | T2 |
| T4: "Needs Attention" tile in `home.py` | **Antigravity** | T1 (wait for it to exist) |

**Build order:**
```
WAVE 1:  Codex T1 (service + tests)
WAVE 2:  Codex T2 (page) — starts after T1 is merged
WAVE 3:  Codex T3 (wiring) — starts after T2 is merged
         Antigravity T4 (home tile) — starts after T1 is merged
```

---

## Universal rules

1. No new Python dependencies. Allow-list is in `requirements.txt`.
2. Audit-first: any state-changing branch emits an audit event in the same
   transaction. The Review Queue service is read-only — no audit event needed.
3. Read `CLAUDE.md` and `AGENTS.md` before touching any file.
4. Run `pytest tests/ -x -q --tb=no` before AND after. Must stay at 453+ passed.
5. Coverage target ≥ 80% line coverage on every new file.

---

## TASK T1 — `src/services/review_queue_service.py` (Codex)

### Goal

A read-only service that aggregates "needs attention" items from five sources
and returns them as a sorted list. No writes. No audit event.

### Public API (implement exactly these signatures)

```python
from __future__ import annotations
from datetime import date


def get_attention_items(project_id: str) -> list[dict]:
    """
    Returns all items needing engineer attention, sorted by severity descending.

    Each item dict has these keys:
        category   str  — "Conflict" | "RFI" | "Defect" | "Action"
        severity   str  — "critical" | "high" | "medium" | "low"
        title      str  — one-line human description
        entity_id  str  — the primary key of the source record
        jump_page  str  — exact PAGES key to navigate to
                          e.g. "Equipment Document Search", "RFIs", "Defects",
                               "Action Register"
    """
    ...


def count_attention_items(project_id: str) -> int:
    """Quick count — used by the Home KPI tile and sidebar badge."""
    return len(get_attention_items(project_id))
```

### What to query (in severity order, highest first)

**1. Open equipment conflicts** (category = "Conflict", severity = "high")

```sql
SELECT conflict_id, equipment_tag, attribute
FROM equipment_conflict_records
WHERE project_id = :project_id AND status = 'open'
```

Title format: `"Conflicting {attribute} values for {equipment_tag}"`  
jump_page: `"Equipment Document Search"`

**2. Overdue RFIs** (category = "RFI", severity = "high")

```sql
SELECT rfi_id, title, response_due_date
FROM rfis
WHERE project_id = :project_id
  AND status NOT IN ('closed', 'answered')
  AND response_due_date IS NOT NULL
  AND response_due_date < :today
```

Pass `:today` as `date.today().isoformat()`.  
Title format: `"Overdue RFI: {title} (due {response_due_date})"`  
jump_page: `"RFIs"`

**3. High or Critical open defects** (category = "Defect", severity = "critical" for critical, else "high")

```sql
SELECT defect_id, description, severity
FROM defects
WHERE project_id = :project_id
  AND status != 'closed'
  AND severity IN ('high', 'critical')
```

Title format: `"[{severity.title()}] Defect: {description[:80]}"`  
jump_page: `"Defects"`

**4. Past-due actions** (category = "Action", severity = "medium")

```sql
SELECT action_id, title, due_date
FROM action_items
WHERE project_id = :project_id
  AND status NOT IN ('done', 'cancelled')
  AND due_date IS NOT NULL
  AND due_date < :today
```

Title format: `"Past-due action: {title} (due {due_date})"`  
jump_page: `"Action Register"`

### Severity sort order

Return the list sorted: `critical` → `high` → `medium` → `low`.
Use `{"critical": 0, "high": 1, "medium": 2, "low": 3}` as the sort key.

### Tests (`tests/services/test_review_queue_service.py`)

Follow the fixture pattern from `tests/services/test_rfi_service.py`.
Use `tmp_path` + `db.init_db(...)`, monkeypatch `config.settings.db_path`.

Required test cases:

1. `test_empty_project_returns_empty_list` — project with no data → `[]`
2. `test_open_conflict_appears` — insert one open conflict → 1 item, category="Conflict"
3. `test_resolved_conflict_excluded` — insert resolved conflict → `[]`
4. `test_overdue_rfi_appears` — RFI with `response_due_date` yesterday, status="open" → 1 item
5. `test_answered_rfi_excluded` — RFI with status="answered" → not in list
6. `test_high_defect_appears` — open defect severity="high" → 1 item
7. `test_medium_defect_excluded` — open defect severity="medium" → not in list
8. `test_past_due_action_appears` — action with due_date yesterday, status="open" → 1 item
9. `test_done_action_excluded` — action status="done" → not in list
10. `test_severity_sort_order` — seed critical + medium + high → returned in critical, high, medium order
11. `test_count_matches_list_length` — `count_attention_items` == `len(get_attention_items(...))`

---

## TASK T2 — `src/ui/review_queue.py` (Codex, after T1)

### Goal

A full page that renders all attention items grouped by category, with
one-click navigation to the source record using `navigate_with_prefill`.

### Page structure

```python
"""Review Queue — aggregated attention items across the project."""

from __future__ import annotations
from html import escape
import streamlit as st
from src.domain.errors import AppError
from src.services import review_queue_service
from src.ui._components import navigate_with_prefill, status_badge


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def render() -> None:
    project_id = _require_project()
    if not project_id:
        return

    # Page header — same HTML pattern as other pages
    st.markdown(
        """
        <section class="ds-page-head">
          <div class="ds-page-head-body">
            <div class="ds-page-icon">
                <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                    <path d="M9 11l3 3L22 4"/>
                    <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>
                </svg>
            </div>
            <div style="flex: 1; min-width: 0;">
              <div class="ds-page-kicker">Review Queue</div>
              <h1>Needs attention</h1>
              <div class="ds-page-copy">
                Open conflicts, overdue RFIs, critical defects, and past-due
                actions — all in one place. Click any row to jump straight to
                the source record.
              </div>
            </div>
          </div>
          <aside class="ds-page-meta">
            <strong>Read-only view</strong><br/>
            This page never writes records. All actions happen on the
            source page after navigation.
          </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )

    items = review_queue_service.get_attention_items(project_id)

    if not items:
        st.success("Nothing needs attention right now. All clear.", icon="✅")
        return

    st.markdown(f"**{len(items)} item(s) need attention**")

    # Group by category for readability
    _render_group(project_id, "Conflict", items)
    _render_group(project_id, "RFI", items)
    _render_group(project_id, "Defect", items)
    _render_group(project_id, "Action", items)


def _render_group(project_id: str, category: str, all_items: list[dict]) -> None:
    group = [i for i in all_items if i["category"] == category]
    if not group:
        return

    st.subheader(f"{category}s ({len(group)})")
    for item in group:
        with st.container(border=True):
            col_badge, col_title, col_action = st.columns([1, 5, 2])
            with col_badge:
                sev = item["severity"]
                kind = {"critical": "critical", "high": "warning",
                        "medium": "info", "low": "muted"}.get(sev, "info")
                status_badge(sev.title(), kind)
            col_title.write(item["title"])
            with col_action:
                if st.button(
                    f"Go to {category}",
                    key=f"rq_jump_{item['entity_id']}",
                    use_container_width=True,
                ):
                    navigate_with_prefill(item["jump_page"], "_rq_noop", {})
```

**Important:** `navigate_with_prefill` is already in `src/ui/_components.py`.
Import it as shown. Do NOT re-implement it.

---

## TASK T3 — Wire into `app.py` + sidebar badge (Codex, after T2)

### Step 1 — Add import

In `app.py`, find the import block (around line 15):
```python
from src.ui import (
    actions,
    ai_assistant,
    audit,
    commissioning,
    compare,
    defects,
    equipment,
    equipment_documents,
    home,
    procurement,
    project_knowledge,
    register,
    rfis,
    tags,
    tender,
    timeline,
)
```

Add `review_queue,` after `register,`:
```python
from src.ui import (
    actions,
    ai_assistant,
    audit,
    commissioning,
    compare,
    defects,
    equipment,
    equipment_documents,
    home,
    procurement,
    project_knowledge,
    register,
    review_queue,
    rfis,
    tags,
    tender,
    timeline,
)
```

### Step 2 — Add to PAGES dict

In `app.py`, find the PAGES dict. Add the Review Queue entry between
"Action Register" and "Project Timeline":

```python
PAGES = {
    "Home / Dashboard": home.render,
    "Document Register": register.render,
    "Revision Compare": compare.render,
    "Tag Reconciliation": tags.render,
    "Commissioning Pack": commissioning.render,
    "Procurement Planner": procurement.render,
    "Equipment Schedule": equipment.render,
    "Equipment Document Search": equipment_documents.render,
    "Tender Quote Review": tender.render,
    "RFIs": rfis.render,
    "Defects": defects.render,
    "Action Register": actions.render,
    "Review Queue": review_queue.render,   # ← ADD THIS LINE
    "Project Timeline": timeline.render,
    "Local AI Assistant": ai_assistant.render,
    "Project Knowledge Chat": project_knowledge.render,
    "Audit Log": audit.render,
}
```

### Step 3 — Sidebar badge

In `app.py`, `main()` currently ends with:
```python
    render_theme()
    render_premium_overlay()
    choice = render_sidebar(list(PAGES.keys()))
    if choice is None:
        choice = next(iter(PAGES))
    PAGES[choice]()
```

Replace with this — it prefixes the Review Queue nav label with a count
badge when there are items, then strips the badge back before dispatching:

```python
    render_theme()
    render_premium_overlay()

    # Build nav labels — badge Review Queue when items exist
    from src.services import review_queue_service
    _project_id = st.session_state.get("sel_project_id")
    _attention = (
        review_queue_service.count_attention_items(_project_id)
        if _project_id else 0
    )
    _badge_key = "Review Queue"
    _badge_label = (
        f"🔴 Review Queue ({_attention})" if _attention > 0 else "Review Queue"
    )
    _nav_labels = [
        _badge_label if k == _badge_key else k for k in PAGES.keys()
    ]
    _label_to_page = {
        _badge_label if k == _badge_key else k: k for k in PAGES.keys()
    }

    choice = render_sidebar(_nav_labels)
    if choice is None:
        choice = next(iter(PAGES))
    else:
        choice = _label_to_page.get(choice, choice)
    PAGES[choice]()
```

**Why this approach:** `navigate_with_prefill` sets `st.session_state["nav"]`
to the canonical page name (e.g. `"Review Queue"`), not the badge label.
But `st.radio` is keyed by the displayed label. The `_label_to_page` map
resolves the badge label back to the canonical key before dispatch.
`navigate_with_prefill` already sets `st.session_state["nav"] = target_page`
(the canonical name), so after `st.rerun()`, the radio will select the
matching label from `_nav_labels` — Streamlit matches by value, and since
only the "Review Queue" label is badged, the canonical `"Review Queue"` won't
match `"🔴 Review Queue (N)"`. Fix: after the rerun the radio re-renders with
the fresh badge label, and `st.session_state["nav"]` gets overwritten by the
radio's value. That is fine — the dispatch loop above strips it back.

If `navigate_with_prefill` navigation to "Review Queue" breaks in testing,
add this guard in `_label_to_page` resolution:
```python
choice = _label_to_page.get(choice, PAGES.get(choice, next(iter(PAGES))))
```

---

## TASK T4 — "Needs Attention" KPI tile in `home.py` (Antigravity)

> **Antigravity: this is your entire task. Read ONLY the steps below.
> Do NOT read other files. Do NOT discover method names yourself.
> Copy-paste exactly what is written here.**

### Prerequisites

Wait until Codex has finished T1 (`src/services/review_queue_service.py`
exists on disk) before starting this task.

### What you are doing

You are adding ONE new KPI metric tile to the Home page that shows how many
items need the engineer's attention. Nothing else changes.

---

### Step 1 — Add the import

Open `src/ui/home.py`.

Find this block (around line 19–28):
```python
from src.services import (
    action_service,
    ai_workflow_service,
    audit_service,
    defect_service,
    demo_service,
    project_service,
    register_service,
    rfi_service,
)
```

Change it to (add `review_queue_service,` after `register_service,`):
```python
from src.services import (
    action_service,
    ai_workflow_service,
    audit_service,
    defect_service,
    demo_service,
    project_service,
    register_service,
    review_queue_service,
    rfi_service,
)
```

---

### Step 2 — Add the attention count to the metrics dict

Find this block in `render()` (around line 364):
```python
    metrics = _collect_home_metrics(selected)
    _render_kpis(metrics)
```

Change it to:
```python
    metrics = _collect_home_metrics(selected)
    metrics["attention_count"] = review_queue_service.count_attention_items(selected)
    _render_kpis(metrics)
```

---

### Step 3 — Add the KPI tile

Find the `_render_kpis` function. Inside it, find this block (around line 211):
```python
    col4, col5 = st.columns(2)
    col4.metric(
        "Open Actions",
        metrics["open_actions"],
        help="Action items not Done or Cancelled",
    )
    col5.metric(
        "AI assists",
        metrics["ai_assists"],
        delta=f"+{metrics['ai_assists_last_30']} in last 30 days",
        help=(
            "Lifetime count of `ai_assist` audit events for this project. "
            "The delta counts successful local-AI drafts in the last 30 days. "
            "AI never saves project records itself."
        ),
    )
```

Replace it with (adds `col6` and the new tile — everything else is unchanged):
```python
    col4, col5, col6 = st.columns(3)
    col4.metric(
        "Open Actions",
        metrics["open_actions"],
        help="Action items not Done or Cancelled",
    )
    col5.metric(
        "AI assists",
        metrics["ai_assists"],
        delta=f"+{metrics['ai_assists_last_30']} in last 30 days",
        help=(
            "Lifetime count of `ai_assist` audit events for this project. "
            "The delta counts successful local-AI drafts in the last 30 days. "
            "AI never saves project records itself."
        ),
    )
    col6.metric(
        "Needs Attention",
        metrics.get("attention_count", 0),
        help=(
            "Open equipment conflicts, overdue RFIs, critical/high defects, "
            "and past-due actions. Go to Review Queue for details."
        ),
    )
```

---

### Step 4 — Verify

Run:
```
pytest tests/ -x -q --tb=no
```

Suite must stay at 453+ passed. If it fails, revert your changes and
report the error exactly — do NOT attempt to fix service code.

That is all. Do not touch any other file.

---

## Verification (after all tasks complete)

```bash
pytest tests/services/test_review_queue_service.py -v
pytest tests/ -x -q --tb=no   # must be 453+ passed
```

**Manual smoke:**

1. Load the demo project. Home shows "Needs Attention" KPI tile with a number.
2. Sidebar shows "🔴 Review Queue (N)" badge.
3. Click Review Queue → page shows grouped items: Conflicts, RFIs, Defects, Actions.
4. Click "Go to Defect" on a Defect row → navigates to the Defects page.
5. Navigate back to Home — KPI tile still shows the same count.
6. Resolve a conflict via Equipment Document Search → badge count decrements on next Home load.
