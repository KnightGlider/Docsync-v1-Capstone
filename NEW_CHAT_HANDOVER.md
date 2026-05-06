# DocSync Scheduler — New Chat Handover
## Read this first before touching anything

---

## 1 · CRITICAL: Working Directory

The **one and only** working directory is:

```
C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT
```

**DO NOT:**
- Create or continue work in `.claude\worktrees\...` (Claude Code sometimes
  auto-opens a worktree here; if that happens, stop immediately and switch back)
- Clone or copy the project into any sub-folder
- Create a new nested project folder inside the root

**If Claude Code opens you in a worktree**, you'll see a path like:
```
C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT\.claude\worktrees\some-name
```
Stop. Run `git status --short` from the root path above instead.
Use absolute paths in every Bash call (e.g. `cd "/c/Users/jhuyn/Documents/Claude/Capstone - ChatGPT" && ...`).

---

## 2 · Collaboration Model (Claude + Codex)

- **Claude Code** (this tool) and **Codex** both push work to the root workspace above.
- This is a **shared, single git repo**. Before editing, always run
  `git status --short` to see if Codex left uncommitted changes.
- Neither assistant should overwrite the other's edits. If a file has recent
  changes you didn't make, read it before touching it.
- Codex describes the workspace as "dirty" when there are uncommitted changes.
  That's a git term (not a code-quality judgement). After a session, commit
  consolidated work so the next session starts clean.

**Verification commands** (run before and after any change):

```powershell
cd "C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT"
git status --short
python -m pytest -q                         # must stay green (currently 325 passed)
python -m ruff check src tests app.py       # must stay clean
python -c "import app; print('app imports OK')"
```

---

## 3 · What This App Is

**DocSync Scheduler** — a local-first, offline Streamlit desktop tool for
NSW HVAC mechanical subcontractors. Single operator, no cloud, no auth.
All data in SQLite at `data/db/docsync.sqlite` (auto-created on first run).

**Original MVP scope** (specified in `_specs/` — gitignored, read-only):

| Feature | Spec ref |
|---|---|
| Projects + Home dashboard | PRD §2 |
| Document Register (upload, parse, supersede) | SRS FR-2 |
| Revision Compare (PDF text diff) | SRS FR-3 |
| Tag Reconciliation (draw/sched/schematic CSV) | SRS FR-5, FR-6 |
| Commissioning Packs (checklist + ARC refrigerant) | SRS FR-7 |
| Procurement Planner (cashflow + lead-time) | SRS FR-8 |
| Audit Log + Rollback | SRS FR-9 |
| Equipment Schedule (CSV import, tag upsert) | SRS FR-12 (P1) |
| RFIs | SRS FR-13 (P1) |
| Defects | SRS FR-14 (P1) |

Run the app: `python -m streamlit run app.py` → `http://localhost:8501`

---

## 4 · What We Added Beyond Original Scope

Everything in this section was built **after** the original spec was handed over.

### 4a · Demo Seed

`src/services/demo_service.py` + **Home → Load demo data** button.

- Seeds a complete project with documents, tags, commissioning packs, RFIs,
  defects, equipment rows, and 3 pre-built Action Register rows.
- Idempotent (skip-if-exists per slice); safe to re-run.
- Demo assets in `data/demo/` and `data/templates/`.

### 4b · Local AI Workflows (Ollama + Gemma)

Embedded draft-only AI in every major page. **No cloud. No auto-save.**
Gemma is called through Ollama at `http://localhost:11434` using stdlib HTTP
(no new dependency).

Optional setup:
```powershell
winget install Ollama.Ollama
$ollama = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
& $ollama pull gemma4:e4b      # recommended for Project Knowledge Chat
# & $ollama pull gemma3:4b    # lower-spec fallback
$env:LOCAL_AI_ENABLED = "true"
$env:LOCAL_AI_MODEL   = "gemma4:e4b"
python -m streamlit run app.py
```

The app still works fully without Ollama — AI panels show setup guidance.

**Key files:**
- `src/services/local_ai_service.py` — Ollama status + chat wrapper
- `src/services/ai_workflow_service.py` — named task dispatch, prompt rails,
  parsers, audit logging (1,739 lines; split is deferred)
- `src/ui/_ai.py` — shared `render_ai_draft()` panel component

**Named AI tasks shipped:**

| Task | Where it surfaces |
|---|---|
| `project_health_summary` | Home, Local AI Assistant cockpit |
| `compare_change_summary` | Revision Compare page |
| `tag_reconciliation_explainer` | Tag Reconciliation page |
| `rfi_draft` | RFIs create panel |
| `defect_resolution_draft` | Defects detail panel |
| `procurement_mitigation` | Procurement Planner |
| `commissioning_missing_items_summary` | Commissioning Pack page |
| `audit_timeline_explainer` | Audit Log |
| `tasks_from_change` (Stage 1) | Compare → Action Register draft panel |
| `document_gap_scan` (Stage 2) | Register → Analyse tab |
| `document_priority` (Stage 2) | Register → Analyse tab |
| `hvac_scope_extract` (Stage 2) | Register → Analyse tab |
| `schedule_impact_predictor` (Stage 3) | Compare page |
| `tender_quote_compliance` (Stage 3) | Tender Quote Review page |
| `equipment_schedule_normalisation` (Stage 3) | Equipment Schedule page |

**AI contract rules (do not violate):**
- AI never calls any service write method. Drafts only.
- Every successful generation writes one `ai_assist` audit row with
  task / model / context counts — no full prompt, no response text.
- The Home dashboard shows an **AI assists** KPI tile with lifetime count
  + last-30-days delta.
- `render_ai_draft()` accepts `context=` (static Mapping) **or**
  `context_builder=` (a `Callable[[], Mapping]` thunk called only on
  button click — use this for expensive snapshots like
  `build_project_snapshot()`).

### 4c · Project Knowledge Chat

`src/services/project_knowledge_service.py` + `src/ui/project_knowledge.py`

Retrieval-first freeform Q&A across indexed project evidence (register,
register file text, compare summaries, tag runs, packs, equipment, RFIs,
defects, recent audit events, optional capped scan of project base folder).
Answers include `[K#]` citations. Evidence shown before AI answer.

### 4d · Action Register (Gemma Feature Brief Stage 1)

New `action_items` table bridging document control → scheduling.

- AI generates a draft JSON task list from a compare diff (strict JSON,
  3-6 items, bounded trade/priority vocab).
- User batch-reviews in a `st.data_editor`, ticks rows, presses **Save
  selected to Action Register** → `action_service.create_many`.
- Dedicated **Action Register** page with filter toolbar + inline edit.
- Source FKs trace each action back to `compare_runs` or `documents`.

### 4e · Document Analysis Backbone (Stage 2)

Adds AI analysis of individual registered documents.

- Three sub-tabs per document in Register detail: **Gaps & Risks**,
  **Priority**, **HVAC Scope**.
- Gap/risk rows have **Draft RFI** and **Create action** pre-fill buttons
  (user still presses the normal create button to save).
- **AI priority** column added to Register table (`documents.ai_priority`
  nullable column, backfill migration). Applying AI priority does NOT flip
  `manual_override`.
- `project_knowledge_service.extract_document_text()` exposed and reused.

### 4f · Tender Quote, Equipment Normalisation, Schedule Impact (Stage 3)

- **Tender Quote Review page** (`src/ui/tender.py`) — paste expected scope
  + supplier quote; Gemma drafts included/excluded items, gaps, and
  clarification questions. Advisory only.
- **Equipment Schedule Normalisation** panel inside Equipment page — upload
  or paste a supplier CSV; Gemma suggests column mappings and tag matches.
  User still imports rows manually.
- **Schedule Impact Predictor** on Compare page — classifies impact
  (Low/Medium/High/Requires Review), lists programme risks and recommended
  actions.

---

## 5 · Current Build State

```
Suite   : 325 passed
Ruff    : clean
Import  : app imports OK
Commit  : b94bf34 (all work consolidated into clean working tree)
```

**Module table:**

| # | Module | Status | Tests |
|---|---|---|---|
| 1 | `project_service` + Home | ✅ | 10 |
| 2 | `register_service` + Register | ✅ | 35 |
| 3 | `compare_service` + Compare | ✅ | 17 |
| 4 | `tag_service` + Tag Reconciliation | ✅ | 41 |
| 5 | `commissioning_service` + Packs | ✅ | 22 |
| 6 | `procurement_service` + Procurement | ✅ | 39 |
| 7 | `audit_service` + Audit Log | ✅ | 13 |
| 8a | `equipment_service` + Equipment | ✅ | 17 |
| 8b | `rfi_service` + RFIs | ✅ | 9 |
| 8c | `defect_service` + Defects | ✅ | 11 |
| 9 | `demo_service` + Home seed | ✅ | 12 |
| 10 | Local AI workflows + Knowledge Chat | ✅ | 41 |
| 11 | Action Register (Stage 1) | ✅ | 29 |
| 12 | Document Analysis Backbone (Stage 2) | ✅ | 19 |
| 13 | Tender / Equipment / Impact (Stage 3) | ✅ | 11 |

---

## 6 · Things Still To Implement / Known Gaps

These are real items that remain open. Pick them up in priority order.

### 6a · Deferred Bugs (from audit pass — see AUDIT_AND_REMEDIATION.md)

| ID | Item | Priority |
|---|---|---|
| B3 | **Audit-first FS ordering** in `tag_service.approve`, `commissioning_service.build_pack`, `audit_service.rollback` — FS mutations happen before audit row is committed; if the audit insert fails, DB rolls back but FS is already mutated. Fix: stage writes to temp dir, record audit row, then move atomically. | 🔴 HIGH |
| B4 | `register_service.upload_documents` — `write_bytes` runs before `documents_insert`; partial-batch failure leaves orphan file bytes on disk. | 🔴 HIGH |
| B5 | `defect_service.create` — photo copy runs before defect row insert; insert failure leaves orphan photo. | MED |
| B8 | **UTC→Sydney display** — `fmt_datetime_au` shows UTC wall-clock as if Sydney local. Needs spec decision: SRS says "AU locale dd/mm/yyyy" (format, not TZ). Fix options: (a) add `tzdata` to allow-list and use `ZoneInfo("Australia/Sydney")`; (b) suffix `Z` on times to make UTC unambiguous. | MED |
| B9 | `local_ai_service.chat` raises `LocalAiUnavailableError` on blank Ollama response. Bubbles past the `_normalise_workflow_content` deterministic fallback. Fix: treat empty content as malformed and route through the fallback. | LOW |
| B10 | `project_knowledge_service._iter_supported_files` materialises the whole rglob tree before the `_MAX_PROJECT_FILES` cap fires — slow on large trees; POSIX symlink-loop risk. | LOW |
| B15 | `procurement_service.plan` keys per-item synthetic map by `item_name`; duplicate names overwrite silently. | LOW |

### 6b · Test Gaps

- No test for `register_service.upload_documents` partial-batch failure (B4).
- No test that `audit_service.record` failure during `tag_service.approve`
  or `commissioning_service.build_pack` rolls back FS state (B3 family).
- No test for `local_ai_service.chat` empty-content AI fallback path.
- `tests/e2e/` is empty — AT-1..AT-10 acceptance tests are claimed but no
  end-to-end test harness exists.
- `fmt_datetime_au` UTC handling not test-locked (would need a TZ decision first).

### 6c · Supervisor-Blocked Spec Questions

These need a decision before code can be written:

- **RFI response PDF** — should schema/API add `response_document_id` or
  `response_path`, or should users cross-reference via the Document Register
  manually? (`rfi_service.close` currently stores `closed_date`/`closed_by` only)
- **Procurement persistence** — `procurement_service.plan()` is pure compute
  for MVP (no rows in `procurement_items` / `cashflow_events`). Should `plan()`
  upsert, or should a separate CRUD endpoint manage those tables?
- **UTC display** — see B8 above.

### 6d · P2 / Future Enhancements (from spec §HVAC Domain Enhancements)

- NSW public holiday calendar for procurement business-calendar (currently
  Mon–Fri only; holiday table deferred per HVAC Domain Enhancements §11).
- Equipment tags as a tag-reconciliation source (FR-12.2, partially wired
  but no tag-page hook yet).
- Commissioning pack links to equipment tags (FR-12.3; packs keyed by
  area/system, not tag — needs design).
- RFI response attachment binding (see supervisor-blocked above).
- Procurement CRUD endpoints to populate `procurement_items` table.

### 6e · Code Housekeeping (deferred, low risk)

- **Split `ai_workflow_service.py`** — currently 1,739 lines mixing prompts,
  parsers, normalisers, and public surface for 15 tasks. Refactor into
  `ai_prompts.py`, `ai_parsers.py`, `ai_workflow_service.py`. Good
  engineering but no behaviour change.
- **Lift `_snapshot_label()` to `infrastructure/file_store.py`** — currently
  duplicated in `audit_service` and `tag_service`.
- **Manual Gemma 4 walkthrough for Stage 3** has not yet been run on the
  user's machine (Stage 3 was written and test-locked but not live-demoed
  with a real Gemma model).

---

## 7 · Repository Layout

```
C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT\
├── app.py                   Streamlit entrypoint (sidebar + page router)
├── src/
│   ├── config.py            Settings from env vars (no pydantic-settings)
│   ├── domain/              Pydantic models, enums, errors, ids, validators
│   ├── persistence/         SQLAlchemy engine, schema DDL, migrations, repos
│   ├── services/            Business logic (one file per domain area)
│   ├── infrastructure/      file_store, pdf_tools, fmt, logging, business_cal
│   └── ui/                  Streamlit pages + shared components
├── tests/                   Mirrors src/ layout; tmp_env fixture isolates each
├── data/
│   ├── demo/                Demo seed CSVs (committed)
│   ├── templates/           Default commissioning template CSV (committed)
│   ├── db/                  SQLite database (gitignored, auto-created)
│   ├── projects/            Per-project file stores (gitignored)
│   └── logs/                App logs (gitignored)
├── outputs/                 Generated reports, packs, manifests (gitignored)
├── _specs/                  Original spec docs (gitignored — read-only inputs)
├── CLAUDE.md                Live build log + decision log (update each session)
├── CLAUDE_HANDOVER.md       Latest session handover state
├── AGENTS.md                Collaboration norms for Codex
├── HANDOVER.md              Workspace consolidation notes
├── AUDIT_AND_REMEDIATION.md Full audit findings + deferred item rationale
└── NEW_CHAT_HANDOVER.md     This file
```

---

## 8 · Key Architectural Rules (never break these)

1. **Audit-first, shared transaction** — every state-changing service call
   must emit an audit row in the same `conn` as the primary DB write.
   Pattern: `audit_service.record(..., conn=conn)` inside `with get_conn() as conn`.

2. **Draft-only AI contract** — AI never calls service write methods.
   `run_task()` returns text; the user saves via the normal form buttons.
   Gemma generates → user reviews → user presses the existing Save button.

3. **`from src import config`, never `from src.config import settings`** —
   tests monkeypatch `config.settings` at runtime; direct attribute import
   captures a stale reference.

4. **No new dependencies beyond Architecture §2 allow-list** — if something
   is missing it's intentional. The allow-list includes: `streamlit`,
   `sqlalchemy`, `pydantic`, `pypdf`, `python-docx`, `rapidfuzz`,
   `pytest`, `ruff`, `python-json-logger` (structured logging), `pandas`
   (data display), and `plotly` (cashflow charts). Ollama is called via
   stdlib HTTP.

5. **AU locale in UI, ISO-8601 UTC in storage** — `dd/mm/yyyy` and `$` on
   screen; UTC ISO strings in DB and all API boundaries.

6. **Only shipped pages wired in `app.py`** — keep commented-out PAGES
   entries for in-progress work to avoid broken sidebar links.

7. **`import pdf_tools as a module`** — `from src.infrastructure import pdf_tools`
   so tests can monkeypatch `svc.pdf_tools.extract_text` without a stale
   captured reference. Same for config.

---

## 9 · Common Pitfalls

| Pitfall | How to avoid |
|---|---|
| Claude opens in a worktree, starts editing there | Check `pwd` at start; if it's under `.claude/worktrees/`, stop and use the root path |
| Codex committed changes you don't know about | `git status --short` and `git log --oneline -5` before editing |
| Test failure due to shared Streamlit session state | Re-run the suite a second time; if it passes then it's a test-ordering flake |
| Pydantic Literal rejects value before service layer | Use `Model.model_construct(...)` in tests to bypass Pydantic and test the service guard |
| `context` vs `context_builder` in `render_ai_draft` | Use `context=` for cheap static dicts; `context_builder=lambda: ...` for anything that calls `build_project_snapshot()` |
| `audit_service.record` returns the new `audit_id` | Capture it — don't re-query the audit table to find it |

---

## 10 · How to Start a Session

```powershell
cd "C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT"
git status --short                          # check for Codex changes
python -m pytest -q                         # must be 325+ passed
python -m ruff check src tests app.py       # must be clean
python -c "import app; print('OK')"         # must print OK
```

Then read (in order):
1. This file (`NEW_CHAT_HANDOVER.md`)
2. `CLAUDE.md` (build log + decision log)
3. `AGENTS.md` (Codex collaboration norms)
4. The specific source files you need to change

Make changes → run tests → ruff → commit if instructed.
