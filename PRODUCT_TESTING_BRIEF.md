# DocSync Scheduler — Product Testing Brief
**For:** Claude Cowork (Product Tester)  
**Prepared by:** Claude (Senior Engineer)  
**Date:** 2026-05-17  
**Suite status:** 467 tests passing · App imports OK

---

## How to Use This Document

Read this document top to bottom before opening the app. It tells you:
- What the app is and who it's for
- What every page does and what you should verify on each
- What the AI system can and cannot do (critical)
- Which gaps are known and acceptable (don't fail on these)
- **How to format your feedback** (Section 9)

---

## 1. What This App Is

**DocSync Scheduler** is a local-first construction project management tool built for HVAC mechanical contractors and project managers on Australian construction sites. It replaces the messy spreadsheet-and-email workflows that engineering teams use to manage drawings, RFIs, defects, equipment commissioning, procurement, and site coordination.

**The core problem it solves:** Construction projects generate hundreds of documents — drawings, specifications, schedules, RFI responses — across multiple revisions. Keeping track of which version is current, what changed between revisions, whether equipment values match across different drawings, and whether site inspections have been completed is genuinely hard. DocSync puts everything in one auditable place.

**Target users:** HVAC mechanical contractor project managers and engineers. Australian locale throughout (dd/mm/yyyy dates, $ AUD, AU spelling).

**Tech stack:** Python 3.13 · Streamlit · SQLite · python-docx · pypdf · Ollama (optional local AI sidecar)

**How to run:**
```powershell
cd "C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT"
python -m streamlit run app.py
```
With local AI (Ollama must be running separately):
```powershell
$env:LOCAL_AI_ENABLED = "true"
$env:LOCAL_AI_MODEL = "gemma4:e4b"
python -m streamlit run app.py
```

---

## 2. Application Architecture (Overview)

```
Sidebar navigation → 17 pages
Each page → 1+ service(s) → SQLite database
State-changing writes → always emit an audit event in same DB transaction
AI panels → always draft-only → user must explicitly save any AI output
```

**Data lives at:**
- `data/db/docsync.sqlite` — all structured data
- `data/projects/{project_id}/uploads/` — uploaded files
- `data/projects/{project_id}/library/` — Register document mirrors
- `outputs/` — generated reports, tag CSVs, packs, compare exports

**Key invariants that must always hold:**
1. Every state-changing action appears in the Audit Log
2. AI never writes records directly — only the user can save AI output
3. The app must be fully functional when Ollama/Gemini/Anthropic are unavailable
4. Dates display as dd/mm/yyyy; currency as $ AUD

---

## 3. Page-by-Page Feature Guide

### 3.1 Home (Dashboard)

**Purpose:** Project selector + KPI dashboard for the selected project.

**What it shows:**
- Project selector dropdown (create new project or pick existing)
- 5 KPI tiles: Documents, Open RFIs, Open Defects, Open Actions, AI Assists (lifetime count with 30-day delta)
- "Needs Attention" count — items needing action across RFIs/defects/actions
- Embedded `AI: project health summary` panel (draft-only, streamable)

**What to verify:**
- Creating a project with a duplicate name must be rejected with a clear error
- KPI tiles update when you add an RFI or defect (60s cache — refresh or wait)
- "AI Assists" tile increments after any AI generation
- Switching projects clears the sidebar chat history
- Home renders with no data (empty project) without crashing

---

### 3.2 Document Register

**Purpose:** Upload, organise, and manage construction documents in a series/placeholder library structure.

**Structure:** Series → Sub-series → Placeholders → Document slots (Current/Superseded/Void)

**Key features:**
- **Series + Placeholder management** — create preset series (mechanical, electrical, structural, etc.) or custom series; create named placeholders within series
- **Document upload** — drag-and-drop uploader; auto-detects discipline, level, revision, and family from filename
- **Staged upload preview** — before committing, shows detected metadata (revision, discipline, level, placeholder match) for user review
- **Auto-supersede** — uploading a newer revision into an existing placeholder automatically marks the old document as Superseded and mirrors a library copy
- **Document inspector** — selecting a document shows: file preview (PDF embedded, images inline, text extracted, Excel as dataframe), metadata editor, equipment facts indexed from the file
- **Equipment facts review** — indexed HVAC facts (tag, attribute, value) are editable before saving; saved facts feed into Equipment Document Search
- **Soft-trash** — marking a document Void removes it from active library but keeps the file on disk for audit
- **Series trash** — trashing a series voids all documents in it
- **AI analysis panel** (per-document): `document_gap_scan` (Gap/Risk items), `document_priority` (ranked priority), `hvac_scope_extract` (HVAC scope table) — all strict JSON, all draft-only

**What to verify:**
- Upload a PDF with a filename like `MEC-AHU-L03-01-RevB.pdf` — verify discipline=Mechanical, revision=RevB, level=L3 are detected
- Upload a second revision of the same document to an occupied placeholder — verify old document becomes Superseded
- Indexed equipment facts should only appear for HVAC equipment tags (AHU-L03-01 etc), not random numbers from PDFs
- Soft-trashed document should not appear in Equipment Document Search or Tag Reconciliation sources
- AI analysis outputs must not auto-save to RFI or Action Register — user must click Save

**Filename parsing rules (know these):**
- Level: L1, L2, L3, LRF, LB, LG, LL, LM, LP, LR
- Discipline: MEC/MECH=Mechanical, ELE/ELEC=Electrical, CIV/CIVIL=Civil, STR/STRUCT=Structural, ARC/ARCH=Architectural, PB/PLUMB=Plumbing, FP/FIRE=Fire
- Revision: RevA, RevB, Rev01, Rev B (with space), [L] bracket form → all normalised to RevX form
- Bracket revisions like `11011[L]` → `RevL`

---

### 3.3 Revision Compare

**Purpose:** Compare two registered documents side-by-side to identify what changed between revisions.

**Workflow:** Select Left document → Select Right document → Run Compare → View results

**What it shows:**
- Text diff with Added/Removed/Changed/Unchanged line counts
- Equipment airflow comparison table (extracted, colour-coded Match/Changed/Needs Review/Missing)
- AI: change summary panel (prose narrative of changes — streamable, draft-only)
- AI: schedule impact predictor (JSON structured — what programme items are affected)
- AI: action register draft (JSON list of actions to raise — editable table, user selects rows to save)

**Key rules:**
- Scanned/image-only PDFs get `TextDiffStatus.SKIPPED` — compare renders but says extraction failed
- Compare summary is saved to `outputs/compare/{compare_id}/summary.json` — re-opening the page can regenerate the export without re-extracting PDFs
- Action Register rows are only created when user ticks them and clicks "Save selected to Action Register"

**What to verify:**
- Compare with two text-extractable PDFs → diff renders with coloured lines
- Compare with a scanned PDF → graceful SKIPPED message, no crash
- AI change summary is editable before any save
- Saving selected actions creates rows in Action Register with `source_compare_id` populated
- Audit Log shows `compare_run` + `compare_export` (on export) events

---

### 3.4 Tag Reconciliation

**Purpose:** Import equipment tag lists from multiple sources, normalise and de-duplicate tags, and approve a canonical tag list for the project.

**Workflow:** Import sources (CSV files or registered document equipment facts) → Reconcile (dry-run) → Review → Approve

**Tabs:**
- **Value corroboration** — matrix showing every equipment attribute across all source documents; colour-coded: Match (green), Conflict (amber), Resolved (teal — canonical value set), Canonical (blue)
- **Tag matching** — fuzzy-matched tag list with normalisation rules applied; shows suggested merges
- **Approve** — writes approved tag list to `outputs/tags/{run_id}/`; creates DB snapshot for rollback

**Key rules:**
- Reconcile (dry-run) does NOT write to DB — only Approve writes
- Rollback restores prior approved state from snapshot
- Tag normalisation is deterministic 6-step pipeline: trim whitespace → collapse spaces → normalise separators (`.` → `-` between tokens) → uppercase → zero-pad numbers → strip trailing punctuation
- Fuzzy matching threshold is 0.88 (RapidFuzz)
- Canonical column appears after `canonical_equipment_service.set_canonical_value()` is called (from Equipment Document Search or this page)

**What to verify:**
- Import two CSVs with overlapping but differently-formatted tags → normalisation brings them together
- Reconcile produces output in `outputs/tags/{run_id}/` but does NOT add DB rows yet
- Approve adds DB rows and creates snapshot — second approve of same run creates a second snapshot (not overwrite)
- Conflict tags in the value matrix get amber status; setting canonical value on Equipment Document Search changes them to teal/resolved here

---

### 3.5 Commissioning Pack

**Purpose:** Generate commissioning documentation packs (PDF bundles) for mechanical equipment, track ITP (Installation Test Procedures), record refrigerant charges.

**Tabs:**
- **AI Generator** — `AI: commissioning_missing_items_summary` (which checklist items are missing)
- **ITP Templates** — library of commissioning/inspection templates (built-in + custom)
- **Fill ITP** — fill in a template for a specific session; record pass/fail per item; attach supporting docs
- **Attachments** — manage supporting documents bound to checklist items
- **Export** — generate CITC (Commissioning Inspection Test Checklist) or ITP DOCX sheets
- **Legacy Pack** — PDF merge of all attached documents into a single pack

**Key rules:**
- Commissioning pack attachments bind to specific checklist items (not just the pack) — this is how missing-item detection works
- `record_refrigerant` emits its own audit event (`pack_refrigerant_record`) separate from pack generation
- Pack rollback: live files moved to `snapshots/<iso>/`, pack ID remains as a record

**What to verify:**
- Creating an ITP template and filling a session → session results persist in DB
- Generating a CITC or ITP DOCX produces a downloadable file
- Missing checklist items surface in the AI panel
- Refrigerant recording creates an audit row distinct from pack generation
- Commissioning page renders without crashing when no packs exist

---

### 3.6 Procurement Planner

**Purpose:** Calculate order dates and cashflow profile for procurement items (materials, equipment, subcontract packages) based on need dates, lead times, and buffer days.

**Tabs:** Procurement items · Cashflow events · Analysis window

**Important:** Procurement planning is **pure-compute** — it calculates results and displays them but does NOT write to a procurement_items or cashflow_events database table. The full plan is stored in the audit payload only.

**Key rules:**
- `lead_days` = calendar days (what suppliers quote)
- `buffer_days` = business days (M–F only, no NSW holidays in MVP)
- Order date = need_date − lead_days − buffer_days (business day stepping backwards)
- Running plan() twice gives the same result — no duplicates created
- Cashflow chart (Plotly) shows expenditure by month

**What to verify:**
- Input items with realistic lead times → order dates land on working days
- Re-running the planner on the same inputs → no duplication anywhere
- Cashflow chart renders and shows correct monthly spend distribution
- AI: cashflow mitigation plan panel is draft-only and editable
- Audit Log shows a `procurement_plan` event each time the planner runs

---

### 3.7 Equipment Schedule

**Purpose:** Import, view, and edit the HVAC equipment schedule for the project.

**Workflow:** Upload CSV (or Excel) → auto-import → view/edit in grid → export

**Key rules:**
- Import upserts on (project_id, tag) — re-importing same CSV updates rows, no duplicates
- CSV headers are case-insensitive and whitespace-tolerant (`"Supply Air Flow (L/s)"` matches `supply_air_flow`)
- Unknown columns are ignored but surfaced as warnings (tolerant of supplier-shaped spreadsheets)
- Equipment tags from this schedule appear in the equipment_tag_picker on all other pages
- AI: equipment schedule normalisation (JSON) — suggests tag/value corrections — draft-only

**What to verify:**
- Import CSV with mixed-case headers → imports correctly
- Import CSV with unknown columns → imports valid columns, warns about unknowns
- Re-import same file → row count unchanged (upsert, not duplicate)
- Equipment tags from schedule appear in picker on RFI create form
- Audit Log shows `equipment_import` event

---

### 3.8 Equipment Document Search

**Purpose:** Cross-reference equipment tags across all registered documents — find every place a tag appears, compare values, and flag conflicts.

**What it shows:**
- Search bar (filter by tag or type)
- Stats: Document count, Facts indexed, Corroboration flags, Open conflicts
- Per-document evidence table (tag, attribute, value, source document)
- **Corroboration flags** panel — values that don't agree across documents
- **Review conflicts** panel — open conflict records with Resolve/Dismiss actions
- **Set canonical value** form — set the approved project truth for a tag+attribute

**Key rules:**
- Equipment facts are only indexed from documents that have been reviewed (Register → Equipment facts review tab)
- Conflicts are detected when the same tag+attribute appears with different values in different documents
- Setting a canonical value marks the open conflict as Resolved and persists the decision
- Dismissing a conflict removes it from the open count but keeps the record

**What to verify:**
- A tag that appears in two documents with different airflow values → corroboration flag appears
- Resolving the conflict → conflict moves from Open to Resolved; canonical column shows in Tag Reconciliation
- Dismissing a conflict → removed from open count; still in conflict records
- Equipment Document Search returns no results for a soft-trashed document

---

### 3.9 RFIs (Requests for Information)

**Purpose:** Track RFIs raised during the project, assign them, track due dates, and close them.

**Tabs:** Open · Overdue · Closed

**Key fields:** Title, Raised by (person picker), Assigned to, Due date, Equipment tag (picker), Status, Priority, Description, Response

**What to verify:**
- Create RFI → appears in Open tab + sidebar Review Queue badge increments
- Mark overdue RFI → appears in Overdue tab
- Close RFI → moves to Closed tab; Review Queue count decrements
- RFI with equipment tag → tag appears in Equipment 360° drawer (Values tab)
- AI: RFI draft panel generates a draft description — editable, not auto-saved
- Audit Log shows `rfi_create` and `rfi_patch` events

---

### 3.10 Defects

**Purpose:** Log site defects, assign rectification, track severity and resolution.

**Tabs:** Open · Closed

**Key fields:** Title, Description, Severity (Critical/High/Medium/Low), Assigned to, Area, Equipment tag, Photo (optional), Status, Resolved date

**What to verify:**
- Create defect with photo → photo copied to managed location; path not leaked in audit payload
- Critical defects appear in Review Queue with higher priority than Medium
- Close defect → moves to Closed tab; count decrements in Review Queue + Home KPI
- AI: resolution notes draft is editable, not auto-saved
- Deep-link from another page pre-fills create form (defect_create_prefill in session state)

---

### 3.11 Action Register

**Purpose:** Track discrete project actions — tasks raised from compare reviews, document gaps, or manually.

**Key features:**
- Create actions manually or from AI: action register draft (Compare page) — user selects rows and clicks Save
- Status flow: Open → In Progress → Done / Cancelled
- Source traceability: `source_compare_id` and `source_document_id` FKs trace each action back to its origin
- Priority: Critical, High, Medium, Low
- Assignee (person picker)

**What to verify:**
- AI-generated actions from Compare page only appear in Action Register after user selects + saves them
- Action status transitions: Open → In Progress → Done all produce `action_patch` audit events
- Actions appear in Review Queue (Open + High/Critical priority)
- Completed actions do not appear in Review Queue count

---

### 3.12 Review Queue

**Purpose:** Single-page attention dashboard — shows all items needing action across RFIs, Defects, and Actions, grouped by type and severity.

**What it shows:**
- Grouped list: Open Overdue RFIs, Critical/High Defects, Open Critical/High Actions
- Severity badges (colour-coded)
- "Go to" navigation buttons — deep-links to the relevant record on its page

**What to verify:**
- Review Queue badge in sidebar shows correct count (matches items on page)
- "Go to RFI" button navigates to RFIs page and highlights/pre-selects the correct RFI
- Count updates after closing an RFI or defect (within 30s cache window)
- Empty state (no attention items) shows clean empty message, not an error

---

### 3.13 Project Timeline

**Purpose:** Multi-team interactive Gantt chart for project scheduling, with task checklists and bottleneck tracking.

**Tabs:** Gantt · Tasks · Bottlenecks · Import from Document · AI Analysis

**Task types:** Task · Milestone · Delivery · Bottleneck

**Key features:**
- Create/edit/delete timelines (one project can have multiple timelines, e.g. "Mechanical", "Electrical")
- Drag-and-drop task ordering (within same timeline)
- Per-task checklists — checklist items with completion tracking
- Bottleneck tracking with blocking notes
- Bulk import from a document (AI parses programme from text)
- AI: timeline risk analysis + smart checklist generation (JSON, draft-only)
- Defect/action sync — `sync_defects_to_timeline` mirrors open actions to an "Action Register" timeline

**What to verify:**
- Create a timeline → create tasks with different types → Gantt renders them
- Task checklist items persist across page reloads
- Bottleneck tasks show distinctly in the Gantt view
- AI timeline risk analysis produces structured JSON output — editable before save
- Audit Log shows `timeline_task_create`, `timeline_checklist_update` events

---

### 3.14 Tender Quote Review

**Purpose:** Compare supplier tender quotes against expected HVAC scope and flag gaps, exclusions, and compliance issues.

**Tabs:** Expected scope & checklist · Supplier quotes (one tab per supplier) · Comparison notes

**Key features:**
- Define expected scope (what should be included in any compliant tender)
- Upload/paste supplier quote text
- AI: tender quote compliance — analyses each supplier quote against scope (strict JSON)
- AI: scope checklist extract — extracts scope items from a document
- AI: supplier quote comparison — multi-supplier side-by-side comparison

**What to verify:**
- AI tender compliance output is editable and not auto-saved
- Multiple supplier quotes can be loaded in separate tabs
- Comparison notes tab consolidates findings across suppliers
- Without Ollama/Gemini/Anthropic, page renders with a clear "AI unavailable" message

---

### 3.15 Local AI Assistant

**Purpose:** Dedicated AI cockpit page — embedded project health panel + full context explorer for understanding what data the AI sees.

**Sections:**
- AI: project health summary (streamed narrative)
- Context cockpit — expandable sections showing what data is fed to the AI (Register, Compare, Tags, Equipment, RFIs, Defects, Actions, Audit)
- Setup instructions (if Ollama unavailable)

**What to verify:**
- When Ollama unavailable: shows setup instructions, does NOT show duplicate warnings (the page suppresses the inline panel status since it already shows its own full-page Ollama status)
- Context cockpit sections expand to show what data the AI actually received
- Generating health summary emits an `ai_assist` audit event (check Audit Log)

---

### 3.16 Project Knowledge Chat

**Purpose:** Freeform Q&A about the project — answers are grounded in real project evidence with [K#] citations.

**Tabs:** Project Q&A · Weekly Check-In

**Project Q&A features:**
- Evidence gathered from: Register documents (extracted text), Compare summaries, Tag runs, Procurement plans, RFIs, Defects, Equipment, Audit events, local project files (up to 60 files, 750KB cap)
- Answers include [K#] numbered citations — expandable evidence snippets
- Chat history capped at 6 turns per session (context management)

**Weekly Check-In tab:**
- Rich text weekly note editor (Markdown)
- AI draft panel — `weekly_checkin_draft` generates questions, risks, carry-overs (streamable)
- Saves note as `data/projects/{project_id}/weekly_checkins/YYYY-MM-DD.md`
- **Generate weekly status DOCX** button — bundles latest check-in note + open RFI summary + open defect summary + upcoming cashflow + equipment conflicts into a downloadable `.docx`
- Download button appears immediately after generation

**What to verify:**
- Q&A answers cite specific evidence with [K#] markers — not hallucinated facts
- Weekly note saves and appears in Project Q&A evidence on next question
- Status DOCX generates successfully (check file size > 0); downloads correctly
- Audit Log shows `weekly_checkin_save` and `status_report_export` events

---

### 3.17 Audit Log

**Purpose:** Read-only log of every state-changing event in the project. Supports rollback of tag approvals and commissioning packs.

**Features:**
- Filter by event type (multiselect), actor, date range
- Preset filter buttons: "AI Assists", "Approvals", "Rollbacks" (one click)
- Select any event to expand payload (pretty-printed JSON)
- For `ai_assist` events: shows friendly "Context fed to AI" summary before raw JSON
- Rollback button available for: `tag_approve`, `pack_generate` events
- Rollback creates a new `rollback` audit event and restores prior state

**What to verify:**
- Every create/edit/delete action on other pages produces a row here
- AI assist rows show only task/model/context metadata — no prompt text stored
- Rollback of a tag approve → prior CSV/HTML files restored; Audit Log shows `rollback` event
- Rollback of a pack → live pack files moved to snapshot, pack ID still visible in list

---

## 4. The AI System — What It Can and Cannot Do

This is the most important section. Getting the AI testing wrong will result in false failures.

### 4.1 Three Backends

| Backend | How to enable | Default model | Cost |
|---|---|---|---|
| **Ollama (local)** | `LOCAL_AI_ENABLED=true`, Ollama running | `gemma4:e4b` | Free (local) |
| **Google Gemini** | `GEMINI_API_KEY=<key>` | `gemini-1.5-flash` | Free tier |
| **Anthropic Claude** | `ANTHROPIC_API_KEY=<key>` | `claude-opus-4-7` | Paid |

The app selects whichever backend is available and configured. If none are configured, all AI panels show setup instructions. The app must work fully without any AI backend.

### 4.2 The Draft-Only Contract (NEVER Violates This)

**AI never writes records directly.** This is an absolute rule, test-locked, and cannot be broken.

What this means in practice:
- Generating an AI response in any panel does NOT create any DB records
- The generated text appears in an editable form/text area
- The user must explicitly click "Save", "Save to Action Register", "Create RFI", etc.
- If the user closes the panel without saving, the AI output is gone
- Audit Log `ai_assist` rows contain task name + model + context key counts ONLY — no prompts, no responses

**Testing this:**
- Generate any AI output → close the panel → re-open → confirm output is gone (not stored)
- Check Audit Log after any AI generation → confirm only `ai_assist` row exists, no record creation rows

### 4.3 Complete List of AI Tasks

**Streamable (freeform prose):**
| Task | Page | What it does |
|---|---|---|
| `project_health_summary` | Home | Overall project status narrative |
| `compare_change_summary` | Compare | What changed between two revisions |
| `tag_reconciliation_explainer` | Tags | Why tags mismatch, resolution recommendations |
| `rfi_draft` | RFIs | Drafts an RFI description from context |
| `defect_resolution_draft` | Defects | Suggests resolution notes for a defect |
| `procurement_mitigation` | Procurement | Cashflow risk mitigation strategies |
| `commissioning_missing_items_summary` | Commissioning | Which items are missing/outstanding |
| `audit_timeline_explainer` | Audit Log | Narrative explanation of the audit timeline |
| `weekly_checkin_draft` | Project Knowledge | Weekly check-in questions, risks, carry-overs |
| `citc_gap_fill` | Commissioning | Fills gaps in CITC checklist |
| `itp_draft` | Commissioning | Drafts ITP items for a session |

**Strict-JSON (structured output, parsed and rendered as tables/forms):**
| Task | Page | Output |
|---|---|---|
| `tasks_from_change` | Compare | Action items list (title, priority, assignee, due date) |
| `document_gap_scan` | Register | Gap/Risk items (title, severity, recommendation) |
| `document_priority` | Register | Priority ranking with rationale |
| `hvac_scope_extract` | Register | HVAC scope items extracted from document |
| `schedule_impact_predictor` | Compare | Programme items affected by changes |
| `tender_quote_compliance` | Tender | Per-clause compliance assessment |
| `scope_checklist_extract` | Tender | Scope items from a document |
| `supplier_quote_comparison` | Tender | Multi-supplier comparison table |
| `equipment_schedule_normalisation` | Equipment | Suggested tag/value corrections |
| `timeline_risk_analysis` | Timeline | Risk items on the programme |
| `timeline_smart_checklist` | Timeline | Suggested checklist items for a task |

**Freeform (chat):**
| Feature | Page | What it does |
|---|---|---|
| `project_knowledge_chat` | Project Knowledge | Evidence-grounded Q&A with [K#] citations |
| Chat bubble sidebar | All pages | Page-context-aware mini-chat (last 6 turns) |

### 4.4 System Prompt Rails (Do Not Test for These Violations — They Are Enforced)

The AI system prompt forbids:
- Fabricated equipment tags, RFI numbers, drawing IDs, dates, dollar values
- Non-AU locale (must use dd/mm/yyyy, $ AUD, AU spelling)
- "I have saved", "I have created", "I have updated" language
- Markdown headings as prose (except structured output)

These are test-locked. If AI output violates them, that's a finding — but the automated test already catches it.

### 4.5 When Ollama Is Unavailable

Every AI panel must:
- Show "Local AI is unavailable" (compact warning)
- Show Ollama setup instructions in an expander
- NOT crash or show an error page
- Still allow the user to do all non-AI workflows

---

## 5. Cross-Page Flows to Test End-to-End

These are the most valuable tests because they cross module boundaries.

### Flow 1: Document → Equipment Conflict → Canonical Resolution
1. Upload a document with equipment facts (Register)
2. Upload a second document for the same tag with a different airflow value
3. Navigate to Equipment Document Search → verify corroboration flag appears
4. Click "Resolve" → set canonical value → verify conflict marked Resolved
5. Navigate to Tag Reconciliation → verify canonical column shows the resolved value in teal

### Flow 2: Compare → Action Register
1. Run a compare between two document revisions (Compare page)
2. Generate AI: action register draft
3. Select 2 rows → click "Save selected to Action Register"
4. Navigate to Action Register → verify 2 actions exist with `source_compare_id` populated
5. Navigate to Audit Log → verify `compare_run` + `action_create` × 2 events all exist

### Flow 3: RFI → Review Queue → Close → Queue Clears
1. Create a high-priority RFI (RFIs page)
2. Verify sidebar "Review Queue (N)" badge increments
3. Navigate to Review Queue → verify RFI appears
4. Close the RFI
5. Verify Review Queue count decrements; RFI no longer in queue

### Flow 4: Tag Reconciliation Rollback
1. Import tag sources → Approve
2. Note the snapshot path in Audit Log payload
3. Audit Log → select the `tag_approve` event → Rollback
4. Verify: prior state restored, `rollback` event appears in Audit Log

### Flow 5: Weekly Check-In → Knowledge Chat Evidence
1. Write and save a weekly check-in note (Project Knowledge → Weekly Check-In)
2. Switch to Project Q&A tab
3. Ask a question related to content in the note
4. Verify the note appears as a [K#] citation in the answer

### Flow 6: Equipment 360° Drawer
1. Ensure a tag has: canonical value set, at least one RFI referencing it, at least one defect referencing it
2. Navigate to Equipment Schedule or Equipment Document Search
3. Click the 360° button for that tag
4. Verify drawer tabs show: Values (canonical + document facts), Documents, RFIs & Defects, Actions & Compare

---

## 6. Known Acceptable Gaps (Do Not Fail On These)

These are documented design decisions — not bugs.

| Gap | Details | Why Acceptable |
|---|---|---|
| **Timestamps show UTC, not Sydney time** | Audit Log and all timestamps display UTC wall-clock. A "16:30 UTC" in May is "02:30 AEST" — 10h skew visible. | Spec decision pending: AU format (dd/mm/yyyy) is done; AU timezone needs `tzdata` dep + spec sign-off. Note it but don't fail. |
| **Procurement plan not persisted** | Running the planner shows results + cashflow chart but does NOT write to procurement_items table. | Pure-compute MVP by design. Full result in audit payload. Re-running gives same result — no duplication. |
| **RFI response PDF field missing** | No field to attach a response document to an RFI. | Spec is silent on whether this needs `response_document_id` or manual Register cross-reference. Deferred. |
| **NSW public holidays not in calendar** | Business day calculation for procurement is M–F only; Good Friday treated as working day. | P2 scope per spec. Good Friday in the spec example confirms this is correct for now. |
| **OCR not available** | Scanned/image-only PDFs return `TextDiffStatus.SKIPPED`. | `pypdf` is the allowed extractor; OCR is not on the allow-list. Graceful degradation is the correct behaviour. |
| **Defect reported-by/closed-by fields absent from UI** | The domain model doesn't expose these fields to the UI. | Domain model was restored from prior state; these fields require a schema/DTO change. Deferred. |
| **Action area field absent from UI** | Same as above. | Same reason. Deferred. |
| **7 flaky UI tests in full suite** | 7 tests fail only in the 30-minute full suite run; all pass individually. | Pre-existing SQLite cross-test contamination. Not a regression. |

---

## 7. Business Rules to Specifically Verify

These are the rules most likely to be missed in testing.

1. **Every state change has an audit row** — create a document, RFI, defect, action, canonical value, checklist update, anything. Check Audit Log. If it's not there, that's a bug.

2. **Rollback is reversible but destructive** — rolling back a tag approve removes the current approved state and restores the snapshot. There's no "undo rollback". Tell testers to use the demo project for rollback testing.

3. **Equipment facts only from reviewed documents** — equipment values are NOT auto-indexed on upload. The engineer must go to Register → select document → Equipment facts tab → review and save. Until then, Equipment Document Search won't show that document's values.

4. **Tag normalisation is aggressive** — `AHU-L03-01`, `AHU L03-01`, `ahu.l03.01` all normalise to the same canonical form. A tester who uploads inconsistently-formatted tags should see them merged, not listed separately.

5. **Procurement plan emits audit on every run** — even though nothing is persisted to DB tables, `procurement_plan` audit event is created each run. Check Audit Log after running the planner.

6. **Compare run emits audit even without export** — Audit Log will show `compare_run` as soon as the compare is executed, before the user clicks "Export". This is intentional.

7. **Duplicate project names are rejected** — error must be shown, not silently creating a second project with the same name.

8. **Library mirrors vs. managed uploads** — uploaded files live in `uploads/`; the Register also maintains `library/in_use/` and `library/superseded/` mirror copies. The managed upload is the authoritative file; library copies are for navigation convenience. Soft-trashing removes from library but NOT from `uploads/`.

---

## 8. Smoke Test Sequence (Run This First)

If you run nothing else, run this sequence to confirm the app is healthy:

```
1. Launch app → Home renders, no errors
2. Create project "Test Project"
3. Home KPI tiles show all zeros
4. Navigate to Register → upload any PDF → file appears in list
5. Navigate to RFIs → create RFI "Test RFI" with priority High
6. Sidebar badge shows "Review Queue (1)"
7. Navigate to Review Queue → Test RFI appears
8. Close Test RFI → badge drops to (0)
9. Navigate to Audit Log → confirm project_create, document_upload, rfi_create, rfi_patch events all exist
10. Generate any AI panel output → output appears, editable, no auto-save
11. Switch project → chat bubble history clears (no bubble_history in session state)
12. Restart app → project survives (data/db/docsync.sqlite persisted)
```

---

## 9. Feedback Format

Structure your feedback as follows. Use this exact format for each finding so it can be actioned efficiently.

---

### FINDING FORMAT

```
## [SEVERITY] Finding: <Short title>

**Page / Feature:** <which page and what feature>
**Steps to reproduce:**
1. Step one
2. Step two
3. Step three

**Expected:** <what should happen>
**Actual:** <what actually happens>
**Impact:** <who is affected and how severely>
**Acceptable gap?** Yes / No (reference Section 6 if yes)
**Screenshot/evidence:** <description or paste>
```

**Severity levels:**
- 🔴 **BLOCKER** — App crashes, data is lost, a core workflow is broken, or the audit-first contract is violated
- 🟠 **MAJOR** — Feature doesn't work as described, significant UX confusion, wrong data shown
- 🟡 **MINOR** — Small UX issue, missing label, cosmetic glitch, inconsistent behaviour
- 🔵 **OBSERVATION** — Not a bug, but worth flagging (e.g. "this could be confusing for a new user")

---

### Summary Report Format

At the end of your testing, provide:

```markdown
## Test Summary

**Date tested:** dd/mm/yyyy
**AI backend used:** [Ollama / Gemini / Anthropic / None]
**Model (if AI tested):** 

### Counts
- 🔴 Blockers: N
- 🟠 Major: N
- 🟡 Minor: N
- 🔵 Observations: N

### Smoke test result: PASS / FAIL

### Flows completed:
- [ ] Flow 1: Document → Equipment Conflict → Canonical Resolution
- [ ] Flow 2: Compare → Action Register
- [ ] Flow 3: RFI → Review Queue → Close → Queue Clears
- [ ] Flow 4: Tag Reconciliation Rollback
- [ ] Flow 5: Weekly Check-In → Knowledge Chat Evidence
- [ ] Flow 6: Equipment 360° Drawer

### High-priority findings:
1. [BLOCKER] Finding title
2. [MAJOR] Finding title
...

### Acceptable gaps confirmed:
- [ ] UTC timestamp skew noted (not failed)
- [ ] Procurement non-persistence noted (not failed)
- [ ] 7 flaky tests excluded from manual findings

### Areas needing most attention:
<free text — what surprised you, what felt incomplete, what a real HVAC engineer would struggle with>
```

---

### What We Most Want to Know

Beyond pass/fail, we're most interested in:

1. **Does the AI draft-only contract hold everywhere?** Did you find any case where AI output was saved without explicit user action?

2. **Does the audit trail actually capture everything?** Pick 10 random actions and check if they all appear in Audit Log.

3. **Is the cross-page data consistent?** If you create an RFI referencing equipment tag AHU-L03-01, does that tag show in the Equipment 360° drawer → RFIs & Defects tab?

4. **Does the app degrade gracefully?** Test with Ollama disabled. Test with a corrupted PDF. Test with an empty project.

5. **Would a real HVAC engineer understand it?** Flag anything that requires domain knowledge not explained in the UI, or workflows that feel broken/incomplete to someone who actually manages construction documentation.

---

## 10. Quick Reference

### Status Values
| Entity | Valid statuses |
|---|---|
| Document | Draft, IFC (Issued for Construction), Superseded, Void |
| RFI | Open, In Progress, Closed |
| Defect | Open, In Progress, Closed |
| Action | Open, In Progress, Done, Cancelled |
| Equipment conflict | Open, Resolved, Dismissed |
| Timeline task | Not Started, In Progress, Done, Blocked |

### Key File Paths
```
data/db/docsync.sqlite                          Main database
data/projects/{id}/uploads/                     Uploaded files
data/projects/{id}/library/in_use/              Current document mirrors
data/projects/{id}/library/superseded/          Superseded document mirrors
data/projects/{id}/weekly_checkins/             Weekly check-in Markdown notes
data/projects/{id}/defect_photos/               Managed defect photos
outputs/tags/{run_id}/                          Tag reconciliation exports
outputs/packs/{pack_id}/                        Commissioning pack files
outputs/compare/{compare_id}/summary.json       Compare summaries
outputs/status_reports/{id}/YYYY-MM-DD_status.docx  Weekly status DOCX
```

### Environment Variables
```powershell
$env:LOCAL_AI_ENABLED = "true"          # Enable Ollama
$env:LOCAL_AI_MODEL = "gemma4:e4b"      # Ollama model
$env:GEMINI_API_KEY = "..."             # Enable Gemini
$env:ANTHROPIC_API_KEY = "..."          # Enable Anthropic
$env:DATA_DIR = "data"                  # Data directory (default: data)
$env:OUTPUTS_DIR = "outputs"            # Outputs directory (default: outputs)
```

### Audit Events (All 35+)
`project_create`, `document_upload`, `document_patch`, `document_supersede_mirror`, `document_void`, `compare_run`, `compare_export`, `tag_import`, `tag_reconcile`, `tag_approve`, `pack_generate`, `pack_refrigerant_record`, `procurement_plan`, `equipment_import`, `rfi_create`, `rfi_patch`, `defect_create`, `defect_patch`, `action_create`, `action_patch`, `equipment_canonical_set`, `equipment_conflict_scan`, `weekly_checkin_save`, `status_report_export`, `comm_template_create`, `comm_session_create`, `comm_session_complete`, `comm_session_upload`, `citc_sheets_generate`, `itp_generate`, `timeline_create`, `timeline_delete`, `timeline_task_create`, `timeline_task_patch`, `timeline_task_delete`, `timeline_checklist_update`, `rollback`, `ai_assist`

---

*End of Product Testing Brief — DocSync Scheduler v1.0 (capstone build)*
