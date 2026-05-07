# DocSync Scheduler — Full Application Test Manual

**Audience:** Claude Cowork (automated browser QA agent)
**App:** DocSync Scheduler — local-first HVAC document control and AI workflow platform
**Test project pre-loaded:** "Trial Project" (run `python seed_trial_project.py` from project root if not yet done)
**Documents pre-organised at:** `data/demo/trial/docs/` (11 subfolders, 38 files)

---

## 0. Launch & Baseline

### 0.1 Start the Application

Open PowerShell from the project root and run:

```powershell
$env:LOCAL_AI_ENABLED = "true"
$env:LOCAL_AI_MODEL = "gemma4:e4b"
python -m streamlit run app.py
```

**Expected:** Browser opens at `http://localhost:8501`. Sidebar shows navigation links. No Python tracebacks in the terminal.

**If Ollama is not running:** The AI panels will show a warning ("Local AI is disabled" or "Ollama not ready") — this is correct behaviour. Note which panels show the warning and confirm the rest of the page still loads fully.

**If Ollama IS running:** All AI panels should show "Local AI ready: `gemma4:e4b`" or similar.

### 0.2 Select the Trial Project

- Look at the **left sidebar**. There should be a project selector (dropdown or selectbox) near the top.
- Select **"Trial Project"**.
- **Expected:** The sidebar updates to show "Trial Project" as active. Pages that require a project now render content instead of the "Select or create a project first" info message.
- **Defect to watch:** If "Trial Project" does not appear in the dropdown, the seed script did not run. Stop and run `python seed_trial_project.py`.

### 0.3 Sidebar Navigation Check

Verify the following pages are accessible from the sidebar (click each, confirm page loads without error):

| Page | Expected heading on load |
|---|---|
| Home | "Project Overview" or similar dashboard |
| Document Register | "Document register" |
| Compare | "Compare documents" |
| Tag Reconciliation | "Tag reconciliation" |
| Equipment Schedule | "Equipment schedule" |
| Action Register | "Action register" |
| RFIs | "RFIs" / "Query control board" |
| Defects | "Defects" / "Punch-list control board" |
| Procurement Planner | "Procurement planner" |
| Commissioning | "Commissioning" |
| Tender Quote Review | "Tender quote review" |
| Audit Log | "Audit log" |
| Local AI Assistant | "Local AI assistant" |
| Project Knowledge Chat | "Project knowledge" |

**Note:** Any page that throws an unhandled exception (red Streamlit error box at top of page) is a **Critical defect** — record the exact error message.

---

## 1. Home Page

### Purpose
Dashboard showing project KPIs and an AI-generated project health summary.

### 1.1 KPI Tiles

Navigate to **Home**.

**Expected KPI tiles (row 1 — 3 tiles):**
- **Documents** — count of documents in the register (starts at 0 until you upload)
- **Open RFIs** — starts at 0
- **Open Defects** — should show **2** (pre-seeded: duct insulation + access panel)

**Expected KPI tiles (row 2 — 2 tiles):**
- **Open Actions** — should show **6** (pre-seeded action items)
- **AI assists** — count of `ai_assist` audit events; starts at 0; increments each time you press Generate on any AI panel throughout testing

**Defects to watch:**
- Tiles showing 0 when they should show non-zero values (seed data not loading)
- Tiles overflowing or truncating text on narrow viewport
- Delta value on "AI assists" tile (shows "+N in last 30 days") not incrementing after AI use

### 1.2 AI: Project Health Summary Panel

**Pre-condition:** Ollama must be running with `gemma4:e4b`.

1. Scroll down to the "AI: project health summary" panel (blue "Local AI · draft only" badge).
2. Confirm helper text reads something like: "Drafts are advisory only…"
3. Press **Generate draft**.
4. **Expected:** Spinner appears, then a warning banner ("Review required — this is a draft") and an editable text area with the AI summary.
5. The summary should reference: open defects, open actions, project name. It should NOT contain fabricated dates, invented RFI numbers, or dollar amounts not fed to it.
6. Press **Regenerate draft** — confirm it re-runs and produces a new draft.
7. Press **Clear** — confirm the text area disappears and the shimmer placeholder returns.

**Defects to watch:**
- Spinner never resolves (Ollama timeout)
- AI output contains "I have saved…" or similar language implying it wrote records
- Warning banner missing above the editable text area
- "AI assists" KPI on Home does not increment after generation

---

## 2. Document Register

### Purpose
Upload, categorise, and AI-analyse project documents. The backbone for all comparison and gap-scan workflows.

### 2.1 Upload — Specification / Brief

1. Navigate to **Document Register**.
2. Click **Upload Document** (or expand the upload section).
3. Fill in the form:
   - **File:** Browse to `data/demo/trial/docs/09_Specifications_Briefs/Base Building Brief 13 October 2022_r15.1.pdf`
   - **Title:** `Base Building Brief`
   - **Discipline:** `Mechanical`
   - **Status:** `Superseded` (this is the old revision)
   - **Revision:** `r15.1`
4. Submit. **Expected:** Success message. Document appears in the register table.
5. Repeat for the newer revision:
   - **File:** `09_Specifications_Briefs/Base Building Brief 13.05.24_r16.pdf`
   - **Title:** `Base Building Brief`
   - **Discipline:** `Mechanical`
   - **Status:** `For Construction`
   - **Revision:** `r16`
6. Upload the HVAC scope/return brief:
   - **File:** `09_Specifications_Briefs/ECJ-ME-RPT-00004 (G)_Mezzanine & Mezzanine Roof Return Brief_Specification.pdf`
   - **Title:** `Mezzanine Roof Return Brief & Specification`
   - **Discipline:** `Mechanical`
   - **Status:** `For Construction`
   - **Revision:** `G`

**Defects to watch:**
- Upload button does nothing (form submit broken)
- File name with parentheses `(G)` causes a path error
- Duplicate title/revision not flagged (or crashes)
- Document does not appear in table after upload

### 2.2 Upload — Air Schematics (Revision Pair)

Upload one old and one new revision of the same schematic:

1. **File:** `01_Schematics_Air/ECJ-ME-11001[I] - AIR SCHEMATIC - SHEET 1_OUT.pdf`
   - Title: `Air Schematic Sheet 1`, Discipline: `Mechanical`, Status: `Superseded`, Revision: `I`
2. **File:** `01_Schematics_Air/ECJ-ME-11001[J] - AIR SCHEMATIC - SHEET 1.pdf`
   - Title: `Air Schematic Sheet 1`, Discipline: `Mechanical`, Status: `For Construction`, Revision: `J`

**Defect to watch:** Filenames with square brackets `[I]` must not cause upload errors. If they do, note it as a **High** defect.

### 2.3 Upload — AHU Schedule

1. **File:** `05_Schedules_AHU/nSFM AHU Schedule_IFC_A.xlsx`
   - Title: `AHU Schedule (nSFM IFC)`, Discipline: `Mechanical`, Status: `Issued for Construction`, Revision: `A`
2. **File:** `05_Schedules_AHU/WJV-MS-SCD-05 Air Handling Unit Schedule MASTER.xlsx`
   - Title: `AHU Schedule (WJV Master)`, Discipline: `Mechanical`, Status: `For Construction`, Revision: `7` (or latest)

**Note:** XLSX files should be accepted. If only PDF is accepted, note as a **Medium** defect.

### 2.4 Upload — Duct/Pipe Layout Drawing (Revision Pair for Compare)

1. **File:** `03_Drawings_DuctPipeLayout/ECJ-ME-13051_D - DUCT AND PIPE LAYOUT - MEZZANINE ROOF ZONE 1.pdf`
   - Title: `Duct & Pipe Layout - Zone 1`, Discipline: `Mechanical`, Status: `Superseded`, Revision: `D`
2. **File:** `03_Drawings_DuctPipeLayout/ECJ-ME-13051[G] - DUCT AND PIPE LAYOUT - MEZZANINE ROOF ZONE 1.pdf`
   - Title: `Duct & Pipe Layout - Zone 1`, Discipline: `Mechanical`, Status: `For Construction`, Revision: `G`

### 2.5 Upload — BMS & Commissioning

1. **File:** `07_Schedules_BMS/ECJ-ME-SCH-00007 BMS Master Point List_Rev7.xlsx`
   - Title: `BMS Master Point List`, Discipline: `Electrical/Controls`, Status: `For Construction`, Revision: `7`
2. **File:** `10_Commissioning/ECJ-QA-CITC-11017 Commissioning - AHU - AHU-MR-04-PZ.pdf`
   - Title: `Commissioning ITP - AHU-MR-04-PZ`, Discipline: `Commissioning`, Status: `For Construction`, Revision: `1`

### 2.6 Register Table Checks

After uploading the above documents:

1. **Expected:** Register table shows all uploaded documents with columns: Title, Revision, Discipline, Status, Uploaded date.
2. Select each document in the table — a detail panel should appear on the right.
3. Confirm the detail panel shows: file name, upload date, discipline, status, revision.
4. Check the **Manual override** controls: Title, Discipline, Status, Revision fields should be editable and saveable.

**Defects to watch:**
- Table not updating after upload (requires page refresh — should auto-rerun)
- Selecting a document does not populate the detail panel
- Override save button throws an error

### 2.7 AI: Document Gap & Risk Scan

**Pre-condition:** Ollama running. At least one PDF document uploaded (use the Base Building Brief r16).

1. In the Register, select **"Base Building Brief"** (r16 version).
2. Scroll to the AI panel in the detail section — should show **"AI: Gap & Risk Scanner"** or similar.
3. Press **Analyse** (or **Generate draft**).
4. **Expected output:** A list of gaps and risks extracted from the document. Each entry should indicate whether it is a "Gap" or "Risk", with a brief description of the issue.
5. The output should NOT contain fabricated equipment tags (e.g., AHU-XX-99) or invented drawing numbers.
6. **"Create RFI from gap"** button: Click this next to one of the gap rows. Confirm you are taken to/shown the RFI Create form with the gap description pre-filled in the query text. Do NOT submit the RFI yet (just verify the prefill works).

**Defects to watch:**
- Analysis button missing for a document that was successfully uploaded
- AI output is raw JSON visible to the user (parser failed)
- "Create RFI" button does not prefill the RFI form
- Gap/Risk classification shows values other than "Gap" or "Risk"

### 2.8 AI: Document Priority Ranking

1. With the same document selected, find the **"AI: Document Priority Ranking"** panel.
2. Press **Generate**.
3. **Expected:** A priority classification (Critical / High / Medium / Low) with a brief rationale.
4. There should be an **"Apply priority"** button or similar — clicking it should update the document's priority field.

### 2.9 AI: HVAC Scope Extraction

1. Select **"Mezzanine Roof Return Brief & Specification"** document.
2. Find the **"AI: HVAC Scope Extraction"** panel.
3. Press **Generate**.
4. **Expected:** Structured output listing HVAC systems/equipment referenced in the document (systems, areas, equipment types). Source text should be quoted or referenced, not invented.

---

## 3. Compare

### Purpose
Compare two revisions of the same document to detect changes. Feeds the AI action-item generation workflow.

### 3.1 Basic Compare — Base Building Brief

1. Navigate to **Compare**.
2. In the **Document A** selector, choose `Base Building Brief — r15.1 (Superseded)`.
3. In the **Document B** selector, choose `Base Building Brief — r16 (For Construction)`.
4. Click **Run comparison**.
5. **Expected:** A results panel showing:
   - Status: Completed (or similar)
   - Change summary: sections added/removed/modified
   - A diff preview or change list
6. If text extraction fails (e.g., scanned PDF), the status should say "Skipped" or "No text extracted" — **not** crash.

**Defects to watch:**
- Comparing the same document to itself produces a "changes found" result (should produce "no changes")
- Crash or unhandled exception during compare run
- Results panel empty with no status message

### 3.2 Basic Compare — Air Schematic Revision Pair

1. Document A: `Air Schematic Sheet 1 — Rev I (Superseded)`
2. Document B: `Air Schematic Sheet 1 — Rev J (For Construction)`
3. Run comparison.
4. **Expected:** Results appear. Schematics are typically image-heavy PDFs; text extraction may produce limited output. The status should clearly indicate what was or wasn't extracted — it should not crash.

### 3.3 Basic Compare — AHU Schedule XLSX Pair

1. Document A: `AHU Schedule (nSFM IFC) — Rev A`
2. Document B: `AHU Schedule (WJV Master) — Rev 7`
3. Run comparison.
4. **Expected:** XLSX text content compared. Some column/row data should be visible in the diff output.

### 3.4 AI: Change Summary

**Pre-condition:** A completed compare result exists (from 3.1).

1. After running the Base Building Brief compare, look for **"AI: change summary"** panel in the results area.
2. Press **Generate draft**.
3. **Expected:** Plain-English summary of what changed between the two brief revisions. Should reference actual content differences, not fabricated ones.
4. The draft should appear in an editable text area with the "Review required" warning banner.

**Defects to watch:**
- AI panel not appearing after compare runs successfully
- AI output references equipment tags or drawing numbers not present in either document

### 3.5 AI: Schedule Impact Predictor

1. With a compare result loaded (any pair), find the **"AI: schedule impact predictor"** panel.
2. Press **Generate draft**.
3. **Expected:** A structured output listing which work activities could be impacted by the detected changes, with a risk level (High/Medium/Low) per item.
4. Output format should be a list — not free prose. If it appears as raw JSON, the parser failed (**High** defect).

### 3.6 AI: Action Register Draft (Tasks from Change)

1. With the Base Building Brief compare result loaded, find the **"AI: action register draft"** panel.
2. Press **Generate draft**.
3. **Expected:** A table (editable `st.data_editor`) appears with proposed action items. Each row should have: Title, Description, Priority, Trade.
4. Tick 2–3 rows in the checkbox column.
5. Press **"Save selected to Action Register"**.
6. **Expected:** Success message. Navigate to Action Register page and confirm the saved items now appear there.

**Defects to watch:**
- Data editor not rendering (raw JSON shown instead)
- Checkbox column missing or non-interactive
- Save button present but disabled even after ticking rows
- Actions saved but not appearing in Action Register

### 3.7 Export Compare Results

1. With a compare result loaded, find the **Export** button (HTML or CSV download).
2. Click export.
3. **Expected:** File downloads to your browser's default download location. File is not empty (open it and verify it contains the compare result data).

---

## 4. Equipment Schedule

### Purpose
Import and manage the HVAC equipment register. Pre-seeded with 19 items. Also hosts the AI equipment schedule normalisation panel.

### 4.1 View Pre-Seeded Equipment

1. Navigate to **Equipment Schedule**.
2. **Expected:** A table of 19 equipment items appears (AHUs, FCUs, VAVs, EFs, pumps, cooling tower).
3. Columns should include: Tag, Duty Description, Manufacturer, Model, Capacity (kW), Location.
4. Click on a row — a detail panel should show the full record including any linked RFIs or defects.
   - AHU-L03-01 should show **linked defect** (duct insulation) from pre-seeded data.

**Defects to watch:**
- Table empty despite seed being confirmed
- Row click does not populate detail panel
- Linked RFI/defect count showing 0 for AHU-L03-01 when defects are seeded

### 4.2 Import Equipment from XLSX

1. Find the **Import schedule** button or expander.
2. Browse to `05_Schedules_AHU/WJV-MS-SCD-05 Air Handling Unit Schedule MASTER.xlsx`.
3. Run the import.
4. **Expected:** Import result shows rows imported/updated count. Existing tags update rather than duplicate.
5. Check the table — no duplicate AHU entries should exist.

**Defects to watch:**
- Import creates duplicate rows for tags already in the DB (upsert logic broken)
- Import crashes on XLSX with merged cells or non-standard formatting
- Import completes but count shows 0

### 4.3 AI: Equipment Schedule Normalisation

**Pre-condition:** Ollama running.

1. Find the **"AI: equipment schedule normalisation"** panel on the Equipment Schedule page.
2. Press **Generate draft**.
3. **Expected:** The AI reviews the imported schedule and suggests normalisation — e.g., standardising tag formats, flagging missing data fields, suggesting consistent naming conventions.
4. Output should appear in an editable text area with the "Review required" banner.
5. No records are written by the AI — it is draft-only.

---

## 5. Tag Reconciliation

### Purpose
Reconcile equipment tags across multiple source documents (drawing register, equipment schedule, schematic/BMS). Pre-seeded with 3 CSV sources containing intentional mismatches.

### 5.1 View Pre-Seeded Reconciliation Run

1. Navigate to **Tag Reconciliation**.
2. **Expected:** A reconciliation run already exists (from seed). The page should show:
   - Source counts: ~19 drawing tags, ~19 schedule tags, ~16 schematic tags
   - Suggested mappings count
   - Missing tags count (at least `FCU-L01-03`, `FCU-L02-01–04`, `VAV-L02-02/03`, `VAV-L03-02`, `CWP-B1-01/02` are missing from schematic)
3. The intentional mismatches to look for:
   - `AHU L03-01` (space not dash) in schedule — should map to `AHU-L03-01` with high confidence
   - `CWP-B101` (no dash) in schedule — should map to `CWP-B1-01` with lower confidence

**Defects to watch:**
- Page shows "No runs found" despite seed completion
- Mismatched tags not showing as suggestions (reconciliation engine not working)
- Confidence scores all showing 0 or 1.0 uniformly (scoring not computing)

### 5.2 Approve/Reject Mappings

1. In the reconciliation results, find the suggested mappings table.
2. Review the `AHU L03-01` → `AHU-L03-01` suggestion — it should have high confidence (≥ 0.88).
3. Approve it using the approve control.
4. **Expected:** Success message. The approved mapping moves to the "Approved" section or the row is marked approved.
5. Find `CWP-B101` → `CWP-B1-01` (lower confidence). Try **rejecting** it.
6. **Expected:** Row marked rejected. Count updates.

**Defects to watch:**
- Approve button triggers no visible feedback
- Approved row reappears as unapproved on page refresh
- Reject option missing

### 5.3 New Reconciliation Run

1. Find the **"Run new reconciliation"** section or button.
2. Upload new sources using the pre-organised CSVs. These are the seed CSVs that were auto-generated at `data/demo/trial/tags/`:
   - Source A: `data/demo/trial/tags/drawing.csv`
   - Source B: `data/demo/trial/tags/schedule.csv`
   - Source C: `data/demo/trial/tags/schematic.csv`
3. Set similarity threshold to **0.85** and run.
4. **Expected:** New run appears. Results consistent with step 5.1 findings.

### 5.4 AI: Mismatch Explainer

1. After a reconciliation run, find the **"AI: mismatch explainer"** panel.
2. Press **Generate draft**.
3. **Expected:** Plain-English explanation of why the mismatched tags differ and what action should be taken (update the schedule, raise an RFI, etc.).
4. The draft is advisory — no tag records are modified by the AI.

### 5.5 Approve → Export

1. Approve at least one mapping.
2. Find the **Export** button (approved mappings CSV or similar).
3. Download and verify file contains the approved mapping rows.

---

## 6. Action Register

### Purpose
Track action items from document review, compare analysis, and site inspections. Pre-seeded with 6 items.

### 6.1 View Pre-Seeded Actions

1. Navigate to **Action Register**.
2. **Expected:** Table of 6 action items:
   - "Confirm AHU-L03-01 design airflow rating with manufacturer" — Priority: High
   - "Obtain BMS points schedule for AHU integration" — Priority: High
   - "Clarify smoke damper control interface — AHU-L03-02" — Priority: Critical
   - "Update commissioning checklist — Level 3 mechanical plant room" — Priority: Medium
   - "Verify electrical load for CT-RF-01 cooling tower" — Priority: Medium
   - "Review insulation specification for L3 supply ductwork" — Priority: High
3. All should have Status: **Open**.

**Defects to watch:**
- Fewer than 6 items shown
- Priority colours/badges not distinguishing Critical from High from Medium
- Due dates not displaying

### 6.2 Create Manual Action

1. Find the **Create action** form (expand or button).
2. Fill in:
   - **Title:** `Test action — created during QA`
   - **Description:** `This action was created as part of the QA test run.`
   - **Priority:** `Low`
   - **Assignee:** `QA Tester`
   - **Due date:** Any future date
3. Submit.
4. **Expected:** Action appears in the table. Total count is now 7.

### 6.3 Patch Action Status

1. Select the newly created test action.
2. Change **Status** to `In Progress`.
3. Save.
4. **Expected:** Status updates in the table immediately.

### 6.4 View Actions from Compare (if done in section 3.6)

1. If actions were saved from the AI: Action Register Draft in Compare (section 3.6), confirm they appear here with a `source_compare_id` reference or similar indicator.
2. These should be distinct from the 6 pre-seeded items.

---

## 7. RFIs (Request for Information)

### Purpose
Raise, manage, and close RFIs with due-date pressure, linked equipment, and AI draft assistance.

### 7.1 Summary Tiles Check

1. Navigate to **RFIs**.
2. **Expected:** Summary row showing: Open (0), Overdue (0), Answered, Closed, Linked counts. All zero at start (no RFIs pre-seeded beyond what you create).

### 7.2 AI: RFI Draft

**Pre-condition:** Ollama running, Trial Project selected.

1. Expand the **Create RFI** section.
2. Find the **"AI: RFI draft"** panel inside the Create section.
3. Press **Generate draft**.
4. **Expected:** An editable text area appears with a suggested RFI in the format:
   - Title line
   - Query text
   - References block
5. The draft should NOT auto-save anything — only an `ai_assist` audit row is written.
6. Copy the suggested title into the **Title** field of the Create RFI form.

### 7.3 Create an RFI Manually

1. In the Create RFI form:
   - **Number:** `RFI-001`
   - **Title:** `Clarify AHU-L03-01 design airflow — schedule vs drawing conflict`
   - **Raised date:** Today
   - **Response due date:** 7 days from today
   - **Raised by:** `Jordan Huynh`
   - **Related equipment tag:** `AHU-L03-01`
   - **Query text:** `Equipment schedule Rev B shows 2.5 m³/s but duct sizing drawing DA-L03-001 Rev A sizes for 3.0 m³/s. Please confirm correct design airflow parameter before ductwork fabrication commences.`
2. Submit.
3. **Expected:** "Created RFI `rfi_...`" success message. RFI appears in the Open tab.

### 7.4 Create a Second RFI

1. Create another RFI:
   - **Number:** `RFI-002`
   - **Title:** `Smoke damper control interface — AHU-L03-02`
   - **Raised date:** Today
   - **Response due date:** 3 days from today (set to be overdue soon — for testing the Overdue tab)
   - **Raised by:** `Jordan Huynh`
   - **Related equipment tag:** `AHU-L03-02`
   - **Query text:** `Spec Section 15900 requires smoke damper integration with EWIS panel but the M&E services drawing shows no wiring interface. Please provide detail.`
2. Submit.

### 7.5 Open Tab — Register and Detail

1. Click the **Open** tab.
2. **Expected:** Table shows RFI-001 and RFI-002. Columns: #, Title, Raised, Due, Related, Status, Flag.
3. Select RFI-001 in the dropdown.
4. **Expected:** Detail panel shows full query text, equipment tag `AHU-L03-01`, status badge, due date.

### 7.6 Status Update

1. With RFI-001 selected, change status from **Open** to **In Progress**.
2. Press **Update status**.
3. **Expected:** Status badge changes to "In Progress". Table updates.

### 7.7 Close an RFI

1. With RFI-001 selected (status: In Progress or Answered):
2. Set **Closed date** to today.
3. Set **Closed by** to `Jordan Huynh`.
4. Click **Close RFI**.
5. **Expected:** Confirmation dialog/button appears ("This will move the RFI to the Closed tab").
6. Confirm.
7. **Expected:** RFI-001 disappears from Open tab, appears in **Closed** tab.

### 7.8 Overdue Tab

1. Click the **Overdue** tab.
2. If RFI-002's due date is in the past, it should appear here with an "OVERDUE" badge.
3. If it's not yet overdue (you just set it 3 days from now), this tab may be empty — note that and proceed.

**Defects to watch:**
- Closing an RFI that is still "Open" (not "Answered") — app should allow this but may warn
- RFI does not appear in Closed tab after close action
- Overdue flag not showing on a genuinely overdue RFI
- Widget key conflicts causing Streamlit errors when switching between tabs (this was a known bug that was fixed — confirm it's resolved)

---

## 8. Defects (Punch List)

### Purpose
Capture and manage site defects with severity, evidence photos, equipment links, and AI-assisted resolution notes.

### 8.1 View Pre-Seeded Defects

1. Navigate to **Defects**.
2. **Expected:** 2 pre-seeded defects in the Open tab:
   - "Duct insulation incomplete — Level 3 supply duct (AHU-L03-01 discharge)" — Severity: High
   - "AHU-L03-02 maintenance access panel missing hardware" — Severity: Medium

### 8.2 Summary Tiles

**Expected:**
- Total: 2, Open: 2, High/Critical: 1, Closed: 0, Photos: 0, Linked: 2 (both have equipment tags)

**Defects to watch:** "Linked" count showing 0 despite equipment tags being set.

### 8.3 Defect Detail Panel

1. In the Open tab, select the first defect (duct insulation).
2. **Expected:** Detail panel shows:
   - Status badge: Open
   - Severity badge: High
   - Description text
   - Equipment tag: `AHU-L03-01`
   - Location text

### 8.4 AI: Resolution Notes Draft

**Pre-condition:** Ollama running.

1. With the duct insulation defect selected, find **"AI: resolution notes draft"** panel.
2. Press **Generate draft**.
3. **Expected:** Suggested resolution notes including: what to inspect, what corrective work is required, verification steps. Should mention duct insulation, AHU-L03-01 context.
4. The draft should NOT say "I have saved" or similar — it is advisory text for the user to copy into the close form.
5. Review required banner must be visible above the editable text area.

### 8.5 Create a New Defect (with Photo)

1. Expand **Create defect**.
2. Fill in:
   - **Location:** `Level 3 — Mezzanine roof, Zone 4`
   - **Equipment tag:** `CT-RF-01`
   - **Description:** `Water treatment chemical dosing system not installed. Connection points visible but no dosing equipment present. Contractor to confirm scope.`
   - **Severity:** `High`
   - **Raised date:** Today
   - **Target close date:** 14 days from today
   - **Photo:** Upload any image file (JPG/PNG) from your computer — a phone photo or screenshot is fine
3. Submit.
4. **Expected:** "Created defect `defect_...`" message. Defect appears in Open tab.

### 8.6 Photo Display

1. Select the defect you just created (CT-RF-01).
2. **Expected:** The photo appears in the detail panel (thumbnail, ~260px wide).
3. If no photo uploaded, shows "No photo attached." — not an error.

**Defects to watch:**
- Photo upload causes a crash
- Photo does not display (shows broken image or missing-on-disk message)
- Defect created successfully but photo path stored is wrong (image missing on disk)

### 8.7 Close a Defect

1. Select the access panel defect (AHU-L03-02).
2. Set **Closed date** to today.
3. In **Resolution notes:** type `Manufacturer supplied and installed correct quick-release fasteners. Hardware verified on site. Defect closed.`
4. Click **Close defect** → confirm.
5. **Expected:** Defect moves to Closed tab. Summary tiles update: Open=2, Closed=1.

### 8.8 CSV Export

1. Find the **Download CSV** button on the Defects page.
2. Click it.
3. **Expected:** CSV file downloads. Open it and confirm it contains all defect rows with columns: defect_id, location, equipment_tag, description, severity, raised_date, target_close_date, status, photo_path, closed_date, resolution_notes.

---

## 9. Procurement Planner

### Purpose
Model procurement cashflow for long-lead HVAC items. Pre-seeded with 5 procurement items totalling $418,000.

### 9.1 View Pre-Seeded Plan

1. Navigate to **Procurement Planner**.
2. **Expected:** A results panel or table showing the 5 pre-seeded items:
   - AHU supply & installation (Daikin) — $185,000 — Lead: 84 days
   - VAV boxes (Trox) — $48,000 — Lead: 42 days
   - BMS integration — $62,000 — Lead: 28 days
   - Ductwork fabrication — $95,000 — Lead: 21 days
   - Thermal insulation — $28,000 — Lead: 14 days
3. Order-by dates should be calculated (need_date minus lead_days minus buffer_days).
4. Any item where order_by_date has already passed should show a risk flag.

**Defects to watch:**
- Cashflow chart not rendering (plotly error)
- Risk flags not showing for items where order_by_date < today

### 9.2 Run a New Procurement Plan

1. Find the **Create plan / Run planner** form.
2. Add at least one item manually:
   - **Item name:** `FCU supply — Fantech FC-EC series`
   - **Lead days:** `35`
   - **Buffer days:** `7`
   - **Need date:** 60 days from today
   - **Total cost:** `38000`
   - **Deposit %:** `25`
   - **Delivery %:** `65`
3. Run the plan.
4. **Expected:** Order-by date calculated. Deposit and delivery cashflow events shown on timeline/chart.

### 9.3 AI: Cashflow Mitigation Plan

**Pre-condition:** Ollama running, a plan result loaded.

1. Find the **"AI: cashflow mitigation plan"** panel.
2. Press **Generate draft**.
3. **Expected:** Advisory text covering: which items are at risk, suggested mitigation strategies (early ordering, staged delivery, cashflow smoothing). No dollar amounts should be fabricated — it should work from the numbers provided.
4. Review required banner visible.

---

## 10. Commissioning

### Purpose
Manage commissioning checklists and generate commissioning packs. Hosts AI missing-items chase note generation.

### 10.1 Upload Commissioning Checklist Template

1. Navigate to **Commissioning**.
2. Find the checklist template upload or configuration section.
3. Upload: `10_Commissioning/ECJ-QA-CITC-11017 Commissioning - AHU - AHU-MR-04-PZ.pdf`
4. **Expected:** Template accepted. Checklist items parsed from the PDF (if text-extractable) or template stored for reference.

**Note:** Commissioning PDFs are often form-based and may not be text-extractable. If the app falls back gracefully (shows "template stored, items not extractable"), this is acceptable — note it.

### 10.2 Generate Commissioning Pack

1. Find the **Generate pack** section.
2. Select the AHU-MR-04-PZ template (or the one you uploaded).
3. Fill in: Area/System = `Level 3 Mechanical Plant`, equipment scope = `AHU-L03-01, AHU-L03-02`.
4. Generate the pack.
5. **Expected:** Pack created with a pack ID. Files organised into pack folder. Download/view pack button available.

**Defects to watch:**
- Pack generation crashes
- Pack created but no download link
- Pack folder empty on disk despite success message

### 10.3 AI: Missing Items Chase Note

1. After pack generation, find **"AI: missing-items chase note"** panel.
2. Press **Generate draft**.
3. **Expected:** A draft email or site instruction noting which checklist items are outstanding and requesting completion before handover.
4. Editable text area with review banner.

### 10.4 Refrigerant Recording

1. Find the **Record refrigerant charge** section.
2. Fill in: Equipment tag = `AHU-L03-01`, Refrigerant type = `R-410A`, Charge (kg) = `4.2`, Technician = `Jordan Huynh`.
3. Submit.
4. **Expected:** Record saved. Audit Log should later show a `pack_refrigerant_record` event (not `pack_generate` — these are separate event types).

---

## 11. Tender Quote Review

### Purpose
AI-assisted compliance checking of subcontractor/supplier tender quotes against specification requirements.

### 11.1 Load Tender Document

1. Navigate to **Tender Quote Review**.
2. **Note:** There is no pre-uploaded tender document in the demo set. Use the **Base Building Brief r16** as a proxy specification, or use the **Return Brief specification** as the reference.
3. Select a reference document from the register (or upload the brief spec as the "specification to check against").
4. In the tender/quote text area, paste or type a sample quote scope:
   ```
   We propose to supply and install the following mechanical services for the Mezzanine Roof:
   - 2x Daikin AHU units as per schedule, R-410A refrigerant, 380V 3-phase supply
   - VAV boxes per drawing ECJ-ME-13051
   - All ductwork per drawing ECJ-ME-13053
   - Commissioning of all installed mechanical plant
   Price: $295,000 ex GST
   Lead time: 14 weeks from order
   ```

### 11.2 AI: Tender Quote Compliance Check

1. Press **Generate draft** / **Check compliance**.
2. **Expected:** A structured output listing:
   - Items from the spec that ARE covered by the quote
   - Items from the spec that are NOT covered (gaps)
   - Risk flags (e.g., lead time conflict, missing commissioning scope, refrigerant type mismatch)
3. Output should be structured (list-based), not free prose.
4. If output is raw JSON, the parser failed — **High** defect.

**Defects to watch:**
- Page crashes if no document is selected
- AI compliance output fabricates spec clauses not present in the document
- Risk level column absent from output

---

## 12. Audit Log

### Purpose
View all system events with filtering, AI timeline explanation, and rollback capability.

### 12.1 View All Events

1. Navigate to **Audit Log**.
2. **Expected:** A chronological event list showing all actions taken during this test session, including:
   - `project_create` (from seed)
   - `equipment_import` (from seed)
   - `tag_import`, `tag_reconcile`, `tag_approve` (from seed)
   - `action_create` × 6 (from seed)
   - `defect_create` × 2 (from seed)
   - `procurement_plan` (from seed)
   - Various events from your testing: `document_upload`, `rfi_create`, `rfi_patch`, `defect_patch`, `ai_assist`, etc.

### 12.2 Filter by Event Type

1. Use the **event type filter** multiselect.
2. Select only **`ai_assist`** events.
3. **Expected:** Only AI assist rows shown. Count should match the number of times you pressed Generate during testing.
4. Press the **"AI assists" quick filter button** (if present) — should set the multiselect to `[ai_assist]` in one click.

### 12.3 AI Assist Row Detail

1. Select an `ai_assist` row from the list.
2. **Expected:** Detail panel shows:
   - Task name (e.g., `project_health`, `rfi_draft`)
   - Model used (`gemma4:e4b`)
   - **"Context fed to AI"** section listing what context keys/counts were passed (e.g., "5 equipment items, 2 defects")
   - Raw JSON payload (minimised or expandable)
3. The context section should be human-readable, not raw JSON.

### 12.4 Filter Presets

Test each quick-filter button:
- **"AI assists"** → filters to `ai_assist` only
- **"Governance"** (or "Key events") → filters to `tag_approve`, `pack_generate`, `compare_export`
- **"Rollbacks"** → filters to `rollback` events (may be empty)
- **"Clear filters"** → resets multiselect to show all events

**Defects to watch:**
- Quick filter buttons not updating the multiselect
- Multiselect change does not refresh the event list

### 12.5 Rollback Test

1. Find a **`tag_approve`** event in the audit log (from the seed's auto-approval step).
2. Look for a **Rollback** button on that event's detail panel.
3. Click **Rollback**.
4. **Expected:** A confirmation step before execution. Confirm rollback.
5. **Expected:** `rollback` event appears in the audit log. The tag approval is reversed (previously approved mappings are now unapproved or removed).
6. Navigate to Tag Reconciliation to verify the rollback took effect.

**IMPORTANT:** After confirming the rollback works, you do not need to re-approve. The rollback test is complete.

**Defects to watch:**
- Rollback button missing on reversible events
- Rollback executes without any confirmation step
- Rollback event not appearing in the audit log after execution
- Rollback does not actually reverse the database state

---

## 13. Local AI Assistant

### Purpose
Dedicated cockpit page showing all AI capabilities, Ollama status, and embedded project health analysis.

### 13.1 Page Load and Status Block

1. Navigate to **Local AI Assistant**.
2. **Expected top of page:**
   - Page header: "Local AI assistant" or similar
   - Ollama status block (3 metric tiles): "Local AI: On/Off", "Model: gemma4:e4b", "Ollama: Ready/Not ready"
   - If Ollama not running: warning message + setup commands expander
3. **Expected:** The embedded "AI: project health summary" panel below the cockpit status block shows `show_status=False` — meaning the panel does NOT show a second Ollama warning/setup expander. This would be a duplicate if present. **Confirm there is only ONE Ollama warning on the page, not two.**

**Defects to watch:**
- Two separate Ollama status blocks / setup expanders on the same page (double-render bug)
- Page crashes if Ollama is not running (should degrade gracefully)

### 13.2 Context Cockpit

1. Find the **Context cockpit** section (or Register context expander).
2. **Expected:** Shows a summary of what project data is available to feed to AI: document count, equipment count, RFI count, defect count, action count, etc.
3. Expand the **Register** section — should list uploaded documents.

### 13.3 Generate from Cockpit

1. Press **Generate draft** in the embedded health summary panel.
2. **Expected:** Same behaviour as Home page AI panel — spinner, draft output, editable text area, review banner.

---

## 14. Project Knowledge Chat

### Purpose
Freeform search and AI Q&A grounded in project records. Uses all uploaded documents and DB records as evidence.

### 14.1 Search Mode

1. Navigate to **Project Knowledge Chat**.
2. In the search box, type: `AHU-L03-01`
3. Press **Search** (or Enter).
4. **Expected:** Results showing all project records mentioning AHU-L03-01: the equipment record, the linked defect, action items referencing it, any uploaded documents mentioning it.

### 14.2 Ask AI (Evidence-Grounded)

**Pre-condition:** Ollama running.

1. In the chat input, type: `What are the outstanding issues with AHU-L03-01?`
2. Press **Ask AI**.
3. **Expected:** A response citing evidence from the project records — should mention the defect (duct insulation), the action item (airflow rating confirmation), the RFI (if created in section 7.3).
4. Each claim should have a citation `[K1]`, `[K2]` etc. referencing the evidence source.
5. The AI should NOT invent equipment tags, dates, or issues not present in the evidence.

### 14.3 Ask about Documents

1. Type: `What does the return brief say about the mezzanine roof HVAC scope?`
2. Press **Ask AI**.
3. **Expected:** Response grounded in the uploaded Return Brief PDF (if text-extractable). If text could not be extracted, response should acknowledge limited evidence rather than fabricating content.

### 14.4 Clear Conversation

1. Press **Clear** (or clear button).
2. **Expected:** Chat history cleared. Search/input field reset.

**Defects to watch:**
- AI responds without any citations
- AI fabricates specific measurements, tag numbers, or document clause numbers not in the evidence
- Search returns zero results for `AHU-L03-01` despite the equipment record existing
- Chat history persists across page navigation and return (may or may not be intentional — note it either way)

---

## 15. Cross-Page Integration Checks

These verify that data written on one page appears correctly on another.

| Action | Where written | Where to verify |
|---|---|---|
| Create RFI-001 linked to AHU-L03-01 | RFIs page | Equipment Schedule → select AHU-L03-01 → linked RFIs |
| Create defect linked to CT-RF-01 | Defects page | Equipment Schedule → select CT-RF-01 → linked defects |
| Save actions from Compare AI draft | Compare page | Action Register → confirm new rows |
| Close a defect | Defects page | Audit Log → `defect_patch` event with `status=Closed` |
| Generate AI draft | Any page | Home → AI assists KPI increments; Audit Log → new `ai_assist` row |
| Tag approve rollback | Audit Log | Tag Reconciliation → approved mappings reverted |

---

## 16. UI / UX Spot Checks

Run through these on any page:

### 16.1 Date Formatting

All dates should display in **Australian format: DD/MM/YYYY** (e.g., 07/05/2026).
- If any date shows in ISO (2026-05-07) or US format (05/07/2026), note it as a **Medium** defect.

### 16.2 Currency Formatting

All monetary amounts should display with **$ prefix** (e.g., $185,000.00 or $185k).
- No bare numbers without $ for cost fields.

### 16.3 Empty States

Navigate to each page **before** any data of that type exists (e.g., Commissioning before any pack is generated):
- **Expected:** A polite "No data yet" or "No items found" message — not an error or blank white space.

### 16.4 Narrow Viewport

Resize the browser window to approximately tablet width (~900px).
- KPI tiles should stack or resize — not overflow horizontally.
- Table columns should not clip data without scroll.
- AI panels should remain readable.

### 16.5 Error Handling

1. On the Register page, try submitting a document upload **without selecting a file**.
   - **Expected:** Validation error, not a crash.
2. On the RFI page, try submitting **without a Title**.
   - **Expected:** Validation error with a clear message.
3. On the Compare page, try comparing **a document with itself** (select same doc for both A and B).
   - **Expected:** Either an error message or a "no changes" result — not a crash.

---

## 17. Defect Severity Classification

Use this scale when logging findings:

| Severity | Definition | Examples |
|---|---|---|
| **Critical** | App crashes / data loss / security issue | Unhandled exception on page load, rollback deletes wrong data |
| **High** | Feature broken, no workaround | AI panel never returns output, upload crashes on bracket filenames, compare produces no output |
| **Medium** | Feature works but incorrectly | Wrong date format, duplicate equipment rows on re-import, missing audit event |
| **Low** | Minor UX issue | Button label unclear, tooltip missing, minor spacing issue |
| **Note** | Observation, not a defect | AI output quality variability, expected empty state, deferred feature |

---

## 18. What to Record

For each page tested, record:

1. **Page name**
2. **Test steps completed** (check off the section numbers)
3. **Defects found** — severity, page, description, reproduction steps, screenshot path (if browser automation can capture)
4. **AI output quality** — for each AI panel: did it produce sensible output? Any fabricated data?
5. **Performance observations** — any page taking > 5 seconds to load? Any AI generation taking > 60 seconds?
6. **Pass / Fail per section**

---

## 19. Test Order Recommendation

Run tests in this sequence to respect data dependencies:

1. **Section 0** — Launch & project selection
2. **Section 2** — Upload documents (creates register entries needed for Compare, Knowledge Chat)
3. **Section 1** — Home (now has documents to reference in AI context)
4. **Section 4** — Equipment Schedule (verify seed, test import)
5. **Section 5** — Tag Reconciliation (seed already done; test approve/reject/new run)
6. **Section 3** — Compare (requires uploaded documents from section 2)
7. **Section 6** — Action Register (some actions from Compare in section 3)
8. **Section 7** — RFIs
9. **Section 8** — Defects
10. **Section 9** — Procurement
11. **Section 10** — Commissioning
12. **Section 11** — Tender Quote Review
13. **Section 12** — Audit Log (all events now logged from prior steps)
14. **Section 13** — Local AI Assistant
15. **Section 14** — Project Knowledge Chat (richer now that docs + records exist)
16. **Section 15** — Cross-page integration checks
17. **Section 16** — UI/UX spot checks

---

*End of test manual. Total sections: 19. Estimated test duration: 3–4 hours for complete run with Ollama active; 1.5–2 hours for non-AI paths only.*
