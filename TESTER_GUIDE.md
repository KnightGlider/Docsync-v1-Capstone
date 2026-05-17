# DocSync Scheduler — Tester Guide

**Purpose:** Complete data model, status enums, constraints, and business rules for product testers.

**Date:** 2026-05-17  
**App:** DocSync Scheduler (Streamlit HVAC construction document management)

---

## 1. Status Enums

All status values are database CHECK constraints; invalid values are rejected at the database layer.

### DocStatus (Document)
- **Draft** — created but not ready for issue
- **For Review** — pending internal review
- **Issued** — released to construction site
- **For Construction** — actively in use on-site
- **Superseded** — replaced by a newer document (auto-set on upload into same placeholder)
- **Void** — obsolete; manually marked (soft-delete)

### RFIStatus (Request for Information)
- **Open** — raised, awaiting response
- **In Progress** — response in preparation
- **Closed** — response provided and accepted

### DefectStatus (Site Defect)
- **Open** — reported, unresolved
- **In Progress** — being remediated
- **Closed** — fixed and verified

### ActionStatus (Action Register)
- **Open** — created, not started
- **In Progress** — work underway
- **Done** — completed
- **Cancelled** — no longer required

### Priority & Severity (RFI, Defect, Action)
- **Low**, **Medium**, **High**, **Critical** — all four levels valid
- Severity applies to defects; Priority applies to RFIs and actions

### EquipmentConflictStatus
- **open** — conflict detected, awaiting engineer decision
- **resolved** — engineer set a canonical value; conflict marked closed
- **dismissed** — engineer reviewed and accepted the variance; conflict marked closed

### TaskStatus & TaskType (Timeline)
**TaskStatus:**
- **Not Started**, **In Progress**, **Done**, **Blocked**

**TaskType:**
- **task** — work item
- **milestone** — key date marker
- **delivery** — product/phase completion
- **bottleneck** — dependency blocker

### TextDiffStatus (Compare)
- **completed** — PDF text extraction succeeded
- **skipped** — PDF was scanned/image-only; OCR not available
- **failed** — extraction error (corrupted PDF, etc)

### CashflowType (Procurement)
- **inflow** — money in (advance payments, credits)
- **outflow** — money out (supplier invoices)

---

## 2. Key Domain Models (Pydantic DTOs)

### Project
**Fields:**
- `project_id` (str, PK) — UUID
- `name` (str, 1–120 chars, UNIQUE) — project name
- `base_path` (str) — root directory path (typically `data/projects/{project_id}`)
- `client` (str, optional) — client organisation
- `head_contractor` (str, optional) — main contractor
- `package_code` (str, optional) — delivery package ID
- `created_at`, `updated_at` (datetime, ISO-8601 UTC)

**Constraints:**
- Project name is unique across all projects
- Deleting a project cascades to all related documents, RFIs, defects, equipment, audit records

### Document
**Fields:**
- `document_id` (str, PK) — UUID
- `project_id` (str, FK) — parent project
- `series_id` (str, FK, optional) — document series (e.g., "Drawings", "Specifications")
- `placeholder_id` (str, optional) — living document slot; only one document can be "current" per placeholder
- `family_id` (str, optional) — document family (e.g., all revisions of "HVAC Schematic" share a family)
- `title` (str, optional) — human-readable document title (usually parsed or user-set)
- `filename` (str, NOT NULL) — original upload filename
- `stored_path` (str, NOT NULL) — managed path: `data/projects/{project_id}/uploads/{document_id}_{filename}`
- `level` (str, optional) — building level (L1, L02, LG, LB1, LM, LR, LRF, etc.)
- `discipline` (str, optional) — trade discipline (HVAC, MECH, ELEC, FIRE, ARCH, STRUCT, CIVIL, COMMS, BMS, CTRL, PLUMB)
- `status` (DocStatus) — one of {Draft, For Review, Issued, For Construction, Superseded, Void}
- `current_rev` (str, optional) — document revision (e.g., RevA, RevB1, Rev01)
- `ai_priority` (str, optional) — Low, Medium, High, Critical; assigned by AI document analysis
- `manual_override` (bool) — flag: true if user manually edited any parsed fields (level, discipline, revision, etc.)
- `created_at`, `updated_at` (datetime, ISO-8601 UTC)

**Constraints:**
- Uploading a newer document into the same placeholder auto-sets the previous to Superseded
- Older superseded documents are mirrored to `data/projects/{project_id}/library/superseded/`
- Current documents are mirrored to `data/projects/{project_id}/library/in_use/`

### DocumentSeries
**Fields:**
- `series_id` (str, PK)
- `project_id` (str, FK, CASCADE)
- `parent_series_id` (str, FK, optional) — allows nested series (e.g., Drawings > Architectural > Layouts)
- `name` (str, 1–80 chars) — e.g., "Drawings", "Specifications", "Commissioning"
- `code` (str) — short code for display
- `is_preset` (bool) — true for system-provided series (Drawings, Specifications, etc.); false for user-created
- `trashed_at` (datetime, optional) — NULL = active; ISO-8601 UTC = soft-deleted

**Constraints:**
- Soft-delete via `trashed_at` preserves audit trail
- Hierarchical nesting is supported (parent_series_id)

### DocumentPlaceholder
**Fields:**
- `placeholder_id` (str, PK)
- `project_id` (str, FK, CASCADE)
- `series_id` (str, FK) — which series this placeholder belongs to
- `title` (str, 1–160 chars) — placeholder name (e.g., "HVAC General Arrangement Rev A")
- `family_id` (str, optional, 1–160 chars) — family key for matching uploads
- `current_document_id` (str, FK, optional) — points to the active document in this slot
- `trashed_at` (datetime, optional) — soft-delete marker

**Constraints:**
- Uploading a document that matches this placeholder's `family_id` makes it the new current document
- Previous current document is marked Superseded

### RFI
**Fields:**
- `rfi_id` (str, PK)
- `project_id` (str, FK, CASCADE)
- `rfi_number` (str, NOT NULL) — e.g., "RFI-001"
- `raised_date` (date, optional)
- `raised_by` (str, optional)
- `title` (str, optional)
- `description` (str, optional)
- `status` (RFIStatus) — Open, In Progress, Closed
- `closed_date` (date, optional) — date marked closed
- `closed_by` (str, optional) — who closed it

**Constraints:**
- Closing an RFI sets `closed_date` and `closed_by` atomically
- Status transitions: Open → In Progress → Closed (linear expected, but not enforced)

### Defect
**Fields:**
- `defect_id` (str, PK)
- `project_id` (str, FK, CASCADE)
- `defect_number` (str, NOT NULL) — e.g., "DEF-0042"
- `raised_date` (date, optional)
- `raised_by` (str, optional)
- `title` (str, optional)
- `description` (str, optional)
- `photo_path` (str, optional) — managed photo copy: `data/projects/{project_id}/defect_photos/{defect_id}_{filename}`
- `severity` (Severity) — Low, Medium, High, Critical
- `status` (DefectStatus) — Open, In Progress, Closed
- `closed_date` (date, optional)
- `closed_by` (str, optional)
- `resolution_notes` (str, optional)

**Constraints:**
- Photo files are copied to managed location on defect create; source remains untouched
- Closing sets `closed_date`, `closed_by`, and `resolution_notes` atomically

### ActionItem
**Fields:**
- `action_id` (str, PK)
- `project_id` (str, FK, CASCADE)
- `action_number` (str, NOT NULL) — e.g., "ACT-0012"
- `title` (str, 1–160 chars, NOT NULL)
- `description` (str, optional)
- `source_compare_id` (str, FK, optional) — traces back to a document comparison
- `source_document_id` (str, FK, optional) — traces back to a document
- `status` (ActionStatus) — Open, In Progress, Done, Cancelled
- `priority` (Priority) — Low, Medium, High, Critical
- `assigned_to` (str, optional)
- `due_date` (date, optional)
- `area` (str, optional) — building area/system (e.g., "Level 3 HVAC", "Mechanical Room")
- `created_at`, `updated_at` (datetime, ISO-8601 UTC)

**Constraints:**
- AI-generated actions (from Compare page) carry `source_compare_id` for audit trail
- User can manually set status, assigned_to, due_date

### Equipment
**Fields:**
- `equipment_id` (str, PK)
- `project_id` (str, FK, CASCADE)
- `tag` (str, NOT NULL, UNIQUE per project) — equipment identifier (e.g., AHU-L03-01, CHW-02-04)
- `equipment_type` (str, optional) — e.g., AHU, FCU, pump, valve
- `serial_no` (str, optional)
- `location` (str, optional) — room/area
- `duty_description` (str, optional)
- `capacity_kw` (float, optional) — power/airflow capacity
- `refrigerant_type` (str, optional) — e.g., R410A, R32
- `refrigerant_charge_kg` (float, optional)

**Constraints:**
- `(project_id, tag)` is unique; re-importing updates existing rows in place
- Equipment tags are normalised during import (spaces → hyphens, zero-padded numerics)

### EquipmentConflictRecord
**Fields:**
- `conflict_id` (str, PK)
- `project_id` (str, FK, CASCADE)
- `equipment_tag` (str, NOT NULL)
- `attribute` (str) — field name (e.g., "capacity_kw", "refrigerant_type")
- `detected_at` (datetime, ISO-8601 UTC) — when conflict was identified
- `status` (str) — "open" | "resolved" | "dismissed"
- `resolved_at` (datetime, optional)
- `resolved_by` (str, optional)
- `resolution_note` (str, optional)

**Constraints:**
- Created automatically when two registered documents have conflicting equipment facts
- Engineer resolves by calling `set_canonical_value` (status → resolved) or `dismiss_conflict` (status → dismissed)

### EquipmentCanonicalValue
**Fields:**
- `canonical_id` (str, PK)
- `project_id` (str, FK, CASCADE)
- `equipment_tag` (str, NOT NULL)
- `attribute` (str) — field name (e.g., "capacity_kw")
- `value` (str) — engineer-approved value
- `unit` (str, optional) — e.g., "kW", "kg"
- `set_at` (datetime, ISO-8601 UTC)
- `set_by` (str) — who set it

**Constraints:**
- Upserted when engineer approves a canonical value for a tag+attribute pair
- Setting a canonical value auto-resolves any open conflict for that pair

### CompareRun
**Fields:**
- `compare_id` (str, PK)
- `project_id` (str, FK, CASCADE)
- `left_version_id` (str, FK) — reference to first document version
- `right_version_id` (str, FK) — reference to second document version
- `summary_path` (str, optional) — outputs/compare/{compare_id}/summary.json; persisted so exports can regenerate
- `text_diff_status` (TextDiffStatus) — completed, skipped, failed
- `exported_flag` (bool) — true if export has been generated
- `created_at` (datetime, ISO-8601 UTC)

**Constraints:**
- Cannot compare a document with itself (left_version_id ≠ right_version_id)
- Text extraction failure (corrupted/scanned PDF) sets status=skipped

### Timeline & TimelineTask
**Timeline:**
- `timeline_id` (str, PK)
- `project_id` (str, FK, CASCADE)
- `name` (str) — e.g., "Construction Schedule", "Commissioning Plan"
- `created_at` (datetime, ISO-8601 UTC)

**TimelineTask:**
- `task_id` (str, PK)
- `timeline_id` (str, FK, CASCADE)
- `type` (TaskType) — task, milestone, delivery, bottleneck
- `status` (TaskStatus) — Not Started, In Progress, Done, Blocked
- `title` (str)
- `start_date` (date, optional)
- `end_date` (date, optional)
- `assignee` (str, optional)
- `notes` (str, optional)

**Constraints:**
- Bottleneck tasks block other tasks (blocking relationship stored in notes or separate table)
- Milestone/delivery tasks are typically summary items with no work scope

---

## 3. Database Tables

### Core Tables

| Table | Primary Key | Key Indexes |
|-------|------------|-------------|
| **projects** | project_id | uq_projects_name |
| **document_series** | series_id | ix_document_series_project, ix_document_series_parent |
| **documents** | document_id | ix_documents_project, ix_documents_family, ix_documents_project_discipline, ix_documents_project_status |
| **document_placeholders** | placeholder_id | (none indexed) |
| **document_versions** | version_id | (none indexed) |
| **rfis** | rfi_id | ix_rfis_project |
| **defects** | defect_id | ix_defects_project |
| **action_items** | action_id | ix_action_items_project |
| **equipment_schedule** | equipment_id | ix_equipment_project, ix_equipment_document_facts_tag_document |
| **equipment_document_facts** | fact_id | ix_equipment_document_facts (auto from design) |
| **equipment_conflict_records** | conflict_id | (on project_id, equipment_tag) |
| **equipment_canonical_values** | canonical_id | (on project_id, equipment_tag) |
| **compare_runs** | compare_id | (none indexed) |
| **tag_runs** | tag_run_id | (none indexed) |
| **audit_events** | audit_id | ix_audit_project_time, ix_audit_events_project_type |
| **timelines** | timeline_id | (none indexed) |
| **timeline_tasks** | task_id | (none indexed) |
| **task_checklist_items** | checklist_id | (none indexed) |

**Cascade Rules:**
- Deleting a project cascades to all related records (documents, RFIs, defects, actions, equipment, timelines, audit events)
- Deleting a series cascades to placeholders and documents in that series

---

## 4. Filename Parsing Rules

The parser extracts structured metadata from document filenames without user input.

### Extracted Fields
1. **level** — building level
2. **discipline** — trade (HVAC, electrical, etc.)
3. **revision** — document revision
4. **title** — document name (remaining tokens)
5. **family_id_suggested** — filename stem minus revision (for grouping versions)
6. **issue_date** — drawing date (YYYY-MM-DD)
7. **equipment_tag** — HVAC equipment reference (AHU-L03-01, etc.)

### Pattern Recognition

**Level Patterns** (case-insensitive):
- `L1`, `L02`, `L10` — numeric floors
- `LG` or `GF` — ground floor
- `B`, `B1`, `B2` — basement
- `M` — mezzanine
- `R` — roof
- `RF` — roof floor
- Variants: `LEVEL`, `LVL` with optional space/hyphen

**Revision Patterns:**
- `RevA`, `RevB`, `RevC` — letter-based
- `Rev01`, `Rev02`, `Rev1`, `Rev2` — numeric
- `Rev A`, `Revision B` — spaced forms normalized to RevA, RevB
- `[A]`, `(L)` — bracket-enclosed (extracted for equipment context)
- `R1`, `RA`, `RB` — shorthand converted to RevA, RevB, Rev1

**Discipline Patterns** (any case, stop at first match):
- HVAC, MECH, MECHANICAL, ELEC, ELECTRICAL, HYD, HYDRAULIC, FIRE, FP, ARCH, ARCHITECTURAL, STRUCT, STRUCTURAL, CIVIL, COMMS, BMS, CTRL, PLUMB, PLUMBING

**Equipment Tag Pattern:**
- Format: `[A-Z]{2,5}-L?\d{1,3}-\d{1,3}` (case-insensitive input, stored uppercase)
- Examples: `AHU-L03-01`, `CHW-02-04`, `FCU-LG-12`
- Extracted before tokenisation so hyphens don't split the tag

**Issue Date Pattern:**
- ISO-8601: `YYYY-MM-DD`
- Extracted before tokenisation to preserve hyphens

### Confidence Levels
- **high** — revision + (level OR discipline) recognized
- **medium** — at least one structured field recognized
- **low** — only title could be derived
- **none** — empty or unparseable input

### Examples
| Filename | Level | Discipline | Revision | Title | Confidence |
|----------|-------|-----------|----------|-------|------------|
| `HVAC-L03-Rev-A-General-Arrangement.pdf` | L03 | HVAC | RevA | General Arrangement | high |
| `11011-Electrical-Schematic.pdf` | (none) | ELEC | (none) | 11011 Electrical Schematic | medium |
| `2026-03-15-AHU-L01-01-Spec.pdf` | L01 | (none) | (none) | AHU Spec | medium |
| `MyDrawing[B].pdf` | (none) | (none) | RevB | MyDrawing | low |

---

## 5. Tag Normalisation Rules

Applied during Tag Reconciliation to standardise equipment tags from multiple sources (CSVs, PDFs, etc.).

### Deterministic Pipeline (6 steps)

1. **TRIM** — strip leading/trailing whitespace
2. **COLLAPSE_WHITESPACE** — internal `\s+` becomes single space
3. **NORMALIZE_SEPARATOR** — underscore, space, internal dot → hyphen (trailing punctuation preserved for step 6)
4. **UPPER** — convert to uppercase
5. **ZERO_PAD** — numeric suffixes < pad_width (default 2) zero-padded (e.g., `1` → `01`)
6. **STRIP_TRAILING_PUNCT** — remove trailing `.`, `,`, `;`, `:`, `!`, `?`

### Examples
| Input | Output | Rules Applied |
|-------|--------|------------------|
| `ahu l03 01` | `AHU-L03-01` | collapse_whitespace, normalize_separator, upper, zero_pad |
| `AHU_L03_01` | `AHU-L03-01` | normalize_separator, zero_pad |
| `ahu.l03.01` | `AHU-L03-01` | normalize_separator, upper, zero_pad |
| `AHU L03 1` | `AHU-L03-01` | collapse_whitespace, normalize_separator, upper, zero_pad |
| `AHU-L03-01.` | `AHU-L03-01` | strip_trailing_punct |

### Fuzzy Matching
- After normalisation, tags are scored against each other using **rapidfuzz** (Jaro-Winkler)
- Default similarity threshold: **0.88** (80–100% match required)
- Each suggestion tracks which sources had the tag: `sources_present = {source_a: true, source_b: true, source_c: false}`

### Source Tracking
- Users reconcile from up to 3 sources (labeled A, B, C):
  - CSV uploads (Register page)
  - Register equipment facts (from prior indexed documents)
  - Pre-loaded defaults (seed data for demo mode)
- Each mapping tracks presence to help users disambiguate: "both A and B have AHU-L03-01; only C has AHU-L3-1" → suggest normalise C to match consensus

---

## 6. Configuration & Environment Variables

All env vars are read at startup by `src/config.py:load_settings()`. No `.env` file required; all have sensible defaults.

### Path Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `DATA_DIR` | `data` | Root for project data, uploads, defect photos |
| `DB_PATH` | `data/db/docsync.sqlite` | SQLite database file |
| `OUTPUTS_DIR` | `outputs` | Root for exports (compares, packs, procurement, etc.) |

### Runtime & Logging

| Variable | Default | Description |
|----------|---------|-------------|
| `APP_ENV` | `local` | Environment (local, staging, prod); affects log output verbosity |
| `DEFAULT_ACTOR` | `local_user` | Actor name stamped on audit events |
| `LOG_LEVEL` | `INFO` | Logging level: DEBUG, INFO, WARNING, ERROR |
| `BUSINESS_CALENDAR_COUNTRY` | `AU` | Business calendar (M–F only in MVP; NSW holidays deferred) |

### Local AI (Ollama)

| Variable | Default | Description |
|----------|---------|-------------|
| `LOCAL_AI_ENABLED` | `false` | Enable/disable Ollama integration (0/1, true/false, yes/no, on/off) |
| `LOCAL_AI_BASE_URL` | `http://localhost:11434` | Ollama server endpoint |
| `LOCAL_AI_MODEL` | `gemma4:e4b` | Default model; fallback: `gemma3:4b` |
| `LOCAL_AI_TIMEOUT_SECONDS` | `45` | API timeout in seconds |

### AI Backend Selection

| Variable | Default | Description |
|----------|---------|-------------|
| `AI_BACKEND` | `ollama` | Selected backend: `ollama`, `anthropic`, `gemini` |
| `ANTHROPIC_API_KEY` | (empty) | Claude API key; enables Claude backend if set |
| `ANTHROPIC_MODEL` | `claude-opus-4-7` | Claude model to use |
| `GEMINI_API_KEY` | (empty) | Google Gemini API key; enables Gemini backend if set |
| `GEMINI_MODEL` | `gemini-1.5-flash` | Gemini model to use |

### Demo Mode

| Variable | Default | Description |
|----------|---------|-------------|
| `DEMO_MODE` | `false` | Pre-seed sample project with drawings, RFIs, defects, equipment, timelines (idempotent; won't overwrite existing data) |

---

## 7. AU Locale Rules

All dates and currencies conform to Australian English conventions.

### Date Format
- **Display:** `dd/mm/yyyy` (e.g., 15/05/2026)
- **Storage:** ISO-8601 UTC (`YYYY-MM-ddTHH:MM:SSZ`)
- **Business calendar:** Monday–Friday, no NSW holidays (MVP only)

### Currency Format
- **Display:** `$ AUD` with comma thousands separator (e.g., $1,234.56)
- **No cents trailing zeros:** $100 not $100.00
- **Negative:** `($50.00)` in some contexts

### Timezone
- **Internal:** All timestamps stored as UTC ISO-8601
- **Display:** Currently displays UTC; conversion to Sydney time (AEST/AEDT) noted in CLAUDE.md as deferred pending spec clarification on daylight saving
- **Note:** Tests use UTC throughout

### Spelling
- AU English: organisation, colour, capitalisation, favour, etc.
- Enforced in Gemma system prompt to prevent US spellings in AI-generated content

---

## 8. Business Rules & Constraints

### Audit-First Pattern
Every state-changing operation (create, update, delete, approve, rollback) emits an audit event in the **same transaction** so all rows roll back atomically on failure.

Example flow for tagging a document:
1. Service receives tag update request
2. Service begins transaction
3. Document row updated with new tag
4. Audit event inserted with operation metadata
5. **Commit**: both rows succeed or both fail

### Document Lifecycle & Supersession
1. User uploads a document → status = Draft
2. User marks it "Issued" → status = Issued
3. User uploads a newer version into the **same placeholder** → old document auto-marked Superseded
4. New document is mirrored to `data/projects/{project_id}/library/in_use/{series}/{placeholder_family}/`
5. Old document is mirrored to `data/projects/{project_id}/library/superseded/{iso-8601-timestamp}/`

### Equipment Conflict Detection & Resolution
1. When registering a document, parser extracts equipment facts (tag, attribute, value, unit, source text)
2. `register_service.save_equipment_facts_for_document()` calls `canonical_equipment_service.scan_conflicts()`
3. If a fact conflicts with a prior fact (same tag+attribute, different value), a **conflict_record** is created with status=open
4. Engineer can then:
   - **Resolve:** call `set_canonical_value(tag, attribute, approved_value)` → creates/updates `equipment_canonical_values` row, marks conflict resolved
   - **Dismiss:** call `dismiss_conflict(conflict_id)` → marks conflict dismissed, accepts the variance

### Tag Reconciliation & Approval
1. User uploads up to 3 CSVs (sources A, B, C) or selects registered equipment facts
2. `tag_service.reconcile()` normalises tags and suggests mappings via rapidfuzz
3. **Dry-run:** user reviews suggestions; service returns result but writes **no files**
4. **Approve:** user selects approved mappings → `tag_service.approve()` calls:
   - `tag_runs` insert with approved mappings
   - `TagOutputs/` folder created: `outputs/tags/{tag_run_id}/approved.json`
   - Snapshot of prior outputs saved to `outputs/snapshots/{iso-8601-utc}/` (for rollback)
   - Audit event `tag_approve` emitted
5. **Rollback:** `audit_service.rollback(workflow_type=tag_reconciliation, target_run_id=...)` restores prior snapshot and marks run deleted

### Commissioning Pack Generation
1. User selects a checklist template and attaches supporting documents
2. `commissioning_service.build_pack()` calls:
   - Template items merged with user attachments
   - Missing items (from checklist, not provided) flagged
   - Merged PDF generated (if requested)
   - `outputs/packs/{pack_id}/manifest.json` written (list of items + file paths)
   - Audit event `pack_generate` emitted
3. **Rollback:** snapshots live files, clears `outputs/packs/{pack_id}/`, logs `rollback` audit event

### Compare & Change Analysis
1. User selects two document versions → Compare page
2. `compare_service.compare()` extracts text from both PDFs (if readable)
3. `outputs/compare/{compare_id}/summary.json` created with:
   - Metadata diffs (title, discipline, revision changes)
   - Text-diff status (completed, skipped, failed)
   - Equipment airflow comparison table (if HVAC documents)
   - Full text excerpts for user review
4. **Export:** `compare_service.export_compare()` generates HTML + CSV from summary.json (reusable without re-extracting)
5. AI analysis: `ai_workflow_service.change_summary()` feeds equipment comparison + context to Gemma; returns draft advisory notes (draft-only; no writes)

### Procurement Planning
- `procurement_service.plan()` is **pure compute + audit**, no persistence
- User provides items (name, lead_days, need_date, cost, deposit/delivery pcts) + cashflow events
- Service calculates order_by_date based on: `need_date - lead_days - buffer_days` (lead_days = calendar, buffer_days = business days per AU calendar)
- Returns `ProcurementPlanResult` with item schedules, cashflow series, negative-window alerts
- User can review but must approve manually via separate UI action to persist (not yet implemented; deferred per CLAUDE.md)

### AI Assistance (Draft-Only Contract)
All AI-generated content (suggestions, summaries, questions, action drafts) is **draft-only and never auto-writes records**:
- User presses **Generate** button
- Service calls Ollama/Claude/Gemini with context (project snapshot, selected documents, prior audit events, etc.)
- Response is displayed in read-only or editable panel
- Audit event `ai_assist` emitted with lightweight metadata: `task`, `model`, `context_keys`, `context_counts` (full prompts/responses NOT stored)
- User manually approves and saves any record (action, RFI, etc.)

### Soft-Delete (Reversibility)
Series, placeholders, and documents use `trashed_at` column:
- NULL = active
- ISO-8601 UTC timestamp = soft-deleted, hidden from UI by default, restorable
- Full audit trail preserved; no data loss

### Stored Path Conventions
- **Documents:** `data/projects/{project_id}/uploads/{document_id}_{filename}`
- **Defect photos:** `data/projects/{project_id}/defect_photos/{defect_id}_{filename}`
- **Commissioning packs:** `outputs/packs/{pack_id}/`
- **Pack manifests:** `outputs/packs/{pack_id}/manifest.json`
- **Compare summaries:** `outputs/compare/{compare_id}/summary.json`
- **Tag outputs:** `outputs/tags/{tag_run_id}/approved.json`
- **Snapshots:** `outputs/snapshots/{YYYYMMDDTHHMMSSZ}/` (UTC, Windows-safe format)

---

## 9. Audit Event Types

Complete list of event types emitted by the app (enables filtering in Audit Log page):

| Event | Triggered By |
|-------|-------------|
| `project_create` | Creating a new project |
| `document_upload` | Uploading a document |
| `document_patch` | Editing document metadata (status, priority, etc.) |
| `document_series_create` | Creating a document series |
| `document_series_trash` | Soft-deleting a series |
| `document_placeholder_create` | Creating a placeholder |
| `document_placeholder_trash` | Soft-deleting a placeholder |
| `compare_run` | Running a document comparison |
| `compare_export` | Exporting compare results (HTML + CSV) |
| `tag_import` | Importing equipment tags from CSV |
| `tag_reconcile` | Dry-run reconciliation (no writes) |
| `tag_approve` | Approving tag mappings |
| `pack_generate` | Generating a commissioning pack |
| `pack_refrigerant_record` | Recording refrigerant charge |
| `procurement_plan` | Running procurement planner (no persistence) |
| `equipment_import` | Importing equipment schedule CSV |
| `rfi_create` | Creating a new RFI |
| `rfi_patch` | Editing RFI (status, notes, etc.) |
| `defect_create` | Creating a new defect |
| `defect_patch` | Editing defect (status, resolution, etc.) |
| `action_create` | Creating an action item |
| `action_patch` | Editing action item |
| `timeline_create` | Creating a project timeline |
| `timeline_delete` | Deleting a timeline |
| `timeline_task_create` | Creating a timeline task |
| `timeline_task_patch` | Editing timeline task |
| `timeline_task_delete` | Deleting a timeline task |
| `timeline_checklist_update` | Updating checklist progress |
| `comm_template_create` | Creating a commissioning template |
| `comm_session_create` | Starting a commissioning session |
| `comm_session_complete` | Completing session testing |
| `comm_session_upload` | Attaching supporting docs |
| `weekly_checkin_save` | Saving weekly review notes |
| `equipment_conflict_scan` | Auto-detecting equipment value conflicts |
| `equipment_canonical_set` | Engineer setting canonical equipment value |
| `citc_sheets_generate` | Generating CITC/ITP sheets (DOCX) |
| `itp_generate` | Generating ITP from template |
| `ai_assist` | AI model generated draft (task, model, context_counts only) |
| `rollback` | Reverting a workflow (tag approval, pack generation) |
| `status_report_export` | Exporting status snapshot |

---

## 10. Key Validation Rules

### Document Upload
- Filename required (non-empty string)
- File must exist at upload path
- Stored path is auto-generated: `{uploads}/{document_id}_{filename}` to prevent collisions
- Title optional (user can set or leave parser suggestion)
- Discipline must match CHECK constraint if provided
- Level must match regex if provided
- Revision optional; max 6 characters

### Equipment Import (CSV)
- Tag column required; values normalised per pipeline
- Equipment type, serial, location, capacity_kw, refrigerant fields optional
- Duplicate tags within same import: last occurrence wins
- Re-import upserts on (project_id, tag): existing rows updated, new rows inserted
- Conflict detection runs automatically post-import

### Tag Reconciliation
- Sources A, B, C are optional but at least one required
- Similarity threshold: 0.88 (can be overridden, valid range 0.0–1.0)
- Approval must select at least one mapping
- Approved mappings are saved to `TagOutputs/approved.json`

### Procurement Plan
- Items list required (non-empty)
- lead_days, buffer_days: non-negative integers ≤ 365 and ≤ 90 respectively
- deposit_pct, delivery_pct: 0–100%
- total_cost: non-negative float
- Window (start, end) optional; if provided, start ≤ end

### RFI/Defect/Action Create
- Title required (non-empty string)
- Status must match CHECK constraint
- Priority/Severity: one of {Low, Medium, High, Critical}
- Dates (raised, closed, due) optional; if provided, must be valid ISO-8601

---

## 11. Testing Checklist Highlights

**Data Model Tests:**
- ✓ Document supersession: upload doc A to placeholder, then doc B → doc A marked Superseded
- ✓ Tag normalisation: "ahu l03 1" → "AHU-L03-01" with zero-padding
- ✓ Equipment conflict: register two docs with conflicting capacity_kw → conflict_record created
- ✓ Audit events: every state change creates corresponding audit_events row in same transaction

**Status Transitions:**
- ✓ Document: Draft → For Review → Issued → For Construction (user-driven); Superseded (auto on upload)
- ✓ RFI/Defect: Open → In Progress → Closed (linear expected)
- ✓ Action: Open → In Progress → Done | Cancelled
- ✓ Conflict: open → resolved (set_canonical_value) OR dismissed (dismiss_conflict)

**Business Rules:**
- ✓ Soft-delete reversibility: trashing a document should hide it, not delete it
- ✓ Audit-first: rollback should undo document patch + its audit event atomically
- ✓ Placeholder switching: uploading to same placeholder auto-marks old doc Superseded
- ✓ AI draft-only: AI-generated content should emit ai_assist audit event, not modify DB directly

**Config & Locale:**
- ✓ AU locale: dates formatted dd/mm/yyyy in UI, currency as $AUD
- ✓ Business calendar: procurement calculation uses M–F only (no NSW holidays in MVP)
- ✓ AI backend selection: env vars correctly select Ollama vs. Anthropic vs. Gemini
- ✓ Demo mode: DEMO_MODE=true idempotently seeds sample project

---

**End of Tester Guide**
