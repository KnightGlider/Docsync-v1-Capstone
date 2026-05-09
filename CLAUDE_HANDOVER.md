# CLAUDE_HANDOVER.md - DocSync Scheduler Current Handoff

This is the first file Claude should read before continuing work.

## Single Workspace Rule

The project now lives here, and this is the only workspace to edit:

`C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT`

Do not create or continue work in:

`.claude\worktrees\...`

Do not clone/copy the project into a new folder unless the user explicitly asks
for a separate experiment. If Claude opens in the wrong place, stop and run:

```powershell
cd "C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT"
git status --short
```

Work with the files already in this root directory. Preserve Codex/user edits.

## Current State

The app is a Streamlit local MVP for DocSync Scheduler. Core + P1 HVAC modules
are implemented:

- Projects/Home
- Document Register
- Revision Compare
- Tag Reconciliation
- Commissioning Packs
- Procurement Planner
- Audit Log
- Equipment Schedule
- RFIs
- Defects
- Demo seed data
- Local AI workflows + Project Knowledge Chat
- Action Register (Stage 1 of Gemma feature brief)
- Document AI extraction backbone (Stage 2 of Gemma feature brief)
- Stage 3 Gemma workflows

Latest verified baseline:

```powershell
python -m pytest -q
# 322 passed

python -m ruff check src tests app.py
# clean

python -c "import app; print('app imports OK')"
# app imports OK
```

## Latest refinement passes (Claude + Codex)

Refinement pass focused on Gemma prompt quality and panel UX. Specifically:

- **System prompt rails** in `src/services/ai_workflow_service.py::_SYSTEM_PROMPT`
  forbid fabricated IDs / numbers / dates / dollar values, require AU
  locale (dd/mm/yyyy, $ AUD, AU spelling), and ban "I have saved"
  language. Locked in by
  `tests/services/test_ai_workflow_service.py::test_system_prompt_locks_in_draft_only_contract`.
- **Per-task prompts** in the same file now define structured output
  shapes: each task tells Gemma the exact section headings to use so the
  drafts are paste-ready. `procurement_mitigation` calls out the
  canonical levers (later deposit / earlier progress claim / extra
  buffer days) by name.
- **Panel titles standardised on `AI: <noun>`.** Updated across
  `src/ui/{home,compare,tags,procurement,commissioning,rfis,defects,
  audit,ai_assistant}.py`.
- **Helper-text line** added to every panel via the new
  `helper_text` argument on `_ai.render_ai_draft`. Restates the
  draft-only contract before the user clicks Generate.
- **Toast + placeholder copy** in `src/ui/_ai.py` made explicit about
  what was and was not saved.
- **Audit Log preset row** in `src/ui/audit.py` — four buttons:
  *AI assists only*, *Approvals & exports*, *Rollbacks*, *Clear
  filters*. Implements the "AI Assist filter preset" suggestion from
  the previous handover.
- **AI context summary in Audit detail** — selecting an `ai_assist` event now
  shows a friendly "Context fed to AI" line derived from `context_keys` and
  `context_counts` above the unchanged raw JSON payload.
- **README local-AI refresh** — the README now lists every embedded `AI: ...`
  panel and its thesis/workflow purpose, and mentions the Audit Log preset row.
- **Streamlit UI smoke tests for AI panels** — `tests/ui/test_home_ai_panel.py`
  covers Home's `AI: project health summary` unavailable-Ollama path.
  `tests/ui/test_audit_ai_panel.py` covers Audit Log's `AI: audit timeline
  explainer` unavailable-Ollama path and the `Context fed to AI` row-detail
  summary for an `ai_assist` event.
- **Compare AI smoke test** — `tests/ui/test_compare_ai_panel.py` seeds
  `cmp_last_result` session state and covers the `AI: change summary`
  unavailable-Ollama path without real PDFs.
- **Tag AI smoke test** — `tests/ui/test_tags_ai_panel.py` seeds
  `tag_last_result` dry-run state and covers the `AI: mismatch explainer`
  unavailable-Ollama path without CSV uploads or approve/export writes.
- **Procurement AI smoke test** — `tests/ui/test_procurement_ai_panel.py`
  seeds `proc_last_result` with a negative cash window and covers the
  `AI: cashflow mitigation plan` unavailable-Ollama path without running the
  planner.
- **RFI AI smoke test** — `tests/ui/test_rfis_ai_panel.py` renders the
  create-RFI expander and covers the `AI: RFI draft` unavailable-Ollama path
  without saving an RFI.
- **Defects AI smoke test** — `tests/ui/test_defects_ai_panel.py` creates one
  open defect and covers the `AI: resolution notes draft` unavailable-Ollama
  path without closing or patching the defect.
- **Commissioning AI smoke test** —
  `tests/ui/test_commissioning_ai_panel.py` points the page at a temp checklist
  template, seeds `comm_last_result` with missing items, and covers the
  `AI: missing-items chase note` unavailable-Ollama path without generating a
  pack.
- **Local AI Assistant cockpit smoke test** —
  `tests/ui/test_ai_assistant_panel.py` renders the dedicated cockpit page
  with `LOCAL_AI_ENABLED=false` and asserts the page header, the embedded
  `AI: project health summary` panel, the cockpit-level Ollama warning,
  and the Context cockpit section + Register expander. A second test
  locks in `show_status=False` on the embedded panel so the
  "Local AI is disabled" warning + setup expander are never duplicated.
- **`render_ai_draft(show_status=...)` opt-out** — pages that already
  render a full Ollama status block above the panel (only the Local AI
  Assistant cockpit today) pass `show_status=False` so the panel doesn't
  re-render its compact warning. The panel still short-circuits when
  Local AI is unavailable; only the visible duplicate is suppressed. All
  other panels keep the default `show_status=True`.
- **Home `AI assists` KPI tile** — `_render_kpis` now renders a 5th
  metric tile that shows the lifetime count of `ai_assist` audit rows
  for the selected project. Helper tooltip reiterates the draft-only
  contract. Smoke-tested in
  `tests/ui/test_home_ai_panel.py::test_home_ai_assists_kpi_tile_counts_ai_assist_events`,
  which seeds three `ai_assist` events and asserts the tile renders
  value `3`.
- **Home `AI assists` KPI delta** — the same tile now uses
  `st.metric(delta=...)` to show `+N in last 30 days`, computed by filtering
  the existing `audit_service.list_events(..., event_types=["ai_assist"])`
  results in the UI layer. Smoke-tested with two recent rows and one
  45-day-old row.
- **Home KPI browser review** — headless Chrome captures with demo data found
  the forced-open sidebar and single 5-column metric row cramped tablet/narrow
  widths. `app.py` now uses `initial_sidebar_state="auto"` and Home renders the
  five KPI tiles as two rows (`3 + 2`) so labels and the `AI assists` delta stay
  readable.
- **Manual Gemma walkthrough with Ollama** — real `gemma3:4b` runs covered the
  eight named workflow tasks. Codex found project-health and audit-timeline
  quality defects: report wrappers, placeholder dates, raw ISO dates,
  non-English/chatty preambles, and over-broad rollback-sensitive
  classifications.
- **AI workflow prompt hardening** — `ai_workflow_service` now formats dates
  to AU display form before prompt send, adds a near-context response contract,
  emits compact context digests, and adds final output gates for strict section
  starts. Tests lock the prompt rails and date formatting.
- **Malformed Gemma output guard** — if project-health or audit-timeline output
  does not start with the required first section, the service returns a
  deterministic draft built only from supplied context. This keeps the UI
  useful when Gemma returns `N/A`, special tokens, or a generic report wrapper.
  The guard remains draft-only and does not write project records.
- **Project Knowledge Chat** — `src/services/project_knowledge_service.py`
  adds retrieval-first freeform Q&A. It searches project records, register
  metadata and extractable uploaded file text, compare summaries, tag runs,
  commissioning packs, equipment rows, RFIs, defects, recent audit events, and
  an optional capped scan of supported files under the project base folder.
  `src/ui/project_knowledge.py` provides the page, search-only mode, evidence
  snippets, and local AI answers with `[K#]` citations.
- **Revision Compare AI review enriched** — compare `summary.json` now stores
  capped left/right extracted text excerpts plus an
  `equipment_airflow_comparison` table when text extraction succeeds. The
  `AI: change summary` output contract now starts with an equipment airflow
  comparison, keeps unchanged matching equipment visible, then covers what
  changed, downstream impacts, site checks such as balancing/retest, and
  documents to cross-check. This is still draft-only and limited to text
  extraction; scanned/image-only PDFs need manual review unless OCR is added.
- **Revision Compare AI output rendered as structured UI** — the Compare page
  now renders extracted equipment/airflow evidence as a coloured table with
  Match/Changed/Needs review/Missing counts. Gemma's narrative impact notes are
  rendered as compact cards; the raw draft is collapsed into an expander for
  editing. This avoids exposing messy model-generated pipe tables as the
  primary reviewer view.
- **Gemma 4 path** — config/docs/UI now default to `gemma4:e4b` for Project
  Knowledge Chat while keeping `gemma3:4b` as a lower-spec fallback via env
  override. The service still uses the configured `LOCAL_AI_MODEL`, so no code
  change is needed to swap models.

## Gemma Workflow Concept

Gemma is no longer just a standalone chat page. It is now a local,
workflow-embedded assistant.

Principles:

- Local only through Ollama. `gemma4:e4b` is recommended for Project Knowledge
  Chat; `gemma3:4b` remains the lower-spec fallback.
- Text-first only; no multimodal/PDF/image AI analysis yet.
- Draft-only. AI never creates/saves RFIs, defects, files, procurement rows, or
  approvals.
- Existing app service buttons remain the only save path.
- Successful AI generations emit an `ai_assist` audit event.
- Audit payloads store lightweight metadata only: task, model, context keys,
  context counts, timestamp/correlation id. Full prompts/responses are not
  stored by default.

Main files:

- `src/services/local_ai_service.py`
  - Ollama status and chat wrapper using stdlib HTTP.
- `src/services/ai_workflow_service.py`
  - Named workflow tasks, prompt construction, project snapshot, audit logging.
- `src/ui/_ai.py`
  - Shared Streamlit AI draft panel and setup guidance.
- `src/ui/ai_assistant.py`
  - Project health cockpit.
- `src/services/project_knowledge_service.py`
  - Retrieval-first project evidence search + cited local AI Q&A.
- `src/ui/project_knowledge.py`
  - Freeform Project Knowledge Chat page.
- `src/domain/enums.py`
  - Adds `EventType.AI_ASSIST`.
- `tests/services/test_ai_workflow_service.py`
  - Service-level coverage for prompts, local AI call, audit metadata,
    unavailable-AI behavior, AU date formatting, context digests, and
    malformed-output fallbacks.

Named AI tasks:

- `project_health_summary`
- `compare_change_summary`
- `tag_reconciliation_explainer`
- `rfi_draft`
- `defect_resolution_draft`
- `procurement_mitigation`
- `commissioning_missing_items_summary`
- `audit_timeline_explainer`

Pages with embedded AI draft panels:

- Home: project health draft
- Local AI Assistant: project health cockpit + structured context sections
- Revision Compare: AI summarize changes after compare result
- Tag Reconciliation: AI explain mismatches after dry-run suggestions
- Procurement Planner: AI mitigation plan after negative-window detection
- RFIs: AI draft RFI query in create panel
- Defects: AI draft resolution notes for selected open defect
- Commissioning Pack: AI missing-items summary after pack generation
- Audit Log: AI timeline explainer for filtered audit events
- Project Knowledge Chat: freeform evidence-grounded Q&A across indexed records
  and optional project-folder files

## Running The App

Normal app:

```powershell
cd "C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT"
python -m streamlit run app.py
```

With local AI enabled:

```powershell
cd "C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT"
$env:LOCAL_AI_ENABLED = "true"
$env:LOCAL_AI_MODEL = "gemma4:e4b"
python -m streamlit run app.py
```

If Gemma is not installed:

```powershell
winget install Ollama.Ollama
$ollama = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
& $ollama pull gemma4:e4b
# Lower-spec fallback:
# & $ollama pull gemma3:4b
& $ollama list
```

The app should still run normally if Ollama/model is unavailable; AI panels show
setup guidance instead.

## Current Handoff State

Stages 1-3 of the Gemma feature brief are shipped. Stage 1 added the
**Action Register** and `tasks_from_change` strict-JSON task. Stage 2
added the Register document-analysis backbone: strict-JSON
`document_gap_scan`, `document_priority`, and `hvac_scope_extract` tasks,
tolerant parsers, a per-document Analyse panel, RFI/Action form prefill
handoffs, and a user-applied AI priority column/filter on the register.
Stage 3 added strict-JSON `schedule_impact_predictor`,
`tender_quote_compliance`, and `equipment_schedule_normalisation` tasks,
Compare/Equipment UI panels, and a new Tender Quote Review page.
Latest Codex bugfix pass also closed four review concerns: Register detail
widget state is scoped by `document_id`; Register and Action patch services
can clear nullable fields via explicit `None`; and project-create exception
logging no longer uses the reserved `LogRecord.name` key. Suite is now
322 passed. Ruff clean. App imports OK.

Do not change the draft-only contract unless the user explicitly asks for
automatic writes and accepts the audit/governance implications.

## Stage 1 deliverables this session (Action Register)

Files added or changed:

- `src/persistence/schema.py` — new `action_items` table with
  `priority` and `status` CHECK constraints, indexed by
  `(project_id, status)` and `source_compare_id`. FKs to
  `compare_runs.compare_id` and `documents.document_id` so AI batches
  can be traced back to their source change.
- `src/domain/enums.py` — new `ActionPriority` (Low/Medium/High/Critical)
  and `ActionStatus` (Open/In Progress/Done/Cancelled) StrEnums; new
  `EventType.ACTION_CREATE` / `ACTION_PATCH` audit events.
- `src/domain/models.py` — `ActionCreate`, `ActionPatch`, `ActionRead`
  DTOs. `due_date` and `assignee` are first-class P0 fields.
- `src/persistence/repositories.py` — `action_insert`, `action_get`,
  `action_update`, `action_list` with optional status / trade /
  priority / assignee / source_compare_id filters.
- `src/services/action_service.py` — public surface
  `create / create_many / patch / list / get`. Batch path validates
  every source FK up front so a single bad row rolls back the whole
  batch (audit + DB stay consistent). All audit events share the
  caller's transaction.
- `src/services/ai_workflow_service.py` — added
  `AiWorkflowTask.TASKS_FROM_CHANGE` with a strict-JSON prompt rail
  (`reply with the JSON array only`, bounded trade vocabulary, bounded
  priority vocabulary, 3-6 items max). Public helpers
  `tasks_from_change()` and `parse_tasks_from_change()` (the parser
  is tolerant of code fences and chatty preambles, falls back to
  `Other` / `Medium` for unknown vocab, drops blank titles, caps at 6).
- `src/ui/actions.py` — Action Register page: filters toolbar
  (status / priority / trade / assignee), table view, inline detail
  edit form for status/priority/trade/assignee/due_date/notes,
  create-action expander.
- `src/ui/compare.py` — `_render_action_register_panel` after the
  `AI: change summary` panel. Generate button calls
  `ai_workflow_service.tasks_from_change`; results render as an
  editable `st.data_editor` with a `Save?` checkbox per row;
  **Save selected to Action Register** runs
  `action_service.create_many`. Bound to `source_compare_id`
  automatically.
- `app.py` — wired `Action Register` page into `PAGES`.
- `src/services/demo_service.py` — new `seed_actions()` step (idempotent
  by skip-if-any-action-exists) and `seed_demo()` summary now includes
  `action_count`.
- `src/ui/home.py` — demo summary chip mentions action count.
- Tests:
  - `tests/services/test_action_service.py` (20 new) — create + audit,
    create_many batch atomicity, patch lifecycle, list filters,
    cross-project source-id rejection, defence-in-depth priority/status
    rejection via `model_construct`.
  - `tests/services/test_ai_workflow_service.py` extended (8 new) —
    JSON-output prompt rails, parser normalisation, fence stripping,
    fallback for unknown trade/priority, garbage input handling,
    chatty-preamble recovery.
  - `tests/services/test_demo_service.py` extended — `action_count == 3`
    and `EventType.ACTION_CREATE` in the audit chain.

## Stage 2 deliverables this session (Document analysis)

Files added or changed:

- `src/services/ai_workflow_service.py` — added strict-JSON tasks
  `DOCUMENT_GAP_SCAN`, `DOCUMENT_PRIORITY`, `HVAC_SCOPE_EXTRACT` plus
  public helpers and tolerant parsers. Strict-JSON tasks now get a JSON
  return instruction instead of the default Markdown instruction. Manual
  Gemma 4 walkthrough refinements require exact `Gap`/`Risk` values,
  restrained Critical priority, complete visible drawing refs, and real
  source-text evidence.
- `src/services/project_knowledge_service.py` — exposed
  `extract_document_text()` so Register analysis reuses the existing
  `.pdf` / `.docx` / text extraction path.
- `src/domain/models.py`, `src/persistence/schema.py`,
  `src/persistence/repositories.py`, `src/persistence/migrations.py`,
  `src/services/register_service.py` — added nullable `documents.ai_priority`,
  list filtering, read/patch DTO support, and an idempotent SQLite backfill
  migration. Applying only AI priority does not flip `manual_override`.
- `src/ui/register.py` — added AI priority column/filter plus the selected
  document Analyse panel with Gaps + Risks / Priority / HVAC Scope tabs.
  Gap/risk rows pre-fill RFI or Action Register forms through namespaced
  `st.session_state` keys; Priority saves only when the user clicks
  **Apply priority to register**. Register analysis context now includes
  extracted `document_refs` from registered document text.
- `src/ui/rfis.py` and `src/ui/actions.py` — create forms can consume and
  clear document-analysis prefill state. The user still presses the normal
  create button before rows are saved.
- Tests:
  - `tests/services/test_ai_workflow_service.py` extended to 38 passed
    with Stage 2 strict-JSON prompt and parser coverage.
  - `tests/services/test_register_service.py` extended with AI-priority
    filter/patch coverage.
  - `tests/ui/test_register_ai_analysis.py` added for unavailable-Ollama
    Register analysis smoke coverage.

Out-of-scope items deferred to later user-directed work packages per the
staging plan in the feature brief.

## Stage 3 deliverables this session

Files added or changed:

- `src/services/ai_workflow_service.py` — added strict-JSON tasks
  `SCHEDULE_IMPACT_PREDICTOR`, `TENDER_QUOTE_COMPLIANCE`, and
  `EQUIPMENT_SCHEDULE_NORMALISATION` plus public helpers and tolerant parsers.
  The parsers normalise impact/risk levels, confidence, trade vocabulary,
  tender gaps, supplier column mappings, and equipment-match suggestions.
- `src/ui/compare.py` — added `AI: schedule impact predictor` below the Action
  Register draft panel. It classifies the current compare result as
  Low/Medium/High/Requires Review and renders drivers, affected trades,
  programme risks, and recommended actions. It writes only `ai_assist`.
- `src/ui/equipment.py` — added `AI: equipment schedule normalisation` inside
  the Equipment Schedule page. Users upload or paste a supplier CSV; Gemma
  suggests column mappings and tag matches. The user still edits/imports rows
  manually. Also fixed empty-grid dtypes so zero-row projects render cleanly.
- `src/ui/tender.py` — new Tender Quote Review page. Users paste expected scope
  and supplier quote text; Gemma drafts included items, exclusions, gaps, and
  clarification questions. It does not certify compliance or save records.
- `app.py` — wired Tender Quote Review into the sidebar.
- Tests:
  - `tests/services/test_ai_workflow_service.py` extended with Stage 3 prompt
    contract and parser coverage.
  - `tests/ui/test_compare_ai_panel.py` now asserts the schedule-impact panel.
  - `tests/ui/test_equipment_ai_normalisation.py` covers unavailable-Ollama
    rendering for Equipment normalisation.
  - `tests/ui/test_tender_ai_panel.py` covers unavailable-Ollama rendering for
    Tender Quote Review.

Manual Gemma walkthrough for Stage 3 has not yet been run on the user's machine.

## Files To Read Before Editing

Read these in order:

1. `CLAUDE_HANDOVER.md`
2. `CLAUDE.md`
3. `AGENTS.md`
4. `README.md`
5. Relevant source/test files for the page or service being changed

Then run:

```powershell
git status --short
python -m pytest -q
python -m ruff check src tests app.py
python -c "import app; print('app imports OK')"
```

If tests require filesystem/log/cache writes, run them from the root workspace
and do not redirect output into random folders.
