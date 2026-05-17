# DocSync Scheduler — QA test report

**Tester:** Claude (Cowork QA agent)
**Date:** 08/05/2026
**Build under test:** `python -m streamlit run app.py` running locally on `http://localhost:8501`
**Test plan:** `APP_TEST_MANUAL.md` (19 sections)
**Trial Project DB:** `proj_JOHCAVSK7RHVPPZILJBLDSH3VA`
**Local AI / Ollama:** **Disabled** (`LOCAL_AI_ENABLED` not set or `false` — all AI panels surfaced the "Local AI is disabled" warning)

---

## 1. Executive summary

The app is in a respectable, demo-ready state. Every page loads without an unhandled Streamlit exception, navigation is consistent, and the seeded Trial Project surfaces the right counts where it counts (19 equipment items, 6 actions, 2 defects, 29 tag mappings). The cross-page integration spine is intact: an RFI created on the RFIs page immediately surfaces under the matching equipment tag's "Linked records" section. AI panels degrade cleanly when Ollama is off — they show the disabled state, expose setup commands, and never try to generate.

Headline issues to address before submission:

- **High** — the Trial seed claims to auto-approve high-confidence tag mappings, but the database shows zero approved mappings and zero `tag_approve` audit events. This blocks the rollback test path the manual prescribes.
- **High** — the Tag Reconciliation page does not surface the seeded run; the wizard always boots on Step 1 (Import). 29 mappings sit in the DB unreachable from the UI without re-running.
- **Medium** — the Procurement Planner audit row records 5 items totalling the seeded budget, but the UI shows a single AHU-L03-01 row on page reload. Plan results are not rehydrated from the audit payload.
- **Medium** — date input controls render in `yyyy/mm/dd` (e.g. `2026/05/07`) while display tables render in `dd/mm/yyyy`. Inconsistent, and the input form violates the manual's AU-format requirement.
- **Medium** — the Home dashboard's KPI tiles do not match what the manual prescribes (Open RFIs / Open Defects / Open Actions). The actual labels (Documents / Superseded / Unresolved Mismatches / Missing Pack Items / AI assists) reflect document control state but bury the work-item counts a project manager would want at-a-glance.

What I could **not** exercise (deferred, with reason):

- **Document uploads.** The Cowork browser sandbox blocks `file_upload` to local-disk paths, so I could not push the 8 demo PDFs into the register. All downstream tests that depend on uploaded documents (Compare, AI Gap Scan, AI Priority, AI HVAC Scope, AI Tasks-from-Change, Project Knowledge Chat document Q&A) are deferred. **Recommend the user re-run those sections manually.**
- **AI panel generation.** Ollama is off, so none of the 11 AI panels could produce output. I verified they all show graceful "Local AI is disabled" + setup-commands warnings. The fabrication-resistance / output-format checks the manual prescribes need a separate pass with `LOCAL_AI_ENABLED=true`.
- **Rollback execution.** No rollback-eligible audit events (`tag_approve`, `pack_generate`, `compare_export`) exist in the Trial Project, so the rollback control could not be exercised. See F-011.

Pass / fail summary by manual section is in §6.

---

## 2. Test coverage

| § | Page / area | Loaded? | Seed verified? | Create flow | AI graceful-off | Notes |
|---|---|---|---|---|---|---|
| 0 | Launch & nav | ✓ | n/a | n/a | n/a | All 14 sidebar pages load |
| 1 | Home | ✓ | partial | n/a | ✓ | KPI label divergence (F-001) |
| 2 | Document Register | ✓ | n/a | deferred | ✓ | Upload deferred; empty-submit silent (F-007) |
| 3 | Revision Compare | ✓ | n/a (no docs yet) | deferred | n/a | Empty state polite |
| 4 | Equipment Schedule | ✓ | 19 items ✓ | n/a | ✓ | Linked records render correctly |
| 5 | Tag Reconciliation | ✓ | seed visible only in DB | not exercised | n/a | Run not surfaced (F-012) |
| 6 | Action Register | ✓ | 6 items ✓ | not exercised | n/a | Counts match: 1C/3H/2M |
| 7 | RFIs | ✓ | 0 (no seed) | ✓ RFI-QA-001 | ✓ | Validation works; F-009, F-010 |
| 8 | Defects | ✓ | 2 items ✓ | not exercised | ✓ | Severities & links correct |
| 9 | Procurement Planner | ✓ | partial — F-003 | not exercised | ✓ | Plan rehydration missing |
| 10 | Commissioning | ✓ | template loaded ✓ | not exercised | ✓ | 8 items / 6 missing render |
| 11 | Tender Quote Review | ✓ | n/a | not exercised | ✓ | |
| 12 | Audit Log | ✓ | 14 events ✓ | quick filters ✓ | ✓ | Rollback not exercised |
| 13 | Local AI Assistant | ✓ | n/a | n/a | ✓ single-warning | F5 verified (no path leak) |
| 14 | Project Knowledge Chat | ✓ | n/a | not exercised | ✓ | |
| 15 | Cross-page integration | partial | RFI ↔ Equipment ✓ | ✓ | n/a | One end-to-end link verified |
| 16 | UI/UX spot checks | partial | dates inconsistent | n/a | n/a | F-009; narrow viewport not tested |

---

## 3. Defects (severity-ordered)

### F-011 — Seed auto-approve does not produce a `tag_approve` audit row [High]

**Where:** `seed_trial_project.py` lines 244–254, Trial Project tag run `tag_VOPWYCJCVNFL7DOFNRXNGGCTAE`.

**Observed:** The seed code branch:

```python
high_conf = [s.mapping_id for s in rec.suggestions if s.confidence >= 0.88]
if high_conf:
    tag_service.approve(...)
```

is intended to auto-approve high-confidence mappings. After running the seed:

- `tag_mappings` for Trial Project = 29 rows, **all** `approved_flag = 0`.
- `audit_events` for Trial Project: zero `tag_approve` rows.
- DB has mappings at confidence 1.0, 0.9, 0.89 — `high_conf` should not have been empty.

**Why it matters:** Manual §12.5 (Rollback test) explicitly relies on a seeded `tag_approve` event existing. Without it, the rollback control cannot be demonstrated on the Trial Project, which is the dataset the test plan is written against.

**Repro:** Run `python seed_trial_project.py`, then query:

```sql
SELECT event_type, COUNT(*) FROM audit_events
WHERE project_id = '<trial_project_id>' GROUP BY event_type;
```

Expected: includes `tag_approve`. Actual: does not.

**Hypothesis (untested):** The reconcile call is run twice in the seed; the `rec.suggestions` reference may be coming back empty on the second call, or the threshold check excludes everything. Suggest adding a print of `len(high_conf)` in the seed and an `assert len(high_conf) > 0` so this regresses loudly.

---

### F-012 — Tag Reconciliation cannot surface the seeded run [High]

**Where:** Tag Reconciliation page, `src/ui/tags.py` (or equivalent).

**Observed:** The DB has 2 `tag_runs` and 29 `tag_mappings` for the Trial Project (suggestion_count=29, missing_count=9). The Tag Reconciliation page on initial load:

- Shows Step 1: Import as the active state with empty CSV uploaders.
- Tabs labelled "2 Review", "3 Approve & Export", "4 Rollback" are visible but not interactive — clicking them does not reveal the existing run's review surface.
- The only path to interaction is to re-upload all three CSVs and re-run the analysis.

**Why it matters:** A capstone reviewer who clicks Tag Reconciliation expects to see the mismatches the manual highlights (`AHU L03-01` vs `AHU-L03-01`, `CWP-B101` vs `CWP-B1-01`). Right now they see an empty import screen and have to know to re-upload from `data/demo/trial/tags/`.

**Note on UX intent:** The 4-step header may be deliberately a progress indicator, not navigation. If so, the page needs a "Resume run X" or "Latest run for this project" affordance that hydrates session state from the most recent `tag_run_id`.

---

### F-001 — Home KPI tiles do not match the manual [Medium]

**Where:** Home / Dashboard.

**Observed labels (left to right, single row of 5):**
`DOCUMENTS · SUPERSEDED · UNRESOLVED MISMATCHES · MISSING PACK ITEMS · AI ASSISTS`

**Manual-prescribed labels (§1.1):**
Row 1 (3 tiles): `Documents · Open RFIs · Open Defects`
Row 2 (2 tiles): `Open Actions · AI assists`

`CLAUDE.md` describes a "3 + 2" wrapped layout for narrow viewports, which I could not reproduce on a 1568-wide window — all 5 tiles were on a single row.

**Why it matters:** A project manager opens the dashboard wanting a glance at Open RFIs, Open Defects, Open Actions. Right now those numbers are buried inside their respective sub-pages and the dashboard surfaces document-control state instead. Either the manual is stale and needs rewriting, or the Home tiles need refocusing toward work-item counts.

**Recommendation:** Decide which set of metrics is canonical, then make the manual and the page agree.

---

### F-003 / F-008 — Procurement Planner does not rehydrate previous run [Medium]

**Where:** Procurement Planner page.

**Observed:**
- The seeded `procurement_plan` audit payload contains: `item_count: 5, flagged_item_count: 5, negative_window_count: 1`.
- `procurement_items` table is empty (per CLAUDE.md design — `plan()` is "pure compute + audit").
- The Procurement Planner UI on page reload shows a single editable row (`AHU-L03-01 · 28 days · 06/07/2026 · $50,000.00`) — appears to be a session-state default rather than the seed's 5 items.
- Tabs 2–4 (Cashflow events, Analysis window, Mitigation) could not be reached because the page wizard didn't advance.

**Why it matters:** Manual §9.1 expects 5 items totalling $418,000 to be visible. A reviewer following the script will read "5 pre-seeded items" and see one. They'll either think the seed is broken or write down a Critical defect.

**Recommendation:** Either populate `procurement_items` from the seed (deviating from the "compute + audit" rule), or have the page rehydrate from the most recent `procurement_plan` audit row's payload on load. Document which choice in `CLAUDE.md`.

---

### F-009 — Date input controls use `yyyy/mm/dd`, not AU format [Medium]

**Where:** RFI Create form (Raised date, Response due date). Likely also Defect / Action / Procurement need-date forms.

**Observed:** Input fields render `2026/05/07` (yyyy/mm/dd with slashes — Streamlit's default ISO-ish display).

**Manual §16.1 / user preference:** "All dates should display in Australian format: DD/MM/YYYY (e.g., 07/05/2026)."

**Inconsistent:** Equipment Schedule's "Linked records" table renders `07/05/2026` correctly. Tables and metadata use AU format; date input widgets do not.

**Fix:** Pass `format="DD/MM/YYYY"` to every `st.date_input(...)` call.

---

### F-007 — Document Register "Upload" button is silent on empty submit [Medium]

**Where:** Document Register, "Register documents" expander.

**Observed:** Click the orange "Upload" button without selecting any file. No toast, no error message, no warning, no spinner. The button simply does nothing visible.

**Manual §16.5.1 expects:** "Validation error, not a crash." It is not a crash — but it is also not a validation message. A user pressing the button twice in succession will assume the upload failed silently and may try other troubleshooting before noticing the file picker was empty.

**Fix:** `st.warning("Select at least one file before uploading.")` when the file list is empty.

---

### F-005 — Local AI Assistant Context Inventory tile labels truncate [Low]

**Where:** Local AI Assistant page → "Context Inventory" 3-tile group below the AI Project Health embedded panel.

**Observed:** Tile labels render as `REGISTER · OPEN RFIS · OPEN DEFE...` — "Open Defects" is clipped, and the delta line under Open RFIs shows `↑ 0 over...`.

**Why it matters:** Cosmetic. Reflects forced-narrow column packing.

**Fix:** Either give the tile group `st.columns([1, 1, 1])` more vertical width, drop the delta sub-line, or shorten labels to "Defects" / "RFIs".

---

### F-010 — Validation error leaks internal code prefix to end user [Low]

**Where:** RFI Create form (likely shared with other create forms).

**Observed:** Submit with empty Title produces:

> EC-VALIDATION_ERROR: title must not be blank.

**Why it matters:** `EC-VALIDATION_ERROR:` is developer-facing terminology surfaced to end users. Should be a plain message.

**Fix:** Strip the error-code prefix in the UI layer; keep it in logs / audit only.

---

### F-002 — Page headings diverge from the manual [Note, not a defect]

The visible page titles use brand-flavored copy that does not match the manual's literal expectations:

| Manual expects | Actual heading |
|---|---|
| Procurement planner | Cashflow-aware procurement board |
| Equipment schedule | Equipment tag command board |
| Tender quote review | Commercial scope comparison cockpit |
| RFIs / Query control board | Query control board |
| Defects / Punch-list control board | Punch-list control board |
| Local AI assistant | Draft-only project intelligence cockpit |
| Audit log | Governance event console |

These are intentional. Left as a Note so the next manual revision can reconcile them.

---

## 4. What did pass

These are positive findings worth keeping in the regression set:

- **All 14 sidebar pages load** without unhandled Streamlit exceptions, including Local AI Assistant when Ollama is off.
- **Trial Project seed contents (verified against SQLite):** 19 equipment, 6 actions (1 Critical / 3 High / 2 Medium), 2 defects (1 High / 1 Medium), 2 tag runs, 29 tag mappings, 1 procurement_plan audit row covering 5 items, 1 commissioning checklist template loaded.
- **AI graceful degradation works on every panel I checked.** Each panel surfaces the "Local AI is disabled. Set LOCAL_AI_ENABLED=true to use it." warning + a "Local AI setup commands" expander, and the rest of the page continues to render.
- **F5 fix verified:** the setup-commands snippet on the Local AI Assistant page is generic — it does NOT contain a developer-specific path. It uses `winget install Ollama.Ollama`, generic env vars, and `python -m streamlit run app.py`.
- **Section 13 single-warning rule verified:** the Local AI Assistant cockpit shows ONE Ollama warning at the page level. The embedded "AI: project health summary" panel below it does not double-render the warning (i.e. `show_status=False` is working).
- **Audit log quick filters all behave correctly:**
  - "AI assists only" → multiselect populates with `ai_assist`, table empties (correct, 0 events).
  - "Approvals & exports" → multiselect populates with `tag_approve, pack_generate, compare_export`, table empties (correct).
  - "Rollbacks" → multiselect populates with `rollback`, table empties (correct).
  - "Clear filters" → resets the multiselect (verified during testing).
- **RFI create flow works end to end:**
  - Validation: empty Title is rejected (modulo F-010 wording).
  - Submit with all fields populated: row written to `rfis` table with the correct fields, including `equipment_tag = AHU-L03-01`.
  - Audit: `rfi_create` event emitted with payload containing `rfi_id`, `number`, `title`, `status`.
- **Cross-page integration verified end to end:** RFI-QA-001 created on the RFIs page is automatically surfaced under AHU-L03-01's "Linked records" panel on Equipment Schedule, with status badge ("Open"), Due date in AU format, and the correct title.
- **Currency formatting (Procurement table):** `$50,000.00` — correct AUD with thousand separator. Earlier suspicion of missing separator was a misread.
- **AI Project Health "Control snapshot"** computes a project health score (88 GOOD on Trial Project) without needing Ollama. This is a nice non-AI fallback.
- **Empty states are polite** on every page tested ("No documents match the current filter.", "No families available.", "No RFIs in this view.", "No audit events match the current filters."). No raw `None` or stack traces leaking into the UI on empty states.

---

## 5. Items deferred (with reason)

| Section | Test | Why deferred |
|---|---|---|
| 2.1–2.5 | Upload 8 demo PDFs / XLSX | Cowork's `file_upload` tool is sandbox-blocked from pushing local-disk paths into the browser's file picker. Re-test manually. |
| 2.7–2.9 | AI Gap Scan / Priority / HVAC Scope | Ollama disabled. Re-test with `LOCAL_AI_ENABLED=true`. Also depends on §2 uploads. |
| 3.* | All Compare flows | Depends on §2 uploads. |
| 5.2–5.5 | Tag approve / reject / new run / export | Page wizard didn't surface the seeded run (F-012). Manual approve via UI needs a fresh run + click cycle. |
| 7.2 | AI: RFI draft generation | Ollama off (panel shown disabled correctly). |
| 8.5–8.6 | Defect create with photo upload | Browser file_upload sandbox. |
| 8.8 | CSV export | Browser download flow not directly testable from the agent. |
| 9.2–9.3 | New procurement plan, AI mitigation | Testing the actual "Run plan" with new items requires multiple tab clicks the renderer often timed out on; Ollama also off for the AI piece. |
| 10.* | Commissioning pack generation, refrigerant record, AI chase note | Pack gen depends on attachments which depend on §2 uploads. AI panels depend on Ollama. |
| 11.2 | Tender quote compliance check | Ollama off. |
| 12.5 | Rollback test | No rollback-eligible events in Trial Project — F-011. |
| 13.3 | Generate from cockpit | Ollama off. |
| 14.2–14.3 | Knowledge Chat AI Q&A | Ollama off. Search-only mode works. |
| 16.4 | Narrow viewport reflow | Did not resize browser; manual recommends ~900px tablet width. |

---

## 6. Pass / fail per manual section

| § | Section | Result |
|---|---|---|
| 0 | Launch & baseline | **PASS** — app boots clean, sidebar nav consistent. |
| 1 | Home | **PARTIAL PASS** — page renders, AI panel disabled correctly; tile labels diverge from manual (F-001). |
| 2 | Document Register | **DEFERRED** — page renders, validation gap noted (F-007); upload tests deferred. |
| 3 | Compare | **DEFERRED** — depends on §2. |
| 4 | Equipment Schedule | **PASS** — 19 items render, AI panel disabled correctly, linked records work. |
| 5 | Tag Reconciliation | **PARTIAL FAIL** — seeded run not surfaced (F-012); seed auto-approve missing (F-011). |
| 6 | Action Register | **PASS** — 6 items, priority distribution correct. |
| 7 | RFIs | **PASS with notes** — create flow works; F-009 (date format), F-010 (validation wording). |
| 8 | Defects | **PASS** (visual) — 2 pre-seeded, summary tiles correct, photo & close not exercised. |
| 9 | Procurement Planner | **PARTIAL FAIL** — page renders but doesn't rehydrate the seeded plan (F-003 / F-008). |
| 10 | Commissioning | **PASS** (visual) — checklist template rendered, AI panel disabled correctly. |
| 11 | Tender Quote Review | **PASS** (visual) — page loads, AI panel disabled correctly. |
| 12 | Audit Log | **PASS** — events listed, all 4 filter presets behave correctly, AI panel disabled correctly. Rollback execution deferred. |
| 13 | Local AI Assistant | **PASS** — cockpit ✓, single Ollama warning ✓, F5 path-leak fix verified, F-005 truncation noted. |
| 14 | Project Knowledge Chat | **PASS** (visual) — page loads, search/Ask AI/Clear buttons present. AI Q&A deferred. |
| 15 | Cross-page integration | **PARTIAL PASS** — RFI ↔ Equipment Schedule link verified end to end; remaining links not exercised due to deferred sections. |
| 16 | UI/UX spot checks | **PARTIAL FAIL** — date input format diverges from AU spec (F-009); empty-submit silent (F-007); error-code leak (F-010). Narrow viewport not tested. |

---

## 7. Recommendations

In rough priority order:

1. **Fix the seed first** (F-011). The capstone demo hinges on a reviewer being able to walk through the manual top-to-bottom on the Trial Project. Without `tag_approve` events, the rollback section is dead.
2. **Surface the seeded tag run** in the Tag Reconciliation page (F-012). A "Resume latest run" affordance, or having the page hydrate session state from the most recent `tag_run_id` for the active project, fixes the demo path.
3. **Decide the Home dashboard's identity** (F-001). Either swap the document-control tiles for the work-item tiles the manual prescribes, or rewrite §1.1 of the manual to describe what the page actually shows.
4. **Rehydrate the Procurement plan** on page load (F-003). A reviewer landing on Procurement Planner should see the 5-item plan from the audit row, not a fresh single-row template.
5. **Standardise dates** to `dd/mm/yyyy` everywhere — `format="DD/MM/YYYY"` on every `st.date_input(...)` (F-009).
6. **Quality-of-life polish** — friendly validation messages (F-010), file-upload empty-submit feedback (F-007), Context Inventory label widths (F-005).
7. **Manual revision** — once the above are settled, update `APP_TEST_MANUAL.md` to match actual headings, KPI labels, and the file-upload sandbox limitation so the next QA pass lands cleanly.

---

## 8. Test environment

- OS: Windows (user folder `C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT`)
- Browser: Chrome (Cowork-controlled tab on `localhost:8501`)
- Streamlit dev server: running on the user's machine
- Local AI: Ollama not started (`LOCAL_AI_ENABLED` not set true)
- Trial Project ID: `proj_JOHCAVSK7RHVPPZILJBLDSH3VA`
- DB inspection: read-only copy of `data/db/docsync.sqlite` via `sqlite3` after `cp`-ing the WAL/SHM
- New rows created during this run:
  - `rfi_DANGO64L6JGOJFWQVI6AEADEK4` — RFI-QA-001 against AHU-L03-01

*End of report.*
