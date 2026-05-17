# DocSync UI Page Inventory

**Generated:** 2026-05-16 | **Total Pages:** 17 | **App:** DocSync Scheduler

---

## 1. Home

**File:** `src/ui/home.py` | **Nav Label:** Home / Dashboard

**Purpose:** Project command center showing live KPI metrics, recent activity, and draft-only local AI support for project health analysis.

**Sections:**
- Dashboard header (current project context, metadata)
- Quick actions (Load demo data, Create project)
- Project pulse KPIs (6 tiles: Documents, Open RFIs, Open Defects, Open Actions, AI assists, Needs Attention)
- Continue where you left off (shortcut strip to recent pages)
- Today's focus (daily notes expander)
- Recent activity (audit event table)
- Health card (control snapshot with score + metrics list)
- AI: project health summary (draft-only panel)

**Key User Actions:**
- Create new project (form: name, base_path, client, head_contractor, package_code)
- Load demo data (seed full walkthrough dataset)
- Filter/select project from cached list
- Download status report (markdown format, dd/mm/yyyy)
- Navigate from 6 KPI tiles to related pages (Register, RFIs, Defects, Actions, AI Assistant, Review Queue)

**Data:**
- Projects list (cached 60s in session_state)
- Dashboard summary: documents, open RFIs/defects/actions, AI assists lifetime + 30-day delta
- Attention items count (equipment conflicts, overdue RFIs, critical/high defects, past-due actions)
- Recent audit events (up to 3 for continue strip, more for full table)
- Health score computation (88 - (open_items × 4) + min(documents, 8), capped 42-96)

**Notable Features:**
- 60s session-state project cache (P1-C performance optimization)
- Single service call for metrics: `project_service.get_dashboard_summary()`
- Markdown status report download
- All KPI tiles link to related pages with `navigate_with_prefill()`
- Health ring visualization (score + rating badge)

---

## 2. Document Register

**File:** `src/ui/register.py` | **Nav Label:** Document Register

**Purpose:** Organize documents into series/placeholders, manage revisions, auto-mirror supersedes, index HVAC equipment facts from uploads.

**Sections:**
- Page header (workflow: Series → Slot → Current rev → Superseded)
- Document upload section (multi-select files + series/placeholder assignment)
- Library navigator (series tree, placeholders, live/superseded folders)
- Document detail inspector (metadata, revision, status, priority, equipment facts)
- Equipment facts reviewer (indexed values per tag, conflicts, canonical values)
- Soft-trash controls (void documents/series)

**Key User Actions:**
- Upload documents (PDF/DOCX/Excel/images, auto-revision parsing via bracket detection: [L] → RevL)
- Create/manage document series and child series
- Create/manage placeholders within series
- Set status (DRAFT, FOR_REVIEW, ISSUED, FOR_CONSTRUCTION, SUPERSEDED, VOID)
- Set priority (Unranked, Critical, High, Medium, Low)
- View/edit equipment facts extracted from documents
- Soft-trash documents (mark VOID, clear live placeholders, remove equipment facts)
- Manual re-index equipment facts for uploaded files

**Data:**
- Documents (document_id, filename, upload_date, revision, status, priority, series_id, placeholder_id)
- Document series (series_id, parent_series_id, name, description)
- Placeholders (placeholder_id, series_id, title, description)
- Equipment facts (tag, attribute: airflow/flow_type/power, value, document_id, extraction_confidence)
- Equipment conflicts (tag+attribute, conflicting_values, status: open/resolved/dismissed)
- Canonical values (tag+attribute, canonical_value, approved_by, approved_at)
- File previews (inline images, embedded PDFs, dataframe CSV/Excel, text DOCX)

**Notable Features:**
- Bracket & spaced revision parsing (e.g., `[L]`, `Rev B` → `RevL`, `RevB`)
- Auto-supersede mirror to `data/projects/{id}/library/in_use/` and `superseded/`
- Equipment fact indexing from PDF text extraction + Excel transposed schedules
- AHU column-header detection (Supply Air Flow row as total airflow)
- Conflict flagging for non-corroborating values (e.g., 10 L/S vs 12 L/S)
- Canonical Truth Hub integration (resolve/dismiss conflicts, set project truth)
- Read-only file viewer (PDFs embedded, images inline, tables + text preview)

---

## 3. Revision Compare

**File:** `src/ui/compare.py` | **Nav Label:** Revision Compare

**Purpose:** Compare two document versions, review metadata/text changes, export evidence pack, draft downstream actions with AI.

**Sections:**
- Page header (workflow: Pick versions → Compare → Draft actions)
- Compare controls (family picker, left/right version selectors)
- Metadata-changes table (old/new values per field)
- Text diff panel (side-by-side extracted PDF text)
- Equipment comparison (extracted airflow changes, status badges)
- Change summary (AI: change summary draft-only panel)
- Action register draft (AI-proposed actions with user review)
- Export options (HTML report, CSV table)

**Key User Actions:**
- Select document family + left/right versions
- Run comparison (PDF extract → diff → audit log)
- Export HTML + CSV evidence pack
- Generate AI change summary (reads extracted text + equipment airflow)
- Review & approve AI-drafted actions in `st.data_editor`
- Save approved actions to Action Register (batch `action_service.create_many()`)

**Data:**
- Document versions (family_id, version_id, upload_date, revision)
- Metadata changes (field-by-field comparison: drawing_ref, revision, issue_date, etc.)
- Text diff status (FULL, PARTIAL, SKIPPED + reason)
- Extracted text (left/right capped excerpts in `outputs/compare/{id}/summary.json`)
- Equipment airflow comparison (tag, left_airflow, right_airflow, status: Match/Changed/Needs review/Missing)
- AI change summary draft (impact notes, site checks, cross-ref docs)
- AI-drafted actions (task list: trade, priority, status, owner)

**Notable Features:**
- Structured UI rendering of AI equipment comparison (table + impact cards, not raw pipe-table)
- Equipment facts auto-detected from extracted PDFs when text succeeds
- Compare summary persisted as JSON (allows regenerate HTML without re-extract)
- Image-only PDFs skip extraction but remain viewable
- Draft-only: AI never writes actions, only proposes
- Action Register deep-link with prefill from compare

---

## 4. Tag Reconciliation

**File:** `src/ui/tags.py` | **Nav Label:** Tag Reconciliation

**Purpose:** Reconcile equipment tags from drawing/schedule/schematic sources via review-first workflow with dry-run, approval, rollback.

**Sections:**
- Stepper (Import → Review → Approve & Export → Rollback)
- Step 1: Import (source mode: registered documents OR upload files; Source A/B/C + threshold)
- Step 2: Review (dry-run tag suggestions; equipment value conflicts)
- Step 3: Approve & Export (write CSV + HTML, snapshot prior outputs)
- Step 4: Rollback (restore most recent snapshot)

**Key User Actions:**
- Import: select registered documents (Source A/B/C) OR upload new CSV/PDF/Excel files
- Set matching threshold (default 90%)
- Review suggestions (approve/reject mappings, review equipment values)
- Approve & export (write CSV + HTML, snapshot to `snapshots/{UTC}/`, emit audit event)
- Rollback (restore snapshot, remove live files, keep pack folder)

**Data:**
- Tag sources (drawing, schedule, schematic CSV/PDF/Excel)
- Reconciliation dry-run (matched tags, confidence, suggestions)
- Equipment value conflicts (airflow, manufacturer, model)
- Approved tag mappings (tag_runs table, reconciled CSV)
- Snapshot metadata (UTC timestamp folder, manifest)

**Notable Features:**
- 4-step visual stepper
- Dry-run mode (no files until Approve & Export)
- Register integration (can use existing Document uploads as sources)
- Threshold-based matching (SRS §5.3 normalization pipeline)
- Equipment value comparison (canonical column shows approved truth)
- Tag 360 drawer integration
- Rollback snapshots prior outputs to `snapshots/<UTC>/` before overwrite

---

## 5. Commissioning

**File:** `src/ui/commissioning.py` | **Nav Label:** Commissioning

**Purpose:** Build ITP/commissioning checklists from templates, fill checkpoints, attach docs, export DOCX or ZIP.

**Sections:**
- 📋 Templates (browse built-in HVAC, create custom, add/edit/delete items)
- ✅ Fill Checklist (create session, record Pass/Fail/N/A/Comment per checkpoint)
- 📎 Attachments (upload supporting docs, delete unwanted)
- 📦 Export Pack (download DOCX or ZIP + attachments)
- 🔧 Legacy Pack (CSV-template → file-copy pipeline)
- Overview tab (session stats, completion %)

**Key User Actions:**
- Browse/clone built-in or custom templates
- Create custom template with checkpoint items (category, type, description)
- Create fill session from template (select area/system)
- Record result per checkpoint (Pass/Fail/N/A/Comment + measured value)
- Attach supporting docs (markups, certs, photos)
- Export DOCX (checklist only) or ZIP (checklist + attachments)
- Record refrigerant info (type, charge kg)

**Data:**
- Commissioning templates (name, category, checkpoint items list)
- Checkpoint items (category: pre_comm/mechanical/electrical/controls/performance/safety/certificates/general; type, description)
- Fill sessions (session_id, area_or_system, template_id, status: active/complete, total_items, filled_count)
- Session results (checkpoint_id, result: Pass/Fail/N/A/Comment, measured_value, comment)
- Session attachments (filename, upload_category, content)

**Notable Features:**
- Built-in HVAC templates (8 categories, 40+ item types)
- Session overview (completion % per session + overall stats)
- DOCX export (results formatted in structured sections)
- ZIP pack (preserves original filenames, `_N` suffix for collisions)
- Refrigerant recording (type + kg in audit payload)
- Status badges (Complete / % filled)

---

## 6. Procurement Planner

**File:** `src/ui/procurement.py` | **Nav Label:** Procurement Planner

**Purpose:** Model lead times, deposits, delivery claims, cashflow to identify negative-window risks.

**Sections:**
- Step 1: Procurement items (editable grid, add/edit/remove)
- Step 2: Cashflow events (grid for inflows/outflows)
- Step 3: Analysis window (optional date range, auto-derived default)
- Step 4: Mitigation (risk table, Plotly cashflow chart, AI draft)

**Key User Actions:**
- Add/edit/remove items (tag, lead_days, need_date, deposit %, delivery %, buffer_days, cost)
- Add/edit/remove events (date, amount, type: inflow/outflow, note)
- Adjust analysis window (or auto-detect)
- Run planner (compute order dates, cashflow series, negative windows)
- Generate mitigation draft (AI: cashflow mitigation plan)

**Data:**
- Procurement items (tag, lead_days, need_date, deposit_pct, delivery_pct, buffer_days, total_cost)
- Cashflow events (date, amount, type, note)
- Plan result (items + order dates, cashflow per day, negative windows with shortfall + duration)
- Last plan in audit_service payload (no DB rows; `plan()` is pure compute)

**Notable Features:**
- Lead time = calendar days (supplier quote); buffer = business days (contingency)
- Negative window detection (zero balance period, shortfall amount + duration)
- Plotly interactive cashflow chart (per-day balance, date range, stacked flows)
- Risk badges on items (red for negative window overlap)
- AUD formatting all figures + 'business days exclude weekends' footer
- M–F only business calendar (NSW holidays deferred to P2)

---

## 7. Equipment Schedule

**File:** `src/ui/equipment.py` | **Nav Label:** Equipment Schedule

**Purpose:** Maintain HVAC equipment tags, normalize supplier schedules, inspect linked RFIs/defects.

**Sections:**
- Page header (Equipment tag command board)
- Toolbar (Import CSV, Add row, Download CSV)
- Editable grid (st.data_editor, num_rows=dynamic, upsert on tag)
- Linked records panel (RFIs + defects for selected tag)

**Key User Actions:**
- Import equipment CSV (case-insensitive headers, whitespace-tolerant)
- Add row (prepopulated defaults)
- Edit inline (tag, type, mfr, model, serial, location, duty, capacity_kw, refrigerant, charge_kg)
- Delete rows
- Download grid as CSV
- Save (calls `equipment_service.import_schedule()`, upsert on tag, audit event)

**Data:**
- Equipment items (tag, type, manufacturer, model, serial_no, location, duty_description, capacity_kw, refrigerant_type, refrigerant_charge_kg)
- Linked RFIs & defects (read-only reference panel)
- Import status (unknown columns, new/update counts)

**Notable Features:**
- Upsert by tag key (same tag updates row, preserves audit trail)
- CSV import with unknown-column tolerance (supplier schedule compatibility)
- Editable grid with dynamic row addition
- Tag 360 drawer integration
- Background equipment fact indexing from Register uploads

---

## 8. Equipment Document Search

**File:** `src/ui/equipment_documents.py` | **Nav Label:** Equipment Document Search

**Purpose:** Search HVAC tags across documents, view extracted facts, flag non-corroborating values, set canonical project truth.

**Sections:**
- Page header (Equipment evidence search)
- Summary stats (tags matched, documents, facts, conflict flags, open conflicts)
- Equipment tag picker (regex filter by name)
- Equipment type filter (AHU, FCU, VAV, Fan, Pump, Damper, Humidifier, Controls/BMS)
- Fact table (grouped tag → attributes → documents, corroboration flags)
- Open conflicts panel (Resolve/Dismiss forms)
- Set canonical form (dropdown selector)

**Key User Actions:**
- Search/filter by tag (regex picker)
- Filter by type
- Review extracted facts per tag across documents
- Flag non-corroborating values (different airflow, conflicting attributes)
- Resolve conflict (set canonical project truth, emit EQUIPMENT_CANONICAL_SET audit)
- Dismiss conflict (not a conflict, emit EQUIPMENT_CONFLICT_SCAN with action=dismiss)

**Data:**
- Equipment facts (tag, attribute: airflow/flow_type/power/capacity, value, document_id, confidence)
- Conflict records (tag+attribute, conflicting_values list, status: open/resolved/dismissed)
- Canonical values (tag+attribute, canonical_value, approved_by, approved_at)
- Documents with evidence (document_id, name, upload_date)

**Notable Features:**
- Auto-indexed from Register uploads during document save
- HVAC-tagged equipment only (no random values from BMS notes)
- Conflict flagging for mismatched values (e.g., 10 L/S vs 12 L/S)
- Canonical Truth Hub (resolve → set project truth, accessible in tag reconciliation + compare review)
- Canonical column shows approved value when conflict resolved

---

## 9. RFIs

**File:** `src/ui/rfis.py` | **Nav Label:** RFIs

**Purpose:** Raise, triage, close RFIs with due-date pressure, equipment/drawing context, AI draft assistance.

**Sections:**
- Page header (Query control board)
- Summary (Open, Answered, Overdue, Closed counts; Linked count)
- Filters (status, due date, actor, linked equipment)
- RFI list table (ID, status badge, due_date, equipment, raised_by, assigned_to)
- Create/edit form (title, description, due_date, equipment, drawing_ref, assigned_to)
- AI: RFI draft panel

**Key User Actions:**
- Create RFI (title, description, due_date, equipment tag, drawing ref, assigned to)
- Change status (Open → In Progress → Answered → Closed)
- Edit metadata (due_date, assignment, priority)
- Assign to person (equipment_tag_picker + person_picker)
- Generate AI RFI draft (reads context, generates query text)

**Data:**
- RFIs (rfi_id, title, description, status, due_date, related_equipment_tag, related_drawing_id, raised_by, assigned_to, created_at, closed_date)
- Status options (Open, In Progress, Answered, Closed)
- Linked equipment/drawing context
- Overdue detection (due_date < today, status != Closed)

**Notable Features:**
- Due-date pressure highlighting (overdue RFIs red)
- Equipment tag + person pickers for assignment
- Status badges (warning/info/success color coding)
- Draft-only AI RFI generation (never auto-saves)
- Overdue count in home KPI + Review Queue (attention items)

---

## 10. Defects

**File:** `src/ui/defects.py` | **Nav Label:** Defects

**Purpose:** Capture site defects, track severity, attach evidence photos, draft resolution notes without bypassing review.

**Sections:**
- Page header (Punch-list control board)
- Summary (Open, High/Critical, With photos, Linked to equipment)
- Filters (status, severity, equipment tag)
- Defect list table (ID, Status, Severity, Location, Reported by, Closed by)
- Create/edit form (title, severity, location, equipment tag, photo upload, description)
- AI: resolution notes draft panel

**Key User Actions:**
- Create defect (title, severity, location, equipment tag, photo, description, owner)
- Upload photo (managed copy to `data/projects/{id}/defect_photos/{id}_{filename}`)
- Change status (Open → In Progress → Closed)
- Set severity (Low, Medium, High, Critical)
- Edit metadata (description, location, severity, close target date)
- Generate AI resolution notes draft (reads context, drafts closure summary)

**Data:**
- Defects (defect_id, title, severity, status, location, equipment_tag, photo_path, created_at, closed_date, closed_by, description)
- Severity (Low, Medium, High, Critical)
- Status (Open, In Progress, Closed)
- Managed photo paths (copied from source, stored in project folder)

**Notable Features:**
- Photo as managed copy (not moved, stays in project structure)
- Severity color coding (critical/high red, medium orange, low gray)
- Equipment tag link for cross-reference
- Status badges (warning/info/success)
- Draft-only AI resolution notes
- High/Critical count in home KPI + Review Queue (attention items)

---

## 11. Action Register

**File:** `src/ui/actions.py` | **Nav Label:** Action Register

**Purpose:** Bridge document control to scheduling: convert changes/RFIs/defects/procurement into owned work items.

**Sections:**
- Page header (Work item control board)
- Create form (title, trade, priority, status, assigned_to, due_date, source traceability)
- Action list table (ID, Title, Trade, Priority, Status, Due date, Owner)
- Edit detail panel (all metadata + source reference links)

**Key User Actions:**
- Create action (title, trade: Mechanical/Electrical/Hydraulic/Fire/Controls/Commissioning/Procurement/Other, priority: Critical/High/Medium/Low, status: Open/In Progress/Done/Cancelled, due_date, assigned_to)
- Batch create from Compare AI panel (review + approve subset)
- Edit action (update all metadata)
- Change status (Open → In Progress → Done/Cancelled)
- Assign to person (person_picker)
- Set source reference (source_compare_id, source_document_id, source_rfi_id, source_defect_id)

**Data:**
- Actions (action_id, title, trade, priority, status, assigned_to, due_date, source_compare_id, source_document_id, created_at)
- Priority (Critical, High, Medium, Low)
- Status (Open, In Progress, Done, Cancelled)
- Trade (8 options for construction classification)

**Notable Features:**
- Source traceability (FK back to Compare, Document, RFI, or Defect)
- Deep-link from source pages with prefill (Compare AI → approve + save directly)
- Status + priority badges + color coding
- Person picker integration
- Action count in home KPI (Open Actions tile)
- Past-due detection for Review Queue (attention items)

---

## 12. Review Queue

**File:** `src/ui/review_queue.py` | **Nav Label:** Review Queue

**Purpose:** Aggregated attention items: equipment conflicts, overdue RFIs, critical/high defects, past-due actions.

**Sections:**
- Page header (Needs attention)
- Attention items list (read-only, never writes)
- Row excerpt (category, severity, source page link, item ID)
- Dismiss/Snooze controls (session state)

**Key User Actions:**
- Click row to navigate to source page (equipment_documents/RFIs/Defects/actions)
- Dismiss item (removes from visible list for session)
- Snooze item (until selected date)

**Data:**
- Attention items (open equipment conflicts, overdue RFIs, critical/high defects, past-due actions)
- Item ID, category, severity, description, page jump link

**Notable Features:**
- Read-only aggregation (never writes)
- Deep-link navigation with prefill
- Session-state dismiss/snooze (not persisted)
- Item count in home KPI (Needs Attention tile)
- Excerpt preview (first 200 chars or auto-generated label)

---

## 13. Project Timeline

**File:** `src/ui/timeline.py` | **Nav Label:** Project Timeline

**Purpose:** Multi-team Gantt scheduling with task/milestone/delivery/bottleneck types, per-task checklists, AI schedule risk analysis.

**Sections:**
- Page header (Timeline scheduling cockpit)
- Timeline selector (list of named timelines, create new)
- Gantt chart (interactive Plotly, color-coded by trade/status/priority)
- Task list (flat or tree, edit inline or form)
- Task detail panel (type, trade, priority, dates, status, checklists, blocking notes)
- AI: schedule impact predictor panel

**Key User Actions:**
- Create timeline (name, description)
- Add task (title, type: task/milestone/delivery/bottleneck, start/end dates, trade, priority, location, status)
- Edit task (update metadata)
- Delete task
- Add checklist item to task (description, status: Not Started/In Progress/Done/Blocked)
- Update task status (Not Started → In Progress → Done/Blocked)
- Record bottleneck + lift date
- Generate AI schedule risk analysis (reads context, drafts risk/mitigation)

**Data:**
- Timelines (timeline_id, project_id, name, description)
- Timeline tasks (task_id, timeline_id, title, type, start_date, end_date, trade, priority, status, location, blocking_reason, lift_date)
- Task checklists (checklist_item, description, status, task_id)
- Gantt data (title, dates, color by trade, critical path)

**Notable Features:**
- Multiple named timelines per project (Install Team, Commissioning Team, etc.)
- Task types (task: work, milestone: delivery point, delivery: goods, bottleneck: blocked)
- Interactive Plotly Gantt (zoom, hover, color legend by trade)
- Per-task checklist (drill-down to steps, track completion %)
- Bottleneck tracking (reason + lift date)
- Draft-only AI schedule risk analysis (no auto-save)

---

## 14. Tender Quote Review

**File:** `src/ui/tender.py` | **Nav Label:** Tender Quote Review

**Purpose:** Scope allowance checklist generation from text/docs, then AI supplier quote comparison.

**Sections:**
- Page header (Commercial scope comparison cockpit)
- Scope tab (paste text OR upload document)
- AI allowance checklist panel (auto-generated checklist)
- Supplier quotes tab (add suppliers + line items)
- AI tender quote compliance panel (recommends, scores, flags gaps)

**Key User Actions:**
- Paste or upload scope (text extract up to 10k chars)
- Generate AI allowance checklist (scope → structured line items)
- Add supplier (name, contact, commercial terms)
- Add supplier quote line items (description, unit, qty, unit_price, total)
- Generate AI tender comparison (compares, scores compliance, recommends)

**Data:**
- Scope text (pasted or extracted from PDF/DOCX/image)
- AI-generated allowance checklist (work item, description, unit, quantity, cost, remarks)
- Supplier quotes (supplier_name, contact, line items)
- AI comparison output (per-supplier compliance score, gap flags, recommendation)

**Notable Features:**
- Dual-input scope (text paste or document upload with auto-extract)
- 10k char limit (same as Register analysis)
- AI allowance checklist generation (scope → line items + estimated costs)
- Multi-supplier comparison (side-by-side, AI scoring, gap detection)
- Draft-only contract (no auto-approval or send)
- No auto-save of scope or quotes

---

## 15. Local AI Assistant

**File:** `src/ui/ai_assistant.py` | **Nav Label:** Local AI Assistant

**Purpose:** Dedicated cockpit for local Gemma Q&A, Ollama readiness, context-grounded project health.

**Sections:**
- Page header (Draft-only project intelligence cockpit)
- Ollama status block (reachability check, setup commands if unavailable)
- Context summary (stats on Register, RFIs, Defects, Actions)
- AI: project health summary panel (larger than embedded)
- Evidence section (collapsible, context fed to AI)

**Key User Actions:**
- Check Ollama status (reachability ping, setup instructions if offline)
- Generate project health summary (reads 30s-cached snapshot, drafts status)
- Expand evidence section (view context before generation)

**Data:**
- Project snapshot (registers, RFIs, defects, actions, audit events)
- Ollama status (reachable/unreachable, model availability)
- AI model config (LOCAL_AI_MODEL env, defaults gemma4:e4b or gemma3:4b fallback)

**Notable Features:**
- Full-page AI cockpit (vs embedded panels)
- Ollama reachability cached 30s (P1-A perf)
- Setup commands shown if offline
- Context cockpit section + embedded panel with show_status=False (no duplicate warning)
- Snapshot 30s cache per page load
- Draft-only contract (never saves, logs ai_assist audit rows)

---

## 16. Project Knowledge Chat

**File:** `src/ui/project_knowledge.py` | **Nav Label:** Project Knowledge Chat

**Purpose:** Freeform local-AI Q&A over searched project evidence, citations, draft answers.

**Sections:**
- Page header (Evidence-grounded project Q&A)
- Search/chat mode toggle (Search-only or AI answer mode)
- Mode summary (DocSync indexed, project files on/off, AI ready/unavailable)
- Question input box
- Evidence panel (retrieved facts with source, date, category)
- AI answer panel (citations [K#] linked to evidence)
- Weekly Check-In tab (reviewed notes, AI draft Q/S/R)

**Key User Actions:**
- Toggle include_project_files (optional scan of project base folder)
- Type question
- Search (retrieves from Register, RFIs, Defects, Equipment, Audit)
- Generate AI answer (reads evidence, drafts cited response)
- Save weekly check-in notes (markdown, auto-fed to evidence)
- AI draft Q/S/R from notes (editable before save)

**Data:**
- Project knowledge base (Register, RFI summaries, Defect details, Equipment facts, Audit explanations, optional file scans)
- Retrieved evidence (fact, source_type: document/rfi/defect/equipment/audit, source_id, date)
- AI answer (citations [K1]/[K2] linked to evidence)
- Weekly notes (YYYY-MM-DD.md, markdown per project)

**Notable Features:**
- Full-text search over indexed DocSync records (BM25 ranking)
- [K#] citation links to source evidence
- Search-only mode when Ollama unavailable
- Optional project file scan (capped, supported types)
- Weekly Check-In subtab (Markdown notes + AI draft Q/S/R)
- Draft-only contract (logs ai_assist rows, no writes)
- Weekly notes auto-fed into evidence pool (for future Q&A)

---

## 17. Audit Log

**File:** `src/ui/audit.py` | **Nav Label:** Audit Log

**Purpose:** Immutable governance ledger: uploads, approvals, exports, rollbacks, AI assists with reviewer context.

**Sections:**
- Page header (Governance event console)
- Preset filters (AI assists, Approvals/exports, Rollbacks, Clear)
- Filter toolbar (event type multi-select, date range, free-text actor)
- Summary stats (filtered count, AI assists, approvals, rollbacks, unique actors, latest timestamp)
- Event table (reverse-chronological: Event type, When, Actor, Summary, Correlation ID)
- Row detail expander (JSON payload pretty-printed)
- AI: audit timeline explainer panel (draft-only narrative)

**Key User Actions:**
- Filter by event type (multi-select)
- Filter by date range (date picker)
- Search actor (free-text)
- Click preset filter buttons (AI assists/Approvals/Rollbacks)
- Expand row detail (show full JSON)
- Generate AI timeline explainer (reads events, drafts narrative)

**Data:**
- Audit events (event_id, project_id, event_type: 25+ types, actor, occurred_at, payload JSON, correlation_id)
- Event types (project_create, document_upload, tag_approve, pack_generate, compare_export, rollback, ai_assist, etc.)
- Summary payloads (event-specific: project name, filename, compare_id, run_id, pack_id)
- AI assist payloads (task, model, context_keys, context_counts; no prompt/response)

**Notable Features:**
- Preset filter buttons (AI assists, Approvals, Rollbacks, Clear all)
- Reverse-chronological (newest first)
- Correlation ID for tracing related events (audit_id shared)
- Compact summary field (not full JSON in table)
- AI assist detail shows Context fed to AI summary (context_keys + counts) before raw payload
- Draft-only AI timeline explainer (reads recent 10 events, drafts narrative)
- Governance sensitivity filtering (tag_approve, pack_generate, compare_export, rollback)

---

## Summary Statistics

| Metric | Value |
|--------|-------|
| **Total Pages** | 17 |
| **File Type** | Python Streamlit UI modules |
| **AI-Integrated Pages** | 12 (Home, Compare, Tags, Equipment, RFIs, Defects, Commissioning, Procurement, Tender, Local AI Assistant, Project Knowledge, Audit) |
| **Read-Only Pages** | 2 (Review Queue, Audit Log) |
| **Transactional Pages** | 13 (Create/edit/delete/status updates) |
| **Key Domains** | Project management, Document control, Commissioning, Procurement, Governance |
| **Primary User Actions** | Create, Edit, Delete, Filter, Search, Export, Generate (AI drafts), Approve, Dismiss, Snooze |
| **Common Patterns** | Filters, Status badges, Person pickers, Equipment tag pickers, Date range selectors, Editable grids, Draft-only AI panels |

