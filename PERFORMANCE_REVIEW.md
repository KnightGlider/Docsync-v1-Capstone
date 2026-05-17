# DocSync Scheduler — Performance Review

**Date:** 2026-05-15  
**Method:** 5 parallel Haiku agents across DB/persistence, hot-path services, UI/Streamlit patterns, AI/Ollama layer, and file I/O services  
**Total findings:** 38 across 5 domains  
**Summary:** The app is slow for three compounding reasons — (1) expensive DB queries fire on every Streamlit rerun because nothing is cached, (2) several DB queries that should be one round-trip are split across 4-7 sequential queries, and (3) PDF/Excel text is re-extracted from disk on operations where it was already extracted moments earlier. Fixes are grouped below by impact and effort.

---

## Priority 1 — Critical, Easy Fixes (do these first, biggest bang for effort)

These are each small code changes (3-10 lines) with disproportionate impact because they affect every single page render.

### P1-A: `check_status()` HTTP call on every Streamlit rerun
**File:** `src/ui/_ai.py`, lines 76 and 162  
**Problem:** `local_ai_service.check_status()` makes an HTTP request to Ollama's `/api/tags` endpoint on every rerun — every button click, every text input, every widget interaction. Adds 50–200ms per render even when the user is doing nothing AI-related.  
**Fix:** Cache in session state with a TTL:
```python
# In _ai.py or local_ai_service.py
@st.cache_data(ttl=30)
def _cached_check_status():
    return local_ai_service.check_status()
```
Or guard in session state: check timestamp, only re-poll Ollama if >30s since last check.

---

### P1-B: `count_attention_items()` called twice per render, returns `len()` of a full list
**Files:** `app.py` line 75, `home.py` line 374  
**Problem (double call):** The sidebar badge in `app.py` calls `count_attention_items()` on every render. Then `home.py` calls it again independently. Two DB hits for the same number.  
**Problem (materialises full list to count):** `count_attention_items()` internally calls `get_attention_items()` and returns `len()`. This fetches every attention row — all columns — just to count them.  
**Fix 1:** Replace implementation with a COUNT(*) SQL query using a UNION subquery, not a Python `len()`.  
**Fix 2:** Cache the result in session state for 30s. Pass it down from `app.py` to the home render or use `@st.cache_data(ttl=30)`.

---

### P1-C: `list_projects()` and `_collect_home_metrics()` run unconditionally on every render
**File:** `src/ui/home.py`, lines 345 and 373  
**Problem:** Both calls run at the top of `render()` with no guard. Every button click on the home page re-queries the projects list and the full dashboard summary (which itself runs 7 sequential COUNT queries — see P2-A).  
**Fix:** Wrap with `@st.cache_data(ttl=60)` or store in session state keyed on `project_id`.

---

### P1-D: `_load_library()` and `list_documents()` run unconditionally on every Register rerun
**File:** `src/ui/register.py`, lines 63–70 and 818  
**Problem:** `_load_library()` rebuilds the full series/placeholder tree on every interaction. `list_documents()` re-queries all documents matching the current filters on every rerun. The Register page has 20+ `st.rerun()` calls, each of which triggers both.  
**Fix:** Cache `_load_library()` result in session state keyed on `(project_id, _last_modified_timestamp)`. Cache `list_documents()` result in session state keyed on `(project_id, hash(filters))`, invalidated on upload/patch.

---

## Priority 2 — DB Structural Fixes (one-time schema + query changes)

These require adding indexes to `schema.py` and consolidating multi-query patterns. Each fix is permanent and compounds across all callers.

### P2-A: `projects_get_dashboard_summary` runs 7 sequential COUNT queries
**File:** `src/persistence/repositories.py`, lines 59–124  
**Problem:** The Home dashboard summary issues 7 separate COUNT queries (documents, rfis, defects, actions, etc.) one after another. This is 7 DB round-trips where 1–2 would do.  
**Fix:** Consolidate with a UNION ALL or aggregation subquery:
```sql
SELECT 'documents' as kind, COUNT(*) FROM documents WHERE project_id=:pid
UNION ALL SELECT 'rfis', COUNT(*) FROM rfis WHERE project_id=:pid
UNION ALL SELECT 'defects', COUNT(*) FROM defects WHERE project_id=:pid
-- etc.
```

---

### P2-B: `review_queue_service.get_attention_items()` runs 4 separate queries
**File:** `src/services/review_queue_service.py`, ~line 20  
**Problem:** Executes 4 sequential SELECTs (conflicts, RFIs, defects, actions) then merges them in Python. Every render that shows the sidebar badge or the Review Queue page pays this cost.  
**Fix:** One UNION ALL query returning all four entity types, sorted by severity in SQL.

---

### P2-C: Missing compound indexes on high-traffic tables
**File:** `src/persistence/schema.py`  
**Problem:** Several columns used in WHERE + ORDER BY have no index, forcing full table scans:

| Table | Missing index | Used by |
|---|---|---|
| `audit_events` | `(project_id, event_type)` | Audit Log filter, AI assist KPI count |
| `documents` | `(project_id, discipline)` | Register filter |
| `documents` | `(project_id, status)` | Register filter |
| `equipment_document_facts` | `(equipment_tag, document_id)` | Equipment Document Search |
| `equipment_schedule` | `(project_id, tag)` | Equipment sort |

**Fix:** Add these indexes to `schema.py` table declarations. SQLite indexes are cheap to add and make a large difference on filtered queries.

---

### P2-D: Leading-wildcard LIKE causes full scan on actor search
**File:** `src/persistence/repositories.py`, ~line 707  
**Problem:** Actor search uses `LIKE '%actor%'` which cannot use an index, forcing a full table scan of `audit_events` every time.  
**Fix:** Change to prefix match `LIKE 'actor%'` (drops leading wildcard) or add a separate actor search index. If substring search is required, consider a virtual FTS5 table or store actor normalised.

---

### P2-E: `lookups_service` fires 3–8 separate queries where UNION would do
**File:** `src/services/lookups_service.py`  
**Problem:** `_cached_equipment_tags` does 3 separate queries; `_cached_people_seen` does 3; `_cached_levels_seen` does 2. Each set fetches the same kind of data from related tables.  
**Fix:** Consolidate each group with UNION ALL and let SQLite handle deduplication. ~6 round-trips reduced to ~3.

---

## Priority 3 — File I/O Efficiency (targeted, high-effort but high-impact on document-heavy projects)

### P3-A: PDF text re-extracted on every `compare_versions` call without cache check
**File:** `src/services/compare_service.py`, lines 185–186  
**Problem:** Every time two documents are compared, the service extracts text from both PDFs even if the same document pair was compared before. The summary JSON is persisted but text extraction happens again regardless.  
**Fix:** Cache extracted text keyed by `(document_id, stored_path)` — either in the summary JSON sidecar or in a lightweight `document_text_cache` table. Before extracting, check if a cached version exists.

---

### P3-B: `scan_conflicts` loads ALL equipment facts for the entire project
**File:** `src/services/canonical_equipment_service.py`, line 129  
**Problem:** After every `save_equipment_facts_for_document()` call, `scan_conflicts` queries ALL facts for ALL tags across ALL documents in the project. For a project with 20 documents and 50 equipment tags, this is a large in-memory load triggered on every equipment fact save.  
**Fix:** Pass the `equipment_tag` of the document just saved and filter `search_equipment_documents()` to only that tag's facts. Only scan the relevant subset.

---

### P3-C: `scan_conflicts` does N sequential SQL queries for idempotency checks
**File:** `src/services/canonical_equipment_service.py`, lines 136–140  
**Problem:** For each detected conflict, a separate `_open_conflict_for()` SQL query checks if a conflict record already exists. If 10 conflicts are found, that's 10 queries.  
**Fix:** Fetch all existing open conflict records for the project in one bulk query before the loop. Use an in-memory set `{(tag, attribute)}` for O(1) idempotency checks inside the loop.

---

### P3-D: `analyze_upload` extracts full PDF text before user confirms
**File:** `src/services/register_service.py`, ~line 812  
**Problem:** The staged upload preview calls equipment fact extraction (which requires full PDF text extraction) before the user clicks Confirm. For a large HVAC drawing PDF, this can take 2–5 seconds just to show the preview screen.  
**Fix:** Defer equipment fact extraction to `commit_staged_upload`. In `analyze_upload`, only extract filename metadata and series/placeholder matching (fast). Show an empty equipment facts table in the preview with a note: "Equipment facts indexed on confirm."

---

### P3-E: `_document_text_for_equipment_index` re-extracts text already extracted in `analyze_upload`
**File:** `src/services/register_service.py`, lines 729–740  
**Problem:** After confirm, `save_equipment_facts_for_document` re-extracts PDF/Excel text from disk even though `analyze_upload` already extracted it. The extracted text is discarded after `analyze_upload` returns.  
**Fix:** Store extracted text in the `StagedUpload` model (a `extracted_text: str | None` field) so `commit_staged_upload` can pass it through and avoid re-extraction.

---

### P3-F: `tag_360_service` reads summary JSON files from disk in a loop
**File:** `src/services/tag_360_service.py`, ~line 110  
**Problem:** When building the where-used payload for a tag, the service loops over all compare runs and calls `Path.read_text()` on each summary JSON to search for the tag. For a project with 30 compare runs, that's 30 disk reads per where-used lookup.  
**Fix:** Add a denormalised column `tags_mentioned TEXT` to `compare_runs` (comma-separated tag list populated at compare time). The 360 service can filter in SQL with `WHERE tags_mentioned LIKE '%:tag%'` instead of reading every file.

---

### P3-G: Excel files re-read from disk on every call to `read_excel_raw`
**File:** `src/infrastructure/excel_tools.py`, lines 31–64  
**Problem:** No memoization — every call to `read_excel_raw` opens, reads, and parses the entire `.xlsx` file via pandas/XML.  
**Fix:** Add `@st.cache_data` keyed on `(filepath, os.path.getmtime(filepath))` so the same file is only parsed once per modification.

---

## Priority 4 — AI/Ollama Tuning (medium effort, measurable improvement)

### P4-A: Ollama 180-second timeout causes the UI to appear frozen
**File:** `src/config.py`, `src/services/local_ai_service.py`  
**Problem:** The default timeout is 3 minutes. If Ollama is slow or the model is loading, the Streamlit thread hangs silently for up to 3 minutes with no feedback.  
**Fix:** Reduce to 45 seconds. Add a progress message in the UI ("Still thinking… Ollama may be loading the model"). 45s is sufficient for normal Gemma responses; 180s just masks problems.

---

### P4-B: AI assistant page builds snapshot eagerly even if user never clicks Generate
**File:** `src/ui/ai_assistant.py`, lines 27–28  
**Problem:** `_cached_snapshot(project_id)` is called at page load with `@st.cache_data(ttl=30)`. The snapshot is always computed and held in cache even if the user only visits the page to check Ollama status.  
**Fix:** Use the `context_builder` lazy pattern already used in `home.py`: pass `context_builder=lambda: ai_workflow_service.build_project_snapshot(project_id)` to `render_ai_draft()` so the snapshot is only built when the user clicks Generate.

---

### P4-C: Context JSON has no size cap as project data grows
**File:** `src/services/ai_workflow_service.py`, ~line 2720  
**Problem:** `json.dumps(prompt_context)` serialises the full context with no character limit. For a large project with 50+ documents and 100+ equipment tags, context payloads could reach 100KB+, slowing Ollama significantly.  
**Fix:** Add a `_truncate_context(context, max_chars=40_000)` pass before serialisation. Trim the longest list fields (documents, equipment) to a sensible cap (e.g., top 20 documents, top 30 tags) with a note appended: `"... (truncated)"`.

---

## Summary Table

| Priority | Finding | Files | Effort | Impact |
|---|---|---|---|---|
| P1-A | Cache Ollama `check_status()` — runs every render | `_ai.py` | 5 min | -100–200ms/render |
| P1-B | Fix `count_attention_items` — double call + full materialise | `app.py`, `home.py`, `review_queue_service.py` | 30 min | -2 DB queries/render |
| P1-C | Cache `list_projects` + `_collect_home_metrics` | `home.py` | 20 min | -7 DB queries on Home |
| P1-D | Cache `_load_library` + `list_documents` in Register | `register.py` | 45 min | Biggest Register speedup |
| P2-A | Consolidate `get_dashboard_summary` 7 queries → 1 | `repositories.py` | 30 min | -6 queries per Home load |
| P2-B | Consolidate `get_attention_items` 4 queries → UNION | `review_queue_service.py` | 20 min | -3 queries per render |
| P2-C | Add 5 compound indexes | `schema.py` | 20 min | Large tables become fast |
| P2-D | Fix leading-wildcard LIKE on actor search | `repositories.py` | 10 min | Audit filter speed |
| P2-E | Consolidate lookups queries with UNION | `lookups_service.py` | 30 min | -5 queries per picker |
| P3-A | Cache PDF extracted text by document_id | `compare_service.py` | 1–2h | Eliminates repeat extraction |
| P3-B | Scope `scan_conflicts` to updated tag only | `canonical_equipment_service.py` | 1h | Eliminates project-wide scan |
| P3-C | Bulk conflict idempotency check | `canonical_equipment_service.py` | 20 min | -N queries per scan |
| P3-D | Defer equipment extraction to commit | `register_service.py` | 1h | Preview loads 3–5s faster |
| P3-E | Pass extracted text through StagedUpload | `register_service.py`, `models.py` | 30 min | Eliminates double extraction |
| P3-F | Index tags_mentioned in compare_runs | `tag_360_service.py`, `schema.py` | 1h | Eliminates disk reads in loop |
| P3-G | Cache Excel parse result | `excel_tools.py` | 15 min | Eliminates re-parse per import |
| P4-A | Reduce Ollama timeout from 180s to 45s | `config.py` | 5 min | UI no longer hangs |
| P4-B | Lazy snapshot on AI assistant page | `ai_assistant.py` | 15 min | Page load faster |
| P4-C | Cap context JSON at ~40KB | `ai_workflow_service.py` | 30 min | Faster Ollama responses |

---

## Recommended Fix Order

If you have one session to spend on performance:

1. **P1-A + P4-A** — 10 minutes total. Cache the Ollama status check and reduce the timeout. These are 2-line changes with immediate visible effect.
2. **P1-B + P2-B** — Fix `count_attention_items` properly (COUNT SQL + cache). The sidebar badge fires on every single render.
3. **P1-C + P2-A** — Cache Home metrics and consolidate the 7-query dashboard summary. Home is the most-visited page.
4. **P2-C** — Add the 5 missing compound indexes to `schema.py`. One-time, permanent, zero risk.
5. **P1-D** — Cache `_load_library` and `list_documents` in Register. Biggest UX improvement for document-heavy workflows.
6. **P3-B + P3-C** — Scope and optimise `scan_conflicts`. This fires after every equipment save.
7. **P3-D + P3-E** — Fix the double PDF extraction on upload preview + commit.
