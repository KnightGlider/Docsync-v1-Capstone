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
| Compare                  | next   |
| Tags · Packs · Procurement · Audit | queued |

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
2. Expand **⬆ Register documents**, pick one or more files (e.g. drag in
   `L3-HVAC-Plan-RevB.pdf`). Click **Upload**.
3. The table populates: `Fam=L3-HVAC-Plan`, `Rev=RevB`, `Level=L3`, `Disc=HVAC`,
   `Status=Draft` — all parsed from the filename (FR-2.3).
4. Upload `L3-HVAC-Plan-RevC.pdf`. Both versions now share family `L3-HVAC-Plan`.
5. Pick the RevC row in the detail selector → scroll to **Supersede** → choose
   RevA/B → two-step confirm. The older row flips to **Superseded** (FR-3.3).
6. Try superseding across families (e.g. `L3-HVAC-Plan` vs `L2-ELEC-Schedule`).
   Toast shows `EC-FAMILY_MISMATCH` (FR-3.5).
7. Edit a row's title/status via the detail panel. `manual_override` flips to
   `Yes` (FR-2.4).
8. Filter by Status or Discipline; type in the search box to match title or
   filename substrings (FR-2.5).
9. Home → KPI tiles update: Documents and Superseded counts reflect real data.
10. Every action writes a `document_upload` or `document_patch` row in
    `audit_events` with a correlation_id (FR-9.1).

## Testing

```bash
pytest -q                    # service + persistence tests
pytest -q --cov=src          # with coverage
python -m ruff check src tests app.py
```

Service-layer suite: 9 passed. Coverage target ≥80 % per module
(project_service 94 %, audit_service 93 %).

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
