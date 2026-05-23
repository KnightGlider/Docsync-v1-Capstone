# CLAUDE.md — DocSync Scheduler build log

Living state for anyone (Claude or human) picking up this project. Keep short.
Authoritative specs live in `_specs/` (gitignored — read-only inputs).

## Collaboration workspace rule

Codex and Claude are collaborating in **one shared workspace**:

`C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT`

Do all future work in that root folder. Do not create or continue work inside
`.claude/worktrees/...` or any other nested checkout unless the user explicitly
asks for a separate experimental branch/worktree. If a tool starts Claude in a
temporary worktree, stop and switch back to the root path above before editing.

Before making changes, read `CLAUDE_HANDOVER.md`, this file, and `AGENTS.md`,
then run
`git status --short` from the root path so you can see both Codex and Claude
changes already in progress. Never overwrite another assistant's edits; work
with the current root files and update this build log when the project state
changes.

## Playbook rules (condensed)

1. One module per session per Playbook §4 build order.
2. Mirror signatures from API Contract §7 exactly — no drift.
3. No new dependencies beyond Architecture §2 allow-list: `streamlit`,
   `sqlalchemy`, `pydantic`, `pypdf`, `python-docx`, `rapidfuzz`, `pytest`,
   `ruff`, `python-json-logger` (structured logging), `pandas` (data display),
   and `plotly` (cashflow charts).
4. Every state-changing branch emits an audit event; audit row shares the
   primary transaction so it rolls back together (Playbook rule 7).
5. Tests first, target ≥80 % per-module line coverage; acceptance tests from
   `08_Acceptance-Tests.docx` mapped by ID (AT-1, AT-9, …).
6. AU locale in UI (`dd/mm/yyyy`, `$`), ISO-8601 UTC at every boundary.
7. No invented `.docx` content — if a spec is silent, flag it in *Open
   questions* below rather than guessing.

## Module status

| # | Module                   | Status  | Tests    | Coverage         |
|---|--------------------------|---------|----------|------------------|
| 1 | `project_service` + Home | ✅ done | 10 green | 94 % service     |
| 2 | `register_service` + Register page | ✅ done | 35 green | 96 % service, 91 % parsing |
| 3 | `compare_service` + Compare page | ✅ done | 17 green | 94 % service     |
| 4 | `tag_service` + Tag Reconciliation page | ✅ done | 41 green (22 svc + 19 matching) | 100 % service, 95 % matching, 93 % tag_io |
| 5 | `commissioning_service` + Commissioning page | ✅ done | 22 green | 94 % service, 93 % checklist |
| 6 | `procurement_service` + Procurement Planner page | ✅ done | 39 green (17 svc + 22 cal) | 96 % service, 95 % calendar |
| 7 | `audit_service` (list + rollback) + Audit Log page | ✅ done | 13 green | 97 % service |
| 8a | `equipment_service` + Equipment Schedule page | ✅ done | 17 green | 100 % service, 92 % csv |
| 8b | `rfi_service` + RFIs page (P1) | ✅ done | 9 green | 95 % service |
| 8c | `defect_service` + Defects page (P1) | ✅ done | 11 green | 99 % service |
| 9 | `demo_service` + Home seed button | ✅ done | 12 green | 99 % service |
| 10 | Local AI workflows + Project Knowledge Chat | ✅ done | 41 green (28 svc + 13 UI) | service + smoke tested |
| 11 | `action_service` + Action Register page (Stage 1 of Gemma feature brief) | ✅ done | 29 green (21 svc + 8 ai_workflow JSON-task) | 100 % service |
| 12 | Document AI extraction backbone (Stage 2) | ✅ done | 19 green (16 ai_workflow + 2 register svc + 1 UI) | parser + smoke tested |
| 13 | Stage 3 Gemma workflows | ✅ done | 11 green (9 ai_workflow + 2 UI; Compare smoke extended) | parser + smoke tested |
| 14 | `canonical_equipment_service` + Equipment Truth Hub | ✅ done | 18 green | 100 % service |
| 15 | `citc_service` + CITC/ITP sheet generation + `comm_session_service` + ITP template library | ✅ done | 9 green | service + smoke tested |
| 16 | Alternative AI backends — `gemini_ai_service` (Google Gemini API) + `anthropic_ai_service` (Anthropic API) | ✅ done | covered in AI svc tests | backends + config |
| 17 | `timeline_service` + Project Timeline page (multi-team Gantt, checklists, bottleneck tracking) | ✅ done | UI smoke | service + smoke tested |

Overall suite: **582 passed** (552 pre-wave + 30 new tests from Antigravity Wave 3 UI pass).
UX Phases 1-5 fully implemented (service layer by Claude parallel Haiku agents
+ UI wiring by Codex). Performance fixes P1-A through P2-E and P3-A through
P4-C are all applied (see below). 7 UI tests are pre-existing flaky due to
SQLite cross-test contamination in long runs; all pass individually.

## Decision log

- **Python 3.13 used locally; spec pins 3.11.** All deps support 3.13, so no
  behavioural deviation. `.python-version` stays `3.11` to match the spec.
  Flag for reviewer. Enums converted to `StrEnum` (3.11+) per ruff UP042.
- **Dropped `pydantic-settings` and `python-dotenv`** — neither is on the
  Architecture §2 allow-list. `src/config.py` reads env with plain `os.getenv`
  and has a frozen `@dataclass` Settings; `load_settings()` is re-callable for
  tests.
- **`from src import config`, never `from src.config import settings`.**
  Tests monkeypatch `config.settings` at runtime; importing the attribute
  directly captures a stale reference. Applied in `db.py`, `file_store.py`,
  `logging_utils.py`.
- **Audit-first via shared `conn`.** `audit_service.record(..., conn=conn)`
  joins the caller's transaction so a failed write rolls the audit row back.
  Used in `create_project`; pattern for every future write.
- **Only shipped pages wired in `app.py`.** Other pages in `PAGES` dict stay
  commented out until their service ships — avoids broken UI links during demos.
- **Filename parser pre-extracts hyphen-joined tokens.** ISO dates
  (`2026-03-15`) and equipment tags (`AHU-L03-01`) are detected by regex
  against the whole stem before the `-/_/.` split, otherwise they'd be shredded
  and misclassified. See `src/domain/parsing.py`.
- **`DocumentPatch` reused for upload overrides.** Avoids a second near-identical
  DTO; `manual_override=1` only flips when any override field is non-None.
- **Stored path is `{uploads}/{document_id}_{filename}`.** Prevents collision
  across users who re-upload the same filename; `document_id` is the stable key.
- **`pdf_tools` imported as a module, not by name.** `compare_service` does
  `from src.infrastructure import pdf_tools` so tests can monkeypatch
  `svc.pdf_tools.extract_text` without swapping a captured reference. Same
  reason we avoid `from src.config import settings`.
- **`compare_run` audit event emitted even without export.** FR-9.1 only lists
  `compare_export`, but Playbook rule 7 requires every state-changing write to
  emit an audit row. Added `EventType.COMPARE_RUN`; flag for reviewer.
- **Compare summary persisted as `outputs/compare/{compare_id}/summary.json`**
  so `export_compare` can regenerate HTML + CSV without re-extracting PDFs and
  without round-tripping through the DB. Full text-diff preview lives there,
  not in `CompareResult` (keeps the Pydantic response lightweight).
- **Tag separator regex preserves trailing `.`/`,`.** Step 3 of the
  normalisation pipeline (SRS §5.3) only converts internal `.` (between
  non-whitespace tokens) to `-` so trailing punctuation reaches step 6 and
  gets recorded under the `strip_trailing_punct` rule rather than vanishing
  inside `normalize_separator`. See `src/domain/matching.py`.
- **`reconcile` writes DB rows but no files; `approve` is the only writer.**
  AT-4 enforces this contract explicitly. The `outputs/tags/{run_id}/` folder
  may not even exist after a dry-run.
- **Re-approval snapshots prior outputs into `snapshots/<UTC>/`** before
  overwriting (FR-6.7). Folder name uses `%Y%m%dT%H%M%SZ` (no colons) so it's
  Windows-safe.
- **`PackAttachment.checklist_item` added to bind attachments to checklist
  rows.** API §6 omits this field but FR-7.4 (missing-item detection) is
  unimplementable without it — the service has no other way to know which
  item an attachment satisfies. Flag for reviewer: confirm the field stays in
  the public DTO surface.
- **Pack file copies, not moves.** Attachments stay at their source path;
  the pack folder gets `shutil.copy2` copies into the FR-7.5 category
  subfolder. Filename collisions get an `_N` suffix.
- **`pdf_tools.merge_pdfs` is crash-proof like `extract_text`.** Non-PDFs
  (`.docx`, etc.), missing files, and unreadable PDFs go into
  `MergeResult.skipped` with a reason; the function never raises. If zero
  PDFs merge, `output_path=None` and the manifest records the skip list.
- **`lead_days` is calendar, `buffer_days` is business.** FR-8.2 wording is
  ambiguous ("business days; weekends excluded" can read multiple ways), but
  the acceptance example (`need_date=2026-05-12, lead=28, buffer=7 → 2026-04-03`)
  only resolves under this interpretation. Lead time is what suppliers quote
  (calendar); buffer is internal contingency in working days. See
  `src/infrastructure/business_calendar.py`.
- **MVP business calendar = M–F only, no NSW holidays.** The FR-8.2 example
  lands on Good Friday — including holidays would break that test. HVAC
  Domain Enhancements §11 explicitly defers the NSW holiday table to P2.
  The procurement page footer says so to set reviewer expectations.
- **`procurement_service.plan()` is pure compute + audit.** It does NOT
  insert into `procurement_items` or `cashflow_events` tables, despite the
  schema declaring them. The full input/output is preserved in the audit
  row's payload. Re-running `plan()` would otherwise create duplicate rows
  with no upsert key the spec defines. P2 CRUD endpoints can populate those
  tables via dedicated add/edit/remove paths. Flag for reviewer.
- **Snapshot labels are uniqueness-enforced.** `_snapshot_label()` uses
  second-precision `%Y%m%dT%H%M%SZ`; back-to-back rollbacks (or rollback
  immediately after re-approve) can collide. `_unique_snapshot_dir` appends
  `_N` when the base label already exists, so we never write into / damage
  an existing snapshot. Lives in `src/services/audit_service.py`.
- **Pack rollback removes live files but keeps the pack folder.** The pack
  ID stays valid as a record of what was generated; the live files (manifest,
  category subfolders, merged.pdf) are copied into `snapshots/<iso>/` then
  deleted. Means a re-rollback can restore them. Differs from tag rollback
  which is a file-by-file overlay.
- **`equipment_import` event added to `EventType`.** FR-9.1's literal list
  predates the P1 HVAC track; Playbook rule 7 still requires a state-changing
  action to emit an audit row, so this extension is consistent with how
  `compare_run` was added in Module 3. Flag for reviewer.
- **`import_schedule` upserts on `(project_id, tag)`.** The schema has no
  unique constraint there (only an index), so the service enforces the
  identity. Re-importing the same CSV updates rows in place rather than
  duplicating; the return value is the count of rows touched (insert + update).
- **CSV header matching is case-insensitive + whitespace-tolerant** in
  `equipment_io.py` (also normalises spaces to underscores so `"Capacity KW"`
  matches `capacity_kw`). Unknown columns are surfaced via `info["unknown_columns"]`
  but ignored — keeps imports tolerant of supplier-shaped spreadsheets.
- **FR-12.2 still deferred; FR-12.3 partly wired.** Equipment tags as a
  tag-reconciliation source still needs a tag-page hook. Equipment page now
  shows linked RFIs and defects for the selected tag; commissioning-pack links
  remain deferred because packs are keyed by area/system, not tag.
- **`rfi_create`, `rfi_patch`, `defect_create`, `defect_patch` event types
  added.** FR-9.1 predates P1 HVAC records, but Playbook rule 7 applies to
  these state-changing branches too. Matches the earlier `equipment_import`
  extension.
- **RFI response attachment binding is deferred.** FR-13.3 mentions a response
  PDF, but API §6 (`RfiPatch`) and the `rfis` table do not expose a response
  attachment/path field. Service signatures stay exact; close captures
  `closed_date` + `closed_by` and writes audit. Needs supervisor decision
  before adding schema/API surface.
- **Defect photo paths point at managed copies.** `DefectCreate.photo_path` is
  treated as a source path; the service copies it to
  `data/projects/{project_id}/defect_photos/{defect_id}_{filename}` and stores
  that managed path on the defect row.
- **Demo seed idempotency is skip-if-exists per slice.** The seed does not wipe
  and reseed. Project/register/tag import/tag approve/commissioning/procurement
  and RFI/defect steps each check their durable marker first, then only write
  missing data. Equipment is refreshed through its existing tag upsert.
- **Local AI is an optional Ollama sidecar, not bundled weights.** Gemma 3 is
  called through `http://localhost:11434` with stdlib HTTP so no new Python
  dependency or cloud service is introduced. The app stays usable when Ollama is
  absent; the Local AI Assistant page shows setup commands instead.
- **Gemma workflow outputs are draft-only and auditable.** `ai_workflow_service`
  wraps `local_ai_service` with named tasks for project health, compare, tags,
  procurement, RFIs, defects, commissioning, and audit timeline explanation.
  Successful generations emit `ai_assist` with task/model/context counts only;
  full prompts/responses are intentionally not stored in audit payloads.
- **System prompt rails are test-locked.** The Gemma system prompt forbids
  fabricated equipment tags / RFI numbers / drawing IDs / dates / dollar
  values, requires AU locale (dd/mm/yyyy, $ AUD, AU spelling), and bans
  "I have saved" language. `tests/services/test_ai_workflow_service.py::
  test_system_prompt_locks_in_draft_only_contract` asserts those rails so a
  future refactor can't quietly drop them.
- **Embedded AI panel titles standardised on `AI: <noun>`.** Across Home,
  Compare, Tags, Procurement, RFIs, Defects, Commissioning, and Audit, every
  embedded panel now uses the same colon-prefixed pattern and a per-page
  `helper_text` line restating the draft-only contract before the user
  presses Generate. Mirrors `src/ui/_ai.py` defaults.
- **Audit Log adds preset filters.** Quick buttons set the multiselect to
  `[ai_assist]`, `[tag_approve, pack_generate, compare_export]`, or
  `[rollback]`, plus a Clear-filters reset. Lets reviewers find AI-assist
  rows or governance-sensitive events in one click.
- **Audit detail explains AI context.** Selecting an `ai_assist` row now shows
  a friendly `Context fed to AI` summary built from `context_keys` and
  `context_counts` before the raw JSON payload. The audit payload shape itself
  remains unchanged.
- **Streamlit UI smoke tests added for AI panels.** `tests/ui/test_home_ai_panel.py`
  renders Home with a temp project and `LOCAL_AI_ENABLED=false`, asserting the
  `AI: project health summary` panel and unavailable-Ollama warning render.
  `tests/ui/test_audit_ai_panel.py` seeds an `ai_assist` row, filters Audit Log
  to AI assists, and asserts the `AI: audit timeline explainer` panel plus
  `Context fed to AI` summary render. Both use `tmp_env` and avoid real
  `data/` or `outputs/`.
- **Compare AI panel smoke test added.** `tests/ui/test_compare_ai_panel.py`
  seeds `cmp_last_result` session state for a real temp project and asserts
  the `AI: change summary` panel plus unavailable-Ollama warning render without
  requiring PDF uploads or compare exports.
- **Tag AI panel smoke test added.** `tests/ui/test_tags_ai_panel.py` seeds the
  same `tag_last_result` dry-run shape the service stores after reconcile and
  asserts the `AI: mismatch explainer` panel plus unavailable-Ollama warning
  render without CSV uploads or approve/export writes.
- **Procurement AI panel smoke test added.** `tests/ui/test_procurement_ai_panel.py`
  seeds `proc_last_result` with a negative window and asserts the
  `AI: cashflow mitigation plan` panel plus unavailable-Ollama warning render
  without running the planner.
- **RFI AI panel smoke test added.** `tests/ui/test_rfis_ai_panel.py` renders
  the create-RFI expander for a temp project and asserts the `AI: RFI draft`
  panel plus unavailable-Ollama warning render without saving an RFI.
- **Defects AI panel smoke test added.** `tests/ui/test_defects_ai_panel.py`
  creates one open defect through `defect_service`, renders the Defects page,
  and asserts the `AI: resolution notes draft` panel plus unavailable-Ollama
  warning render without closing or patching the defect.
- **Commissioning AI panel smoke test added.** `tests/ui/test_commissioning_ai_panel.py`
  points the page at a temp checklist template, seeds `comm_last_result` with
  missing items, and asserts the `AI: missing-items chase note` panel plus
  unavailable-Ollama warning render without generating a pack.
- **AI Assistant cockpit smoke test added.** `tests/ui/test_ai_assistant_panel.py`
  renders the dedicated Local AI Assistant page with `LOCAL_AI_ENABLED=false`
  and asserts: page header, embedded `AI: project health summary` panel,
  cockpit-level Ollama warning, Context cockpit section + Register expander.
  A second test locks in `show_status=False` on the embedded panel so the
  "Local AI is disabled" warning + setup expander are never duplicated on
  this page.
- **`render_ai_draft(show_status=...)` opt-out added.** Pages that already
  render a full Ollama status block above the panel (currently only the
  Local AI Assistant cockpit) pass `show_status=False` so the panel skips
  its inline `render_ai_status(compact=True)` call. The panel still
  short-circuits if Local AI is unavailable; only the visible warning +
  setup expander is suppressed. Other panels keep the default
  `show_status=True` behaviour.
- **Home KPI row now has 5 tiles, including `AI assists`.** Lifetime count
  of `ai_assist` audit rows for the selected project, with a tooltip that
  reinforces the draft-only contract. Surfaces concrete usage evidence
  for the capstone evaluation without changing any service contract.
  Smoke-tested in `tests/ui/test_home_ai_panel.py`
  (`test_home_ai_assists_kpi_tile_counts_ai_assist_events`).
- **Home `AI assists` KPI now has a last-30-days delta.** The tile keeps the
  lifetime count as the main value and shows `+N in last 30 days` via
  `st.metric(delta=...)`. It reuses `audit_service.list_events(...)` and
  filters timestamps in the UI layer without changing the service contract.
  Smoke-tested with two current rows plus one 45-day-old row.
- **Home KPI layout browser-reviewed and wrapped.** Desktop headless capture
  showed the KPI group cleanly; tablet/narrow review exposed truncation from
  the forced-open sidebar and 5-column metric row. `app.py` now uses
  `initial_sidebar_state="auto"` and Home renders the five KPI tiles over two
  rows (`3 + 2`) so labels and the AI-assist delta remain readable.
- **Manual Gemma 3 walkthrough completed with Ollama.** Real `gemma3:4b`
  runs covered the eight named workflow tasks. Findings: the model could add
  report wrappers, placeholder dates, raw ISO dates, non-English/chatty
  preambles, and over-broad rollback-sensitive classifications. Prompt rails
  now include response contracts, AU date formatting before prompt send,
  context digests, final output gates, and stricter audit rollback scoping.
- **Malformed Gemma output guard added.** If project-health or audit-timeline
  output does not start with the required first section, `ai_workflow_service`
  returns a deterministic draft built only from supplied context instead of
  showing malformed model text. The guard is test-locked and remains
  draft-only; it does not write records or store prompts/responses.
- **Project Knowledge Chat added.** `src/services/project_knowledge_service.py`
  collects searchable evidence from project records, register metadata and
  extractable uploaded file text, compare summaries, tag runs, packs, equipment,
  RFIs, defects, recent audit events, and an optional capped scan of supported
  files under the project base folder. `src/ui/project_knowledge.py` exposes a
  freeform page with search-only mode plus evidence-grounded local AI answers
  using `[K#]` citations. Successful answers emit lightweight `ai_assist`
  metadata with `task=project_knowledge_chat`; prompts/responses are not stored.
- **Project Knowledge weekly check-ins added.** `weekly_checkin_service` saves
  reviewed weekly Markdown notes under
  `data/projects/{project_id}/weekly_checkins/YYYY-MM-DD.md`, emits
  `weekly_checkin_save`, and feeds those notes back into Project Knowledge
  evidence automatically. The Project Knowledge page now has a Weekly Check-In
  tab where Gemma can draft questions, summaries, risks, carry-overs, and
  proposed Action Register rows; only user-approved actions are created.
- **Gemma 4 default for knowledge chat.** `LOCAL_AI_MODEL` now defaults to
  `gemma4:e4b` in config/docs/UI for freeform project Q&A; `gemma3:4b` remains
  the lower-spec fallback via env override.
- **Action Register added (Stage 1 of Gemma feature brief).** New
  `action_items` table joins document control to scheduling. Schema
  carries `source_compare_id` / `source_document_id` FKs so each row can
  be traced back to the change that prompted it. `action_service.create`,
  `create_many` (batch), `patch`, `list`, `get` mirror the rfi_service
  pattern and emit `action_create` / `action_patch` audit events. The
  Compare page hosts an `AI: action register draft` panel that runs the
  new `tasks_from_change` AI task (strict JSON output, parsed via
  `parse_tasks_from_change`) and renders an editable `st.data_editor`;
  the user ticks rows and presses **Save selected to Action Register**
  to call `create_many`. Draft-only contract preserved — AI never writes
  to the table directly. Demo seed includes three pre-built actions
  (Mechanical High, Commissioning Medium, Procurement Critical) so the
  page renders content on first launch.
- **Document AI extraction backbone added (Stage 2).** New strict-JSON
  tasks `document_gap_scan`, `document_priority`, and `hvac_scope_extract`
  sit in `ai_workflow_service` with tolerant parsers. The Register page can
  analyse a selected document using the same text extraction path as Project
  Knowledge Chat, show JSON outputs, pre-fill RFI/Action forms from gap rows,
  and apply a reviewed AI priority through `document_patch`. AI still only
  writes lightweight `ai_assist` rows; it never auto-saves RFIs or actions.
- **Manual Gemma 4 walkthrough completed for Stage 2.** Real `gemma4:e4b`
  runs on a temp HVAC scope document produced parseable JSON for gap/risk,
  priority, and HVAC scope. Findings were folded into prompt rails/parser
  normalisation: gap scan must choose exactly `Gap` or `Risk`, dimension/
  coordination gaps default below Critical unless blocking impact is explicit,
  Register context now includes extracted `document_refs`, and HVAC scope
  evidence must be source text rather than generic labels.
- **Bugfix pass from review screenshot.** Register detail widgets are now keyed
  by `document_id` so selected-document state cannot leak across rows. Register
  and Action patch paths use Pydantic `model_fields_set` so explicit `None`
  clears nullable fields, while omitted fields remain unchanged. Project-create
  unexpected-failure logging now uses `project_name` in `extra` to avoid masking
  the original exception with a reserved `LogRecord.name` collision.
- **Stage 3 Gemma workflows added.** `ai_workflow_service` now has strict-JSON
  tasks and tolerant parsers for `schedule_impact_predictor`,
  `tender_quote_compliance`, and `equipment_schedule_normalisation`. Compare
  renders `AI: schedule impact predictor`; Equipment Schedule renders
  `AI: equipment schedule normalisation`; new `src/ui/tender.py` adds the
  Tender Quote Review page with `AI: tender quote compliance`. All outputs are
  advisory and draft-only; no tender, programme, or equipment rows are saved by
  AI.
- **Equipment empty-grid dtype fix.** The Equipment Schedule page now gives the
  empty editable grid stable text/number dtypes so Streamlit does not infer
  `tag` as float when a project has zero equipment rows.
- **Revision Compare AI review enriched.** Compare summary JSON now stores
  capped left/right extracted text excerpts plus a deterministic
  `equipment_airflow_comparison` table when text extraction succeeds. The
  `AI: change summary` prompt now starts with an equipment airflow comparison,
  includes unchanged matching equipment, then covers what changed, downstream
  impacts, site checks such as balancing/retest, and documents to cross-check.
  This remains draft-only and text-extraction-based; scanned/image-only PDFs
  still require manual review unless OCR is added later.
- **Revision Compare AI output rendered as structured UI.** The `AI: change
  summary` page panel no longer shows Gemma's equipment comparison as a raw
  editable pipe-table. The app renders extracted equipment/airflow evidence in
  a coloured table with Match/Changed/Needs review/Missing counts, then shows
  Gemma's impact notes in compact cards with the raw draft collapsed for editing.
  Smoke-tested in `tests/ui/test_compare_ai_panel.py`.
- **Document Register library model added.** Register uploads now assign
  documents to preset/custom series and live placeholders. Uploading a newer
  document into the same placeholder automatically marks the previous current
  document as Superseded and mirrors generated library copies under
  `data/projects/{project_id}/library/in_use/...` and `superseded/...` without
  moving the authoritative managed upload. The Register UI can create series,
  sub-series, and placeholders, and selected-document detail shows indexed
  equipment facts.
- **Equipment Document Search added.** New sidebar page searches indexed
  equipment evidence across registered documents by tag/type and flags
  non-corroborating values such as conflicting airflow figures. The first pass
  uses deterministic text extraction on upload, not automatic Gemma writes, so
  it stays auditable and works when Ollama is unavailable. Full suite now
  passes at 378 tests.
- **Register revision/trash/equipment extraction tightened.** Filename parsing
  now recognises bracket revisions such as `11011[L]` as `RevL`. Register detail
  can soft-trash a document, and the library manager can soft-trash a series
  plus child series; documents become `Void`, live placeholders are cleared, and
  equipment search facts are removed while managed files stay on disk for audit.
  Upload-time equipment indexing is now stricter: only listed HVAC equipment
  tags are indexed, flow values must appear on the same extracted-text line as
  the tag, CHW/water schematics store `water_flow`, and broad random datapoints
  such as BMS notes or untagged numbers are ignored.
- **Register read-only file viewer added.** Selected documents now show a
  preview in the inspector before the edit/supersede/trash controls. PDFs are
  embedded, image files render inline, CSV/TSV and Excel sheets render as capped
  dataframes, and text/DOCX-compatible files render as read-only extracted text.
- **Excel preview/index fallback added.** `src/infrastructure/excel_tools.py`
  reads `.xlsx` files through pandas when an engine is available and otherwise
  falls back to direct worksheet XML parsing. Register equipment indexing now
  flattens Excel rows before applying the same HVAC equipment fact extractor, so
  equipment schedules can populate `Equipment in file` from spreadsheet uploads.
- **Revision family matching and flow extraction refined.** Filename parsing now
  treats spaced revision forms such as `Rev B` / `Revision B` as `RevB` and
  removes them from the family key, so later uploads land in the existing
  placeholder and supersede the old current document. Placeholder matching also
  compares revision-stripped canonical keys to recover from older placeholder
  names. HVAC flow extraction now assigns the nearest same-line flow to each
  equipment tag and can attach a single adjacent-line flow when PDF extraction
  splits a tag/value pair across lines.
- **Register equipment facts are now reviewable.** The Register page displays
  revision values without the `Rev` prefix, aggregates `Equipment in file` to
  one editable row per equipment tag, allows rows to be kept/removed/edited, and
  saves reviewed facts back to the same table used by Equipment Document Search.
  Excel fallback parsing also handles sparse first rows so BMS/equipment
  schedules with blank title rows still preview and index.

## Known Unresolved Spec Questions

- PDF text extraction for compare (FR-3): pypdf is in allow-list but OCR is
  not. `TextDiffStatus.SKIPPED` reason vocab needs confirmation.
- Equipment tag CSV schema (P1): spec shows columns but not header-casing
  rules — will default to snake_case + case-insensitive match on import.
- ~~Business calendar for NSW (FR-6 procurement)~~: resolved — MVP is M–F
  only, holiday table deferred to P2 per HVAC Domain Enhancements §11.
- Procurement persistence: `plan()` is pure-compute for MVP; should the
  schema's `procurement_items` / `cashflow_events` tables be populated via
  separate CRUD endpoints, or should `plan()` upsert? Spec is silent.
- RFI response PDFs: should the schema/API add `response_document_id` or
  `response_path`, or should users upload the response to the Document Register
  and cross-reference it manually?

## Current State Snapshot

Stages 1-3 of the Gemma feature brief are shipped: Action Register /
`tasks_from_change`, the Register document-analysis backbone (Gap & Risk
Scanner, Document Priority Ranking, HVAC Scope Extraction), plus Stage 3
Schedule Impact Predictor, Tender Quote Compliance Checker, and Equipment
Schedule Normalisation. The Register now has document series/placeholders,
automatic supersede mirrors, equipment fact indexing, Equipment Document Search,
soft-trash controls, bracket revision parsing, stricter HVAC-tagged flow
extraction, and a read-only file viewer for selected documents. Suite was last
fully green at 378 passed before the latest targeted Register refinements.

**Audit & remediation pass (2026-05-05).** A full-app audit was run; see
`AUDIT_AND_REMEDIATION.md` for the full finding list. 10 fixes landed in
this pass:

- **F1** `tag_service.import_tag_sources` now emits a `tag_import` audit
  event in the same transaction as the `tag_runs` insert. New
  `EventType.TAG_IMPORT` value. Closes a Playbook-rule-7 / FR-9.1 gap.
  Locked in by `test_import_writes_tag_import_audit_event`.
- **F2** `tag_service.approve` snapshot folder now goes through
  `audit_service._unique_snapshot_dir` so back-to-back approvals in the
  same UTC second produce two distinct folders instead of overwriting
  each other. Locked in by
  `test_approve_back_to_back_in_same_second_keeps_both_snapshots`.
- **F3** `commissioning_service.build_pack` now captures the new
  `audit_id` directly from `audit_service.record(...)` instead of
  re-querying the audit table after commit; the `_latest_audit_id`
  helper and its extra DB round-trip are removed.
- **F4** `commissioning_service.record_refrigerant` now emits the new
  `EventType.PACK_REFRIGERANT_RECORD` event so the Audit Log
  `pack_generate` filter no longer surfaces refrigerant-only writes.
  Locked in by `test_record_refrigerant_emits_dedicated_audit_event`.
- **F5** `src/ui/_ai.py::setup_commands` no longer hard-codes the
  developer-specific path; the snippet now instructs users to `cd` to
  their own project root.
- **F6** `repositories.action_list` docstring now matches the SQL
  ordering it actually emits (`created_at DESC, title ASC`).
- **F7** `_days(n)` shim removed from `ai_workflow_service`; we call
  `timedelta(days=n)` directly with a top-of-module import.
- **F8** `_ai.render_ai_draft` accepts an optional
  `context_builder: Callable[[], Mapping]` thunk so expensive context
  (the Home / RFIs / Defects `build_project_snapshot` call) is only
  computed when the user presses Generate, not on every Streamlit
  rerun. Existing callers with cheap static `context` keep working.
- Register Excel schedule indexing is now table-aware. Uploaded `.xlsx`
  files preview as raw visible sheet rows, and AHU-style transposed
  schedules are indexed by reading equipment tags from column headings
  and the `Supply Air Flow (l/s)` row as the total airflow fact. The
  Register equipment panel also has a manual re-index action for
  already-uploaded files.
- Tag Reconciliation can now use Register evidence. The tag page defaults
  to selecting already-registered documents as Source A/B/C and builds
  dry-run tag sources from saved `Equipment in file` facts, with the
  older upload-new-files workflow still available as an alternate mode.
  The review area also surfaces the selected equipment value facts and
  conflict count.
- Codex's "dirty workspace" complaint was about the uncommitted state
  of `git status`, not about code quality. The capstone work is now
  committed in one consolidated commit so future sessions start clean.

- **Equipment Canonical Truth Hub added.** New `equipment_conflict_records` and
  `equipment_canonical_values` tables (both `create_all(checkfirst=True)`, no
  backfill needed). `canonical_equipment_service` provides `scan_conflicts`
  (idempotent, persists new conflicts), `set_canonical_value` (upsert + resolves
  open conflict in same transaction, emits `EQUIPMENT_CANONICAL_SET`), and
  `dismiss_conflict` (emits `EQUIPMENT_CONFLICT_SCAN` with `action=dismiss`).
  `register_service.save_equipment_facts_for_document` now calls `scan_conflicts`
  after every manual review save (wrapped in try/except so a conflict scan failure
  never blocks a fact save). Equipment Document Search gains a canonical column,
  open-conflicts panel with Resolve/Dismiss forms, and a stand-alone set-canonical
  form. Tag Reconciliation value comparison gains a Canonical column + resolved pill
  + set-canonical expander. Revision Compare equipment review gains a "Save as
  canonical" form for Changed/needs-review rows. 18 service tests; 407 total green.

- **CITC/ITP generation added (Module 15).** `citc_service.py` generates
  functional commissioning (CITC) and installation testing (ITP) sheets as
  structured DOCX. `comm_session_service.py` provides an ITP template library
  (built-in + user-created templates) with fill sessions, per-item results
  recording, and supporting document upload. New schema tables:
  `comm_templates`, `comm_template_items`, `comm_sessions`,
  `comm_session_results`, `comm_session_uploads`. New EventTypes:
  `COMM_TEMPLATE_CREATE`, `COMM_SESSION_CREATE`, `COMM_SESSION_COMPLETE`,
  `COMM_SESSION_UPLOAD`, `CITC_SHEETS_GENERATE`, `ITP_GENERATE`.
  9 service tests.

- **Alternative AI backends added (Module 16).** `gemini_ai_service.py` adds
  the Google Gemini API (free tier, `gemini-1.5-flash` default) and
  `anthropic_ai_service.py` adds the Anthropic Claude API as alternatives to
  local Ollama. All three backends are selectable via env vars. Config defaults
  to Ollama; if `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` is set the corresponding
  backend is available alongside or instead of Ollama.

- **Project Timeline page added (Module 17).** `timeline_service.py` provides
  multi-team Gantt scheduling with task/milestone/delivery/bottleneck types,
  checklists per task, and blocking note tracking. `ui/timeline.py` renders
  the interactive timeline. New schema tables: `timelines`, `timeline_tasks`,
  `task_checklist_items`. New EventTypes: `TIMELINE_CREATE`, `TIMELINE_DELETE`,
  `TIMELINE_TASK_CREATE`, `TIMELINE_TASK_PATCH`, `TIMELINE_TASK_DELETE`,
  `TIMELINE_CHECKLIST_UPDATE`. All pages now wired in `app.py`. Total: 421 tests.

- **UX Phases 1-5 recovered and reimplemented.** Claude restored the service
  and component layer for smart pickers, Review Queue, staged Register upload
  preview, status DOCX export, and the page-aware sidebar AI chat. Codex then
  completed the Wave 3/4 UI wiring from `CODEX_UX_WAVES_3_4_HANDOVER.md`:
  Review Queue app/sidebar/Home wiring, `navigate_with_prefill`, chat bubble
  sidebar wiring, Register upload preview UI, sticky filters, picker wiring,
  cross-page deep links, and Equipment 360 drawer triggers. Defect
  reported-by/closed-by and Action area widgets remain intentionally absent
  because the current restored domain/service models do not expose those fields.

- **Performance P1-A/B/C + P2-C applied.** `_ai.py` caches Ollama reachability
  in `st.session_state` for 30 s (P1-A). `review_queue_service.count_attention_items()`
  switched to direct SQL COUNT + 30 s in-process dict cache (P1-B). `home.py`
  `_get_projects_cached()` caches `list_projects()` for 60 s (P1-C). `schema.py`
  adds 4 compound indexes: `ix_documents_project_discipline`,
  `ix_documents_project_status`, `ix_equipment_document_facts_tag_document`,
  `ix_audit_events_project_type` (P2-C). Remaining: P2-A/B/D/E, P3-A/B, P4-A —
  see `PERFORMANCE_REVIEW.md` for full detail. Suite: 467 passed.

- **Codex UX Waves 1-5 per-page polish implemented.** UI-only handoff work from
  `CODEX_UX_WAVES_5_DELEGATION.md` added persisted filters, Home KPI shortcuts,
  continue strip and daily notes, RFI/Defect/Action triage shortcuts, Review
  Queue dismiss/snooze/bulk acknowledge, Register equipment badges and
  compare-to-previous handoff, Tag/Procurement resume shortcuts, Compare to
  Equipment Document Search jumps, Equipment conflict/search shortcuts,
  Equipment Document Search attribute/sort/canonical presets, and Project
  Knowledge weekly carry-over context. No schema/service contract changes.

- **Parallel performance + QoL wave shipped (2026-05-22).** 9 parallel agents
  (4 Claude service-layer + 5 Codex UI-layer) implemented all remaining items
  from `PARALLEL_IMPLEMENTATION_PLAN.md`. Commits: f352bcc (P3-F tags_mentioned),
  8311ec1 (Home/RFI/Defect QoL), 6693f29 (all remaining perf + QoL). Key
  changes by category:
  - **Performance:** P2-D LIKE prefix fix (index-safe actor search); P2-E
    lookups UNION ALL; P3-D/E StagedUpload.extracted_text to avoid double
    PDF read; P3-F tags_mentioned column + migration so tag_360_service
    filters compare_runs by SQL instead of reading summary JSON files; P4-C
    AI context capped at 40 KB before sending to model.
  - **Verified already done (not re-implemented):** P2-A dashboard UNION ALL,
    P2-B attention-items UNION ALL, P3-A PDF LRU cache, P3-B scan_conflicts tag
    scoping, P3-C bulk idempotency, P3-G Excel parse cache, P4-A 45 s timeout,
    QoL-AUDIT-1 audit CSV, M2 Timeline AI panel.
  - **Bug fixes:** M4 knowledge-chat RFI rail marks open RFIs as [OPEN QUESTION];
    M6 parse_itp_draft corrects unknown checkpoint_type to comment_only with flag;
    m1 page scroll-to-top on navigation; m7 Review Queue dismiss now DB-persisted
    before session state + unconditional DB hydration on render.
  - **Per-page QoL (UI):** Home today's-priorities + stale-data warnings;
    Register library/doc caching + age indicator chips + equipment-tag filter
    (P1-D); Compare doc status badges + one-click action shortcuts for changed
    rows; Actions urgency dots + CSV export; Equipment stats banner + CSV;
    Equipment Doc Search batch canonical setter; RFI age caption + overdue
    highlight; Defects raise-RFI quick-nav; Commissioning progress bar +
    duplicate session; Procurement copy-as-text; Tags approved map CSV;
    Project Knowledge pinned Q&A carry-over; Timeline team-colour Gantt toggle;
    AI Assistant context preview panel.

- **Repair & QoL Wave fully shipped (2026-05-23).** All 19 tasks from the
  valiant-sleeping-dragon plan were confirmed complete (Wave 1 critical fixes +
  Wave 2 workflow connectivity + Wave 3 polish). Implementations were already in
  the codebase; this pass added the 3 missing Wave 1/2 test files:
  `test_tag_360_drawer.py` (drawer key alignment), `test_review_queue_deep_links.py`
  (Conflict→eqdoc_prefill routing + inclusion_rule), and `test_action_timeline_nav.py`
  (list_tasks_for_action + actions page expander smoke). 13 new tests pass.
  Key features now verified: Equipment 360° modal renders all 7 sections, 4-digit
  airflow values (`2700 L/s`) are captured, tag wizard Back button clears all state,
  tag approval promotes canonical values, Review Queue dismissals survive refresh,
  Conflict deep links navigate to Equipment Document Search, Action ↔ Timeline
  navigation is bidirectional, commissioning clone auto-selects new template and
  Use→Fill jumps directly to Fill tab, export preflight warns on unanswered required
  items, inclusion_rule explains every Review Queue item, source freshness badges
  shown in Equipment Document Search, quick status chips on RFIs/Defects, "Show only
  mine" filter in Action Register.

- **QoL Wave 2 service layer shipped (2026-05-22/23).** 7 Track A tasks via
  subagent-driven development: `saved_views` + `project_last_seen` schema tables,
  `SavedView` + `GlobalSearchResult` domain models, `links_service` (G1 related
  items), `saved_views_service` (P1 filter views), `patch_many` on rfi/defect/action
  services (P2 bulk edits), `whatsnew_service` (T1 bell buckets), `global_search_service`
  (C1 cross-entity search). Track B UI wiring (Tasks 8–16) pending Codex.

- **Wave 3 QoL instructions written (2026-05-22/23).** ~100 per-page features
  documented in `docs/ANTIGRAVITY_WAVE3_INSTRUCTIONS.md` for Antigravity agent.
  Schema-gated items flagged 🔴 NEEDS SCHEMA require Claude involvement first.

- **Codex defect-audit fixes applied (2026-05-23).** Review findings from the
  final bug pass were fixed across persistence, audit, and UI state: managed
  upload filenames are path-sanitised, attachment/document/compare/weekly-note
  artifact failures roll back or clean up matching DB/audit state, compare facts
  preserve source/confidence provenance, commissioning checklist result saves now
  emit `comm_session_result`, Project Knowledge source caching invalidates on
  audit changes, lookup cache busting uses audit count + timestamp instead of
  random IDs, project-scoped widget keys prevent stale filters, and tag/legacy
  commissioning wizard state clears on project switch. Focused verification:
  150 service regressions + 10 UI regressions passed. Final full suite:
  639 passed / 2 skipped.

- **Bug audit & 13-fix pass (2026-05-23).** 4 parallel subagents audited the
  full codebase; 13 confirmed bugs fixed in one commit (8d30f84):
  - CRITICAL: commissioning CITC download guard (missing file → graceful error
    instead of crash); `rfi_service.patch_rfi` renamed to `.patch` in UI calls;
    project-knowledge action approval row iteration fixed (iterrows not iter);
    tender temp-file unlink guard (UnboundLocalError → safe cleanup).
  - HIGH: `batch_update` cross-project scope added `project_id` WHERE clause on
    rfi/defect/action services; equipment-documents RFI prefill keys corrected.
  - MEDIUM: `weekly_checkin_service` conflict row Pydantic model field access
    (`.attribute`, `.detected_at` not `.get()`); migrations added `_ensure_*`
    guards for `action_items`, `equipment_conflict_records`,
    `equipment_canonical_values`; `chat_bubble` and `compare_ignored_changes`
    session keys namespaced by `project_id`; register Save-All respects Keep
    filter; tags wizard `iterdir()` race condition guarded; config `float()`
    crash on empty env var fixed.

- **Windows installer built (2026-05-23).** `installer/` scaffold compiled to
  `DocSync_HVAC_Setup_v1.0.0.exe` (104 MB) via Inno Setup 7. Bundles Python
  3.13 embeddable + 56 pre-downloaded dependency wheels (no internet required
  at install time). Custom wizard page auto-detects GPU VRAM and recommends
  the matching Ollama/Gemma model. Installs to `%LOCALAPPDATA%\DocSync HVAC\`,
  user data in `%APPDATA%\DocSync HVAC\` (survives reinstalls/updates).
  Build artifact is gitignored (`installer/build/`); rebuild with
  `installer/prepare_build.bat` then compile `installer/DocSync_HVAC.iss`.

Items deliberately deferred (with rationale) are listed in
`AUDIT_AND_REMEDIATION.md §3` — most importantly the audit-first FS
ordering refactor for `tag_service.approve`,
`commissioning_service.build_pack`, and `audit_service.rollback`, plus
the UTC→Sydney display question, which needs a spec decision before we
add a `tzdata` dependency.
