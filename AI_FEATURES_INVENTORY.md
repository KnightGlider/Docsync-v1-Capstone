# DocSync Scheduler — Complete AI Features Inventory

**Date:** 2026-05-17  
**Scope:** All AI-powered features, backend selection, safety rails, and UI integration

---

## Overview

DocSync Scheduler embeds Gemma/Claude as a **draft-only** assistant across 8 named workflow tasks (11 total with document-analysis variants) plus freeform Project Knowledge Chat. Every AI output is advisory; only the human user saves records. AI never writes to the database, creates files, or approves workflows directly.

---

## 1. Backend Selection & Configuration

### Three Pluggable Backends

| Backend | Type | Config Env Var | Model Env Var | Default | Status |
|---------|------|----------------|---------------|---------|--------|
| **Ollama** | Local (offline) | `AI_BACKEND=ollama` | `LOCAL_AI_MODEL=gemma4:e4b` | Yes | Fully local, no API keys needed |
| **Gemini** | Google API (free tier) | `AI_BACKEND=gemini` | `GEMINI_MODEL=gemini-1.5-flash` | — | Uses free Google AI Studio; requires API key |
| **Anthropic** | Claude API | `AI_BACKEND=anthropic` | `ANTHROPIC_MODEL=claude-opus-4-7` | — | Paid cloud service; requires API key |

**Backend Selection Logic** (`ai_workflow_service.run_task`):
- Checks `config.settings.ai_backend` to route calls
- Ollama: calls `local_ai_service.generate()` → Ollama HTTP API at `http://localhost:11434`
- Gemini: calls `gemini_ai_service.chat()` → `generativelanguage.googleapis.com`
- Anthropic: calls `anthropic_ai_service.chat()` → Anthropic API endpoint

**Context Window Adjustments**:
- Standard tasks: 4,096 token limit (Ollama default 8k supports this)
- Document-analysis tasks (gap scan, priority, scope extract, tender review, equipment normalisation, scope checklist, supplier comparison, timeline import): 16,384 token limit (double default Ollama to prevent OOM)

---

## 2. System Prompt & Safety Rails

### System Prompt (Locked Test)

```
You are DocSync Scheduler's local AI assistant for an Australian HVAC 
mechanical subcontractor. Use only the supplied project/workflow context JSON. 
Your response is always a draft for a human reviewer to edit and save through 
the existing app forms.
```

**Enforced Rails** (test-locked in `test_ai_workflow_service.py::test_system_prompt_locks_in_draft_only_contract`):

1. **No "I have saved" claims** — AI must never claim to have created or saved RFIs, defects, packs, files, approvals, or rows. Only recommendations: "Suggested next step: …"
2. **No fabricated facts** — Never invent equipment tags, RFI numbers, drawing IDs, dates, dollar values, project names. If missing, write **TBD**.
3. **Australian locale only** — Dates as **dd/mm/yyyy**, currency as **$ AUD**, spelling (organise, prioritise, colour).
4. **English only, no preamble** — No "Okay", "Sure", "Here's…"; start directly with requested content.
5. **Concise & structured** — Prefer bullets over paragraphs. Follow exact section structure requested.
6. **No invented metadata** — No report IDs, placeholder project IDs, today's date unless in context.
7. **ISO → AU date conversion** — Transform `2026-05-15T14:30:00Z` to `15/05/2026` before sending to user.
8. **State uncertainty plainly** — "Context does not show…" instead of guessing.

**Rationale**: These rails prevent Gemma/Claude from generating hallucinated equipment lists, fake RFI approvals, or unfounded compliance claims that could mislead a reviewer into expensive decisions.

---

## 3. Freeform vs. Strict-JSON Tasks

### Freeform Tasks (Streamable)

These tasks return plain-text prose and can use Ollama's `stream: true` mode for real-time output rendering:

| Task | Page/Panel | Context Input | Output Format | Audit Event |
|------|-----------|----------------|---------------|------------|
| `project_health_summary` | **Home**, Local AI Assistant cockpit | Project snapshot (dashboard KPIs, register, tags, procurement, RFI/defect counts, audit timeline) | 8 sections: Register, Tags, Procurement, RFIs, Defects, Commissioning, Audit, Recommended actions | `ai_assist` |
| `compare_change_summary` | **Compare** (Revision Review) | Left/right PDF metadata, optional text excerpts, equipment airflow comparison table | 5 sections: Equipment airflow, What changed, Downstream impacts, Site checks, Documents to cross-check | `ai_assist` |
| `tag_reconciliation_explainer` | **Tags** (Tag Reconciliation) | Dry-run tag-source mismatches, confidence scores | 3 sections: Likely causes, Approval cautions, Reviewer QA notes | `ai_assist` |
| `rfi_draft` | **RFIs** (Create RFI expander) | Open defects + context, selected document text | RFI template: Title, Query, References, Answer required by | `ai_assist` |
| `defect_resolution_draft` | **Defects** (Close defect) | Open defect record, related documents | 3 sections: Resolution notes, Verification check, Follow-up | `ai_assist` |
| `procurement_mitigation` | **Procurement** (Negative windows) | Most recent cashflow plan with negative windows, item list | 4 sections: Negotiate strategy, Progress claim, Buffer strategy, Recommended sequence | `ai_assist` |
| `commissioning_missing_items_summary` | **Commissioning** (Missing items) | Pack template + missing-item list | 3 sections: Subject, Body (chased items + ownership), Priority | `ai_assist` |
| `audit_timeline_explainer` | **Audit Log** | Filtered audit event rows (created, approved, rolled back, AI assists) | 3 sections: Sequence of key events, Rollback-sensitive actions (only `tag_approve`, `pack_generate`, `rollback`), What to verify | `ai_assist` |
| `weekly_checkin_draft` | **Project Knowledge** (Weekly Check-In tab) | Project snapshot + prior weekly notes | Markdown: Overview, Risks, Carry-overs, Proposed action rows | `ai_assist` |
| `citc_gap_fill` | **Commissioning** (CITC sheet generation) | Template metadata + extracted commissioning checklist + hold-point definitions | Markdown gap-fill notes for CITC document generation | `ai_assist` |
| `itp_draft` | **Commissioning** (ITP template library) | Equipment facts + selected ITP template definition | Markdown ITP draft with pre-filled sections | `ai_assist` |

### Strict-JSON Tasks (Blocking)

These tasks return structured JSON that must be parsed for UI rendering or downstream saves. They use blocking `run_task()` calls with a spinner:

| Task | Page/Panel | Context Input | JSON Schema | Parsed Into | Audit Event |
|------|-----------|----------------|-------------|------------|------------|
| `tasks_from_change` | **Compare** (Action Register panel) | Compare metadata + text diff | `[{title, description, trade, priority, due_in_days}]` | Editable `st.data_editor` → Save to Action Register | `ai_assist` |
| `document_gap_scan` | **Register** (Document detail) | Document text + extracted facts | `[{type: Gap\|Risk, title, description, trade, priority, evidence, suggested_rfi_title, suggested_rfi_query}]` | Expandable rows + Create RFI buttons | `ai_assist` |
| `document_priority` | **Register** (Document detail) | Document metadata + text | `{priority, reason, signals, recommended_action}` | Priority badge + recommended-action callout | `ai_assist` |
| `hvac_scope_extract` | **Register** (Document detail) | Document text + equipment context | `{scope_items, exclusions, assumptions, clarifications_needed}` | Collapsible scope sections | `ai_assist` |
| `schedule_impact_predictor` | **Compare** (Schedule tab) | Compare summary + programme context | `{impact, reason, drivers, affected_trades, programme_risks, recommended_actions}` | Colour-coded impact card + trade bubbles | `ai_assist` |
| `tender_quote_compliance` | **Tender** (Quote Review page) | Quote document text + scope of works context | `{overall_risk, summary, included_items, excluded_items, gaps, clarification_questions}` | Tabbed UI: Included/Excluded/Gaps + clarifications list | `ai_assist` |
| `equipment_schedule_normalisation` | **Equipment** (Schedule import) | Supplier CSV columns + equipment rows + internal tags | `{column_mappings, equipment_matches, unmatched_supplier_rows, normalisation_notes}` | Mapping hints + confidence badges | `ai_assist` |
| `scope_checklist_extract` | **Tender** (Scope docs) | Scope of works document text | `{checklist: [{item, category, priority, notes}], summary}` | Checklist UI with category/priority filters | `ai_assist` |
| `supplier_quote_comparison` | **Tender** (Multiple quotes) | 2+ quote documents | `{recommendation, recommendation_reason, suppliers: [{label, trade, overall_score, allowances, exclusions, price_signal, risks, notes}], comparison_notes}` | Comparison table + recommendation banner | `ai_assist` |
| `timeline_risk_analysis` | **Timeline** (Schedule page) | Task list + equipment + procurement context | `{risk_level, drivers, mitigations, affected_milestones}` | Risk cards + mitigation action list | `ai_assist` |
| `timeline_smart_checklist` | **Timeline** (Task detail) | Task + related documents + team context | `{checklist: [{item, owner, prerequisite, acceptance_criteria}]}` | Editable checklist for task | `ai_assist` |

---

## 4. Task Invocation by Page

### Home Page (`src/ui/home.py`)
- **`project_health_summary`** (freeform, streamable)
  - Panel: **AI: project health summary**
  - Context: Built by expensive `build_project_snapshot(project_id)` call (register, tags, RFI/defect counts, recent audit events)
  - Uses `context_builder` thunk so cost is only paid when user clicks Generate
  - Output: Streamed prose into editable text area
  - Save path: User must manually action recommendations; no auto-save
  - Audit: Emits `ai_assist` with task + model + context counts

### AI Assistant Cockpit (`src/ui/ai_assistant.py`)
- **`project_health_summary`** (same as Home, cockpit variant)
  - Same context, same output
  - `render_ai_draft(..., show_status=False)` so Ollama warning doesn't duplicate on this page
  - Also renders embedded **Project Knowledge Chat** (freeform, via sidebar chat bubble)

### Revision Compare (`src/ui/compare.py`)
- **`compare_change_summary`** (freeform, streamable)
  - Panel: **AI: change summary**
  - Context: Compare metadata (doc names, dates, size delta), text extraction status, equipment airflow comparison table, left/right text excerpts
  - Output: Streamed prose with equipment analysis + impact notes
  - Save path: None; advisory only
  - Audit: Emits `ai_assist`

- **`tasks_from_change`** (strict JSON)
  - Panel: **AI: action register draft**
  - Context: Same compare metadata
  - Output: Parsed JSON → editable `st.data_editor` rows
  - Save path: User checks rows + clicks **Save selected to Action Register** → bulk `action_service.create_many()`
  - Audit: Emits `ai_assist` once; multiple Action rows emit `action_create`

- **`schedule_impact_predictor`** (strict JSON)
  - Panel: **Schedule Impact** (Compare Schedule tab)
  - Context: Compare + programme/milestone context
  - Output: Risk level + trade bubbles + mitigation bullets
  - Audit: Emits `ai_assist`

### Tag Reconciliation (`src/ui/tags.py`)
- **`tag_reconciliation_explainer`** (freeform, streamable)
  - Panel: **AI: mismatch explainer**
  - Context: Dry-run tag-source results, conflict counts, confidence scores
  - Output: Streamed bullets re: likely causes, approval cautions, QA notes
  - Save path: None; advisory for reviewer
  - Audit: Emits `ai_assist`

### Procurement Planner (`src/ui/procurement.py`)
- **`procurement_mitigation`** (freeform, streamable)
  - Panel: **AI: cashflow mitigation plan**
  - Context: Most recent plan with negative windows, item list, dates
  - Output: Streamed mitigation strategies (negotiate, progress claim, buffer), recommended sequence
  - Save path: None; advisory only
  - Audit: Emits `ai_assist`

### RFIs (`src/ui/rfis.py`)
- **`rfi_draft`** (freeform, streamable)
  - Panel: **AI: RFI draft** (Create RFI expander)
  - Context: Linked defects, selected document text or equipment context
  - Output: Streamed RFI template (Title, Query, References, Answer required by)
  - Save path: User edits → clicks **Save RFI** → `rfi_service.create()` emits `rfi_create`
  - Audit: `ai_assist` for draft; `rfi_create` for saved record

### Defects (`src/ui/defects.py`)
- **`defect_resolution_draft`** (freeform, streamable)
  - Panel: **AI: resolution notes draft** (Close defect form)
  - Context: Open defect record, related RFIs/equipment, linked documents
  - Output: Streamed resolution notes (action taken, verification check, follow-up)
  - Save path: User edits + clicks **Close defect** → `defect_service.patch()` emits `defect_patch`
  - Audit: `ai_assist` for draft; `defect_patch` for saved change

### Commissioning (`src/ui/commissioning.py`)
- **`commissioning_missing_items_summary`** (freeform, streamable)
  - Panel: **AI: missing-items chase note**
  - Context: Pack template + missing-item list (item type, owner, evidence needed)
  - Output: Streamed subject line + chase bullets + priority flags
  - Save path: User refines text → can email or export; no auto-save
  - Audit: `ai_assist` only

- **`citc_gap_fill`** (freeform, streamable)
  - Panel: **CITC gap-fill notes** (CITC sheet generation)
  - Context: Equipment facts + commissioning template + hold-point counts
  - Output: Markdown gap notes
  - Audit: `ai_assist`

- **`itp_draft`** (freeform, streamable)
  - Panel: **ITP draft** (ITP template session)
  - Context: Equipment facts + selected ITP template definition
  - Output: Markdown ITP pre-filled sections
  - Audit: `ai_assist`

### Audit Log (`src/ui/audit.py`)
- **`audit_timeline_explainer`** (freeform, streamable)
  - Panel: **AI: audit timeline explainer**
  - Context: Filtered audit event rows (created, approved, rolled back, AI assists)
  - Output: Streamed sequence of key events (dates in dd/mm/yyyy), rollback-sensitive actions (only `tag_approve`/`pack_generate`/`rollback`), verification follow-ups
  - Save path: None; advisory for auditor
  - Audit: `ai_assist`

### Equipment Schedule (`src/ui/equipment.py`)
- (No direct AI panel; equipment facts are indexed from documents)
- **`equipment_schedule_normalisation`** (strict JSON, if used in future supplier integration)
  - Context: Supplier CSV + internal equipment tags
  - Audit: `ai_assist`

### Tender Quote Review (`src/ui/tender.py`)
- **`tender_quote_compliance`** (strict JSON)
  - Panel: **AI: tender quote compliance**
  - Context: Quote document text + scope of works + supplier context
  - Output: Parsed JSON → tabbed UI (Included/Excluded/Gaps)
  - Save path: User reviews + manually updates Tender record; AI does not write
  - Audit: `ai_assist`

- **`supplier_quote_comparison`** (strict JSON)
  - Panel: **Supplier comparison** (multiple quotes)
  - Context: 2+ quote documents
  - Output: Recommendation + supplier scorecards + comparison notes
  - Audit: `ai_assist`

- **`scope_checklist_extract`** (strict JSON)
  - Panel: **Scope checklist** (from uploaded scope doc)
  - Context: Scope of works text
  - Output: Parsed checklist with category/priority
  - Audit: `ai_assist`

### Timeline (`src/ui/timeline.py`)
- **`timeline_risk_analysis`** (strict JSON)
  - Context: Task list + equipment + procurement dates
  - Output: Risk level + drivers + mitigations
  - Audit: `ai_assist`

- **`timeline_smart_checklist`** (strict JSON)
  - Context: Task + related documents + team
  - Output: Editable checklist per task
  - Audit: `ai_assist`

### Document Register (`src/ui/register.py`)
- **`document_gap_scan`** (strict JSON)
  - Panel: **Gaps & Risks** (Document detail inspector)
  - Context: Document text + extracted equipment facts
  - Output: Parsed gaps/risks → expandable rows + **Create RFI** buttons
  - Save path: User selects gap rows → clicks **Create RFI** → `rfi_service.create()` emits `rfi_create`
  - Audit: `ai_assist` for scan; `rfi_create` for saved RFI

- **`document_priority`** (strict JSON)
  - Panel: **Document Priority** (Document inspector)
  - Context: Document metadata + text
  - Output: Priority level + reason + signals + recommended action
  - Audit: `ai_assist`

- **`hvac_scope_extract`** (strict JSON)
  - Panel: **HVAC Scope** (Document inspector)
  - Context: Document text + equipment context
  - Output: Scope items + equipment tags + drawing refs + exclusions/assumptions
  - Audit: `ai_assist`

- Uses `project_knowledge_service.answer_question()` for freeform document Q&A in sidebar chat

### Project Knowledge Chat (`src/ui/project_knowledge.py`)
- **`project_knowledge_chat`** (freeform, streamable)
  - Page: **Project Knowledge Chat** (dedicated page)
  - Context: Evidence grounded in register documents, compare summaries, tag runs, equipment, RFIs, defects, audit timeline, optional project-folder scans (limited to 60 files, 750KB cap)
  - Output: Streamed prose answer with `[K#]` citations to evidence sources
  - Save path: None; chat history stored in session state only
  - Audit: Emits lightweight `ai_assist` with task + model + evidence counts; prompts/responses not stored
  - Evidence sources (from `project_knowledge_service.collect_evidence()`):
    - Register: document titles, superseded flags, extracted equipment facts
    - Compare summaries: equipment changes, metadata diffs
    - Tag runs: reconciliation results, confidence scores
    - Procurement: plan summaries, cashflow windows
    - RFIs: open/closed counts, titles
    - Defects: open/closed counts, priority
    - Equipment: schedule + canonical truth hub conflicts
    - Commissioning: pack summaries, missing-item flags
    - Audit: recent event summaries (last 30 days by default)
    - Project-folder scan: plain-text files (`.txt`, `.csv`, `.md`, `.json`, `.log`, etc.), capped at 60 files / 750KB total

### Sidebar Chat Bubble (`src/ui/_chat_bubble.py`)
- **Page-aware contextual panel** rendered on every page bottom
- Input: Free-form question
- Context detection: Current page name + selected entity hints (document, tag, RFI, defect, action)
- Output: Single answer via `project_knowledge_service.answer_question()`, streamed
- Chat history: Last 3 Q&A pairs (max 6 messages) cached in sidebar session state, clearable
- Audit: Emits `ai_assist` per answer; no prompt/response stored
- Availability: Disabled if Ollama is down; shows status message

---

## 5. UI Panel Rendering (`src/ui/_ai.py`)

### `render_ai_draft()` Function

**Signature**:
```python
def render_ai_draft(
    *,
    project_id: str,
    task: AiWorkflowTask,
    context: Mapping[str, Any] | None = None,
    context_builder: Callable[[], Mapping[str, Any]] | None = None,
    key: str,              # Session state key for draft storage
    title: str,            # Panel title (standardised on "AI: <noun>")
    button_label: str = "Generate draft",
    output_label: str = "AI draft",
    user_instruction: str | None = None,
    height: int = 220,
    helper_text: str | None = None,
    show_status: bool = True,  # Skip AI status block if page already shows it
) -> str | None:
```

**Rendering Flow**:

1. **Status check** (`render_ai_status()`):
   - Cached every 30 seconds per session (avoids hammering Ollama on every rerun)
   - Shows backend name (Local AI, Claude API, Gemini API) + model version
   - If unavailable: shows setup instructions for selected backend

2. **Generate button**:
   - Label toggles: "Generate draft" → "Regenerate draft" if draft exists
   - On click: Resolves `context_builder` thunk (only on user click, not every rerun)
   - Routes to streaming or blocking based on `_STREAMABLE_TASKS` set

3. **Streaming path** (freeform tasks):
   - Calls `ai_workflow_service.run_task_stream(...)` generator
   - Yields text chunks → `st.write_stream()` for real-time UI update
   - Emits `ai_assist` audit event once at end with full context

4. **Blocking path** (strict-JSON tasks):
   - Calls `ai_workflow_service.run_task(...)` with spinner
   - Parses JSON → returns `AiWorkflowResult(task, model, content, audit_id, correlation_id)`
   - Emits `ai_assist` audit event

5. **Draft storage & editing**:
   - Session state key holds draft text
   - User can edit text area
   - Session state captures model name + audit_id for audit trail display
   - "Clear draft" button removes state

6. **Draft contract banner**:
   - Always shown: "⚠ **Review required** — this is a draft… Nothing is saved until you submit."
   - Audit metadata line: `AI draft only — no records saved: model `gemma4:e4b` · audit `a1b2c3d4`

---

## 6. Draft-Only Contract

### What AI Cannot Do

- **Never writes records** — No RFI/defect/action rows created by AI directly
- **Never modifies files** — No document uploads, deletes, or version overwrites
- **Never approves workflows** — No tag approvals, pack generation, or rollbacks
- **Never saves to session state** — Only drafts are stored; user must click form buttons
- **Never sends emails or messages** — Output is always displayed for review first

### How Records Get Saved

1. **RFI**: User reviews AI draft → edits in form → clicks **Save RFI** → `rfi_service.create()` emits `rfi_create`
2. **Defect**: User edits resolution notes → clicks **Close defect** → `defect_service.patch()` emits `defect_patch`
3. **Action**: User selects rows in `st.data_editor` → clicks **Save selected to Action Register** → `action_service.create_many()` emits `action_create`
4. **Document priority**: User manually updates document status through form (AI is advisory only)
5. **Procurement mitigation**: User reads suggestions, manually executes procurement actions (no auto-import)
6. **Commissioning items**: User manually follows up or imports missing-item evidence (no auto-request)

### Audit Trail

Every AI-assisted task emits exactly one `ai_assist` audit row with:
- `task` — name of the workflow task (e.g., "project_health_summary")
- `model` — model used (e.g., "gemma4:e4b" or "claude-opus-4-7")
- `context_keys` — list of data sources fed to AI (e.g., `["register", "equipment", "audit"]`)
- `context_counts` — cardinality of each source (e.g., `{"register": 15, "equipment": 42}`)
- **Prompts and responses are deliberately NOT stored** — audit row is lightweight for privacy

---

## 7. AI Model Defaults & Overrides

### Ollama (Default)

**Setup** (Windows):
```powershell
winget install Ollama.Ollama
$ollama = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
& $ollama pull gemma4:e4b
# Fallback for lower-spec machines:
# & $ollama pull gemma3:4b
& $ollama list

# Run from project root:
$env:LOCAL_AI_ENABLED = "true"
$env:LOCAL_AI_MODEL = "gemma4:e4b"
python -m streamlit run app.py
```

**Model Progression**:
- **Gemma 4** (`gemma4:e4b`) — Recommended, 4B params, faster on weak hardware, better reasoning
- **Gemma 3** (`gemma3:4b`) — Fallback, 4B params, slightly lower quality but still solid for HVAC drafts

**Context limits**:
- Default Ollama `num_ctx=8192` — standard tasks fit comfortably
- Document tasks override to `num_ctx=16384` — double context for large scope/quote documents

### Gemini (Free tier option)

**Setup**:
```powershell
$env:AI_BACKEND = "gemini"
$env:GEMINI_API_KEY = "AIza..."           # from aistudio.google.com/app/apikey
# Optional:
# $env:GEMINI_MODEL = "gemini-2.0-flash"
python -m streamlit run app.py
```

**Default model**: `gemini-1.5-flash` (free tier, generous rate limits)

### Anthropic (Production-grade option)

**Setup**:
```powershell
$env:AI_BACKEND = "anthropic"
$env:ANTHROPIC_API_KEY = "sk-ant-..."    # from console.anthropic.com
# Optional:
# $env:ANTHROPIC_MODEL = "claude-haiku-4-5"  # faster, cheaper
python -m streamlit run app.py
```

**Default model**: `claude-opus-4-7` (best reasoning, highest token cost)

---

## 8. Streaming & Blocking Call Patterns

### Streaming Path (Freeform Tasks)

**File**: `ai_workflow_service.run_task_stream(project_id, task, context, actor) → Iterator[str]`

```python
for chunk in ai_workflow_service.run_task_stream(project_id, task_id, context, actor=...):
    # Chunk is yielded as it arrives from the model
    collected.append(chunk)  # accumulate full text
    yield chunk              # display in real-time via st.write_stream()

# After iteration completes, emit ai_assist audit row with joined text
```

**Applicable tasks**: `project_health_summary`, `compare_change_summary`, `tag_reconciliation_explainer`, `rfi_draft`, `defect_resolution_draft`, `procurement_mitigation`, `commissioning_missing_items_summary`, `audit_timeline_explainer`, `weekly_checkin_draft`, `citc_gap_fill`, `itp_draft`

**Backend support**:
- **Ollama**: Native `stream=True` mode in HTTP API
- **Gemini**: Uses `stream_generate_content()` API
- **Anthropic**: Uses `stream` parameter on client call

### Blocking Path (Strict-JSON Tasks)

**File**: `ai_workflow_service.run_task(project_id, task, context, actor, user_instruction) → AiWorkflowResult`

```python
# Spinner shown while waiting
result = ai_workflow_service.run_task(project_id, task, context, ...)

# Returns AiWorkflowResult(task, model, content, audit_id, correlation_id)
# content is complete parsed JSON or markdown

# Parse JSON using typed function: parse_tasks_from_change(content) → list[dict]
# Render parsed output in UI (editable rows, expandable sections, etc.)
```

**Applicable tasks**: All `*_scan`, `*_priority`, `*_extract`, `*_compliance`, `*_normalisation`, `*_comparison` tasks that return structured JSON

**Error handling**:
- If streaming fails, falls back to blocking call
- Malformed JSON is detected by `parse_*()` function and logged
- On parse error, UI shows toast: "Failed to parse AI response"

---

## 9. Project Knowledge Chat & Evidence

### Evidence Sources (`project_knowledge_service.collect_evidence()`)

```python
{
    "register_documents": [
        {"title": "...", "doc_id": "d123", "status": "current|superseded|void",
         "equipment_facts": ["tag: value", ...]}
    ],
    "compare_summaries": [
        {"summary_id": "c456", "left_doc": "...", "right_doc": "...",
         "change_count": 5, "equipment_airflow": {...}}
    ],
    "tag_runs": [
        {"run_id": "t789", "source_count": 3, "approval_date": "2026-05-15"}
    ],
    "procurement_plan": {
        "cashflow_summary": "...", "negative_windows": 2
    },
    "rfis": {"open": 3, "closed": 12, "titles": [...]},
    "defects": {"open": 1, "closed": 8, "titles": [...]},
    "equipment": {"count": 42, "conflicts": 2},
    "audit_events": [
        {"event_type": "tag_approve", "occurred_at": "2026-05-14", "actor": "..."}
    ],
    "project_folder_files": [
        {"path": "data/projects/p1/notes.txt", "excerpt": "..."}
    ]
}
```

**TTL**: 120 seconds in-process cache per project (avoids re-querying 7 tables + audit service on every chat turn)

**Citation Format**: `[K#]` markers in answer text
- `[K1]` points to first evidence element used
- Example: "The equipment schedule shows 42 units [K1]. Recent RFIs cover cooling capacity [K2]."

### Chat Bubble (`src/ui/_chat_bubble.py`)

- Renders in sidebar footer on every page
- Pre-populates page context: `"Page: Equipment | Tag: AHU-L03-01"`
- User types question → `project_knowledge_service.answer_question()` calls local AI with evidence
- Answer displayed in sidebar; chat history kept (max 6 messages)
- History clearable with "Clear chat" button
- No persistence to disk (session-only)

---

## 10. System Requirements & Known Limitations

### Ollama Setup

- **Installation**: Windows, Mac, Linux via executable
- **Memory**: 8GB minimum for Gemma 3; 16GB+ recommended for Gemma 4 + full cache
- **Disk**: ~5GB for Gemma 3, ~8GB for Gemma 4
- **Network**: Localhost only (no internet access needed once model is pulled)
- **Port**: `http://localhost:11434` (configurable via `LOCAL_AI_BASE_URL` env var)
- **Timeout**: Default 45 seconds per task; configurable via `LOCAL_AI_TIMEOUT_SECONDS`

### Model Compatibility Notes

| Task | Ollama | Gemini | Anthropic | Notes |
|------|--------|--------|-----------|-------|
| Freeform prose | ✅ Gemma 3/4 | ✅ | ✅ | Streaming supported; fast enough for sidebar chat |
| Strict JSON parsing | ⚠️ Gemma 3 (less reliable) | ✅ | ✅ | Gemma 3 sometimes hallucinates keys; parsing guards in place |
| Long documents (16k tokens) | ✅ | ✅ | ✅ | All backends support; Ollama benefits from explicit `num_ctx` override |
| Australian locale compliance | ⚠️ Need system prompt | ✅ Better | ✅ Better | Gemma sometimes forgets AU date format mid-response; Claude more consistent |
| No fabrication (equipment tags, RFI numbers) | ⚠️ Needs rails | ✅ | ✅ | Ollama can invent; system prompt + output guards mitigate |
| Streaming speed | ✅ Fast (local) | ✅ ~200ms latency | ✅ ~200ms latency | Local Ollama has lowest latency for real-time UI |

### Known Hallucination Risks

1. **Gemma 3** can invent equipment tags or RFI numbers not in context
   - **Mitigation**: System prompt forbids this; output is draft-only; user must verify

2. **All models** can add placeholder dates (e.g., "01/01/2026") if timeline is ambiguous
   - **Mitigation**: System prompt says write "TBD"; output guard detects raw ISO dates and halts malformed output

3. **Gemini/Anthropic** may include preamble ("Here's your answer…") despite system prompt
   - **Mitigation**: UI layer strips leading whitespace; parser expects JSON to start with `[` or `{`

4. **Gemma** occasionally forgets AU locale mid-response (e.g., writes "organize" instead of "organise")
   - **Mitigation**: Accepted for draft-only workflow; user edits before submission

### Fallback Behavior

- **Ollama unavailable** → UI shows setup instructions; "Local AI unavailable" message in sidebar
- **Streaming fails** → Falls back to blocking call automatically
- **JSON parse fails** → Toast error; draft not saved; user can retry or manually write
- **API key missing (Gemini/Anthropic)** → Status shows setup instructions; no fallback to Ollama

---

## 11. Audit & Compliance

### Audit Event: `ai_assist`

Every AI-assisted task emits exactly one `ai_assist` row:

```sql
INSERT INTO audit_events (event_type, project_id, payload, created_at, actor)
VALUES (
  'ai_assist',
  'p123',
  JSON_OBJECT(
    'task', 'project_health_summary',
    'model', 'gemma4:e4b',
    'context_keys', ['register', 'tags', 'audit'],
    'context_counts', {'register': 15, 'tags': 3, 'audit': 22},
    'correlation_id', 'corr_abc123'
  ),
  '2026-05-17 14:30:00Z',
  'local_user'
)
```

**Privacy guarantee**: Prompts and model responses are **never stored** in audit rows. Audit row is lightweight metadata only, designed for traceability without bloating the database.

### Non-Persistence of Drafts

- Draft text lives in `st.session_state[key]` only
- On page refresh or session timeout, draft is lost
- User must explicitly save through the form button to persist to database

---

## 12. Feature Parity Across Backends

| Feature | Ollama | Gemini | Anthropic |
|---------|--------|--------|-----------|
| Streaming prose | Yes | Yes | Yes |
| Blocking JSON | Yes | Yes | Yes |
| System prompt rails | Yes | Yes | Yes |
| Citation in Project Knowledge | Yes | Yes | Yes |
| AU locale enforcement | Partial (needs guard) | Good | Good |
| Cost | Free (local) | Free (tier) | Paid |
| Setup complexity | High (install Ollama) | Low (API key) | Low (API key) |
| Data privacy | Full (local) | Sent to Google | Sent to Anthropic |
| Latency | <100ms | ~200ms | ~200ms |
| Context window | Configurable (default 8k) | Up to 1M tokens | Up to 200k tokens |

---

## 13. Testing & Verification

### Test Files

- `tests/services/test_ai_workflow_service.py` — 41 tests covering all tasks, context builders, output parsing, system prompt rails
- `tests/ui/test_*_ai_panel.py` — Smoke tests for Home, Compare, Tags, Procurement, RFIs, Defects, Commissioning, Audit, AI Assistant panels
- `tests/ui/test_project_knowledge.py` — Project Knowledge Chat smoke tests

### System Prompt Lock

```python
# tests/services/test_ai_workflow_service.py::test_system_prompt_locks_in_draft_only_contract
# Asserts that _SYSTEM_PROMPT includes all 8 safety rails
```

This test ensures the system prompt cannot be accidentally modified to drop AI safety guardrails.

---

## 14. Summary Table: All 25 AI Features

| # | Task | Type | Page(s) | Output | Audit | Stream? |
|---|------|------|---------|--------|-------|---------|
| 1 | `project_health_summary` | Freeform | Home, AI Assistant | Prose (8 sections) | `ai_assist` | ✅ |
| 2 | `compare_change_summary` | Freeform | Compare | Prose (5 sections) | `ai_assist` | ✅ |
| 3 | `schedule_impact_predictor` | JSON | Compare (Schedule) | Risk + drivers | `ai_assist` | ❌ |
| 4 | `tag_reconciliation_explainer` | Freeform | Tags | Prose (3 sections) | `ai_assist` | ✅ |
| 5 | `rfi_draft` | Freeform | RFIs | Prose (RFI template) | `ai_assist` → `rfi_create` | ✅ |
| 6 | `defect_resolution_draft` | Freeform | Defects | Prose (3 sections) | `ai_assist` → `defect_patch` | ✅ |
| 7 | `procurement_mitigation` | Freeform | Procurement | Prose (4 sections) | `ai_assist` | ✅ |
| 8 | `commissioning_missing_items_summary` | Freeform | Commissioning | Prose (chase note) | `ai_assist` | ✅ |
| 9 | `audit_timeline_explainer` | Freeform | Audit Log | Prose (3 sections) | `ai_assist` | ✅ |
| 10 | `tasks_from_change` | JSON | Compare | Action rows (editable) | `ai_assist` → `action_create` | ❌ |
| 11 | `document_gap_scan` | JSON | Register | Gaps/risks (rows) | `ai_assist` → `rfi_create` | ❌ |
| 12 | `document_priority` | JSON | Register | Priority + reason | `ai_assist` | ❌ |
| 13 | `hvac_scope_extract` | JSON | Register | Scope structure | `ai_assist` | ❌ |
| 14 | `tender_quote_compliance` | JSON | Tender | Risk + gaps (tabs) | `ai_assist` | ❌ |
| 15 | `equipment_schedule_normalisation` | JSON | Equipment | Mappings (hints) | `ai_assist` | ❌ |
| 16 | `scope_checklist_extract` | JSON | Tender | Checklist (rows) | `ai_assist` | ❌ |
| 17 | `supplier_quote_comparison` | JSON | Tender | Comparison + recommendation | `ai_assist` | ❌ |
| 18 | `timeline_risk_analysis` | JSON | Timeline | Risk + mitigations | `ai_assist` | ❌ |
| 19 | `timeline_smart_checklist` | JSON | Timeline | Checklist per task | `ai_assist` | ❌ |
| 20 | `weekly_checkin_draft` | Freeform | Project Knowledge | Markdown notes | `ai_assist` | ✅ |
| 21 | `citc_gap_fill` | Freeform | Commissioning | Markdown (CITC gaps) | `ai_assist` | ✅ |
| 22 | `itp_draft` | Freeform | Commissioning | Markdown (ITP sections) | `ai_assist` | ✅ |
| 23 | `project_knowledge_chat` | Freeform | Project Knowledge (page) | Prose with citations | `ai_assist` | ✅ |
| 24 | Sidebar chat bubble | Freeform | All pages (sidebar) | Prose (single answer) | `ai_assist` | ✅ |
| 25 | `scope_checklist_extract` (future) | JSON | Tender scope | Checklist | `ai_assist` | ❌ |

**Total**: 23 active + 2 future = 25 AI features  
**Freeform (streamable)**: 13  
**Strict-JSON (blocking)**: 12  
**All features**: Draft-only, audit-logged, no direct database writes

---

## 15. Deployment Checklist

- [ ] Choose backend: Ollama (local) or Gemini (free tier) or Anthropic (paid)
- [ ] Set env vars (`AI_BACKEND`, `GEMINI_API_KEY` or `ANTHROPIC_API_KEY`, optional `LOCAL_AI_MODEL`)
- [ ] If Ollama: Pull model (`gemma4:e4b` or `gemma3:4b`)
- [ ] Verify backend available before starting app (UI will show setup instructions if missing)
- [ ] Review system prompt rails are locked (test: `test_system_prompt_locks_in_draft_only_contract`)
- [ ] Confirm all `ai_assist` audit events are lightweight (no prompts/responses stored)
- [ ] Verify draft-only contract: AI never writes records, files, or approvals directly
- [ ] Test streaming on freeform tasks (Home health, Compare changes, RFI draft)
- [ ] Test JSON parsing on strict tasks (Document gaps, Tender quotes, Actions)
- [ ] Confirm fallback to blocking call if streaming fails
- [ ] Check sidebar chat bubble is available on all pages
- [ ] Verify Project Knowledge evidence collection (register, compare, equipment, audit)

---

**End of Inventory**

