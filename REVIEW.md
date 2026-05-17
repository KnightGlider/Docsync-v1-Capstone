# DocSync Scheduler — Consolidated Code Review

**Date:** 2026-05-06
**Method:** 4 parallel `feature-dev:code-reviewer` agents (Opus 4.7), each scoped to an independent slice.
**Scope:** Whole codebase (`src/`, `app.py`, `tests/`).
**Suite at review time:** 325 passed, ruff clean, app import OK, git clean (last commit `c5bac21`).

This review identifies **23 new findings** beyond the 7 known bugs already tracked in `AUDIT_AND_REMEDIATION.md`.

---

## Summary by severity

| Severity | Count | Category |
|---|---|---|
| 🔴 Critical | 3 | Architectural-rule violation, undocumented B3 instances, schema/migration drift |
| 🟡 Important | 12 | Silent data loss, UTC drift, cross-project leakage, non-atomic writes, eager AI snapshots, test infrastructure gaps |
| 🔵 Minor | 8 | Audit-pass leftover, vocab consistency, doc sync, edge cases |

No issue threatens data integrity in single-user demo use, but **C2** (compare_service B3 family) and **I4-AI** (session-state cross-project leak) are the two most likely to cause visible problems during a live capstone demo.

---

## Slice verdicts

| Slice | Verdict | Top concern |
|---|---|---|
| Services + domain | With fixes | C1, C2 — undocumented architectural violations |
| AI subsystem | With fixes | I4 — cross-project state leak (5-line fix, highest demo risk) |
| Infrastructure + persistence | With fixes | C1 — migration vs schema CHECK drift |
| Non-AI UI | With fixes | I-2, I-3 — silent due-date set + cross-project commissioning leak |

All four slices: **production-ready with fixes**. None blocked from capstone submission.

---

## 🔴 Critical (3)

### C1-Services — `commissioning_service.py:47` imports `merge_pdfs` by name
**File:** `src/services/commissioning_service.py:47`

```python
from src.infrastructure.pdf_tools import merge_pdfs   # WRONG
```

Violates documented architectural rule (`NEW_CHAT_HANDOVER.md §8 rule 7`, `CLAUDE.md` decision log). Only service in the codebase that does this. Captures a stale reference, blocks monkeypatching.

**Fix:** Replace with `from src.infrastructure import pdf_tools` and call `pdf_tools.merge_pdfs(...)` at line 204. **2-line change.**

### C2-Services — `compare_service` has B3 pattern (FS write before DB commit) in 2 functions
**Files:**
- `src/services/compare_service.py:267, 292` (`compare_versions`)
- `src/services/compare_service.py:359, 364–378` (`export_compare`)

Same anti-pattern as the documented B3 bugs (tag/commissioning/rollback) but in compare_service — undocumented. `ensure_dir` + `write_summary_json` execute inside `with get_conn()` *before* the DB insert/update commits. Failed commit leaves orphan `summary.json`, `report.html`, `report.csv`.

**Fix:** Roll into the existing B3 staged-write refactor (temp dir → DB commit → atomic rename). Add to `AUDIT_AND_REMEDIATION.md §3` so it's not forgotten.

### C1-Infra — `ai_priority` CHECK constraint missing on upgraded DBs
**Files:** `src/persistence/migrations.py:29` vs `src/persistence/schema.py:66-69`

`ALTER TABLE documents ADD COLUMN ai_priority TEXT` lacks the CHECK constraint declared in `schema.py`. Fresh installs get `ck_documents_ai_priority`; upgraded DBs do not. Mitigated by `Literal` validation in `DocumentPatch`, but DB-layer guard absent.

**Fix:** Extend migration to include `CHECK (ai_priority IS NULL OR ai_priority IN ('Low','Medium','High','Critical'))`. SQLite supports CHECK on `ALTER TABLE ADD COLUMN`. **1-line change.**

---

## 🟡 Important (12)

### Services + domain (2)

**I1-Services** — `rfi_service._today()` uses `date.today()` (local wall clock), not UTC.
- File: `src/services/rfi_service.py:41` (called from line 208 for `is_overdue`).
- Drifts overdue detection by 10–11 hours vs the UTC mandate. Only service that doesn't use `datetime.now(UTC)`.
- Fix: `return datetime.now(UTC).date()`. **2-line change.**

**I4-Services** — `DocumentPatch.notes` field is silently ignored.
- Files: `src/domain/models.py:49` declares the field; `src/services/register_service.py:243-257` never reads it.
- The `documents` table has no `notes` column either. Classic silent data loss.
- Fix: either remove `notes` from `DocumentPatch` or wire it through to `document_versions.notes`.

### AI subsystem (4)

**I1-AI** — `ai_assistant.py:54` runs `build_project_snapshot()` eagerly on every Streamlit rerun (6 service calls).
- Unlike `home.py:241` and `rfis.py:58` which correctly use `context_builder=lambda: ...`.
- Snapshot is needed for `_metric_row(snapshot)` so cannot be fully deferred. Fix: wrap with `@st.cache_data(ttl=30)` keyed on `project_id`.

**I2-AI** — `user_instruction` injected raw into prompt with no length cap.
- File: `src/services/ai_workflow_service.py:1285`.
- All current callers pass `None` or hardcoded strings. Public API though — one `st.text_input` widget away from a user-controlled injection vector.
- Fix: `_MAX_USER_INSTRUCTION = 500` validation in `run_task()`.

**I3-AI** — `collect_sources()` reads up to 500 documents from disk per search query.
- File: `src/services/project_knowledge_service.py:105, 339`.
- Same anti-pattern as known bug B10, but in the structured-document path (B10 covers `_iter_supported_files`).
- Fix: `@st.cache_data(ttl=60)` at the UI call site, or two-pass (metadata first, text only for top candidates).

**I4-AI** — Session state keys not project-scoped (HIGHEST DEMO RISK).
- Files: `src/ui/compare.py:114`, `src/ui/tags.py:105`, `src/ui/procurement.py:301`, `src/ui/commissioning.py:283`.
- Keys `cmp_last_result`, `tag_last_result`, `proc_last_result`, `comm_last_result` carry stale Project A data into Project B's AI panels after a project switch — invisibly.
- `project_knowledge.py` correctly scopes via `_history_key(project_id)`; pattern should propagate.
- Fix: rename keys to `f"cmp_last_result_{project_id}"` etc. and clear stale keys on project switch. **~5-line change.**

### Infrastructure + persistence (3)

**I1-Infra** — `logging_utils._configured` module singleton never resets between tests.
- File: `src/infrastructure/logging_utils.py:14-38`.
- Once set in test 1, all subsequent tests skip `_configure_root()` and the `RotatingFileHandler` keeps targeting test 1's already-deleted `tmp_path`.
- Fix: add `reset_logging()` and call it in `conftest.py::tmp_env` next to `reset_engine()`.

**I2-Infra** — Architecture §2 allow-list docs out of sync with `requirements.txt`.
- Docs (`NEW_CHAT_HANDOVER.md §8`, `CLAUDE.md`) list 8 deps; `requirements.txt` ships `python-json-logger`, `pandas`, `plotly` too.
- Fix: docs update — add the 3 deps with one-line rationale each.

**I3-Infra** — No atomic write primitive in `file_store.py`.
- All callers use `Path.write_bytes()` / `Path.write_text()` directly. Power-cut or interrupted process leaves a partial file at the target path.
- Especially acute for `exporters.py::write_summary_json` and `checklist.py::write_pack_manifest`.
- Fix: add `write_bytes_atomic` / `write_text_atomic` (tempfile + `Path.replace()`); replace direct calls.

### UI (3)

**I-1-UI** — Raw ISO date in Equipment linked-records RFI table (only AU locale violation).
- File: `src/ui/equipment.py:401`.
- Fix: `"Due": _fmt_raw_date(r.get("response_due_date"))`. **1-line change.**

**I-2-UI** — Action patch form silently sets `due_date=date.today()` on null-due actions.
- File: `src/ui/actions.py:303-327`.
- `date_input(value=None)` defaults to today; change-detection at line 327 always fires; opening any null-due action's patch panel and pressing Save inserts today's date.
- Fix: add `has_due` checkbox guard mirroring the create form (line 130).

**I-3-UI** — `comm_attachments` not cleared on project switch (cross-project leak).
- File: `src/ui/commissioning.py:89-152`.
- Browse-sourced attachments from Project A persist in session state; switching to Project B and generating a pack will copy Project A's files into Project B's pack folder if checklist item names match.
- Fix: `st.session_state.pop("comm_attachments", None)` at the top of `render()` when project_id changed, or after a successful pack generate.

---

## 🔵 Minor (8)

### Services + domain
- **M1** — F9 noqa fix from prior audit pass was documented but never applied: `rfi_service.py:206`, `defect_service.py:206` still missing `# noqa: A001`.
- **M2** — `rfi_service._patch_fields` and `defect_service._patch_fields` use `if x is not None:` instead of `model_fields_set` (inconsistent with action/register; low impact given closure-only fields).

### AI
- **M1-AI** — Malformed-output guard covers 2 of 8 prose tasks (`project_health_summary`, `audit_timeline_explainer`); other 6 return raw model output.
- **M2-AI** — `parse_tasks_from_change` truncates titles at 200 chars but the prompt specifies `<=80`.
- **M3-AI** — Prompt injection through context fields (informational only — no AI path can write).

### Infra
- **M1-Infra** — No latin-1/CP1252 fallback in `equipment_io.py:115-119` and `tag_io.py:73-77`. Windows Excel exports will hard-fail with "not valid UTF-8".
- **M2-Infra** — No `tests/persistence/` directory. Repository functions exercised only indirectly via service tests.

### UI
- **M-1-UI** — `_TEMPLATE_DIR` in `commissioning.py:32` hardcodes `Path("data")` instead of `config.settings.data_dir`.
- **M-2-UI** — `tag_rollback_confirm` key in `tags.py:274` not scoped by `run_id`; can target the wrong run after a re-dry-run.
- **M-3-UI** — Home Documents KPI silently truncates count at 500 (`home.py:134-136`).

---

## Test coverage gaps (cross-cutting)

1. **No `tests/persistence/`** — repository layer untested in isolation.
2. **No non-AI UI runtime smoke tests** — only `test_register_detail_keys.py` exists, and it uses static `inspect.getsource` not Streamlit `AppTest`. The infrastructure exists (used by AI panel tests); not extended to non-AI flows.
3. **B4 test covers wrong failure direction** — `tests/services/test_register_service.py:406` monkeypatches `Path.write_bytes` to raise immediately. Real B4 bug is the opposite: write succeeds, then DB insert fails leaving orphan bytes.
4. **No test for `local_ai_service.chat` empty-response fallback** (B9 family).
5. **6 prose AI tasks** lack malformed-output guard tests (only `project_health_summary` and `audit_timeline_explainer` are test-locked).
6. **Session-state cross-project contamination** has no test (would have caught I-3-UI and I4-AI).
7. **`tests/e2e/`** is empty — AT-1..AT-10 acceptance tests live at service layer only.

---

## Recommended fix order

### Phase A — Safe quick wins (~30 min, no behaviour risk)
Land these in one commit. All ≤2-line changes, no architectural impact.

1. **C1-Services** — Fix `commissioning_service.py:47` pdf_tools module import.
2. **C1-Infra** — Add CHECK constraint to `ai_priority` migration.
3. **I1-Services** — `rfi_service._today()` → UTC.
4. **I-1-UI** — `equipment.py:401` use `_fmt_raw_date`.
5. **M1-Services** — Apply F9 `# noqa: A001` to rfi/defect `list` functions.
6. **M-1-UI** — `commissioning._TEMPLATE_DIR` use `config.settings.data_dir`.
7. **I2-Infra** — Update allow-list docs to include `python-json-logger`, `pandas`, `plotly`.

### Phase B — Highest demo risk (~1–2 hours)
8. **I4-AI** — Project-scope session state keys (`cmp_/tag_/proc_/comm_last_result`). 5-line change, prevents the most visible class of demo confusion.
9. **I-3-UI** — Clear `comm_attachments` on project switch / after pack generate. Same project-switch class.
10. **I-2-UI** — Add `has_due` checkbox guard to action patch form.
11. **I4-Services** — Decide: remove `DocumentPatch.notes` or wire to `document_versions.notes`.

### Phase C — Architectural integrity (~1 day, requires care)
12. **C2-Services** — Add `compare_service` to the B3 staged-write refactor list. Fix `compare_versions` and `export_compare` together with the existing B3 family in one coordinated change.
13. **I3-Infra** — Add `write_bytes_atomic` / `write_text_atomic` to `file_store.py`. Replace direct writes in `exporters.py`, `checklist.py`. Lays groundwork for B3/B4/B5 staged-write fix.
14. **I1-Infra** — Add `reset_logging()` and wire into `conftest.py::tmp_env`.

### Phase D — AI hygiene (~1 hour)
15. **I1-AI** — Cache `build_project_snapshot` in `ai_assistant.py` with `@st.cache_data(ttl=30)`.
16. **I2-AI** — Length cap `user_instruction` in `run_task()`.
17. **I3-AI** — Cache `collect_sources` at the UI call site.

### Phase E — Test debt (~1 day)
18. **B4 test** — write proper "DB-fails-after-disk" coverage.
19. **`tests/persistence/`** — 8–10 targeted unit tests for repository guard clauses.
20. **Non-AI UI smoke tests** — at minimum: defect create, action patch (catches I-2), commissioning project-switch (catches I-3-UI).
21. **AI prose-task malformed-output guards** — extend coverage to all 6 currently-uncovered tasks.

### Phase F — Deferred (no urgency)
22. **`ai_workflow_service.py` split** into `_prompts.py` + `_parsers.py` + `_service.py`. 1,732 lines is reviewable but unwieldy.
23. **CSV latin-1 fallback** in `equipment_io.py` / `tag_io.py`.
24. **NSW holiday calendar** for procurement (P2 per spec).

---

## Notes on review process

- Four parallel `feature-dev:code-reviewer` agents (Opus 4.7), each ~7-9 min.
- Each was briefed on `NEW_CHAT_HANDOVER.md`, `CLAUDE.md`, `AUDIT_AND_REMEDIATION.md`, and `AGENTS.md`.
- Each was told NOT to re-report known B3/B4/B5/B8/B9/B10/B15 bugs but to flag other instances of the same anti-pattern. C2-Services and I3-AI are the result of that instruction working — both are undocumented instances of known patterns in different code paths.
- Per-slice findings were returned inline because the agents' tool restrictions blocked file writes; this consolidated `REVIEW.md` is written from those returns and contains the full content of all four slice reviews.
