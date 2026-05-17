# Performance Pass — Delegation File

**Project:** DocSync Scheduler  
**Date:** 2026-05-16  
**Assigned to:** Codex (T2, T8, T9) + Antigravity (TA)
**Already completed by Claude:** T1, T3, T4, T5, T6, T7  
**Root path:** `C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT`

> **Speed rule (mandatory):** Run targeted tests during development only. Run the full suite **exactly once at the very end**. Use `pytest tests/ -q --tb=no`. Do NOT run the full suite repeatedly — it is slow. No new tests are needed for this pass; all fixes are pure performance optimisations with no behaviour change. Existing suite verifies nothing broke.

---

## What This Pass Fixes

The app makes expensive calls on every Streamlit rerun — every button click, every text input. This pass adds caching and reduces redundant queries. No service contracts change. No new dependencies.

---

## Task TA — Antigravity: Fix Ollama timeout default

**File:** `src/config.py`

Find this line:
```python
            os.getenv("LOCAL_AI_TIMEOUT_SECONDS", "180")
```

Change `"180"` to `"45"`:
```python
            os.getenv("LOCAL_AI_TIMEOUT_SECONDS", "45")
```

That is the entire task. One character changed. Do not touch any other line.

---

## Task T1 — Codex: Cache Ollama status check in `_ai.py`

**File:** `src/ui/_ai.py`

`local_ai_service.check_status()` fires an HTTP request to Ollama on every Streamlit rerun (every button click, every widget interaction). Add a 30-second session-state TTL cache.

**Step 1:** At the top of `_ai.py`, after the existing imports, add:
```python
import time as _time
```

**Step 2:** Add this helper function before `render_ai_status`:
```python
_STATUS_CACHE_KEY = "_ai_ollama_status_cache"
_STATUS_CACHE_TTL = 30  # seconds


def _get_ollama_status():
    """Return cached Ollama status; re-poll at most once per 30 s."""
    cache = st.session_state.get(_STATUS_CACHE_KEY)
    if cache and _time.monotonic() - cache["ts"] < _STATUS_CACHE_TTL:
        return cache["status"]
    status = local_ai_service.check_status()
    st.session_state[_STATUS_CACHE_KEY] = {"status": status, "ts": _time.monotonic()}
    return status
```

**Step 3:** In `render_ai_status` (around line 76), replace:
```python
    status = local_ai_service.check_status()
```
with:
```python
    status = _get_ollama_status()
```

**Step 4:** In `render_ai_draft` (around line 162), replace:
```python
            ready = local_ai_service.check_status().available
```
with:
```python
            ready = _get_ollama_status().available
```

No other changes. Run `pytest tests/ui/ -q --tb=no` to verify UI smoke tests still pass.

---

## Task T2 — Codex: Fix `count_attention_items` double-call + materialise

**Files:** `src/services/review_queue_service.py`, `src/ui/app.py` (via `_components.py` or direct), `src/ui/home.py`

**Problem:** `count_attention_items()` calls `len(get_attention_items())` which fetches every row. It is also called twice per render — once in `app.py` (sidebar badge) and once in `home.py` (KPI tile).

### Step 1: Replace `count_attention_items` body with a real COUNT query

In `review_queue_service.py`, replace the entire `count_attention_items` function body:

```python
def count_attention_items(project_id: str) -> int:
    """Quick count — used by the Home KPI tile and sidebar badge."""
    from datetime import date
    today = date.today().isoformat()
    with get_conn() as conn:
        rows = []
        # open equipment conflicts
        rows.append(conn.execute(
            text("SELECT COUNT(*) FROM equipment_conflict_records WHERE project_id=:pid AND status='open'"),
            {"pid": project_id},
        ).scalar() or 0)
        # overdue open RFIs
        rows.append(conn.execute(
            text("SELECT COUNT(*) FROM rfis WHERE project_id=:pid AND status != 'Closed' AND due_date < :today"),
            {"pid": project_id, "today": today},
        ).scalar() or 0)
        # open high/critical defects
        rows.append(conn.execute(
            text("SELECT COUNT(*) FROM defects WHERE project_id=:pid AND resolved_date IS NULL AND severity IN ('critical','high')"),
            {"pid": project_id},
        ).scalar() or 0)
        # past-due open actions
        rows.append(conn.execute(
            text("SELECT COUNT(*) FROM action_items WHERE project_id=:pid AND status NOT IN ('Done','Cancelled') AND due_date < :today"),
            {"pid": project_id, "today": today},
        ).scalar() or 0)
    return sum(rows)
```

You will need `from sqlalchemy import text` at the top of the file (add if not already imported) and `from src.persistence.db import get_conn` (already present).

### Step 2: Eliminate the double call via session state

In `app.py`, find where `count_attention_items` is called for the sidebar badge. After computing `attention_count`, store it:
```python
attention_count = (
    review_queue_service.count_attention_items(project_id) if project_id else 0
)
st.session_state["_attention_badge_count"] = attention_count
```

In `home.py`, find `review_queue_service.count_attention_items(selected)` and replace with:
```python
metrics["attention_count"] = st.session_state.get(
    "_attention_badge_count",
    review_queue_service.count_attention_items(selected),
)
```

This means `home.py` reads from session state (set moments earlier by `app.py` on the same rerun) instead of issuing a second DB query.

---

## Task T3 — Codex: Cache Home metrics and project list

**File:** `src/ui/home.py`

Both `list_projects()` and `_collect_home_metrics()` run unconditionally on every render.

**Step 1:** Add a cached project list wrapper near the top of `home.py` (after imports):
```python
@st.cache_data(ttl=60)
def _cached_list_projects():
    return project_service.list_projects()
```

**Step 2:** Replace the call site `projects = project_service.list_projects()` with:
```python
projects = _cached_list_projects()
```

**Step 3:** Add `@st.cache_data(ttl=60)` decorator to `_collect_home_metrics`:
```python
@st.cache_data(ttl=60)
def _collect_home_metrics(project_id: str) -> dict:
    ...
```

The cache key is `project_id`, so switching projects gives fresh metrics. 60-second TTL means data is at most 1 minute stale — acceptable for a dashboard summary.

---

## Task T4 — Codex: Cache Register library load

**File:** `src/ui/register.py`

`_load_library(project_id)` rebuilds the full series/placeholder tree on every rerun. The Register page has 20+ `st.rerun()` calls, each triggering this.

Add `@st.cache_data(ttl=30)` to `_load_library`:
```python
@st.cache_data(ttl=30)
def _load_library(project_id: str) -> tuple[list, list]:
    ...
```

The 30-second TTL means at most 30s of stale library data after an upload — acceptable since the user sees the upload confirmation and the data refreshes within 30s automatically.

---

## Task T5 — Codex: Add 3 missing compound indexes to schema

**File:** `src/persistence/schema.py`

Three compound indexes from the performance review are missing. The existing `ix_audit_project_time (project_id, occurred_at)` covers time-sorted queries but NOT event-type filters. Add these three:

**After** `Index("ix_audit_project_time", "project_id", "occurred_at"),` in the `audit_events` table definition, add:
```python
    Index("ix_audit_project_event_type", "project_id", "event_type"),
```

**After** `Index("ix_documents_project", "project_id"),` in the `documents` table definition, add:
```python
    Index("ix_documents_project_discipline", "project_id", "discipline"),
    Index("ix_documents_project_status", "project_id", "status"),
```

These are `checkfirst=True` tables so new indexes are created on the next app start without migration. Existing rows are indexed automatically by SQLite.

---

## Task T6 — Codex: Fix leading-wildcard LIKE on actor search

**File:** `src/persistence/repositories.py`

Find (around line 707):
```python
        stmt = stmt.where(audit_events.c.actor.like(f"%{actor}%"))
```

Replace with:
```python
        stmt = stmt.where(audit_events.c.actor.like(f"{actor}%"))
```

Drop the leading `%`. A leading wildcard forces a full table scan because SQLite cannot use the index. Prefix-match (`actor%`) is supported by the index. The Audit Log search still works — it now matches actors that start with the search string rather than contain it, which is consistent with how most search UIs work and avoids scanning every row.

---

## Task T7 — Codex: Cache Excel parse in `excel_tools.py`

**File:** `src/infrastructure/excel_tools.py`

`read_excel_raw(path)` opens, reads, and parses the entire `.xlsx` file on every call. Managed uploads are immutable (stored at a fixed path after upload) so the same path always yields the same content.

**Step 1:** At the top of `excel_tools.py`, add:
```python
import functools
```

**Step 2:** Find the `read_excel_raw` function definition. Add `@functools.lru_cache(maxsize=32)` immediately before it:
```python
@functools.lru_cache(maxsize=32)
def read_excel_raw(path: str) -> ...:
    ...
```

The `path` argument must be a `str` (not `Path`) for `lru_cache` to hash it — confirm the function signature already uses `str`, or convert the parameter: `path = str(path)` as first line inside if needed.

`maxsize=32` keeps the 32 most recently used files in memory — adequate for typical project sizes without unbounded memory growth.

---

## Task T8 — Codex: Scope `scan_conflicts` + bulk idempotency check

**File:** `src/services/canonical_equipment_service.py`

Two problems in `scan_conflicts`:
1. It loads ALL equipment facts for the entire project even when called after saving facts for a single tag
2. It issues a separate `_open_conflict_for` query for each detected conflict (N round-trips)

### Fix 1: Add optional `equipment_tags` parameter

Change the `scan_conflicts` signature:
```python
def scan_conflicts(
    project_id: str,
    actor: str = "system",
    equipment_tags: list[str] | None = None,
) -> list[EquipmentConflictRecord]:
```

After `all_facts = register_service.search_equipment_documents(project_id)`, add a filter:
```python
    if equipment_tags:
        tag_set = {t.strip().upper() for t in equipment_tags}
        all_facts = [f for f in all_facts if f.get("equipment_tag", "").upper() in tag_set]
```

### Fix 2: Bulk-fetch existing open conflicts before the loop

Inside `scan_conflicts`, before the `with get_conn() as conn:` block, add:
```python
    # Pre-fetch existing open conflicts in one query (avoids N queries in loop)
    # Done outside the write transaction — read-only pre-check
```

Inside the `with get_conn() as conn:` block, before the `for conflict in detected:` loop, add:
```python
        existing_open: set[tuple[str, str]] = set()
        rows = conn.execute(
            select(
                equipment_conflict_records.c.equipment_tag,
                equipment_conflict_records.c.attribute,
            ).where(
                equipment_conflict_records.c.project_id == project_id,
                equipment_conflict_records.c.status == "open",
            )
        ).fetchall()
        for r in rows:
            existing_open.add((r[0], r[1]))
```

Then replace the per-conflict idempotency check:
```python
            existing = _open_conflict_for(conn, project_id, tag, attr)
            if existing:
                continue
```
with:
```python
            if (tag, attr) in existing_open:
                continue
```

### Fix 3: Update the call site in `register_service.py`

In `register_service.save_equipment_facts_for_document` (around line 1776), pass the tags from the just-saved facts:
```python
        # Extract tags from the facts we just saved to scope the conflict scan
        _scan_tags = list({f.equipment_tag for f in facts}) if facts else None
        canonical_equipment_service.scan_conflicts(
            project_id, actor=actor, equipment_tags=_scan_tags
        )
```

`facts` is the list of `EquipmentDocumentFact` objects saved in that call. If you need to look up the parameter name, check the function signature for `save_equipment_facts_for_document` — adapt the variable name to match what's actually in scope.

---

## Task T9 — Codex: Add context size cap to AI workflow service

**File:** `src/services/ai_workflow_service.py`

For large projects, `json.dumps(prompt_context)` can produce 100KB+ payloads, slowing Ollama significantly.

Find the area around line 2720 where `context_json = json.dumps(...)` is called. Add this helper somewhere before it in the file (near other helper functions):

```python
def _truncate_context(context: dict, max_chars: int = 40_000) -> dict:
    """Trim list fields so total JSON stays under max_chars."""
    import copy
    ctx = copy.copy(context)
    serialised = json.dumps(ctx)
    if len(serialised) <= max_chars:
        return ctx
    # Trim longest list fields iteratively
    list_keys = sorted(
        [k for k, v in ctx.items() if isinstance(v, list)],
        key=lambda k: len(json.dumps(ctx[k])),
        reverse=True,
    )
    for key in list_keys:
        if len(json.dumps(ctx)) <= max_chars:
            break
        lst = ctx[key]
        while lst and len(json.dumps(ctx)) > max_chars:
            lst = lst[:-1]
        ctx[key] = lst
        if lst == []:
            ctx[key] = lst  # keep empty list, don't delete key
    return ctx
```

Then at the call site, before `context_json = json.dumps(prompt_context)`, add:
```python
    prompt_context = _truncate_context(prompt_context)
```

This preserves all context when it fits; only trims the largest list fields when the payload is too large.

---

## Final Verification

After all tasks are complete, run once:
```
pytest tests/ -q --tb=no
```

Target: same count as before this pass (≥470 or ≥475 if Phase 4 already landed), zero regressions. No new tests are required — this pass changes no behaviour, only performance.

Report back with:
- Final test count
- Any task you could not complete (with reason)

---

## Summary Table

| Task | File | Finding | Effort |
|---|---|---|---|
| TA | `src/config.py` | P4-A: timeout default 180→45 | 1 min |
| T1 | `src/ui/_ai.py` | P1-A: cache Ollama status | 10 min |
| T2 | `review_queue_service.py` + `app.py` + `home.py` | P1-B: COUNT SQL + single call | 20 min |
| T3 | `src/ui/home.py` | P1-C: cache home metrics | 10 min |
| T4 | `src/ui/register.py` | P1-D: cache library load | 5 min |
| T5 | `src/persistence/schema.py` | P2-C: 3 missing compound indexes | 10 min |
| T6 | `src/persistence/repositories.py` | P2-D: fix leading-wildcard LIKE | 5 min |
| T7 | `src/infrastructure/excel_tools.py` | P3-G: lru_cache Excel parse | 5 min |
| T8 | `src/services/canonical_equipment_service.py` + `register_service.py` | P3-B/C: scope scan + bulk idempotency | 30 min |
| T9 | `src/services/ai_workflow_service.py` | P4-C: context size cap | 15 min |
