# DocSync Scheduler — AI Features Test Manual (Manual Run)

**Audience:** Jordan Huynh (manual tester with Ollama running)
**Pre-condition:** All defects from QA report (F-001 to F-012) are now fixed.
**Ollama must be running** with `gemma4:e4b` for all sections.
**Trial Project must be selected** in the sidebar throughout.

This manual covers ONLY what Cowork could not test last time:
- All 11 AI "Generate draft" panels
- Document upload + downstream AI analysis workflows
- Rollback execution (now unblocked by F-011/F-012 fixes)
- Deferred cross-page integration checks that depend on uploads or AI output

---

## Before You Start

### Start the App

```powershell
cd "C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT"
$env:LOCAL_AI_ENABLED = "true"
$env:LOCAL_AI_MODEL = "gemma4:e4b"
python -m streamlit run app.py
```

Open `http://localhost:8501`. Select **Trial Project** in the sidebar.

### Confirm Ollama is Ready

On any AI panel you should see a green **"Local AI ready: gemma4:e4b"** status badge (or similar).
If it shows the "Local AI is disabled" warning — stop. Ollama is not running. Start it (`ollama serve`) and reload.

### Check Starting State

Before any AI tests, verify these pre-seeded values on **Home**:
- Open Defects: **2**
- Open Actions: **6**
- AI assists: **0** (or whatever the current count is — note it as your baseline)
- Tag Reconciliation page: should show **Step 2 Review** (not Step 1 Import) — this is the F-012 fix

---

## Section A — Home Page

### A.1 AI: Project Health Summary

1. Navigate to **Home**.
2. Scroll below the KPI tiles to the **"AI: project health summary"** panel.
3. Confirm the panel header shows a **blue "Local AI · draft only"** badge.
4. Confirm helper text is visible below the header (one sentence about the draft being advisory).
5. Press **Generate draft**.

**Expected behaviour:**
- Spinner shows ("Generating…")
- Spinner resolves within ~30 seconds (Gemma 4 on GPU) or ~90 seconds (CPU)
- A yellow/orange **"Review required — this is a draft"** warning banner appears above the text area
- An editable text area appears with the health summary

**Check the output content:**
- [ ] References "Trial Project" by name (or the project name)
- [ ] Mentions open defects (count or description)
- [ ] Mentions open actions (count or description)
- [ ] Does **NOT** contain fabricated drawing numbers (e.g., "ECJ-ME-99999") or invented RFI IDs
- [ ] Does **NOT** say "I have saved…" or "I have updated…" — it is advisory only
- [ ] Does **NOT** contain raw ISO dates like `2026-05-09` — should be formatted DD/MM/YYYY if dates appear
- [ ] Output starts with a recognisable section heading (not a preamble like "Here is a summary:")

6. Press **Regenerate draft** — confirm it re-runs and produces a fresh output (may differ slightly from first run).
7. Press **Clear** — confirm text area disappears and the "Generate draft" button returns.

**After generation:**
- Navigate back to **Home** and check the **AI assists** KPI tile — it should have incremented by 1 (or 2 if you regenerated).
- Check **Audit Log** — a new `ai_assist` row should be present with `task = project_health_summary`.

**Defects to record:**
- Spinner never resolves → **High** (Ollama timeout or connection error)
- Output starts with a lengthy chatty preamble ("Certainly! Here is your summary…") → **Medium** (system prompt rail not enforced)
- "Review required" banner missing → **Medium**
- AI assists KPI does not increment → **Medium**
- Raw JSON visible in output → **High** (parser failed)
- Second "Local AI" status block appearing on Home — should only be one inline banner in the panel, NOT a full setup expander → **Medium**

---

## Section B — Document Register (Uploads + AI)

This entire section was deferred by Cowork. Complete uploads first, then run AI panels.

### B.1 Upload — Specification Brief (Two Revisions)

1. Navigate to **Document Register**.
2. Expand **Upload Document**.
3. Upload the OLD revision first:
   - **File:** `data/demo/trial/docs/09_Specifications_Briefs/Base Building Brief 13 October 2022_r15.1.pdf`
   - **Title:** `Base Building Brief`
   - **Discipline:** `Mechanical`
   - **Status:** `Superseded`
   - **Revision:** `r15.1`
   - Submit. **Expected:** Green success message. Row appears in register.

4. Upload the NEW revision:
   - **File:** `data/demo/trial/docs/09_Specifications_Briefs/Base Building Brief 13.05.24_r16.pdf`
   - **Title:** `Base Building Brief`
   - **Discipline:** `Mechanical`
   - **Status:** `For Construction`
   - **Revision:** `r16`
   - Submit. **Expected:** Success. Second row appears. Both rows visible in table.

5. Upload the HVAC Return Brief:
   - **File:** `data/demo/trial/docs/09_Specifications_Briefs/ECJ-ME-RPT-00004 (G)_Mezzanine & Mezzanine Roof Return Brief_Specification.pdf`
   - **Title:** `Mezzanine Roof Return Brief`
   - **Discipline:** `Mechanical`
   - **Status:** `For Construction`
   - **Revision:** `G`
   - Submit.

**Defects to record:**
- Filename with parentheses `(G)` causes a path error → **High**
- Upload button does nothing (no error, no success) → **High**
- Document not appearing in table after upload (requires manual refresh) → **Medium**

### B.2 Upload — Schematics (Bracket Filenames — Critical Test)

These filenames contain square brackets `[I]` and `[J]` which are known to cause issues on Windows paths.

1. Upload:
   - **File:** `data/demo/trial/docs/01_Schematics_Air/ECJ-ME-11001[I] - AIR SCHEMATIC - SHEET 1_OUT.pdf`
   - **Title:** `Air Schematic Sheet 1`
   - **Discipline:** `Mechanical`
   - **Status:** `Superseded`
   - **Revision:** `I`
2. Upload:
   - **File:** `data/demo/trial/docs/01_Schematics_Air/ECJ-ME-11001[J] - AIR SCHEMATIC - SHEET 1.pdf`
   - **Title:** `Air Schematic Sheet 1`
   - **Discipline:** `Mechanical`
   - **Status:** `For Construction`
   - **Revision:** `J`

**Defects to record:**
- Any file upload crash involving `[I]` or `[J]` in the filename → **High**

### B.3 Upload — Duct Layout (Revision Pair for Compare)

1. Upload:
   - **File:** `data/demo/trial/docs/03_Drawings_DuctPipeLayout/ECJ-ME-13051_D - DUCT AND PIPE LAYOUT - MEZZANINE ROOF ZONE 1.pdf`
   - **Title:** `Duct & Pipe Layout - Zone 1`
   - **Discipline:** `Mechanical`
   - **Status:** `Superseded`
   - **Revision:** `D`
2. Upload:
   - **File:** `data/demo/trial/docs/03_Drawings_DuctPipeLayout/ECJ-ME-13051[G] - DUCT AND PIPE LAYOUT - MEZZANINE ROOF ZONE 1.pdf`
   - **Title:** `Duct & Pipe Layout - Zone 1`
   - **Discipline:** `Mechanical`
   - **Status:** `For Construction`
   - **Revision:** `G`

### B.4 AI: Document Gap & Risk Scan

**Pre-condition:** "Base Building Brief r16" uploaded (from B.1).

1. In the register table, select **"Base Building Brief"** — click the r16 row.
2. The detail panel should open on the right.
3. Find the **"AI: Gap & Risk Scanner"** section in the detail panel.
4. Press **Analyse** (or **Generate draft**).

**Expected output:**
- A list of items, each classified as either **"Gap"** or **"Risk"** (exactly those two words — no other values)
- Each item has a brief description
- No fabricated drawing numbers or equipment tags invented by the AI
- Source references appear in descriptions (e.g., "Section 4.2 states…") — not invented citations

**Check specifically:**
- [ ] Every row shows `Gap` or `Risk` — nothing else (e.g., "Issue", "Finding" would be a defect)
- [ ] The list is rendered as a readable table or list — not raw JSON
- [ ] A **"Create RFI from this gap"** button (or similar) appears next to at least one gap row
- [ ] Clicking that button opens/populates the Create RFI form with the gap description pre-filled — do NOT submit, just verify the prefill

**Defects to record:**
- AI output is raw JSON visible to user → **High** (parser failed)
- Gap/Risk values are anything other than "Gap" or "Risk" → **Medium**
- "Create RFI" button missing → **Medium**
- "Create RFI" button present but clicking it does nothing → **High**
- Prefill populates wrong field → **Medium**

### B.5 AI: Document Priority Ranking

1. With **"Base Building Brief r16"** still selected in the register.
2. Find **"AI: Document Priority Ranking"** panel (may be below the gap scan in the same detail panel).
3. Press **Generate**.

**Expected output:**
- A priority classification: **Critical / High / Medium / Low** (one of these four values exactly)
- A brief rationale explaining why the document was assigned that priority
- An **"Apply priority"** button (or similar) that, when clicked, saves the priority to the document record

**Check:**
- [ ] Priority value is one of the four valid classifications
- [ ] Rationale is coherent and references the document content (not generic boilerplate)
- [ ] "Apply" button exists
- [ ] After clicking Apply, the document record in the register table shows the updated priority field

**Defects to record:**
- Priority value not one of the four allowed → **Medium**
- Apply button present but throws an error → **High**
- Priority not persisting after Apply (disappears on page reload) → **High**

### B.6 AI: HVAC Scope Extraction

1. Select **"Mezzanine Roof Return Brief"** from the register.
2. Find **"AI: HVAC Scope Extraction"** panel.
3. Press **Generate**.

**Expected output:**
- A structured list of HVAC systems / equipment / areas referenced in the document
- Items should match what's actually in the brief (mezzanine roof, AHU, HVAC plant)
- Source text or section references should be quoted — not invented
- No fabricated equipment tags (AHU-XX-99 style tags not in the document)

**Defects to record:**
- Output contains fabricated equipment tags → **High** (system prompt rail violated)
- Output is raw JSON → **High**
- No scope items extracted despite document having extractable text → **Medium**

---

## Section C — Compare (AI Panels)

Complete these after uploads in Section B are done.

### C.1 Run Base Building Brief Comparison

1. Navigate to **Compare**.
2. **Document A:** `Base Building Brief — r15.1 (Superseded)`
3. **Document B:** `Base Building Brief — r16 (For Construction)`
4. Click **Run comparison**.
5. **Expected:** Results panel appears with a change summary (added/removed/modified sections).

**Note:** If text extraction is limited (scanned PDF), the result may show "limited text extracted" — this is acceptable. What is NOT acceptable: a crash, or a "No changes" result when two different documents are compared.

### C.2 AI: Change Summary

1. With the compare result loaded (from C.1), find **"AI: change summary"** panel.
2. Press **Generate draft**.

**Expected output:**
- Plain-English narrative of what changed between the two brief revisions
- References actual content differences (not generic "changes were found")
- Editable text area with "Review required" banner
- No fabricated clause numbers or policy statements not in either document

**Defects to record:**
- Panel not visible after a successful compare run → **High**
- Output fabricates specific clause text → **High**
- "Review required" banner missing → **Medium**

### C.3 AI: Schedule Impact Predictor

1. With the compare result loaded, find **"AI: schedule impact predictor"** panel.
2. Press **Generate draft**.

**Expected output:**
- A structured list (NOT free prose) of work activities that may be impacted by the changes
- Each item has a risk level: **High / Medium / Low**
- Items are plausible for an HVAC project (procurement lead times, commissioning, ductwork fabrication)

**Check specifically:**
- [ ] Output is a list — not a single paragraph of prose
- [ ] Each item has a risk level field (not just text)
- [ ] If raw JSON is visible in the output → **High** defect (parser failed)

**Defects to record:**
- Output is raw JSON → **High**
- Output is one long paragraph with no structure → **Medium**
- Risk levels use values other than High/Medium/Low → **Medium**

### C.4 AI: Action Register Draft (Tasks from Change) — Full Flow

This is a critical end-to-end AI workflow test.

1. With the Base Building Brief compare result loaded, find **"AI: action register draft"** panel.
2. Press **Generate draft**.

**Expected:** An editable `st.data_editor` table appears with proposed action items. Each row should have columns: Title, Description, Priority, Trade (and a checkbox column on the left).

3. Inspect the rows:
   - [ ] At least 2–3 rows generated
   - [ ] Priority values are: Critical / High / Medium / Low
   - [ ] Rows are plausible for an HVAC construction project
   - [ ] No fabricated RFI numbers in the action descriptions

4. Tick **2 rows** using the checkbox column.

5. Press **"Save selected to Action Register"**.

**Expected:** Green success message. Note how many were saved.

6. Navigate to **Action Register**.

**Verify:**
- [ ] The 2 rows you saved now appear in the Action Register table
- [ ] They are distinct from the 6 pre-seeded items (total should now be 8+)
- [ ] The saved actions have a source reference (source_compare_id or similar indicator)

**Defects to record:**
- Data editor table not rendering (raw JSON instead) → **High**
- Checkbox column missing or not interactive → **High**
- Save button grayed out even after ticking rows → **High**
- Actions saved but NOT appearing in Action Register → **High**
- Actions appear in Action Register but have no source_compare_id reference → **Medium**

### C.5 Export Compare Results

1. With a compare result loaded, find the **Export** button (HTML or CSV).
2. Click export.
3. **Expected:** File downloads. Open it — it should contain the comparison data (not empty, not a 0-byte file).

**Defects to record:**
- Export button missing → **Medium**
- File downloads but is empty → **High**
- File download fails with an error → **High**

---

## Section D — Tag Reconciliation (Now with DB Hydration Fix)

### D.1 Verify F-012 Fix — Page Auto-Advances to Review

1. Navigate to **Tag Reconciliation** (fresh page load, do not import anything yet).
2. **Expected (F-012 fix):** The stepper shows **Step 2 (Review)** as active — NOT Step 1 (Import).
3. The review table should show 29 suggested mappings.
4. Check for these specific rows:
   - `AHU L03-01` → `AHU-L03-01` — confidence should be ≥ 0.88 (shown as ticked/approved if F-011 fix worked)
   - `CWP-B101` → `CWP-B1-01` — lower confidence

**Defects to record:**
- Page still shows Step 1 Import on fresh load despite seed data being present → **High** (F-012 not working)
- Review table shows 0 rows despite 29 mappings in DB → **High**
- Already-approved mappings (from F-011 fix) do not show as approved/ticked → **Medium**

### D.2 Verify F-011 Fix — Seed Approve Worked

1. Navigate to **Audit Log**.
2. Filter event type to `tag_approve`.
3. **Expected:** At least 1 `tag_approve` event exists (from the seed auto-approve step).

**If zero `tag_approve` events exist:** Re-run `python seed_trial_project.py` from the project root. The F-011 fix should now fire the approve step even if reconcile runs already exist. Check again.

**Defects to record:**
- Zero `tag_approve` events after seed re-run → **High** (F-011 not working)

### D.3 AI: Mismatch Explainer

1. Back on **Tag Reconciliation** (with the review table visible — Step 2 active).
2. Find the **"AI: mismatch explainer"** panel (usually in the right column alongside the review table).
3. Press **Generate draft**.

**Expected output:**
- Plain-English explanation of why the mismatched tags differ
- Specifically mentions `AHU L03-01` vs `AHU-L03-01` (space vs dash) as the primary mismatch type
- Recommends an action (update the schedule, raise an RFI, etc.)
- Draft-only — no tag records are modified

**Check:**
- [ ] Output mentions the specific mismatches, not generic boilerplate
- [ ] "Review required" banner visible
- [ ] Output is not raw JSON

**Defects to record:**
- AI output is generic ("mismatches were found") without referencing the actual tags → **Medium**
- Raw JSON visible → **High**

### D.4 Rollback Test (Requires F-011 approve event to exist)

**Pre-condition:** A `tag_approve` event must exist in the audit log (verified in D.2).

1. Navigate to **Audit Log**.
2. Filter to `tag_approve` events.
3. Select the `tag_approve` row.
4. Look for a **Rollback** button in the detail panel.
5. Click **Rollback**.
6. **Expected:** A confirmation step appears ("Are you sure? This will undo the tag approval.").
7. Confirm.
8. **Expected:**
   - Success message with a `rollback` audit event ID.
   - `rollback` event now appears in the Audit Log.
   - Navigate to Tag Reconciliation — previously approved mappings should now show as unapproved (checkboxes unchecked).

**Defects to record:**
- Rollback button missing on `tag_approve` event → **High**
- Rollback executes without any confirmation prompt → **High**
- Rollback event not appearing in Audit Log → **High**
- Tag mappings still show as approved after rollback → **High**
- Rollback crashes with an unhandled exception → **Critical**

---

## Section E — RFIs

### E.1 AI: RFI Draft Panel

1. Navigate to **RFIs**.
2. Expand the **Create RFI** section.
3. Find the **"AI: RFI draft"** panel inside that section.
4. Press **Generate draft**.

**Expected output:**
- A suggested RFI in structured format: Title, Query text, References block
- References should be to real project context (equipment tags from the DB, documents from the register)
- Does NOT auto-save anything
- Only an `ai_assist` audit row is written

**Check:**
- [ ] Output has three recognisable sections (Title / Query / References or similar)
- [ ] Content is relevant to the project (mentions HVAC, equipment, or the uploaded documents)
- [ ] "Review required" banner visible above the text area
- [ ] You can copy/paste the suggested title into the Title field of the Create RFI form (manual action — just verify the text is copyable)

**Defects to record:**
- AI output is raw JSON → **High**
- AI output references an RFI number (e.g., "RFI-007") — AI should not be inventing IDs → **Medium** (system prompt rail)
- Draft contains fabricated dollar amounts → **Medium**

### E.2 Create an RFI and Verify Audit

1. In the Create RFI form:
   - **Number:** `RFI-001`
   - **Title:** `Clarify AHU-L03-01 design airflow — schedule vs drawing conflict`
   - **Raised date:** Today (verify format shows DD/MM/YYYY in the picker — **this is the F-009 fix**)
   - **Response due date:** 7 days from today
   - **Raised by:** `Jordan Huynh`
   - **Related equipment tag:** `AHU-L03-01`
   - **Query text:** `Equipment schedule Rev B shows 2.5 m³/s but duct sizing drawing sizes for 3.0 m³/s. Please confirm correct design airflow before fabrication.`
2. Submit.
3. **Expected:** Success message. RFI appears in the Open tab.
4. **Check F-009 fix:** The date picker should display in `DD/MM/YYYY` format (e.g., `09/05/2026`), not `2026/05/09`.

---

## Section F — Defects

### F.1 AI: Resolution Notes Draft

1. Navigate to **Defects**.
2. In the Open tab, select the **"Duct insulation incomplete"** defect (AHU-L03-01).
3. Find **"AI: resolution notes draft"** panel in the detail section.
4. Press **Generate draft**.

**Expected output:**
- Suggested resolution notes: what to inspect, corrective work required, verification steps
- References AHU-L03-01 or duct insulation context from the defect record
- Does NOT say "I have saved" or "I have closed this defect"
- "Review required" banner visible

**Check:**
- [ ] Output is actionable resolution text — not a generic template
- [ ] Mentions AHU-L03-01 or duct insulation (uses the defect context, not boilerplate)
- [ ] Does not contain invented dollar amounts or invented inspection dates
- [ ] "Review required" banner present

**Defects to record:**
- Output is entirely generic with no reference to the specific defect → **Medium**
- Output says "I have resolved…" or "Defect is now closed" → **High** (system prompt rail violated)
- Raw JSON visible → **High**

---

## Section G — Procurement Planner

### G.1 Verify F-003 Fix — Plan Rehydrates on Page Load

1. Navigate to **Procurement Planner** (fresh page load — do not run a plan yet).
2. **Expected (F-003 fix):** The pre-seeded plan results should already be visible — 5 items totalling $418,000. You should NOT need to re-run the planner to see the seeded data.
3. Verify the 5 items are present:
   - AHU supply & installation (Daikin) — $185,000
   - VAV boxes (Trox) — $48,000
   - BMS integration — $62,000
   - Ductwork fabrication — $95,000
   - Thermal insulation — $28,000

**Defects to record:**
- Page shows empty/blank results on load → **High** (F-003 not working)
- Only 1 item shows (single AHU row) → **High** (partial rehydration)
- Items show but dollar amounts wrong → **Medium**

### G.2 AI: Cashflow Mitigation Plan

1. With the plan results visible (from G.1), find **"AI: cashflow mitigation plan"** panel.
2. Press **Generate draft**.

**Expected output:**
- Advisory text covering: which items are at risk (order_by_date already past or imminent), suggested mitigation strategies
- Dollar amounts used in the output should match the seeded values ($185k AHU, $48k VAV, etc.) — not fabricated figures
- "Review required" banner visible

**Check:**
- [ ] Output references specific items from the plan (AHU, VAV boxes, etc.)
- [ ] Risk items are identified (items where order_by_date has passed)
- [ ] No fabricated dollar values outside the supplied range
- [ ] Output is advisory prose — not raw JSON

**Defects to record:**
- AI invents procurement items not in the supplied plan → **High**
- Raw JSON visible → **High**
- Dollar values fabricated (e.g., "$2.5 million" when max is $418k) → **High**

---

## Section H — Commissioning

### H.1 Generate Commissioning Pack

1. Navigate to **Commissioning**.
2. Upload the checklist template:
   - **File:** `data/demo/trial/docs/10_Commissioning/ECJ-QA-CITC-11017 Commissioning - AHU - AHU-MR-04-PZ.pdf`
3. Fill in pack details:
   - Area/System: `Level 3 Mechanical Plant`
   - Equipment scope: `AHU-L03-01, AHU-L03-02`
4. Click **Generate pack**.
5. **Expected:** Pack created. Pack ID shown. Download pack button available.

**Defects to record:**
- Pack generation crashes → **Critical**
- Pack created but no download link → **High**

### H.2 AI: Missing Items Chase Note

1. After pack generation, find **"AI: missing-items chase note"** panel.
2. Press **Generate draft**.

**Expected output:**
- Draft email or site instruction listing outstanding checklist items
- Addresses the recipient (site supervisor, commissioning team, etc.)
- References the specific missing items from the commissioning pack
- "Review required" banner visible
- Does NOT say "I have sent this email" or "I have saved this note"

**Check:**
- [ ] Output reads like a professional site communication (not a list of raw field names)
- [ ] Missing items referenced are plausible for AHU commissioning
- [ ] Draft-only language throughout — no implied automatic actions

**Defects to record:**
- Output implies the email was sent or the note was filed → **High**
- Raw JSON visible → **High**
- No reference to the commissioning checklist context → **Medium**

---

## Section I — Tender Quote Review

### I.1 AI: Tender Quote Compliance Check

1. Navigate to **Tender Quote Review**.
2. Select a reference document (the Mezzanine Roof Return Brief uploaded in B.1, or the Base Building Brief r16).
3. In the tender/quote text area, paste:
   ```
   We propose to supply and install the following mechanical services for the Mezzanine Roof:
   - 2x Daikin AHU units as per schedule, R-410A refrigerant, 380V 3-phase supply
   - VAV boxes per drawing ECJ-ME-13051
   - All ductwork per drawing ECJ-ME-13053
   - Commissioning of all installed mechanical plant
   Price: $295,000 ex GST
   Lead time: 14 weeks from order
   ```
4. Press **Generate draft** / **Check compliance**.

**Expected output:**
- A structured list with three categories: ✓ Covered / ✗ Not covered / ⚠ Risk flags
- "Covered" items match what's in the quote (AHU, VAV, ductwork, commissioning)
- "Not covered" items are things the spec requires but the quote omits
- Risk flags may include: lead time conflicts, missing commissioning scope detail, refrigerant compliance

**Check specifically:**
- [ ] Output is structured (table or categorised list) — NOT a single block of prose
- [ ] Covered / Not covered / Risk categories are visible
- [ ] "Review required" banner visible
- [ ] AI does NOT fabricate spec clauses not present in the reference document

**Defects to record:**
- Output is one long prose paragraph with no structure → **Medium**
- Raw JSON visible → **High**
- AI invents spec clauses (e.g., "Clause 5.4.2 requires…" when that clause doesn't exist in the document) → **High**
- Page crashes if no document is selected → **High**

---

## Section J — Local AI Assistant Cockpit

### J.1 Page Load with Ollama Running

1. Navigate to **Local AI Assistant**.
2. **Expected:**
   - Page header: "Local AI assistant" (or similar)
   - **Exactly ONE** Ollama status block at the top — 3 metric tiles showing: "Local AI: On", "Model: gemma4:e4b", "Ollama: Ready"
   - Below the cockpit, the **"AI: project health summary"** embedded panel
   - The embedded panel does **NOT** show a second Ollama status block or setup expander (this is the `show_status=False` fix from the audit pass)

**Defects to record:**
- Two separate "Local AI is ready" blocks on the same page → **Medium** (double-render)
- Two "setup commands" expanders → **Medium**
- Page crashes with Ollama running → **Critical**

### J.2 Context Cockpit Section

1. Find the **Context cockpit** or **"Register"** expander section.
2. Expand it.
3. **Expected:** A summary tile showing:
   - Document count (should match what you uploaded in Section B)
   - Equipment count: 19
   - RFI count: 1 (from E.2 — if you created one)
   - Defect count: 2 (or 3 if you created one in the previous test pass)
   - Action count: 6 (or more if you saved from Compare AI)

**Check the label lengths** (this is the F-005 fix):
- Labels like "Docs", "RFIs", "Defects", "Actions" should be SHORT enough to fit the metric tile without truncation
- If labels are truncated or show "…" → **Low** defect

### J.3 Generate from Cockpit

1. Press **Generate draft** in the embedded health summary panel.
2. **Expected:** Same result as Home A.1 — spinner, then editable text area with review banner.
3. Check that running Generate here also increments the **AI assists** KPI on the Home page (navigate back and check).

---

## Section K — Project Knowledge Chat

### K.1 Search Mode

1. Navigate to **Project Knowledge Chat**.
2. In the search box, type: `AHU-L03-01`
3. Press **Search** (or Enter).
4. **Expected:** Results listing all records mentioning AHU-L03-01:
   - The equipment record (from the seed)
   - The linked defect (duct insulation)
   - Any action items referencing AHU-L03-01
   - The RFI you created in E.2 (if created)
   - Any uploaded documents mentioning AHU-L03-01

**Defects to record:**
- Zero results despite equipment record existing → **High**
- RFI created in this session not appearing in results → **Medium**

### K.2 Ask AI — Equipment-Specific Query

1. In the chat input, type: `What are the outstanding issues with AHU-L03-01?`
2. Press **Ask AI** (or **Submit**).

**Expected:**
- A response that cites evidence from project records
- Mentions: the defect (duct insulation), the action item (airflow rating confirmation), the RFI (airflow conflict) — all of which reference AHU-L03-01
- Each claim has a citation `[K1]`, `[K2]` etc.
- Does NOT invent equipment measurements or dates not in the evidence

**Check:**
- [ ] At least 2 citations in the response (`[K1]`, `[K2]` etc.)
- [ ] Citations reference real records (defect, action, RFI) — not fabricated
- [ ] Response does not say "the airflow is 3.5 m³/s" if that's not in the records
- [ ] "Review required" or "draft-only" context is communicated

**Defects to record:**
- Zero citations in the response → **High** (grounding failed)
- AI invents specific measurements not in the project records → **High**
- AI says "I cannot find any information" when 4+ records reference AHU-L03-01 → **High**

### K.3 Ask AI — Document Query

1. Type: `What does the return brief say about the mezzanine roof HVAC scope?`
2. Press **Ask AI**.

**Expected:** Response grounded in the uploaded Mezzanine Roof Return Brief (from B.1). If text extraction was limited, AI should acknowledge "limited text was extractable" rather than fabricating content.

**Check:**
- [ ] If the PDF had extractable text — AI references specific content from it
- [ ] If the PDF had no extractable text — AI says so, does not fabricate
- [ ] Response has at least one citation `[K#]` pointing to the document

**Defects to record:**
- AI fabricates specific spec clauses from a document it couldn't read → **High**
- AI gives a confident answer about document contents with no citations → **High**

### K.4 Conversation Continuity

1. After asking 2+ questions, navigate away (e.g., go to Home) then come back to Project Knowledge Chat.
2. **Note:** Does the chat history persist across navigation?
   - If yes — this is session state preserved (note it, not necessarily a defect)
   - If no — the conversation is cleared on navigation (also acceptable — note it)

---

## Section L — Audit Log AI Features

### L.1 AI Assist Event Count

1. Navigate to **Audit Log**.
2. Click the **"AI assists" quick filter** button.
3. Count the `ai_assist` rows.
4. **Expected:** Should match the total number of "Generate draft" presses you've done across all sections (Sections A through K).
5. Compare to the **AI assists** KPI tile on Home — counts should match.

**Defects to record:**
- Audit count and Home KPI count do not match → **Medium**
- Quick filter button doesn't work → **Medium**

### L.2 AI Assist Row Detail

1. Select any `ai_assist` row.
2. **Expected in detail panel:**
   - **Task name** (e.g., `project_health_summary`, `rfi_draft`, `tasks_from_change`)
   - **Model** (`gemma4:e4b`)
   - **"Context fed to AI"** section — human-readable summary of what was passed (e.g., "5 equipment items, 2 defects, 1 RFI")
   - Raw JSON payload (minimised or expandable)

**Check:**
- [ ] "Context fed to AI" section is readable prose/table — NOT raw JSON
- [ ] Task name matches the panel that generated it
- [ ] Full prompts/responses are NOT stored in the audit payload (only metadata)

**Defects to record:**
- "Context fed to AI" section is raw JSON → **Medium**
- Full AI response stored in audit payload → **Medium** (privacy / storage concern)
- Task name shows as `null` or empty → **Medium**

### L.3 Governance Quick Filter

1. Click the **"Governance"** quick filter (or "Key events").
2. **Expected:** Multiselect updates to show `tag_approve`, `pack_generate`, `compare_export` events only.
3. Click **"Rollbacks"** quick filter.
4. **Expected:** Shows only `rollback` events (including the one from Section D.4 if you ran rollback).
5. Click **"Clear filters"**.
6. **Expected:** All events visible again.

---

## Section M — Cross-Page AI Integration Checks

Run through this table after completing all sections above:

| Action | Written where | Verify where | What to check |
|--------|---------------|--------------|---------------|
| AI: Project health generate | Home | Audit Log → `ai_assist` | Task = `project_health_summary` |
| AI: Gap & Risk Scan generate | Register | Audit Log → `ai_assist` | Task = `document_gap_scan` |
| AI: Document Priority generate | Register | Audit Log → `ai_assist` | Task = `document_priority` |
| AI: HVAC Scope generate | Register | Audit Log → `ai_assist` | Task = `hvac_scope_extract` |
| AI: Change Summary generate | Compare | Audit Log → `ai_assist` | Task = `compare_summary` (or similar) |
| AI: Schedule Impact generate | Compare | Audit Log → `ai_assist` | Task = `schedule_impact_predictor` |
| AI: Action Register Draft → Save | Compare | Action Register | New rows with source_compare_id |
| AI: RFI Draft generate | RFIs | Audit Log → `ai_assist` | Task = `rfi_draft` |
| AI: Resolution Notes generate | Defects | Audit Log → `ai_assist` | Task = `defect_resolution` (or similar) |
| AI: Cashflow Mitigation generate | Procurement | Audit Log → `ai_assist` | Task = `cashflow_mitigation` (or similar) |
| AI: Mismatch Explainer generate | Tag Recon | Audit Log → `ai_assist` | Task = `tag_mismatch_explainer` (or similar) |
| AI: Missing Items Chase generate | Commissioning | Audit Log → `ai_assist` | Task = `comm_chase_note` (or similar) |
| AI: Tender Compliance generate | Tender | Audit Log → `ai_assist` | Task = `tender_compliance` (or similar) |
| AI: Knowledge Chat Ask | Proj Knowledge | Audit Log → `ai_assist` | Task = `project_knowledge_chat` |
| All above | — | Home → AI assists KPI | Total count matches total generates |

---

## Defect Severity Scale

| Severity | Definition |
|----------|------------|
| **Critical** | App crashes, data loss, security issue |
| **High** | Feature completely broken, no workaround |
| **Medium** | Feature works but incorrectly (wrong output, missing UI element) |
| **Low** | Minor UX issue (label, spacing, tooltip) |
| **Note** | Observation, not a defect (AI output variability, deferred feature) |

---

## What to Record for Each AI Panel

For every AI panel you test, note:

1. **Panel name** (the title shown in the UI)
2. **Did it generate?** (Yes / Spinner hung / Error)
3. **Time to generate** (rough estimate: <15s / 15–60s / >60s)
4. **Review banner present?** (Yes / No)
5. **Output format correct?** (Prose / Structured list / Raw JSON / Empty)
6. **Any rail violations?** (Fabricated IDs/dates/amounts / "I have saved" language / Non-English)
7. **Any defects?** (Describe with severity)

---

## After You Finish

Run a final check:
1. **Home → AI assists KPI** — record the final count. This is the total AI panel usage count for the capstone demo evidence.
2. **Audit Log → `ai_assist` rows** — count should match the KPI.
3. Note any panels that could not be tested (e.g., if Ollama timed out on a specific task).

Send back a report in the same format as the previous QA_TEST_REPORT.md.
