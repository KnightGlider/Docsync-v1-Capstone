# UX Phase 3 — Smart Upload Preview

**Project:** DocSync Scheduler  
**Date created:** 2026-05-15  
**Suite baseline:** 464 passed, 0 failed (verified before this delegation was written)  
**Assigned to:** Antigravity (T1 — one model, fully scripted) + Codex (T2–T3)

---

## Why Phase 3

Currently a document upload commits immediately. If the parser detected the wrong
revision or matched the wrong placeholder, the engineer fixes it after the audit
row is already written. Phase 3 adds a one-step preview between "select file" and
"commit" — engineers see exactly what will be written and can correct anything
before it lands in the DB.

---

## Architecture

The implementation splits `upload_documents()` into two separate phases:

1. **`analyze_upload()`** — pure computation, zero writes. Parses the filename,
   does read-only DB lookups to find the matching series/placeholder and any
   supersede target, extracts equipment facts. Returns a `StagedUpload`.

2. **`commit_staged_upload()`** — thin wrapper. Converts the (possibly
   user-edited) `StagedUpload` back into a `DocumentPatch`, then calls the
   **existing `upload_documents()`** unchanged. No risk to the commit path.

The existing `upload_documents()` is **not modified**. This keeps regression
risk at zero.

---

## Scope

| Task | Owner | Depends on |
|------|-------|------------|
| T1: Add `StagedUpload` model to `src/domain/models.py` | **Antigravity** | — |
| T2: `analyze_upload()` + `commit_staged_upload()` in `register_service.py` + tests | **Codex** | T1 |
| T3: Preview UI flow in `src/ui/register.py` | **Codex** | T2 |

**Build order:**
```
WAVE 1 (parallel — T1 and Codex reading/planning):
  Antigravity: T1 — add StagedUpload model (~5 min)

WAVE 2:
  Codex: T2 — service functions + tests (after T1 exists)

WAVE 3:
  Codex: T3 — UI changes (after T2)
```

---

## Universal rules

1. No new Python dependencies. Allow-list is in `requirements.txt`.
2. Audit-first: the commit phase uses existing `upload_documents()` which already
   emits `document_create` audit events. No new audit event type needed.
3. Read `CLAUDE.md` and `AGENTS.md` before touching any file.
4. Run `pytest tests/ -x -q --tb=no` before AND after. Must stay at 464+ passed.
5. Coverage target ≥ 80% line coverage on every new service function.

---

## TASK T1 — `StagedUpload` model in `src/domain/models.py` (Antigravity)

> **Antigravity: this is your entire task. Read ONLY the steps below.
> Copy-paste exactly what is written here. Do not touch any other file.**

### What you are doing

You are adding one new Pydantic model to `src/domain/models.py`. Nothing else.

---

### Step 1 — Find the insertion point

Open `src/domain/models.py`.

Scroll to the very end of the file. The last class you will see is `ItpResult`.
It ends with:

```python
class ItpResult(BaseModel):
    docx_path: str
    tags_covered: list[str]
```

---

### Step 2 — Add the model

After the last line of `ItpResult`, add a blank line, then paste this block
exactly as written:

```python


# --- Smart Upload Preview ---------------------------------------------------


class StagedUpload(BaseModel):
    """Parsed preview of a document before it is committed to the database.

    Populated by ``register_service.analyze_upload()``.
    Passed (possibly with user edits) to ``register_service.commit_staged_upload()``.
    """

    # File identity
    filename: str
    file_bytes: bytes

    # Detected from filename parser
    detected_title: str | None = None
    detected_family: str | None = None
    detected_series_name: str | None = None
    detected_placeholder_name: str | None = None
    detected_revision: str | None = None
    detected_status: str = "Draft"
    detected_discipline: str | None = None
    detected_level: str | None = None
    detected_area: str | None = None

    # Matched from DB read-only lookups
    matched_series_id: str | None = None
    matched_placeholder_id: str | None = None
    supersede_document_id: str | None = None
    supersede_filename: str | None = None

    # Extracted equipment facts
    equipment_facts: list[dict] = Field(default_factory=list)
```

---

### Step 3 — Verify

Run:
```
pytest tests/ -x -q --tb=no
```

Suite must stay at 464+ passed. If it fails, revert your change and report
the exact error. Do not attempt to fix anything else.

That is all. Do not touch any other file.

---

## TASK T2 — Service functions + tests (Codex, after T1)

### Prerequisites

- `StagedUpload` must exist in `src/domain/models.py` (Antigravity T1 done)
- Read `upload_documents()` in full (starts at line 707 of `register_service.py`)
  to understand the existing parsing/resolution chain before writing anything
- Verify all SQL column names against `src/persistence/schema.py`

---

### Function 1: `analyze_upload()`

```python
def analyze_upload(
    project_id: str,
    filename: str,
    file_bytes: bytes,
) -> "StagedUpload":
    """
    Parse and preview a document WITHOUT writing anything to disk or DB.

    Runs the read-only detection phase:
      1. parse_filename(filename) → detected metadata
      2. Read-only DB lookups → best matching series and placeholder
      3. Supersede target → the placeholder's current_document_id if any
      4. _extract_document_equipment_facts() → equipment facts list

    Returns a StagedUpload the UI can display and the user can edit.
    The caller must then pass it to commit_staged_upload() to persist.
    """
```

**Step-by-step implementation guide:**

Import at top of the function (or module-level):
```python
from src.domain.models import StagedUpload
```

**Step 1 — filename parsing (already exists, just call it):**
```python
filename = _safe_filename(filename)
parsed, _ = parse_filename(filename)
```
`parsed` has attributes: `.title`, `.family_id_suggested`, `.revision`,
`.discipline`, `.level`, `.area`. Check the actual `ParsedFilename` dataclass
fields in `src/domain/parsing.py` before using them.

**Step 2 — find best matching series (read-only):**

Open a DB connection and query `document_series`:
```python
with get_conn() as conn:
    _require_project(conn, project_id)
    series_rows = conn.execute(
        text(
            "SELECT series_id, name, discipline "
            "FROM document_series WHERE project_id = :pid ORDER BY name"
        ),
        {"pid": project_id},
    ).fetchall()
```

Find the best match using this priority (stop at first match):
1. Exact name match on `_infer_series_name(filename, parsed.discipline)`
2. Discipline match (`parsed.discipline` == `series.discipline`) — take first
3. None (user will pick manually in the preview form)

Resulting variables: `matched_series_id: str | None`, `matched_series_name: str | None`

**Step 3 — find best matching placeholder (read-only, only if series matched):**

```python
matched_placeholder_id = None
matched_placeholder_name = None
supersede_document_id = None
supersede_filename = None

if matched_series_id:
    placeholders = conn.execute(
        text(
            "SELECT placeholder_id, title, family_id, current_document_id "
            "FROM document_placeholders WHERE series_id = :sid"
        ),
        {"sid": matched_series_id},
    ).fetchall()
```

Find best placeholder by `_canonical_family_key`:
```python
    target_key = _canonical_family_key(filename)
    for ph in placeholders:
        ph_title = ph["title"] or ""
        if _canonical_family_key(ph_title) == target_key:
            matched_placeholder_id = ph["placeholder_id"]
            matched_placeholder_name = ph_title
            old_doc_id = ph["current_document_id"]
            if old_doc_id:
                old_doc = documents_get(conn, old_doc_id)
                if old_doc:
                    supersede_document_id = old_doc_id
                    supersede_filename = old_doc.get("filename")
            break
```

**Step 4 — extract equipment facts (already exists, just call it):**
```python
equipment_facts = _extract_document_equipment_facts(filename, file_bytes)
```

`_extract_document_equipment_facts` is an internal function in
`register_service.py` — call it directly (same module). It returns a list of
fact dicts. Check its actual return type by reading its definition.

**Step 5 — return StagedUpload:**
```python
return StagedUpload(
    filename=filename,
    file_bytes=file_bytes,
    detected_title=parsed.title,
    detected_family=parsed.family_id_suggested,
    detected_series_name=matched_series_name,
    detected_placeholder_name=matched_placeholder_name,
    detected_revision=parsed.revision,
    detected_status="Draft",
    detected_discipline=parsed.discipline,
    detected_level=parsed.level,
    detected_area=getattr(parsed, "area", None),
    matched_series_id=matched_series_id,
    matched_placeholder_id=matched_placeholder_id,
    supersede_document_id=supersede_document_id,
    supersede_filename=supersede_filename,
    equipment_facts=equipment_facts if isinstance(equipment_facts, list) else [],
)
```

**Important:** Check that `parsed` actually has each attribute before using it —
read `src/domain/parsing.py` for the exact `ParsedFilename` field names. Use
`getattr(parsed, "field", None)` for any field you are not 100% sure exists.

---

### Function 2: `commit_staged_upload()`

```python
def commit_staged_upload(
    project_id: str,
    staged: "StagedUpload",
    actor: str = "local_user",
) -> str:
    """
    Commit a previewed upload to disk and DB.

    Converts the (possibly user-edited) StagedUpload into a DocumentPatch
    override and delegates to the existing upload_documents() unchanged.
    Returns the new document_id.
    """
```

**Implementation:**

Build a `DocumentPatch` from the user-edited staged data:
```python
from src.domain.models import DocumentPatch, StagedUpload

patch = DocumentPatch(
    title=staged.detected_title or None,
    revision=staged.detected_revision or None,
    discipline=staged.detected_discipline or None,
    level=staged.detected_level or None,
    series_id=staged.matched_series_id or None,
    placeholder_id=staged.matched_placeholder_id or None,
)
```

Call the existing `upload_documents()`:
```python
results = upload_documents(
    project_id=project_id,
    files=[(staged.filename, staged.file_bytes)],
    overrides=[patch],
    actor=actor,
)
return results[0].document_id
```

That's the entire commit function. `upload_documents()` handles all the
DB writes, file writes, supersede logic, equipment facts, and audit events.
Do not duplicate any of that logic here.

**If the user edited the equipment facts** (via the preview form), those are
saved separately after commit via the existing
`save_equipment_facts_for_document()`. The UI handles this — the service
function does not need to.

---

### Tests (`tests/services/test_register_service_preview.py`)

Follow the fixture pattern from `tests/services/test_register_service.py`.
Use `tmp_path`, `db.init_db(...)`, monkeypatch `config.settings.db_path` and
`config.settings.uploads_dir`.

**Minimum required test cases:**

1. `test_analyze_upload_returns_staged_upload_for_pdf`
   - Create a project, call `analyze_upload(project_id, "WJV-MS-SCD-05-AHU-RevA.pdf", b"fake")`
   - Assert returns `StagedUpload` instance
   - Assert `staged.filename == "WJV-MS-SCD-05-AHU-RevA.pdf"`
   - Assert `staged.detected_revision == "RevA"` (or whatever `parse_filename` returns)
   - Assert `staged.file_bytes == b"fake"`
   - Assert `staged.equipment_facts` is a list (may be empty for fake bytes)

2. `test_analyze_upload_no_writes_to_db`
   - Call `analyze_upload(...)` on a fresh project
   - Assert `SELECT COUNT(*) FROM documents` == 0 (no rows written)

3. `test_analyze_upload_detects_supersede_target`
   - Upload one document via `upload_documents()` (creates a placeholder with current doc)
   - Call `analyze_upload(project_id, same_family_different_revision_filename, b"v2")`
   - Assert `staged.supersede_document_id` is not None

4. `test_commit_staged_upload_writes_document`
   - Call `analyze_upload()` → `commit_staged_upload()`
   - Assert `SELECT COUNT(*) FROM documents WHERE project_id = ?` == 1

5. `test_commit_staged_upload_respects_user_edits`
   - Get staged upload, manually set `staged.detected_revision = "RevZ"`
   - Call `commit_staged_upload()`
   - Assert the document row has `current_rev = "RevZ"` (or whatever the column name is — check schema)

6. `test_commit_staged_upload_returns_document_id`
   - Assert the returned string starts with `"doc_"`

---

## TASK T3 — Preview UI flow in `register.py` (Codex, after T2)

### Prerequisites

- Read `_render_upload()` in `src/ui/register.py` in full before modifying
- `analyze_upload()` and `commit_staged_upload()` must exist in `register_service.py`

### What the new flow looks like

**Before (current):**
```
[File uploader widget]   [Upload button]  →  upload_documents()  →  success message
```

**After:**
```
[File uploader widget]   [Preview button]
         ↓
 analyze_upload() called for each file
 results stored in st.session_state["upload_staged_list"]
         ↓
 [Preview expander per file]
   - Editable: title, revision, status, series (selectbox), placeholder (selectbox)
   - Editable: discipline, level
   - Read-only warning if supersede target detected
   - Editable equipment facts table (st.data_editor, compact)
         ↓
 [Confirm and save all]     [Cancel]
         ↓                      ↓
commit_staged_upload()      clear session state
  for each staged upload    rerun → back to upload form
         ↓
 success messages, rerun
```

### Session state keys

```python
"upload_staged_list"   # list[dict]  — serialised StagedUpload fields (not bytes, see below)
"upload_staged_bytes"  # dict[filename, bytes]  — file bytes keyed by filename
```

**Why split bytes into a separate key:** Pydantic `StagedUpload.file_bytes` is
fine in memory, but `st.session_state` serialises values across reruns. Store
the bytes separately in `"upload_staged_bytes"` (a plain dict) and strip them
from the staged dict for the form state. Reassemble before calling
`commit_staged_upload()`.

### Preview form fields (per staged upload)

Render each staged upload in its own `st.expander(staged["filename"], expanded=True)`.

Inside each expander:

**Metadata fields** — use `st.columns` for a compact layout:
- Title: `st.text_input("Title", value=staged.get("detected_title") or "")` 
- Revision: `st.text_input("Revision", value=staged.get("detected_revision") or "")`
- Status: `st.selectbox("Status", ["Draft", "IFC", "Superseded", "Void"], index=0)`
- Discipline: `st.text_input("Discipline", value=staged.get("detected_discipline") or "")`
- Level: `st.text_input("Level", value=staged.get("detected_level") or "")`
- Series: `st.selectbox("Series", [name for all series in project] + ["— Create new —"])`
  - Pre-select `staged["detected_series_name"]` if it appears in the list
- Placeholder: text input (free-type; pre-fill with `staged["detected_placeholder_name"]`)

**Supersede warning** (if `staged["supersede_document_id"]` is not None):
```python
st.warning(
    f"⚠️ This will supersede: `{staged['supersede_filename']}`",
    icon="⚠️",
)
```

**Equipment facts table:**
```python
if staged["equipment_facts"]:
    st.caption("Detected equipment facts — edit before saving:")
    facts_df = pd.DataFrame(staged["equipment_facts"])
    edited_facts = st.data_editor(
        facts_df,
        use_container_width=True,
        num_rows="dynamic",
        key=f"facts_editor_{staged['filename']}",
    )
else:
    st.caption("No equipment facts detected.")
```

### Confirm and Cancel buttons

After all expanders:

```python
col_confirm, col_cancel = st.columns(2)
if col_confirm.button("✅ Confirm and save all", type="primary", key="upload_confirm"):
    _commit_all_staged(project_id, actor)

if col_cancel.button("Cancel", key="upload_cancel"):
    st.session_state.pop("upload_staged_list", None)
    st.session_state.pop("upload_staged_bytes", None)
    st.rerun()
```

### `_commit_all_staged()` helper

```python
def _commit_all_staged(project_id: str, actor: str) -> None:
    staged_list = st.session_state.get("upload_staged_list", [])
    bytes_map = st.session_state.get("upload_staged_bytes", {})
    
    committed = 0
    errors = []
    for staged_dict in staged_list:
        try:
            from src.domain.models import StagedUpload
            staged = StagedUpload(
                **staged_dict,
                file_bytes=bytes_map.get(staged_dict["filename"], b""),
            )
            # Apply edited facts from data_editor if present
            # (read from st.session_state[f"facts_editor_{staged.filename}"])
            doc_id = register_service.commit_staged_upload(project_id, staged, actor)
            committed += 1
        except Exception as exc:
            errors.append(f"{staged_dict['filename']}: {exc}")
    
    st.session_state.pop("upload_staged_list", None)
    st.session_state.pop("upload_staged_bytes", None)
    
    if errors:
        for e in errors:
            st.error(e)
    if committed:
        st.success(f"Uploaded {committed} document(s).")
    st.rerun()
```

### Where to wire the "Preview" button

In `_render_upload()`, the current "Upload" button is:
```python
if st.button("Upload", type="primary", key="register_upload_btn"):
```

**Replace** with two branches:
1. If `"upload_staged_list"` is NOT in session state → show the existing upload
   form with the button renamed "Preview upload" (or keep "Upload" and add a
   `"Preview before saving"` checkbox — your call, either is fine)
2. If `"upload_staged_list"` IS in session state → show the preview form and
   hide the file uploader

Keep the logic for reading `files` from the `st.file_uploader` widget exactly
as it is. Only the button action changes: instead of calling
`register_service.upload_documents(...)`, call `analyze_upload()` for each
file and store results in session state.

---

## Verification (after all tasks complete)

```bash
pytest tests/services/test_register_service_preview.py -v
pytest tests/ -x -q --tb=no   # must be 464+ passed
```

**Manual smoke:**

1. Load demo project → Document Register → upload a PDF.
2. A preview expander appears showing detected revision, series, placeholder, and any
   supersede warning.
3. Edit the revision field → click "Confirm and save all".
4. The document appears in the register with the edited revision.
5. Upload the same file again → supersede warning shows the previous document's name.
6. Click Cancel → file uploader resets, no document written.
7. Check Audit Log → one `document_create` event per confirmed upload, zero events
   for cancelled uploads.
