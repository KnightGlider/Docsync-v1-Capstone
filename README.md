# DocSync Scheduler

Local-first, single-operator desktop tool for NSW HVAC mechanical subcontractors
— unifies drawing register, revision compare, tag reconciliation, commissioning
packs, procurement cashflow, and an append-only audit log. All data stays on
the operator's machine; no cloud services.

UTS engineering capstone MVP. Build progresses one module at a time per the
**Claude Code Build Playbook** in `_specs/`.

## Status

| Module                   | State  |
|--------------------------|--------|
| Projects + Home          | ✅ shipped |
| Register                 | ✅ shipped |
| Compare                  | ✅ shipped |
| Tags · Packs · Procurement · Audit | ✅ shipped |
| Equipment · RFIs · Defects (P1 HVAC) | ✅ shipped |
| Local AI workflows + Project Knowledge Chat | ✅ shipped |
| Action Register (Stage 1, Gemma feature brief) | ✅ shipped |
| Document AI extraction backbone (Stage 2) | ✅ shipped |
| Stage 3 Gemma workflows | ✅ shipped |
| Document Library + Equipment Document Search | ✅ shipped |

See [CLAUDE.md](CLAUDE.md) for the live module-status table and decision log.

## Setup

Windows / macOS / Linux. Requires Python 3.11+ (spec pins 3.11; 3.13 works).

```bash
python -m venv .venv
# Windows:   .venv\Scripts\activate
# macOS/Lin: source .venv/bin/activate

pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env        # optional — defaults are fine for local dev
```

## Run

```bash
streamlit run app.py
```

Opens at `http://localhost:8501`. The SQLite database auto-creates at
`data/db/docsync.sqlite` on first launch; migrations run on every boot
(idempotent).

## Optional local AI with Gemma 3/4

The app can use Gemma locally through Ollama. This is optional: without
Ollama, the rest of DocSync Scheduler still works. `gemma4:e4b` is recommended
for Project Knowledge Chat; `gemma3:4b` remains a lower-spec fallback.

Install and pull the model:

```powershell
winget install Ollama.Ollama
$ollama = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
& $ollama pull gemma4:e4b
# Optional fallback:
# & $ollama pull gemma3:4b
& $ollama list
```

Start the app with local AI enabled:

```powershell
cd "C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT"
$env:LOCAL_AI_ENABLED = "true"
$env:LOCAL_AI_MODEL = "gemma4:e4b"
python -m streamlit run app.py
```

Open **Local AI Assistant** in the sidebar for the project-health cockpit, or
use the embedded `AI: ...` panels on Home, Register, Compare, Tags,
Procurement, Equipment, RFIs, Defects, Commissioning, Tender Quote Review, and
Audit. Use **Equipment Document Search** to find where each equipment tag
appears across registered documents and flag non-corroborating values. Use
**Project Knowledge Chat** for freeform
questions over retrieved project evidence. The app calls Ollama at
`http://localhost:11434`; no project data is sent to cloud AI services. AI
outputs are advisory drafts only; users still save records through the normal
app buttons. Successful generations write a lightweight `ai_assist` audit row
with task/model/context counts, not the full prompt or response. The Home
dashboard surfaces those rows as an **AI assists** KPI with a last-30-days delta.
Project-health and audit-timeline drafts also have a format guard: if Gemma
returns malformed text, the app falls back to a deterministic draft built only
from the supplied context.

### Embedded AI panels

- Home — **AI: project health summary**: drafts a cross-workflow risk snapshot.
- Local AI Assistant — **AI: project health summary**: cockpit summary plus
  structured context sections for register, tags, procurement, RFIs, defects,
  commissioning, and audit.
- Document Register — **AI document analysis**: per-document strict-JSON
  gap/risk scan, priority ranking, and HVAC scope extraction. Gap/risk rows can
  pre-fill an RFI draft or Action Register create form; priority only saves when
  the user clicks **Apply priority to register**.
- Revision Compare — **AI: change summary**: drafts an equipment-by-equipment
  revision review after a compare run, including extracted airflow side-by-side
  values, change impacts, site considerations, and documents to cross-check.
- Revision Compare — **AI: schedule impact predictor**: classifies likely
  programme impact from a compare result as Low/Medium/High/Requires Review.
- Tag Reconciliation — **AI: mismatch explainer**: drafts likely causes,
  approval cautions, and reviewer notes after a dry-run.
- Procurement Planner — **AI: cashflow mitigation plan**: drafts mitigation
  wording when negative cash windows are detected.
- Equipment Schedule — **AI: equipment schedule normalisation**: drafts supplier
  column mappings and tag match suggestions before the user manually imports or
  edits equipment rows.
- Tender Quote Review — **AI: tender quote compliance**: compares expected scope
  against pasted supplier quote text and drafts inclusions, exclusions, gaps, and
  clarification questions.
- RFIs — **AI: RFI draft**: drafts a query for the create-RFI panel.
- Defects — **AI: resolution notes draft**: drafts closure/progress notes for a
  selected open defect.
- Commissioning Pack — **AI: missing-items chase note**: drafts supplier or
  subcontractor chasing language after pack generation.
- Audit Log — **AI: audit timeline explainer**: drafts a reviewer-friendly
  explanation of the filtered audit timeline.

The Audit Log also has preset buttons for **AI assists only**, **Approvals &
exports**, **Rollbacks**, and **Clear filters**. Selecting an `ai_assist` row
shows a friendly "Context fed to AI" summary above the raw JSON payload.

### Project Knowledge Chat

The **Project Knowledge Chat** page is retrieval-first. It searches indexed
project evidence, shows the evidence snippets, then asks the configured local
model to answer with `[K#]` citations. Indexed evidence includes:

- project record and base path
- document register metadata and extractable text from uploaded `.pdf`, `.docx`,
  `.txt`, `.md`, `.csv`, `.json`, `.html`, `.xml`, and `.log` files
- revision compare summaries
- tag reconciliation runs
- commissioning packs
- equipment schedule rows
- RFIs and defects
- recent audit events
- optional capped scan of supported files under the project base folder

## How to demo this module — Projects

1. Launch `streamlit run app.py`.
2. Home page shows the empty state: *"No projects yet"*.
3. Click **New Project**. Fill in:
   - **Name:** `Demo HVAC`
   - **Base path:** any existing folder (e.g. your Documents)
   - *(optional)* Client, Head contractor, Package code
4. Submit. Home refreshes — KPI tiles render (all zeros until Register ships)
   and the project becomes the selected context in the sidebar.
5. **Restart the app.** The project survives (AT-1 persistence).
6. Try creating a second project with the same name → you get a toast with
   `EC-DUPLICATE_NAME: A project named "Demo HVAC" already exists.` (AT-9).
7. Try an invalid base path → `EC-INVALID_PATH` toast, no row written.
8. Inspect the audit trail (manual, until Audit page ships):
   ```bash
   sqlite3 data/db/docsync.sqlite \
     "SELECT event_type, actor, occurred_at FROM audit_events;"
   ```
   Expect one `project_create` row per successful project.

## How to demo this module — Document Register

1. With a project selected, click **Document Register** in the sidebar.
2. Use **Document library** to review preset series or create custom series,
   sub-series, and placeholders.
3. Expand **Register documents**, pick one or more files (e.g. drag in
   `L3-HVAC-Plan-RevB.pdf`). Click **Upload**.
4. The table populates: `Fam=L3-HVAC-Plan`, `Rev=RevB`, `Level=L3`, `Disc=HVAC`,
   `Status=Draft` — all parsed from the filename (FR-2.3).
5. Upload `L3-HVAC-Plan-RevC.pdf`. It lands in the same placeholder as the
   current document; the older row flips to **Superseded** and a generated copy
   is mirrored under the project library `superseded` side.
6. Select a document and inspect **Equipment in file**. Text-extractable uploads
   automatically index visible HVAC equipment tags and same-line flow values:
   air drawings/schematics use `airflow`, while CHW/water schematics use
   `water_flow`. Excel schedules are flattened row-by-row for the same indexer.
   Untagged numbers and broad BMS/control notes are ignored.
7. Use **File viewer** in the inspector for read-only previews: PDFs and images
   render inline, Excel/CSV files render as tables, and text/DOCX-compatible
   files render as read-only text.
8. Open **Equipment Document Search**, search a tag such as `AHU-01`, and review
   each document where it appears plus any corroboration flags.
9. Try superseding across families (e.g. `L3-HVAC-Plan` vs `L2-ELEC-Schedule`).
   Toast shows `EC-FAMILY_MISMATCH` (FR-3.5).
10. Edit a row's title/status via the detail panel. `manual_override` flips to
   `Yes` (FR-2.4).
11. Use **Trash document** in the inspector or **Trash series** in the library
    manager to soft-trash bad uploads/library branches. Rows become `Void`,
    live placeholders clear, and equipment search facts are removed; managed
    files remain for audit.
12. Filter by Status, Discipline, Series, Placeholder, or AI priority; type in the search box to match
   title or filename substrings (FR-2.5).
13. Select a document and click **Analyse**. The Stage 2 local-AI panel can draft
   gap/risk JSON, priority JSON, and HVAC scope JSON from the registered file
   text. Use the handoff buttons to pre-fill RFIs or Action Register rows; AI
   still does not save anything itself.
14. Home → KPI tiles update: Documents and Superseded counts reflect real data.
15. Every upload, library update, equipment index refresh, or manual patch writes
    an audit row with a correlation_id (FR-9.1).

## Testing

```bash
pytest -q                    # service + persistence tests
pytest -q --cov=src          # with coverage
python -m ruff check src tests app.py
```

Test suite: 378 passed. Coverage target ≥80 % per service module
(new P1 services, optional local AI workflow wrapper, Home `AI assists`
KPI tile + last-30-days delta, and Home/Local AI Assistant/Audit/Compare/
Tag/Procurement/Register/Equipment/Tender/RFI/Defects/Commissioning AI `streamlit.testing` smoke tests
covered; Gemma prompt rails, AU date formatting, context digests,
malformed-output fallbacks, and Project Knowledge Chat retrieval/audit/UI
coverage test-locked; Stage 1 Action Register service + `tasks_from_change`
strict-JSON AI task covered; Stage 2 document gap/risk, priority, and HVAC
scope strict-JSON tasks/parsers covered; Stage 3 schedule impact, tender quote
compliance, and equipment schedule normalisation strict-JSON tasks/parsers
covered; Gemma 4 walkthrough-driven prompt rails for gap type, priority
restraint, drawing refs, and evidence quality covered; Register/Action
clear-field regressions and Register detail widget key scoping covered).

## Repository layout

```
src/
  domain/         pydantic models, enums, errors, id helpers, validators
  persistence/    sqlalchemy engine, schema (DDL), migrations, repositories
  services/       project_service, audit_service (one per build module)
  infrastructure/ file_store, logging_utils, fmt (AU locale)
  ui/             Streamlit pages + shared components (home.py wired)
app.py            Streamlit entrypoint (sidebar + page router)
data/             runtime — db, logs, per-project file stores (gitignored)
outputs/          generated reports, packs, manifests (gitignored)
_specs/           authoritative specs (gitignored — read-only inputs)
tests/            mirrors src/ layout; tmp_env fixture isolates each test
```

## Scope notes

- Single operator, offline-first, no auth, no multi-user.
- AU locale in UI (`dd/mm/yyyy`, `$`); ISO-8601 UTC in storage and API.
- No new dependencies beyond the Architecture §2 allow-list — if something
  looks missing, it's intentional.
- Every state-changing service writes an audit event in the same transaction
  as the primary write (Playbook rule 7). Rollback ships with module 7.
