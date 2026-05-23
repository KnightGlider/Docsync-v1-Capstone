# AI Extraction Review + Equipment Lifecycle Memory — Design Spec

**Date:** 2026-05-23
**Wave:** QoL Wave 4

---

## Goal

Fix the two biggest real-world gaps in DocSync HVAC:

1. **Early project** — Document Register and Tag Reconciliation extract equipment facts
   inaccurately from drawings, schematics, and mixed-format documents. Users end up
   doing a full manual audit anyway, defeating the purpose of the tool.

2. **Late project** — At commissioning sign-off there is no consolidated view of what
   happened to a piece of equipment across the whole project. Engineers need to make
   warranty allowances and sign-off comments but have no quick way to see the equipment's
   history.

---

## Constraint

- No new pages.
- No new Python dependencies (allow-list: streamlit, sqlalchemy, pydantic, pypdf,
  python-docx, rapidfuzz, pytest, ruff, python-json-logger, pandas, plotly).
- AI remains draft-only. Nothing writes to the database without explicit user approval.
- Claude/service layer owns schema + service changes. UI changes follow existing patterns.

---

## Section 1 — AI-Assisted Extraction Review UI (Document Register)

### Problem

`pypdf` extracts text from spatial drawings in unpredictable order. The current regex
pipeline (`equipment_facts.py`) silently drops most values from ductwork drawings and
schematics. Auto-saved facts are often wrong or missing, requiring a full manual re-audit.

### Solution

Replace silent auto-save with an explicit **AI extraction → user review → approve** flow.

#### New AI task: `equipment_fact_extract`

In `src/services/ai_workflow_service.py`, add:

```python
def equipment_fact_extract(project_id: str, document_text: str, known_tags: list[str]) -> str:
    """
    Ask the AI to identify equipment facts from raw document text.
    Returns raw AI response string (strict JSON array).
    System prompt instructs: extract only tags present in known_tags,
    output [{tag, attribute, value, unit, confidence}], confidence = "high"/"medium"/"low",
    no fabricated tags, no invented values.
    """
```

And the tolerant parser:

```python
def parse_equipment_facts_extract(response: str) -> list[dict]:
    """
    Parse AI JSON output into list of fact dicts.
    Falls back to [] on any parse error. Never raises.
    Each dict: {tag, attribute, value, unit, confidence, source="ai"}
    """
```

#### Review flow in `src/ui/register.py`

After a document is uploaded:

1. Run existing `extract_equipment_facts_from_text()` (regex) — label results `source="regex"`.
2. If AI is available, also run `equipment_fact_extract()` — label results `source="ai"`.
3. Merge: deduplicate by (tag, attribute), prefer AI result when both exist, keep regex-only
   rows as well. Store merged list in `st.session_state[f"pending_facts_{document_id}"]`.
4. Render review grid via `st.data_editor`:
   - Columns: ✓ (checkbox, default True for AI high-confidence, False for low), Tag,
     Attribute, Value, Unit, Source, Confidence.
   - User can edit Value and Unit inline.
   - User can untick any row to exclude it.
5. "Save approved facts" button: writes only ticked rows to `equipment_document_facts`
   via existing `register_service.save_equipment_facts_for_document()`. Clears pending state.
6. If AI unavailable: regex results appear in the same grid (no Source/Confidence columns),
   user still reviews and approves before saving. Behaviour is unchanged from today except
   the explicit save step.

#### Improved Excel extraction

`src/infrastructure/excel_tools.py` already handles `.xlsx`. Improve column-header
detection: normalise headers (lowercase, strip units in parentheses), map common HVAC
column names to canonical attributes:

| Common header variants | Canonical attribute |
|------------------------|---------------------|
| supply air flow, supply airflow, SA flow (l/s) | supply_airflow |
| return air flow, RA flow | return_airflow |
| cooling capacity, cooling cap (kW) | cooling_capacity_kw |
| heating capacity, heating cap (kW) | heating_capacity_kw |
| fan motor (kW), motor kW | motor_kw |
| refrigerant, ref type | refrigerant_type |

Excel rows come pre-ticked in the review grid (structured data is reliable).
PDF/drawing rows default to ticked only if confidence = "high".

#### Schema change — `extraction_source` column

Add nullable `extraction_source TEXT` column to `equipment_document_facts` via
migration guard `_ensure_extraction_source(engine)`. Stores "ai_reviewed",
"regex_reviewed", or "excel_reviewed". Existing rows get NULL (treated as legacy).
Facts continue to land in `equipment_document_facts` as before.

---

## Section 2 — Tag Reconciliation AI Mode

### Problem

Tag Reconciliation uses the same regex extractor on source documents, producing the
same inaccurate results from drawings and schematics.

### Solution

Add an **"Use AI extraction"** toggle on the source document selection step in
`src/ui/tags.py`. When enabled (default: True when AI is available):

1. For each selected source document, retrieve stored extracted text from
   `StagedUpload.extracted_text` or re-extract via pypdf.
2. Run `equipment_fact_extract()` with the project's known equipment tags.
3. Build the tag source list from AI output instead of (or merged with) regex output.
4. Feed into the existing reconciliation engine unchanged.

If AI is unavailable, toggle is disabled and regex path runs as before — no degradation.

No schema changes. No changes to reconciliation service logic.

---

## Section 3 — Equipment Lifecycle Journal + AI Sign-off Summary

### 3a. Schema — `equipment_notes` table

New table in `src/persistence/schema.py`:

```python
equipment_notes = Table(
    "equipment_notes", metadata,
    Column("note_id", Text, primary_key=True),
    Column("project_id", Text, ForeignKey("projects.project_id", ondelete="CASCADE"), nullable=False),
    Column("equipment_tag", Text, nullable=False),
    Column("note_text", Text, nullable=False),
    Column("actor", Text, nullable=False),
    Column("created_at", Text, nullable=False),   # ISO-8601 UTC
    Index("ix_equipment_notes_project_tag", "project_id", "equipment_tag"),
)
```

Migration guard: `_ensure_equipment_notes(engine)` — `CREATE TABLE IF NOT EXISTS`.
No backfill needed.

### 3b. Service — `equipment_notes_service.py`

New file `src/services/equipment_notes_service.py`:

```python
def add_note(project_id: str, equipment_tag: str, note_text: str,
             actor: str = "local_user") -> str:
    """Insert a note. Returns note_id. Emits equipment_note_add audit event."""

def list_notes(project_id: str, equipment_tag: str) -> list[dict]:
    """Return notes for tag ordered by created_at ASC."""

def delete_note(project_id: str, note_id: str, actor: str = "local_user") -> None:
    """Soft-delete: remove row. Emits equipment_note_delete audit event."""
```

New `EventType` values: `EQUIPMENT_NOTE_ADD`, `EQUIPMENT_NOTE_DELETE`.

### 3c. Equipment 360° modal — "History & Notes" tab

In `src/ui/_drawers.py`, add a fifth tab to `show_tag_360()`: **"History & Notes"**.

Content (chronological, oldest first):

1. **Notes** — from `equipment_notes_service.list_notes()`. Each shows: date, actor,
   note text, delete button (own notes only).
   "Add note" text area + submit button at the bottom.

2. **Unified timeline** — merge and sort by date:
   - Document facts (date = document upload date from `source_filename` join)
   - RFIs (raised_date)
   - Defects (raised_date)
   - Actions (created_at)
   - Canonical value changes (from audit events with type `equipment_canonical_set`)
   - Commissioning results (from `comm_session_results` joined via item → session → project)

   Render as a compact `st.timeline`-style list: date chip | icon | summary line.

3. **AI sign-off summary button** — "Generate sign-off summary" calls
   `equipment_lifecycle_summary()` AI task. Output appears as an editable text area
   labelled "Draft — review before using". Not saved automatically.

### 3d. New AI task: `equipment_lifecycle_summary`

In `src/services/ai_workflow_service.py`:

```python
def equipment_lifecycle_summary(project_id: str, tag: str, history: dict) -> str:
    """
    Generate a commissioning sign-off narrative for one equipment tag.
    history = {canonical, conflicts, document_facts, rfis, defects,
               actions, compare_runs, notes}
    Output: ~150-word narrative covering confirmed specs, open issues,
    warranty/defect considerations, current state.
    Draft-only contract enforced via system prompt.
    """
```

Parser:

```python
def parse_lifecycle_summary(response: str) -> str:
    """Return cleaned narrative string. Falls back to raw response on error."""
```

### 3e. Commissioning Fill tab — sign-off summary shortcut

In `src/ui/commissioning.py`, in the per-item result recording section, when an item
has an `equipment_tag` field set: show a small "📋 View equipment history" link that
opens the Equipment 360° modal for that tag via `st.session_state`.

This surfaces the lifecycle view at exactly the moment the engineer is signing off
a piece of equipment — no page switching required.

---

## Files Modified

| File | Change |
|------|--------|
| `src/persistence/schema.py` | Add `equipment_notes` table + `extraction_source` column on `equipment_document_facts` |
| `src/persistence/migrations.py` | `_ensure_equipment_notes` + `_ensure_extraction_source` guards |
| `src/services/equipment_notes_service.py` | **New** — add_note, list_notes, delete_note |
| `src/services/ai_workflow_service.py` | Add `equipment_fact_extract` + `parse_equipment_facts_extract` + `equipment_lifecycle_summary` + `parse_lifecycle_summary` |
| `src/domain/models.py` | Add `EventType.EQUIPMENT_NOTE_ADD`, `EQUIPMENT_NOTE_DELETE` |
| `src/infrastructure/excel_tools.py` | Improved column-header normalisation + canonical attribute map |
| `src/ui/register.py` | Replace auto-save with review grid + AI extraction trigger |
| `src/ui/tags.py` | Add "Use AI extraction" toggle on source selection step |
| `src/ui/_drawers.py` | Add "History & Notes" tab to Equipment 360° modal |
| `src/ui/commissioning.py` | Add "View equipment history" shortcut per item |

## New Test Files

| File | Covers |
|------|--------|
| `tests/services/test_equipment_notes_service.py` | add/list/delete notes, audit events, project isolation |
| `tests/services/test_ai_equipment_fact_extract.py` | parser handles valid JSON, malformed JSON, empty response |
| `tests/services/test_ai_lifecycle_summary.py` | parser returns string, handles empty history |
| `tests/domain/test_extraction_source_migration.py` | migration guard is idempotent |

---

## What This Does Not Include

- OCR for scanned/image-only PDFs (no dependency available)
- Auto-linking commissioning results to equipment tags by tag name (deferred —
  requires comm_template_items to carry an equipment_tag field)
- Bulk note import
- Note editing (delete + re-add is the correction path)
