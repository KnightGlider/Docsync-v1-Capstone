# DocSync Scheduler — Parallel Implementation Plan
# Performance + Bug Fixes + QoL Wave

**Date:** 2026-05-22  
**Authors:** Claude (orchestrator) + Codex (co-orchestrator)  
**Scope:** All remaining performance improvements, open bug fixes, and per-page quality-of-life enhancements from the efficiency review and contractor-focused brainstorm sessions. Covers every page; no new pages created; no new Python dependencies.

---

## Collaboration Rules (CRITICAL)

1. **File domain is ABSOLUTE.** Claude agents touch only their assigned files; Codex agents touch only their assigned files. If a file is not explicitly in your list, do NOT edit it.
2. **No service-layer changes from Codex UI agents.** All changes to `src/services/`, `src/persistence/`, `src/domain/`, `src/infrastructure/` are Claude's domain.
3. **No UI-file changes from Claude service agents.** All changes to `src/ui/` and `app.py` are Codex's domain (except M2 fix in `src/ui/timeline.py` which is AI-label only).
4. **Run full suite before committing each agent's work:** `pytest tests/ -q --tb=short`. All tests must pass.
5. **Commit atomically** after each task. Message format: `perf(service_name): ...` / `fix(page): ...` / `feat(ui/page): ...`
6. **No `--no-verify`.** If a hook fails, fix it.

---

## Currently Applied (DO NOT RE-IMPLEMENT)

From previous sessions — already in codebase:
- P1-A: Ollama status 30s cache
- P1-B: `count_attention_items` SQL COUNT + cache
- P1-C: Home project list 60s cache
- P2-C: 4 compound indexes on schema.py
- All Wave 1–5 from `CODEX_UX_WAVES_5_DELEGATION.md`
- All Wave 1–3 tasks from `valiant-sleeping-dragon.md`
- Bug fixes B1, M1, M1b, M3 from `DEEP_PAGE_TEST_REPORT.md`

---

## File Domain Registry

| File | Owner |
|------|-------|
| `src/services/review_queue_service.py` | Claude |
| `src/services/canonical_equipment_service.py` | Claude |
| `src/services/compare_service.py` | Claude |
| `src/services/register_service.py` | Claude |
| `src/services/tag_360_service.py` | Claude |
| `src/services/local_ai_service.py` | Claude |
| `src/services/ai_workflow_service.py` | Claude |
| `src/services/project_knowledge_service.py` | Claude |
| `src/services/lookup_service.py` / `lookups_service.py` | Claude |
| `src/persistence/repositories.py` | Claude |
| `src/persistence/schema.py` | Claude |
| `src/persistence/migrations.py` | Claude |
| `src/infrastructure/excel_tools.py` | Claude |
| `src/domain/models.py` | Claude |
| `src/config.py` | Claude |
| `src/ui/home.py` | Codex |
| `src/ui/register.py` | Codex |
| `src/ui/compare.py` | Codex |
| `src/ui/rfis.py` | Codex |
| `src/ui/defects.py` | Codex |
| `src/ui/actions.py` | Codex |
| `src/ui/equipment.py` | Codex |
| `src/ui/equipment_documents.py` | Codex |
| `src/ui/review_queue.py` | Codex |
| `src/ui/tags.py` | Codex |
| `src/ui/commissioning.py` | Codex |
| `src/ui/procurement.py` | Codex |
| `src/ui/timeline.py` | Codex |
| `src/ui/project_knowledge.py` | Codex |
| `src/ui/audit.py` | Codex |
| `src/ui/ai_assistant.py` | Codex |
| `src/ui/tender.py` | Codex |
| `src/ui/equipment_attachments_page.py` | Codex |
| `src/ui/_drawers.py` | Codex |
| `src/ui/_components.py` | Codex |
| `src/ui/_ai.py` | Codex |
| `app.py` | Codex |
| All new `tests/` files for Claude's tasks | Claude |

---

## Claude's Work Packages

Claude dispatches **4 parallel subagents** across service/infrastructure tasks.

---

### CLAUDE-AGENT-1: DB Performance — Repositories & Lookup Queries

**Model:** `sonnet` (touches multiple files, SQL restructuring)  
**Files:** `src/persistence/repositories.py`, `src/services/lookups_service.py` (or `lookup_service.py` — read first to find the actual filename)

**Task P2-A — Consolidate `get_dashboard_summary` 7 queries → 1 UNION ALL**

In `src/persistence/repositories.py`, find the `projects_get_dashboard_summary` function (or equivalent). It currently issues 7 sequential COUNT queries. Replace with:

```sql
SELECT kind, cnt FROM (
    SELECT 'documents'   AS kind, COUNT(*) AS cnt FROM documents   WHERE project_id = :pid
    UNION ALL
    SELECT 'rfis',        COUNT(*) FROM rfis        WHERE project_id = :pid
    UNION ALL
    SELECT 'defects',     COUNT(*) FROM defects     WHERE project_id = :pid
    UNION ALL
    SELECT 'actions',     COUNT(*) FROM action_items WHERE project_id = :pid
    UNION ALL
    SELECT 'conflicts',   COUNT(*) FROM equipment_conflict_records
                          WHERE project_id = :pid AND status = 'open'
    UNION ALL
    SELECT 'open_rfis',   COUNT(*) FROM rfis WHERE project_id = :pid AND status NOT IN ('Closed', 'Answered')
    UNION ALL
    SELECT 'open_defects',COUNT(*) FROM defects WHERE project_id = :pid AND status NOT IN ('Closed')
)
```

Parse the result into a dict and return the same shape the callers expect (no signature change). The function must keep the same name and return type.

**Task P2-D — Fix leading-wildcard LIKE on actor search**

In `repositories.py`, find every `LIKE '%actor%'` pattern in the audit event queries. Replace with `LIKE 'actor%'` (prefix only). If substring search is essential, add an `UPPER()` index or note this as a DEFERRED comment. For the MVP change, prefix match is correct — actor names are rarely in the middle of a string.

**Task P2-E — Consolidate lookups queries with UNION ALL**

In the lookups service (find it by searching for `_cached_equipment_tags` or `lookups` in src/services/), there are 3–8 separate queries fetching tags, people, and levels from different tables. Consolidate each group:

For equipment tags: combine queries from `equipment_schedule`, `equipment_document_facts`, and `action_items.trade` into one UNION ALL per logical set. Return the same deduplicated list.

For people: combine `rfis.submitter`, `defects.reported_by`, `action_items.owner` into UNION ALL.

For levels: combine wherever levels are drawn from.

Each consolidated query reduces round-trips from 3–4 to 1. Keep all function signatures identical.

**Commit message:** `perf(persistence): consolidate dashboard + lookups queries (P2-A, P2-D, P2-E)`

**Test:** Run `pytest tests/ -q --tb=short` — all existing tests must still pass.

---

### CLAUDE-AGENT-2: DB Performance — Review Queue & Conflict Scan

**Model:** `sonnet`  
**Files:** `src/services/review_queue_service.py`, `src/services/canonical_equipment_service.py`

**Task P2-B — Consolidate `get_attention_items` queries → UNION ALL**

In `review_queue_service.py`, find `get_attention_items()`. It currently issues 4 separate SELECTs (conflicts, RFIs, defects, actions) then merges in Python.

Replace with a single UNION ALL query like:

```sql
SELECT 'Conflict' AS category, 'Critical' AS severity,
       'Open equipment value conflict' AS inclusion_rule,
       ecr.conflict_id AS entity_id,
       ecr.equipment_tag || ' — ' || ecr.attribute AS title,
       'Equipment Document Search' AS jump_page
FROM equipment_conflict_records ecr
WHERE ecr.project_id = :pid AND ecr.status = 'open'

UNION ALL

SELECT 'RFI', 'High', 'Response due date has passed',
       r.rfi_id, 'RFI: ' || r.subject, 'RFIs'
FROM rfis r
WHERE r.project_id = :pid
  AND r.status NOT IN ('Closed','Answered')
  AND r.due_date < date('now')

UNION ALL

SELECT 'Defect', 
       CASE WHEN d.severity IN ('Critical','High') THEN d.severity ELSE 'Medium' END,
       'High or Critical severity, not yet closed',
       d.defect_id, 'Defect: ' || d.title, 'Defects'
FROM defects d
WHERE d.project_id = :pid
  AND d.status NOT IN ('Closed')
  AND d.severity IN ('Critical','High')

UNION ALL

SELECT 'Action',
       CASE WHEN ai.priority = 'Critical' THEN 'Critical' ELSE 'High' END,
       CASE
         WHEN ai.priority IN ('Critical','High') THEN 'Critical or High priority action, not done'
         ELSE 'Medium priority action past due date'
       END,
       ai.action_id, 'Action: ' || ai.title, 'Action Register'
FROM action_items ai
WHERE ai.project_id = :pid
  AND ai.status NOT IN ('Done','Closed')
  AND (
    ai.priority IN ('Critical','High')
    OR (ai.priority = 'Medium' AND ai.due_date IS NOT NULL AND ai.due_date < date('now'))
  )

ORDER BY CASE severity WHEN 'Critical' THEN 1 WHEN 'High' THEN 2 WHEN 'Medium' THEN 3 ELSE 4 END
```

Return the same list-of-dict shape. Verify column names match what `review_queue.py` expects (read it first). Keep `get_attention_items()` signature unchanged.

**Task P3-B — Scope `scan_conflicts` to the updated tag only**

In `canonical_equipment_service.py`, `scan_conflicts()` currently loads ALL equipment facts for ALL tags in the project. 

Find the `scan_conflicts(project_id, ...)` function. Add an optional parameter `equipment_tags: list[str] | None = None`. When provided, add a WHERE filter to the `search_equipment_documents()` or direct SQL call:

```python
if equipment_tags:
    query = query.where(
        equipment_document_facts.c.equipment_tag.in_(equipment_tags)
    )
```

In `register_service.save_equipment_facts_for_document()`, extract the list of unique tags from the saved facts and pass them: `scan_conflicts(project_id, equipment_tags=list({f.equipment_tag for f in saved_facts}))`.

**Task P3-C — Bulk conflict idempotency check**

In `scan_conflicts`, after identifying detected conflicts, the code currently loops and issues a separate SQL query per conflict to check if it already exists. Replace with a bulk fetch before the loop:

```python
# Bulk fetch all existing open conflicts for this project (filtered tags if scoped)
existing = {
    (row.equipment_tag, row.attribute)
    for row in conn.execute(
        select(equipment_conflict_records.c.equipment_tag, equipment_conflict_records.c.attribute)
        .where(
            equipment_conflict_records.c.project_id == project_id,
            equipment_conflict_records.c.status == "open",
        )
    )
}
# Then inside the loop:
if (tag, attribute) not in existing:
    # insert new conflict record
    existing.add((tag, attribute))  # optimistic update
```

**Commit message:** `perf(services): UNION attention-items, scope conflict scan, bulk idempotency (P2-B, P3-B, P3-C)`

**Test:** Run `pytest tests/ -q --tb=short`.

---

### CLAUDE-AGENT-3: File I/O Performance — PDF, Excel, Compare Cache, Tags

**Model:** `sonnet`  
**Files:** `src/services/compare_service.py`, `src/services/tag_360_service.py`, `src/infrastructure/excel_tools.py`, `src/persistence/schema.py`, `src/persistence/migrations.py`

**Task P3-A — Cache PDF extracted text in compare**

In `compare_service.py`, the `compare_versions()` function extracts text from both PDFs on every call. 

Add a lightweight cache keyed on `(document_id, stored_path)`. Use `st.cache_data` if available in context, otherwise use an in-process module-level dict with `(document_id, mtime)` as the key:

```python
_text_cache: dict[tuple[str, float], str] = {}

def _extract_text_cached(document_id: str, path: str) -> str:
    mtime = os.path.getmtime(path) if os.path.exists(path) else 0.0
    key = (document_id, mtime)
    if key not in _text_cache:
        _text_cache[key] = pdf_tools.extract_text(path)
        # Evict old entries if cache grows beyond 50 items
        if len(_text_cache) > 50:
            oldest = next(iter(_text_cache))
            del _text_cache[oldest]
    return _text_cache[key]
```

Replace calls to `pdf_tools.extract_text(path)` in `compare_versions` with `_extract_text_cached(document_id, path)`.

**Task P3-F — Index `tags_mentioned` in compare_runs**

In `schema.py`, add a new column `tags_mentioned` (TEXT, nullable) to the `compare_runs` table:

```python
Column("tags_mentioned", Text),
```

Add a migration in `migrations.py` with a guard: 
```python
def _ensure_compare_runs_tags_mentioned(engine):
    with engine.connect() as conn:
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(compare_runs)"))]
        if "tags_mentioned" not in cols:
            conn.execute(text("ALTER TABLE compare_runs ADD COLUMN tags_mentioned TEXT"))
            conn.commit()
```
Call this from `apply_migrations()`.

In `compare_service.py`, after extracting equipment facts from both documents, build `tags_mentioned` as a comma-separated string of all unique equipment tags found, and save it to the `compare_runs` row on insert/update.

In `tag_360_service.py`, replace any loop that reads individual summary JSON files to check for a tag with a SQL query:

```python
# Instead of: for run in compare_runs: json_text = Path(run['summary_path']).read_text()...
# Use:
matching_runs = conn.execute(
    select(compare_runs)
    .where(
        compare_runs.c.project_id == project_id,
        compare_runs.c.tags_mentioned.like(f"%{tag}%"),
    )
).mappings().all()
```

**Task P3-G — Cache Excel parse result**

In `excel_tools.py`, add memoization to `read_excel_raw` or equivalent entry point:

```python
import os
_excel_cache: dict[tuple[str, float], Any] = {}

def read_excel_raw(filepath: str, ...) -> ...:
    mtime = os.path.getmtime(filepath) if os.path.exists(filepath) else 0.0
    key = (filepath, mtime)
    if key in _excel_cache:
        return _excel_cache[key]
    result = _read_excel_raw_impl(filepath, ...)
    _excel_cache[key] = result
    if len(_excel_cache) > 20:
        del _excel_cache[next(iter(_excel_cache))]
    return result
```

**Commit message:** `perf(compare/excel/schema): PDF text cache, tags_mentioned index, Excel memoize (P3-A, P3-F, P3-G)`

**Test:** Run `pytest tests/ -q --tb=short`.

---

### CLAUDE-AGENT-4: Upload Performance + AI Tuning + Bug Fixes

**Model:** `sonnet`  
**Files:** `src/services/register_service.py`, `src/domain/models.py`, `src/config.py`, `src/services/local_ai_service.py`, `src/services/ai_workflow_service.py`, `src/services/project_knowledge_service.py`

**Task P3-D — Defer equipment extraction to commit in staged upload**

In `register_service.py`, find `analyze_upload()` or `stage_upload()`. It currently calls equipment fact extraction before the user clicks Confirm, making the preview slow (2–5s for large PDFs).

Move the full text extraction + equipment fact extraction call OUT of `analyze_upload` and INTO `commit_staged_upload` (or `finalize_staged_upload`). In `analyze_upload`, only compute:
- Filename metadata parsing
- Series/placeholder/revision matching  
- An EMPTY equipment facts preview with the note: `"Equipment facts will be indexed on confirm."`

The `StagedUpload` model (in `models.py`) should get a new optional field:
```python
extracted_text: str | None = None
```
When `commit_staged_upload` needs equipment facts, it passes `extracted_text` if already computed, otherwise re-extracts.

**Task P3-E — Pass extracted text through StagedUpload to avoid double extraction**

This is the companion to P3-D. If `analyze_upload` already did a lightweight text extraction for other purposes (metadata hints), save it in `StagedUpload.extracted_text`. Then `commit_staged_upload` checks:

```python
text = staged.extracted_text or _document_text_for_equipment_index(staged.stored_path, staged.filename)
```

This avoids re-extracting a PDF that was already read.

**Task P4-A — Reduce Ollama timeout from 180s to 45s**

In `config.py`, find the `LOCAL_AI_TIMEOUT` setting (or equivalent). Change default from `180` to `45`:
```python
local_ai_timeout: int = int(os.getenv("LOCAL_AI_TIMEOUT", "45"))
```

In `local_ai_service.py`, find any hardcoded `timeout=180` and replace with `config.settings.local_ai_timeout`.

**Task P4-C — Cap context JSON at 40KB**

In `ai_workflow_service.py`, before the `json.dumps(prompt_context)` call in the generate functions, add a truncation step:

```python
def _truncate_context(ctx: dict, max_chars: int = 40_000) -> dict:
    """Trim the longest list fields so total JSON stays under max_chars."""
    import copy
    ctx = copy.deepcopy(ctx)
    # Trim document list to top 20
    if "documents" in ctx and len(ctx["documents"]) > 20:
        ctx["documents"] = ctx["documents"][:20]
        ctx["documents_note"] = "(truncated to 20 most recent)"
    # Trim equipment to top 30 tags
    if "equipment" in ctx and len(ctx["equipment"]) > 30:
        ctx["equipment"] = ctx["equipment"][:30]
        ctx["equipment_note"] = "(truncated to 30 tags)"
    # Trim audit events to top 50
    if "audit_events" in ctx and len(ctx["audit_events"]) > 50:
        ctx["audit_events"] = ctx["audit_events"][:50]
    return ctx
```

Call `ctx = _truncate_context(prompt_context)` before serialisation in each AI workflow function.

**Task M4 — Project Knowledge AI: distinguish open RFIs from confirmed facts**

In `project_knowledge_service.py`, find where RFI evidence is formatted for the AI prompt. Add a clear label:

```python
# Before:
rfi_text = f"RFI {rfi['rfi_id']}: {rfi['subject']} — {rfi['status']}"

# After:
status_label = "OPEN QUESTION" if rfi['status'] not in ('Closed', 'Answered') else "RESOLVED"
rfi_text = f"[{status_label}] RFI {rfi['rfi_id']}: {rfi['subject']} — {rfi['status']}"
```

Also add a rail to the knowledge chat system prompt (or instruction block) stating: "When citing an RFI marked OPEN QUESTION, you MUST say the matter is still under review, not confirmed."

**Task M6 — ITP draft parser: filter malformed checkpoint types**

In `ai_workflow_service.py` (or wherever `parse_itp_draft()` lives), after parsing AI JSON output, add type validation for each ITP item:

```python
VALID_CHECKPOINT_TYPES = {"pass_fail", "measure", "comment_only"}

def _filter_valid_itp_items(items: list[dict]) -> list[dict]:
    valid = []
    for item in items:
        ctype = str(item.get("checkpoint_type", "")).lower().strip()
        if ctype not in VALID_CHECKPOINT_TYPES:
            item["checkpoint_type"] = "comment_only"  # Safe default
            item["_type_corrected"] = True  # Flag for UI to show as "corrected"
        valid.append(item)
    return valid
```

Apply this filter in `parse_itp_draft` before returning items.

**Commit message:** `perf(register/ai): staged upload perf, Ollama timeout, context cap, AI quality guards (P3-D/E, P4-A/C, M4, M6)`

**Test:** Run `pytest tests/ -q --tb=short`.

---

## Codex's Work Packages

Codex dispatches **5 parallel subagents** across UI pages.

---

### CODEX-AGENT-1: Register Page — Caching + QoL Polish

**Model:** `sonnet` (file is 66KB, complex caching logic)  
**Files:** `src/ui/register.py`

**Before starting:** Read `src/ui/register.py` in full. Understand:
- `_load_library(project_id)` — rebuilds the full series/placeholder tree on every render
- `list_documents(project_id, ...)` — queries all documents matching filters on every rerun
- The 20+ `st.rerun()` calls that re-trigger both

**Task P1-D — Cache `_load_library()` and `list_documents()` in Register**

Strategy A: cache with invalidation flag in session state.

```python
def _get_library_cached(project_id: str) -> dict:
    """Return library tree, rebuilding only when _lib_dirty_{project_id} is set."""
    cache_key = f"_lib_cache_{project_id}"
    dirty_key = f"_lib_dirty_{project_id}"
    if cache_key not in st.session_state or st.session_state.get(dirty_key):
        st.session_state[cache_key] = _load_library(project_id)
        st.session_state.pop(dirty_key, None)
    return st.session_state[cache_key]
```

Add `st.session_state[f"_lib_dirty_{project_id}"] = True` after every upload, delete, patch, and series-change operation. Replace all calls to `_load_library(project_id)` with `_get_library_cached(project_id)`.

For documents: cache with a hash of filter state:
```python
import hashlib

def _get_docs_cached(project_id: str, filters: dict) -> list:
    filter_hash = hashlib.md5(str(sorted(filters.items())).encode()).hexdigest()[:8]
    cache_key = f"_docs_cache_{project_id}_{filter_hash}"
    dirty_key = f"_docs_dirty_{project_id}"
    if cache_key not in st.session_state or st.session_state.get(dirty_key):
        st.session_state[cache_key] = register_service.list_documents(project_id, **filters)
        st.session_state.pop(dirty_key, None)
    return st.session_state[cache_key]
```

Set `st.session_state[f"_docs_dirty_{project_id}"] = True` in the same mutation callbacks as above.

**Task QoL-REG-1 — Equipment tag filter for document list**

In the document filter bar (near discipline/status filters), add:
```python
eq_tag_filter = st.text_input(
    "Filter by equipment tag", 
    placeholder="e.g. AHU-L03",
    key="reg_eq_tag_filter",
)
```

After loading documents, if `eq_tag_filter` is set: keep only documents whose `document_id` appears in `equipment_document_facts` for the given project with a matching tag prefix. Do this via a set comprehension over the already-available equipment facts data (avoid a new service call if the facts data is already loaded on this page).

**Task QoL-REG-2 — Document age indicator**

In the document list row, after the filename/status badges, show how long ago the document was uploaded:

```python
from datetime import datetime, timezone

def _age_label(uploaded_at: str | None) -> str:
    if not uploaded_at:
        return ""
    try:
        dt = datetime.fromisoformat(uploaded_at.replace("Z", "+00:00"))
        days = (datetime.now(timezone.utc) - dt).days
        if days == 0:
            return "Today"
        elif days == 1:
            return "Yesterday"
        elif days < 7:
            return f"{days}d ago"
        elif days < 30:
            return f"{days // 7}w ago"
        else:
            return f"{days // 30}mo ago"
    except Exception:
        return ""
```

Show `st.caption(_age_label(doc.get("uploaded_at")))` in the document row alongside the existing metadata.

**Task QoL-REG-3 — One-click "Compare to previous revision" button remains robust**

This is already implemented but may have edge cases. Verify it:
- Handles documents with no placeholder (show nothing, no crash)
- Handles placeholders with only one version (button is absent)
- Button uses the correctly ordered pair (older left, newer right)

If any of these edge cases crash, fix them. No new features — just hardening.

**Commit message:** `perf(ui/register): library cache, doc cache, eq-tag filter, age badge (P1-D + QoL)`

---

### CODEX-AGENT-2: Bug Fixes — Review Queue, Timeline AI, Scroll

**Model:** `sonnet`  
**Files:** `src/ui/review_queue.py`, `src/ui/timeline.py`

**Before starting:** Read both files in full.

**Task m7 — Review Queue: confirm dismiss removes item immediately**

In `review_queue.py`, find the dismiss flow. The bug is: clicking "Confirm dismiss" shows success but the item doesn't disappear because the `_rq_dismissed` session state key isn't updated before the `st.rerun()`.

Trace the dismiss path:
1. Find where `dismiss_item()` is called (the service function that writes to DB).
2. Immediately after calling `dismiss_item(...)`, set:
   ```python
   dismissed = st.session_state.get("_rq_dismissed", {})
   dismissed[entity_id] = True
   st.session_state["_rq_dismissed"] = dismissed
   ```
3. Then call `st.rerun()`.

Also check that `_filter_hidden_items()` (or equivalent) is called BEFORE the item list is rendered, and that it checks both `_rq_dismissed` (session) AND `get_hidden_entity_ids()` (DB).

If the page already loads hidden IDs at the top but doesn't merge with session state, add:
```python
# At top of render():
_db_hidden = review_queue_service.get_hidden_entity_ids(project_id)
_sess_hidden = st.session_state.get("_rq_dismissed", {})
_all_hidden = {**_db_hidden, **_sess_hidden}
st.session_state["_rq_dismissed"] = _all_hidden
```

**Task M2 — Timeline page: fix wrong AI panel label**

In `timeline.py`, find where the AI panel is rendered. It currently shows "AI: audit timeline explainer" (the audit-page panel being reused). 

Replace with the correct timeline-specific panel. The AI task should be `timeline_risk_analysis` or `timeline_smart_checklist`, not the audit explainer.

Find the `render_ai_draft(...)` call on the timeline page. Change:
- `title` from `"AI: audit timeline explainer"` to `"AI: timeline risk analysis"`
- `task` from `"audit_timeline_explanation"` (or whatever it currently is) to `"timeline_risk_analysis"`
- `helper_text` to: `"AI will review your programme, flag bottlenecks, and suggest risk mitigations. Output is advisory draft only — review before acting."`

The `timeline_risk_analysis` task already exists in `ai_workflow_service.py`. Verify the task name by checking `ai_workflow_service.py` before editing.

**Task m1 — Scroll to top on page navigation**

In `app.py` (wait — app.py is Codex's domain per the file registry above), or in `_components.py`, add a scroll-to-top call after page navigation.

Actually, this belongs in `app.py` (Codex's file). Add a JavaScript injection after each page render:
```python
# In app.py, after calling the page's render() function:
st.markdown(
    "<script>window.scrollTo(0, 0);</script>",
    unsafe_allow_html=True,
)
```

Since `app.py` is Codex's domain, CODEX-AGENT-2 handles this. Place the scroll call as close to the page render dispatch as possible. Note: this is a best-effort fix; Streamlit's sandboxed iframe may limit its effect, but it works for the Streamlit native apps context.

**Commit message:** `fix(ui): dismiss persists, timeline AI panel correct, scroll reset (m7, M2, m1)`

---

### CODEX-AGENT-3: QoL — Home, RFIs, Defects, Audit

**Model:** `haiku` (UI-only, clear per-widget specs)  
**Files:** `src/ui/home.py`, `src/ui/rfis.py`, `src/ui/defects.py`, `src/ui/audit.py`

**Before starting:** Read all four files. Note existing patterns for `st.metric()`, filters, `navigate_with_prefill()`.

**Task QoL-HOME-1 — "Today's Priorities" morning briefing card**

Below the "Continue where you left off" strip in `home.py`, add a collapsible card:

```python
def _render_todays_priorities(project_id: str) -> None:
    from datetime import date
    today = date.today().isoformat()
    
    # Use already-loaded metrics — avoid new service calls
    rfis_due_today = [r for r in rfi_service.list_rfis(project_id) 
                      if r.get("due_date") == today and r.get("status") not in ("Closed", "Answered")]
    actions_critical = [a for a in action_service.list(project_id)
                        if a.get("priority") == "Critical" and a.get("status") not in ("Done",)]
    
    if not rfis_due_today and not actions_critical:
        return
    
    with st.expander(f"🔴 Today's priorities ({len(rfis_due_today) + len(actions_critical)} items)", expanded=True):
        if rfis_due_today:
            st.markdown("**RFIs due today:**")
            for r in rfis_due_today[:5]:
                col_a, col_b = st.columns([4, 1])
                col_a.markdown(f"• {r['subject']}")
                if col_b.button("Open", key=f"home_rfi_{r['rfi_id']}"):
                    navigate_with_prefill("RFIs", "rfis_prefill", {"entity_id": r["rfi_id"]})
        if actions_critical:
            st.markdown("**Critical actions:**")
            for a in actions_critical[:5]:
                col_a, col_b = st.columns([4, 1])
                col_a.markdown(f"• {a['title']}")
                if col_b.button("Open", key=f"home_act_{a['action_id']}"):
                    navigate_with_prefill("Action Register", "actions_prefill", {"entity_id": a["action_id"]})
```

Call this after the Continue strip: `_render_todays_priorities(project_id)`.

**Task QoL-HOME-2 — Stale data warning**

After the KPI tiles, check for stale conditions. Add a `_render_stale_warnings(project_id, metrics)` function:
- If no document was uploaded in the last 14 days: `st.warning("📂 No document activity in 14 days — is the Register up to date?")`
- If open actions > 10: `st.warning(f"⚡ {n} open actions — consider reviewing the Action Register.")`
- If `metrics["open_rfis"] > 5`: `st.info(f"ℹ️ {n} open RFIs. Check for responses due.")`

Use the already-fetched `metrics` dict — no new service calls.

**Task QoL-RFI-1 — RFI age display + overdue highlight**

In `rfis.py`, in the list rendering, add a days-open counter beside each open RFI:

```python
from datetime import date

def _rfi_age_label(created_at: str | None) -> str:
    if not created_at:
        return ""
    try:
        dt = date.fromisoformat(created_at[:10])
        days = (date.today() - dt).days
        return f"{days}d open"
    except Exception:
        return ""
```

Show this with `st.caption(_rfi_age_label(row.get("created_at")))` in each RFI row. If overdue (due_date < today and not closed), render the subject in **bold red** with:
```python
color = "red" if is_overdue else "inherit"
st.markdown(f'<span style="color:{color};font-weight:bold">{subject}</span>', unsafe_allow_html=True)
```

**Task QoL-RFI-2 — Batch export RFI summary**

At the bottom of the RFIs page (outside any row), add an "Export summary" section:
```python
with st.expander("📥 Export RFI summary"):
    st.caption("Downloads all visible RFIs as CSV")
    if st.button("Download CSV", key="rfi_export_csv"):
        import pandas as pd
        import io
        df = pd.DataFrame(rows)  # use the already-filtered `rows` list
        buf = io.BytesIO()
        df.to_csv(buf, index=False)
        st.download_button(
            "📥 Download CSV",
            data=buf.getvalue(),
            file_name=f"rfis_{project_id[:8]}_{date.today().isoformat()}.csv",
            mime="text/csv",
            key="rfi_csv_download",
        )
```

**Task QoL-DEF-1 — Defects batch export**

Same pattern as QoL-RFI-2, for defects at the bottom of `defects.py`. Export all visible defects as CSV including photo_path filename (not full path).

**Task QoL-DEF-2 — "Link defect to RFI" quick action**

For each open defect in the detail view, add a "Create RFI from this defect" button:
```python
if st.button("→ Raise RFI", key=f"def_to_rfi_{defect_id}"):
    navigate_with_prefill(
        "RFIs", "rfis_prefill",
        {
            "subject": f"Defect: {defect['title']}",
            "description": f"Linked from defect {defect_id}. {defect.get('description','')}"[:500],
            "trade": defect.get("trade", ""),
        }
    )
```

**Task QoL-AUDIT-1 — Export audit log as CSV**

At the bottom of `audit.py`, add a one-click CSV export of the current filtered view:
```python
with st.expander("📥 Export audit log"):
    if st.button("Download CSV", key="audit_csv_btn"):
        import pandas as pd, io
        df = pd.DataFrame([{
            "timestamp": e.created_at,
            "event_type": e.event_type,
            "actor": e.actor,
            "entity_id": e.entity_id,
        } for e in filtered_events])
        buf = io.BytesIO()
        df.to_csv(buf, index=False)
        st.download_button(
            "📥 Download CSV",
            data=buf.getvalue(),
            file_name=f"audit_{date.today().isoformat()}.csv",
            mime="text/csv",
            key="audit_csv_dl",
        )
```

The `filtered_events` variable is whatever the current filtered list is called on the page.

**Commit message:** `feat(ui): home priorities, stale warnings, RFI/defect age + export, audit CSV`

---

### CODEX-AGENT-4: QoL — Actions, Equipment, Equipment Document Search, Compare

**Model:** `haiku` (UI-only, clear specs)  
**Files:** `src/ui/actions.py`, `src/ui/equipment.py`, `src/ui/equipment_documents.py`, `src/ui/compare.py`

**Before starting:** Read all four files. Note existing patterns.

**Task QoL-ACT-1 — Actions CSV export**

At the bottom of `actions.py`, outside the table section:
```python
with st.expander("📥 Export actions"):
    if st.button("Download CSV", key="act_csv_btn"):
        import pandas as pd, io
        from datetime import date
        df = pd.DataFrame(rows)
        buf = io.BytesIO()
        df.to_csv(buf, index=False)
        st.download_button("📥 Download CSV", data=buf.getvalue(),
                           file_name=f"actions_{date.today().isoformat()}.csv",
                           mime="text/csv", key="act_csv_dl")
```

**Task QoL-ACT-2 — Due date calendar thumbnail in table view**

In the table view (not Kanban), add a visual urgency indicator beside the due date:
- Overdue: 🔴
- Due within 7 days: 🟡
- Due within 30 days: 🟢
- No due date or future: ⚪

```python
def _urgency_dot(due_date: str | None, status: str) -> str:
    if status in ("Done", "Closed"):
        return "✅"
    if not due_date:
        return "⚪"
    from datetime import date
    try:
        diff = (date.fromisoformat(due_date) - date.today()).days
        if diff < 0: return "🔴"
        elif diff <= 7: return "🟡"
        elif diff <= 30: return "🟢"
        else: return "⚪"
    except Exception:
        return "⚪"
```

Display as `f"{_urgency_dot(row['due_date'], row['status'])} {fmt_date_au(row['due_date'])}"`.

**Task QoL-EQ-1 — Equipment schedule summary stats**

At the top of `equipment.py`, before the table, render a compact stat bar showing:
- Total equipment count
- Count with open conflicts
- Count with verified canonical values

```python
total = len(rows)
conflict_tags = {c["equipment_tag"] for c in conflicts}  # conflicts already loaded
conflict_count = len([r for r in rows if r["tag"] in conflict_tags])
st.markdown(
    f"**{total}** items · **{conflict_count}** with open conflicts",
    help="Open conflicts = equipment with disagreeing values across documents",
)
```

**Task QoL-EQ-2 — Equipment CSV export**

Below the equipment grid, add:
```python
if st.button("📥 Export schedule as CSV", key="eq_export_csv"):
    import pandas as pd, io
    df = pd.DataFrame([{
        "Tag": r["tag"],
        "Type": r.get("type",""),
        "Area": r.get("area",""),
        "Capacity KW": r.get("capacity_kw",""),
        "Airflow L/s": r.get("airflow_ls",""),
    } for r in rows])
    buf = io.BytesIO()
    df.to_csv(buf, index=False)
    st.download_button("📥 Download CSV", data=buf.getvalue(),
                       file_name="equipment_schedule.csv", mime="text/csv",
                       key="eq_csv_dl")
```

**Task QoL-EQDOC-1 — Batch conflict resolution workflow**

In `equipment_documents.py`, in the conflicts section, add a collapsible "Resolve all conflicts for tag" workflow above the individual resolve/dismiss forms:

```python
with st.expander("⚡ Batch resolve — set canonical for all attributes"):
    st.caption("Sets a canonical value for EVERY conflicting attribute of this tag in one click.")
    batch_values = {}
    for attr in [c["attribute"] for c in tag_conflicts]:
        batch_values[attr] = st.text_input(
            f"Canonical {attr}",
            key=f"batch_canon_{tag}_{attr}",
        )
    if st.button("Set all canonicals", key=f"batch_resolve_{tag}", type="primary"):
        for attr, val in batch_values.items():
            if val.strip():
                canonical_equipment_service.set_canonical_value(
                    project_id, tag, attr, val.strip(), actor=actor,
                )
        st.success(f"Canonical values set for {len([v for v in batch_values.values() if v.strip()])} attribute(s).")
        st.rerun()
```

**Task QoL-CMP-1 — "Send to Action Register" from equipment diff row**

In `compare.py`, in the AI equipment comparison table (the coloured table), for rows with status "Changed" or "Needs review", add a quick action button:

```python
if row_status in ("Changed", "Needs review"):
    if st.button("→ Action", key=f"cmp_eq_action_{tag}", help="Create action from this change"):
        navigate_with_prefill(
            "Action Register", "actions_prefill",
            {
                "title": f"Verify equipment change: {tag} {attribute}",
                "description": f"Compare detected change in {attribute} for {tag}. Left: {left_val} → Right: {right_val}.",
                "source_compare_id": compare_id,
            }
        )
```

**Task QoL-CMP-2 — Status badge on compared documents**

In `compare.py`, where the left/right document labels are displayed (document names at top of compare result), add a `status_badge()` for each document's status:

```python
from src.ui._components import status_badge
# left doc:
st.markdown(f"**Left:** {left_label}")
if left_status == "Superseded":
    status_badge("Superseded", "warning")
elif left_status == "Void":
    status_badge("Void", "critical")
```

Read the document status from the compare result metadata or from `register_service.get_document(left_doc_id)`.

**Commit message:** `feat(ui): actions/equipment CSV export, conflict batch resolve, compare action shortcuts`

---

### CODEX-AGENT-5: QoL — Commissioning, Timeline, Procurement, Tags, Project Knowledge

**Model:** `haiku` (UI-only, clear specs)  
**Files:** `src/ui/commissioning.py`, `src/ui/timeline.py`, `src/ui/procurement.py`, `src/ui/tags.py`, `src/ui/project_knowledge.py`, `src/ui/ai_assistant.py`

**Before starting:** Read all files. Note sizes — commissioning.py is 60KB, timeline.py is 71KB. Focus on targeted additions, not rewrites.

**Task QoL-COMM-1 — Session completion percentage**

In the Fill tab of `commissioning.py`, at the top of the session fill section, show a progress bar:

```python
total_items = len(all_template_items)
answered_items = len([i for i in all_template_items if i["item_id"] in session_results])
if total_items > 0:
    pct = answered_items / total_items
    st.progress(pct, text=f"{answered_items}/{total_items} checkpoints completed ({int(pct*100)}%)")
```

**Task QoL-COMM-2 — "Copy session" button for similar equipment**

In the Pack Generator tab (or session management area), add a "Duplicate session" button beside existing Fill Session rows:

```python
if st.button("📋 Duplicate", key=f"dup_sess_{sess['session_id']}"):
    new_name = f"{sess['area_or_system']} (copy)"
    comm_session_service.create_session(
        project_id=project_id,
        template_id=sess["template_id"],
        area_or_system=new_name,
        actor=actor,
    )
    st.success(f"Created duplicate session: {new_name}")
    st.rerun()
```

**Task QoL-TL-1 — Colour Gantt by team/area**

In `timeline.py`, in the Gantt rendering section, add a toggle:

```python
color_by = st.radio("Colour by", ["Priority", "Team/Area"], horizontal=True, key="tl_color_by")
```

When "Team/Area" is selected: assign a colour to each unique `area` or `owner` value in the tasks. Use a fixed palette of 8 colours cycling by index:

```python
_TEAM_COLORS = ["#4E79A7", "#F28E2B", "#E15759", "#76B7B2", "#59A14F", "#EDC948", "#B07AA1", "#FF9DA7"]
team_color_map = {}
for t in tasks:
    team = t.get("area") or t.get("owner") or "Unassigned"
    if team not in team_color_map:
        team_color_map[team] = _TEAM_COLORS[len(team_color_map) % len(_TEAM_COLORS)]
```

Pass the appropriate colour to the Gantt chart's task rendering. Read the existing Plotly/Streamlit chart code first to understand the chart construction before adding the color dimension.

**Task QoL-PROC-1 — Export cashflow plan as text**

In `procurement.py`, after the procurement plan result renders (if `proc_last_result` exists), add:

```python
with st.expander("📋 Copy plan as text"):
    if proc_result:
        lines = [f"## Procurement Plan — {date.today().strftime('%d/%m/%Y')}"]
        for item in proc_result.get("items", []):
            lines.append(
                f"• {item['description']}: order by {item.get('order_by','?')}, "
                f"deliver by {item.get('deliver_by','?')}, "
                f"${item.get('cost', 0):,.0f}"
            )
        plan_text = "\n".join(lines)
        st.text_area("Plan text (copy to clipboard)", value=plan_text, height=200, key="proc_copy_ta")
```

**Task QoL-TAG-1 — Export approved tag map as CSV**

In `tags.py`, after an approval is complete (step 3 / after `_render_approve_step()`), add:

```python
if approved_state:
    if st.button("📥 Export approved tag map as CSV", key="tag_export_csv"):
        import pandas as pd, io
        rows_data = [{"from_tag": k, "to_tag": v.get("to_tag",k), "rule": v.get("rule","")}
                     for k, v in approved_state.items()]
        df = pd.DataFrame(rows_data)
        buf = io.BytesIO()
        df.to_csv(buf, index=False)
        st.download_button("📥 Download tag map CSV", data=buf.getvalue(),
                           file_name="tag_map.csv", mime="text/csv",
                           key="tag_csv_dl")
```

**Task QoL-PK-1 — Pinned Q&A card in Project Knowledge Chat**

In `project_knowledge.py`, at the bottom of the chat interface, after an answer is rendered, add:

```python
if answer_text:
    if st.button("📌 Save this answer to check-in", key=f"pk_pin_{answer_hash}"):
        note_content = f"**Q:** {last_question}\n\n**A:** {answer_text}"
        st.session_state[f"pk_pin_note_{project_id}"] = note_content
        st.success("Answer saved — it will appear in the Weekly Check-In draft area.")
```

In the Weekly Check-In tab: if `pk_pin_note_{project_id}` is set, show it as a pre-populated "carry-over" note in the check-in text area.

**Task QoL-AI-1 — AI Assistant: context preview before Generate**

In `ai_assistant.py`, before the "Generate" button in the project health AI panel, add a collapsible "What I'll send to the AI" preview:

```python
with st.expander("🔍 Preview AI context", expanded=False):
    ctx_preview = {
        "project_name": project_name,
        "open_rfis": metrics.get("open_rfis", 0),
        "open_defects": metrics.get("open_defects", 0),
        "open_actions": metrics.get("open_actions", 0),
        "recent_compare": "yes" if last_compare else "none",
    }
    st.json(ctx_preview)
    st.caption("This summary (not raw data) is sent to the AI model.")
```

Show this BEFORE the Generate button, not after.

**Commit message:** `feat(ui): commissioning progress, copy session, Gantt team colours, tag export CSV, AI context preview`

---

## Verification Sequence

### After each Claude agent completes:
```bash
pytest tests/ -q --tb=short
python -c "import app; print('OK')"
```

### After each Codex agent completes:
```bash
pytest tests/ -q --tb=short
python -c "import app; print('OK')"
```

### Final full suite (all agents done):
```bash
pytest tests/ -q --tb=short
```

Target: all currently passing tests continue to pass (current baseline: ~467–481 tests depending on uncommitted new test files).

---

## Execution Order

Run the following in parallel (no dependencies between them):

**Parallel batch 1 (all 9 agents run simultaneously):**
- CLAUDE-AGENT-1 (P2-A, P2-D, P2-E — repositories + lookups)
- CLAUDE-AGENT-2 (P2-B, P3-B, P3-C — review queue + conflict scan)
- CLAUDE-AGENT-3 (P3-A, P3-F, P3-G — compare + tags_mentioned + excel)
- CLAUDE-AGENT-4 (P3-D/E, P4-A, P4-C, M4, M6 — register perf + AI tuning)
- CODEX-AGENT-1 (P1-D, Register QoL)
- CODEX-AGENT-2 (m7, M2, m1 — bug fixes)
- CODEX-AGENT-3 (Home + RFIs + Defects + Audit QoL)
- CODEX-AGENT-4 (Actions + Equipment + EqDocSearch + Compare QoL)
- CODEX-AGENT-5 (Commissioning + Timeline + Procurement + Tags + PK QoL)

All 9 can run simultaneously because they touch strictly disjoint files (per the domain registry above).

---

## New Test Files Claude Creates

| File | Tests |
|------|-------|
| `tests/services/test_review_queue_union.py` | Verifies UNION ALL query returns conflicts/RFIs/defects/actions in one result |
| `tests/services/test_conflict_scan_scoped.py` | Verifies scan_conflicts respects equipment_tags filter |
| `tests/services/test_compare_text_cache.py` | Verifies _extract_text_cached deduplicates calls |
| `tests/services/test_ai_context_cap.py` | Verifies _truncate_context stays under 40KB |

---

## Notes on Uncommitted Current Changes

Before dispatching agents, commit the currently uncommitted Wave 1-3 changes in `git status`:
```bash
git add -A
git commit -m "Wave 1-3 implementation: equipment facts accuracy, bug fixes, W3-T5/W3-T6 nav buttons"
```
This gives both Claude and Codex agents a clean base to work from.
