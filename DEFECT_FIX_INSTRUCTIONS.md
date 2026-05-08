# DocSync Scheduler — Defect Fix Instructions

**Source:** QA_TEST_REPORT.md (Cowork QA agent, 08/05/2026)
**Authored by:** Claude (architect/senior)
**Executed by:** Codex (implementer/junior) + Claude (complex fixes)

> **Codex — read this fully before writing a single line.** Each section tells you
> exactly what to change, which file, what the final code should look like, and
> how to verify the fix. Do NOT guess at anything. If something in these
> instructions contradicts what you see in the file, STOP and report back to the
> user before proceeding. After completing ALL tasks in your assigned sections,
> run the test suite (`python -m pytest tests/ -q`) and confirm it still passes.

---

## Responsibility Matrix

| Defect | Severity | Owner | Reason |
|--------|----------|-------|--------|
| F-009 — date input format | Medium | **Codex** | Mechanical: add one kwarg to 9 calls |
| F-010 — error code prefix leak | Low | **Codex** | Mechanical: regex-like search-replace across UI files |
| F-007 — silent empty upload | Medium | **Codex** | One guard clause in register.py |
| F-005 — context inventory truncation | Low | **Codex** | Column label shortening in ai_assistant.py |
| F-001 — Home KPI tiles wrong | Medium | **Codex** | Clear spec, add 3 service calls, restructure layout |
| F-003 — Procurement no rehydration | Medium | **Codex** | Clear spec, read audit row on load |
| F-011 — Seed approve not firing | High | **Claude** | Requires debugging session state / service internals |
| F-012 — Tag page can't resume | High | **Claude** | Architectural: DB → session state reconstruction |

**Codex: complete F-009, F-010, F-007, F-005, F-001, F-003 in that order.**
**Claude: complete F-011 and F-012 independently.**

---

## CODEX TASKS

---

### TASK 1 — F-009: Add AU date format to all `st.date_input()` calls

**Problem:** Every `st.date_input()` renders in `yyyy/mm/dd` (Streamlit default).
The spec requires `dd/mm/yyyy`. Tables already use AU format; input widgets don't.

**Fix:** Add `format="DD/MM/YYYY"` keyword argument to every `st.date_input()` call.

**Files to edit and exact locations:**

#### `src/ui/rfis.py`

Line 149 — Raised date:
```python
# BEFORE
raised_date = col_c.date_input("Raised date", value=date.today())

# AFTER
raised_date = col_c.date_input("Raised date", value=date.today(), format="DD/MM/YYYY")
```

Line 152 — Response due date (inside `if has_due:` block):
```python
# BEFORE
col_d.date_input("Response due date", value=date.today())

# AFTER
col_d.date_input("Response due date", value=date.today(), format="DD/MM/YYYY")
```

Line 263 — Closed date (in `_render_close_panel`):
```python
# BEFORE
closed_date = col_a.date_input(
    "Closed date",
    value=date.today(),
    key=f"rfi_closed_date_{key_scope}_{row['rfi_id']}",
)

# AFTER
closed_date = col_a.date_input(
    "Closed date",
    value=date.today(),
    format="DD/MM/YYYY",
    key=f"rfi_closed_date_{key_scope}_{row['rfi_id']}",
)
```

#### `src/ui/actions.py`

Line 201 — Due date in create form:
```python
# BEFORE
col_e.date_input("Due date", value=date.today())

# AFTER
col_e.date_input("Due date", value=date.today(), format="DD/MM/YYYY")
```

Line 382 — Due date in edit/patch form (check context; it is a `col_e.date_input` call):
```python
# Add format="DD/MM/YYYY" as a kwarg — preserve all existing kwargs
```

#### `src/ui/procurement.py`

Lines 239–243 — Window start and end date inputs:
```python
# Add format="DD/MM/YYYY" to both col_a.date_input and col_b.date_input calls
```

#### `src/ui/defects.py`

Line 265 — Closed date:
```python
# BEFORE
closed_date = st.date_input(
    "Closed date",
    value=date.today(),
    key=f"defect_closed_date_{row['defect_id']}",
)

# AFTER
closed_date = st.date_input(
    "Closed date",
    value=date.today(),
    format="DD/MM/YYYY",
    key=f"defect_closed_date_{row['defect_id']}",
)
```

#### `src/ui/commissioning.py`

Line 280 — the `rdate` date_input:
```python
# Add format="DD/MM/YYYY" — preserve all existing kwargs
```

**Also check `src/ui/defects.py` create form** — the `raised_date` and `target_close_date` inputs in `_create_form`. Add `format="DD/MM/YYYY"` to those too.

**Verification:** Start the app, go to RFI Create → confirm the Raised date picker shows `07/05/2026` style calendar, not `2026/05/07`.

---

### TASK 2 — F-010: Strip error-code prefix from user-facing error messages

**Problem:** When an `AppError` is caught in the UI, it renders:
```
EC-VALIDATION_ERROR: title must not be blank.
```
The `EC-VALIDATION_ERROR:` prefix is developer-facing noise. End users should only see the human message.

**Fix:** In every UI file, change the error display pattern from:
```python
st.error(f"{exc.code}: {exc.message}")
```
to:
```python
st.error(exc.message)
```

**Files affected (do ALL of these):**

- `src/ui/actions.py` — lines 229, 429
- `src/ui/commissioning.py` — lines 140, 365
- `src/ui/compare.py` — lines 152, 220, 407, 536, 614
- `src/ui/defects.py` — lines 182, 255, 292, 402
- `src/ui/equipment.py` — lines 233, 254, 325, 459, 489, 541
- `src/ui/home.py` — lines 101, 170
- `src/ui/procurement.py` — line 414
- `src/ui/project_knowledge.py` — lines 178, 209
- `src/ui/register.py` — lines 95, 144, 308, 346, 502, 580
- `src/ui/rfis.py` — check for the same pattern

**Do NOT touch** `src/ui/tags.py` or `src/ui/audit.py` unless you see the exact same pattern there — check first.

**Fastest approach:** Use your editor's global find-and-replace. The pattern `st.error(f"{exc.code}: {exc.message}")` is exact and consistent across all files. Replace all with `st.error(exc.message)`.

**Verification:** Submit an RFI with an empty Title. The error should now read:
```
title must not be blank.
```
NOT:
```
EC-VALIDATION_ERROR: title must not be blank.
```

---

### TASK 3 — F-007: Add empty-file guard to Document Register upload

**Problem:** Pressing "Upload" without selecting a file does nothing — no feedback.

**File:** `src/ui/register.py`

**Where:** Find the upload handler — the code block that processes `uploaded_files` (or `uploaded` / `file` from `st.file_uploader`). It is inside the "Register documents" expander form submit handler.

**Fix:** At the top of the submit handler, before any processing, add:

```python
if not uploaded_files:  # adjust variable name to match what st.file_uploader returns
    st.warning("Select at least one file before uploading.")
    return  # or st.stop() if inside a form callback
```

If the upload uses a single-file `st.file_uploader` (not multi), the check is:
```python
if uploaded is None:
    st.warning("Select a file before uploading.")
    return
```

**Verification:** Click Upload with no file selected → warning appears immediately, no spinner, no silent failure.

---

### TASK 4 — F-005: Fix Context Inventory label truncation on Local AI Assistant page

**Problem:** The 3-tile context inventory row on the Local AI Assistant page truncates:
`REGISTER · OPEN RFIS · OPEN DEFE...` — "Open Defects" is clipped.

**File:** `src/ui/ai_assistant.py`

**Find the section** that renders the 3 context inventory metric tiles. It will look something like:
```python
col1, col2, col3 = st.columns(3)
col1.metric("Register", ...)
col2.metric("Open RFIs", ...)
col3.metric("Open Defects", ...)
```

**Fix — shorten the labels to prevent wrapping:**
```python
col1.metric("Docs", ...)        # was "Register"
col2.metric("RFIs", ...)        # was "Open RFIs"
col3.metric("Defects", ...)     # was "Open Defects"
```

Also look for the delta line on "Open RFIs" that showed `↑ 0 over...` — if there is a `delta=` argument, trim it to something shorter:
```python
# If delta was: f"↑ {n} over 30 days"
# Change to:    f"+{n} /30d"
```

**Verification:** Navigate to Local AI Assistant. The 3 tiles should all display their label and value without truncation on a standard 1280px wide browser window.

---

### TASK 5 — F-001: Redesign Home page KPI tiles

**Problem:** The current 5 tiles show document-control state:
`DOCUMENTS · SUPERSEDED · UNRESOLVED MISMATCHES · MISSING PACK ITEMS · AI ASSISTS`

Capstone evaluators (and the QA manual) expect work-item counts:
- Row 1 (3 tiles): **Documents · Open RFIs · Open Defects**
- Row 2 (2 tiles): **Open Actions · AI assists** (with last-30-days delta)

**File:** `src/ui/home.py`

**Step A — Add imports at the top of the file:**

```python
from src.services import rfi_service, defect_service, action_service
```

(Check if these are already imported — if so, skip.)

**Step B — Update `_collect_home_metrics(project_id)`:**

Replace the current function body. The new version adds RFI, defect, and action counts:

```python
def _collect_home_metrics(project_id: str) -> dict:
    all_docs = register_service.list_documents(
        project_id, DocumentFilters(limit=500)
    )
    open_rfis = rfi_service.list(project_id)  # returns list[dict], all statuses
    open_rfis_count = sum(
        1 for r in open_rfis if r["status"] != "Closed"
    )
    all_defects = defect_service.list(project_id)
    open_defects_count = sum(
        1 for d in all_defects if d["status"] != "Closed"
    )
    all_actions = action_service.list(project_id)
    open_actions_count = sum(
        1 for a in all_actions if a["status"] not in ("Done", "Cancelled")
    )
    ai_assists = audit_service.list_events(
        project_id=project_id, event_types=["ai_assist"], limit=2000
    )
    recent_cutoff = datetime.now(UTC) - timedelta(days=30)
    ai_assists_last_30 = sum(
        1
        for event in ai_assists
        if event.occurred_at.astimezone(UTC) >= recent_cutoff
    )
    recent_events = audit_service.list_events(project_id=project_id, limit=10)
    return {
        "documents": len(all_docs),
        "open_rfis": open_rfis_count,
        "open_defects": open_defects_count,
        "open_actions": open_actions_count,
        "ai_assists": len(ai_assists),
        "ai_assists_last_30": ai_assists_last_30,
        "recent_events": recent_events,
    }
```

**Step C — Update `_render_kpis(metrics)`:**

Replace the current single `st.columns(5)` row with a 3+2 layout:

```python
def _render_kpis(metrics: dict) -> None:
    st.markdown(
        """
        <div class="ds-section-title">
            <h3>Project pulse</h3>
            <span class="ds-motion-note">KPI tiles reveal current control risk</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    # Row 1 — document control + open work items
    col1, col2, col3 = st.columns(3)
    col1.metric("Documents", metrics["documents"], help="Registered documents")
    col2.metric(
        "Open RFIs",
        metrics["open_rfis"],
        help="RFIs not yet closed",
    )
    col3.metric(
        "Open Defects",
        metrics["open_defects"],
        help="Defects not yet closed",
    )
    # Row 2 — actions + AI activity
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
        help="Lifetime count of AI draft generations on this project",
    )
```

**Step D — Update `_render_health_card`** (the score computation block):

The health card currently uses `metrics["unresolved_mismatches"]` and `metrics["missing_pack_items"]` which no longer exist. Update to use the new keys:

```python
def _render_health_card(metrics: dict) -> None:
    open_items = (
        metrics["open_rfis"]
        + metrics["open_defects"]
        + metrics["open_actions"]
    )
    score = max(42, min(96, 88 - (open_items * 4) + min(metrics["documents"], 8)))
    # rest of the function stays the same
```

Also update any references inside `_render_health_card` that read `metrics["superseded"]`, `metrics["unresolved_mismatches"]`, or `metrics["missing_pack_items"]`. Replace:
- `metrics["superseded"]` → keep it as `0` (or remove that metric display row from the health card HTML if it references it)
- `metrics["unresolved_mismatches"]` → `metrics["open_rfis"]`
- `metrics["missing_pack_items"]` → `metrics["open_defects"]`

Read the full `_render_health_card` function to find all references to old metric keys.

**Verification:**
1. Navigate to Home with Trial Project selected.
2. Row 1 shows: `Documents (N) · Open RFIs (0 initially, then 1 after RFI-QA-001) · Open Defects (2)`.
3. Row 2 shows: `Open Actions (6) · AI assists (0 / +0 in last 30 days)`.
4. The health card renders without KeyError.

---

### TASK 6 — F-003: Rehydrate Procurement Planner from audit on page load

**Problem:** `procurement_service.plan()` is pure-compute + audit — it never writes to
`procurement_items` table. On page reload the UI starts with a fresh empty template
instead of showing the 5 seeded items.

**Fix:** On page load, if `proc_last_result_{project_id}` is not in session state, query
the most recent `procurement_plan` audit event and hydrate from its payload.

**File:** `src/ui/procurement.py`

**Step A — Add import at top if not present:**
```python
from src.services import audit_service
```

**Step B — Add a hydration helper function** (place it near the top of the module,
after the imports and constants):

```python
def _try_load_last_plan(project_id: str) -> None:
    """If no plan result in session state, hydrate from the most recent audit row."""
    key = f"proc_last_result_{project_id}"
    if st.session_state.get(key):
        return  # already loaded this session
    events = audit_service.list_events(
        project_id=project_id,
        event_types=["procurement_plan"],
        limit=1,
    )
    if not events:
        return
    payload = events[0].payload  # dict
    if not payload:
        return
    st.session_state[key] = payload
```

**Step C — Call the helper** at the top of the `render()` function (or whichever
function is the page entry point), BEFORE the tabs/results are rendered:

```python
def render() -> None:
    st.header("Procurement Planner")
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return
    _try_load_last_plan(project_id)   # ← ADD THIS LINE
    # ... rest of the function
```

**Step D — Check what `payload` looks like.** The audit row payload for
`procurement_plan` events (look in `procurement_service.py` for what it passes to
`audit_service.record(payload=...)`). The payload is a dict. The `proc_last_result_*`
session state key expects the structure that `procurement_service.plan()` returns (a
`ProcurementPlanResult` or similar). Make sure the payload matches — if it's stored
as a raw dict, use it directly; if it's a Pydantic model dump, that's also a dict.

**Verification:**
1. Run the app fresh (or in a new incognito tab so session state is empty).
2. Select Trial Project → go to Procurement Planner.
3. The results panel should show 5 items totalling $418,000 (the seeded plan).
4. No need to press "Run plan" again — the last result should already be displayed.

---

## CLAUDE TASKS

---

### TASK 7 — F-011: Fix seed auto-approve not producing `tag_approve` event

**Owner: Claude**

**Problem:** The seed script calls `tag_service.approve()` but zero `tag_approve` audit
rows exist after running the seed. The DB has 29 tag_mappings all with `approved_flag=0`.

**Root cause investigation required.** Debug steps:

1. Add diagnostic prints to `seed_trial_project.py` `seed_tags()`:
   ```python
   print(f"  [DEBUG] reconcile run_id: {rec.run_id}")
   print(f"  [DEBUG] suggestions count: {len(rec.suggestions)}")
   print(f"  [DEBUG] high_conf count: {len(high_conf)}")
   if high_conf:
       print(f"  [DEBUG] first mapping_id: {high_conf[0]}")
   ```
2. Run the seed on a FRESH DB (delete `data/db/docsync.sqlite` and re-run) and observe the debug output.
3. The expected output: suggestions ≥ 1, high_conf ≥ 1.

**Likely causes and fixes:**

**Cause A:** `rec.suggestions` is non-empty but `high_conf` is empty because ALL
returned suggestions have confidence below 0.88. This would happen if the fuzzy
matching for `AHU L03-01` → `AHU-L03-01` scores below 0.88. In that case:
- Fix: Lower the seed's filter threshold to 0.80, OR verify the matching logic.

**Cause B:** The `approve()` call raises an exception that is swallowed. Wrap it:
```python
if high_conf:
    try:
        tag_service.approve(
            project_id=project_id,
            run_id=rec.run_id,
            req=TagApproveRequest(approved_mapping_ids=high_conf, actor=ACTOR),
            actor=ACTOR,
        )
    except Exception as e:
        print(f"  [ERROR] approve failed: {e}")
```

**Cause C (most likely):** The seed's idempotency check skips the ENTIRE tag step
(including approve) if `tag_runs_for_project` returns any rows. If the first run
created runs but failed before approve, subsequent runs skip entirely.

**Fix for Cause C:** Split the seed step into "reconcile" and "approve" checks:

```python
def seed_tags(project_id: str) -> None:
    from src.persistence.repositories import tag_runs_for_project, tag_mappings_for_run
    from src.services import audit_service as _audit

    # Check if approve already done
    approve_events = _audit.list_events(
        project_id=project_id, event_types=["tag_approve"], limit=1
    )
    if approve_events:
        print("[3] Tag runs already approved → skipping")
        return

    # Check if reconcile run exists
    with get_conn() as conn:
        runs = tag_runs_for_project(conn, project_id)

    reconcile_run = None
    for run in runs:
        # The reconcile run has suggestion_count > 0
        if run.get("suggestion_count", 0) > 0:
            reconcile_run = run
            break

    if reconcile_run is None:
        # No reconcile run yet — do full import + reconcile
        # ... (existing import/reconcile code) ...
        pass
    else:
        # Reconcile run exists — just approve its high-conf mappings
        run_id = reconcile_run["tag_run_id"]
        with get_conn() as conn:
            mappings = tag_mappings_for_run(conn, run_id)
        high_conf = [
            m["mapping_id"] for m in mappings if m["confidence"] >= 0.88
        ]
        print(f"  [DEBUG] Resuming approve: {len(high_conf)} high-conf mappings")
        if high_conf:
            tag_service.approve(
                project_id=project_id,
                run_id=run_id,
                req=TagApproveRequest(approved_mapping_ids=high_conf, actor=ACTOR),
                actor=ACTOR,
            )
            _step(f"Approved {len(high_conf)} high-confidence tag mappings")
        else:
            print("  [WARN] No high-confidence mappings to approve")
        return
```

**After fixing:** Re-run seed on Trial Project. Verify:
```sql
SELECT event_type, COUNT(*) FROM audit_events
WHERE project_id = 'proj_JOHCAVSK7RHVPPZILJBLDSH3VA'
GROUP BY event_type;
```
Expected: includes `tag_approve` with count ≥ 1.

---

### TASK 8 — F-012: Surface seeded tag run in the Tag Reconciliation page

**Owner: Claude**

**Problem:** `tag_last_result_{project_id}` session state is only populated when
`_step_one_import` completes in the current session. On a fresh page load, the wizard
shows Step 1 (Import) even though 2 runs and 29 mappings exist in the DB.

**Fix:** Add a DB-hydration step at the start of `render()` in `src/ui/tags.py`.

**Implementation:**

Add this function (import `tag_runs_for_project`, `tag_mappings_for_run`, `get_conn`
at the top if not already imported):

```python
def _try_hydrate_from_db(project_id: str) -> None:
    """Populate tag_last_result from DB if session state is empty."""
    key = f"tag_last_result_{project_id}"
    if st.session_state.get(key):
        return  # already loaded

    from src.persistence.db import get_conn
    from src.persistence.repositories import tag_runs_for_project, tag_mappings_for_run

    with get_conn() as conn:
        runs = tag_runs_for_project(conn, project_id)

    # Find the most recent reconcile run (has suggestion_count > 0)
    reconcile_run = None
    for run in runs:
        if (run.get("suggestion_count") or 0) > 0:
            reconcile_run = run
            break

    if reconcile_run is None:
        return  # no reconcile run in DB — step 1 is correct

    run_id = reconcile_run["tag_run_id"]

    with get_conn() as conn:
        mappings = tag_mappings_for_run(conn, run_id)

    # Reconstruct the session state shape that _step_two_review expects
    # TagReconcileResult.model_dump(by_alias=True) produces:
    # { "run_id": str, "summary": dict, "suggestions": list[dict] }
    # Each suggestion dict uses aliased keys: "from" and "to" (not from_tag/to_tag)
    suggestions = [
        {
            "mapping_id": m["mapping_id"],
            "from": m["from_tag"],          # alias used by TagSuggestion
            "to": m["to_tag"],
            "rule_applied": m["rule_applied"],
            "confidence": m["confidence"],
            "sources_present": {},          # not stored in DB; default empty
        }
        for m in mappings
    ]

    summary = {
        "suggested_mapping_count": reconcile_run.get("suggestion_count", len(mappings)),
        "missing_count": reconcile_run.get("missing_count", 0),
        "duplicate_count": reconcile_run.get("duplicate_count", 0),
        # Source counts not stored in tag_runs; show 0 (cosmetic only)
        "source_a_count": 0,
        "source_b_count": 0,
        "source_c_count": 0,
    }

    st.session_state[key] = {
        "run_id": run_id,
        "summary": summary,
        "suggestions": suggestions,
    }

    # Also restore approved IDs so checkboxes reflect DB state
    st.session_state["tag_approved_ids"] = {
        m["mapping_id"]: True
        for m in mappings
        if m.get("approved_flag") == 1
    }
```

**Where to call it:** At the very top of `render()` in `tags.py`, after resolving the project_id:

```python
def render() -> None:
    st.header("Tag Reconciliation")
    # ... (existing page header) ...
    project_id = _require_project()
    if not project_id:
        return
    _try_hydrate_from_db(project_id)   # ← ADD HERE
    # ... rest of render ...
```

**Expected result:** On first load of the Tag Reconciliation page for Trial Project:
- The stepper shows Step 2 as active (not Step 1)
- The review table shows 29 suggestions including the `AHU L03-01` → `AHU-L03-01` and `CWP-B101` → `CWP-B1-01` mismatches
- Already-approved mappings (after F-011 fix) show as approved in the checkboxes

**Edge case:** If `tag_last_result` key is already in session state (user already ran
a new reconcile this session), the hydration is skipped — correct behaviour.

**Note on `sources_present`:** This field defaults to `{}` (empty dict) from the DB
hydration because the schema doesn't store per-mapping source information. The
`_step_two_review` renderer reads `sources_present` to show A/B/C badges. With an
empty dict it will show no badges — acceptable for the resume path. If this is a
concern, `sources_present` can be derived from `from_tag` membership in each source
CSV, but that is a P2 enhancement.

---

## Verification Checklist

After all fixes are applied, run in this order:

### Automated
```bash
cd "C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT"
python -m pytest tests/ -q
```
**Expected:** All existing tests pass. No new failures.

### Manual smoke (in the running app, Trial Project selected)

| Check | Where | Expected |
|-------|-------|----------|
| Date picker shows `07/05/2026` | RFI Create → Raised date | ✓ DD/MM/YYYY |
| Empty title error | RFI Create → submit empty title | `title must not be blank.` (no `EC-` prefix) |
| Empty upload | Register → Upload button with no file | Warning message shown |
| Home tiles row 1 | Home page | Documents · Open RFIs · Open Defects |
| Home tiles row 2 | Home page | Open Actions (6) · AI assists |
| Open Actions count | Home tile | 6 |
| Open Defects count | Home tile | 2 |
| Procurement pre-loaded | Procurement Planner page on fresh load | 5 items, $418k total |
| Tag Reconciliation auto-advance | Tags page fresh load | Shows review table, not import form |
| Tag approve event | After F-011 seed fix | Audit log has `tag_approve` event |

---

## Codex: Completion Protocol

When you have finished ALL your tasks (Tasks 1–6):

1. Run `python -m pytest tests/ -q` and confirm green.
2. Run `python -m streamlit run app.py` briefly and spot-check the manual items above.
3. Commit your changes:
   ```
   git add -A
   git commit -m "fix(ui): F-009/F-010/F-007/F-005/F-001/F-003 from QA report"
   ```
4. **Tell the user:** "Codex has completed defect tasks F-009, F-010, F-007, F-005, F-001, and F-003. Tests pass. Please review and continue with Claude for F-011 and F-012."

Do NOT proceed to any other work. Claude will handle F-011 and F-012.
