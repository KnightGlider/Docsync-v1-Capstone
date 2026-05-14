# Upcoming Roadmap — Post Phase 1

**Project:** DocSync Scheduler  
**Date:** 2026-05-14  
**Lead:** Claude (with Antigravity + Codex as build agents)

This document lists features that have been **designed at the conceptual level**, are **explicitly worth doing**, and are **queued behind Phase 1** (`UX_PHASE_1_DELEGATION.md`). Each item links to its source brainstorm and includes a one-paragraph rationale, scope, and dependencies. Order = priority.

The CITC/ITP feature (`CITC_ITP_AI_TASK_DELEGATION.md`) is in flight in parallel and is not on this list.

---

## Phase 2 — Unified Review Queue + Project Health Inbox

**Source:** Codex (Unified Review Queue, Project Health Inbox), Gemini (Needs Attention panel, Recent Activity Feed, Stale Data Warnings), original brainstorm (C1 proactive change digest + C6 conflict badge)

**Why now:** Three independent brainstorms landed on the same idea — engineers need ONE surface that says "here is what needs your attention right now". Currently they hunt across 6 pages. After Phase 1 ships the where-used drawer, this is the next biggest UX leverage point.

**Scope:**
- New page `src/ui/review_queue.py` — aggregated list of:
  - Open `equipment_conflict_records`
  - Documents pending supersede confirmation
  - AI gap-scan findings not yet converted to RFIs
  - Overdue RFIs and defects
  - Action register items past due date
  - Tag mismatches detected in last reconcile run
- Each row: severity badge + one-line description + jump-to-source button
- Sidebar badge: total unresolved-attention count, color = max severity
- Home page additions:
  - "Needs attention" tile linking to the review queue (count + delta)
  - Recent activity feed (last 7 audit rows, humanised — "Codex created 3 actions from Rev 2 Compare")
  - Stale data banner if Equipment Schedule > 30 days old, no compares > 14 days, etc.

**Dependencies:** None blocking. Phase 1's where-used drawer and deep-link buttons make the "jump to source" action much better.

**Estimated scope:** Larger than Phase 1. New service `review_queue_service.py` aggregates from 6 source tables; new UI page; sidebar integration; Home additions. Worth one delegation file.

---

## Phase 3 — Smart Upload Preview

**Source:** Codex (Smart Upload Preview)

**Why:** Currently, uploading a document into the Register commits it immediately, then you have to find it and check what got extracted. If the AI parsed the wrong revision or assigned the wrong placeholder, you fix it after the audit row is already written. Codex's proposal: show a preview screen first.

**Scope:**
- After file upload but before commit:
  - Show detected: title, family, series, placeholder, supersede target, revision, status, discipline, level, area
  - Show extracted equipment facts as an editable preview table
  - Editable fields with "Confirm and save" / "Cancel" buttons
- On confirm: write document + facts in one transaction
- On cancel: discard the staged upload (no audit row, no managed file)

**Dependencies:** None.

**Estimated scope:** Touches `register_service.py` (add staged-upload concept), `register.py` (add preview screen between upload widget and commit). Moderate effort.

---

## Phase 4 — Friday Afternoon Status DOCX

**Source:** Gemini (Friday Afternoon Report)

**Why:** End-of-week reporting is currently manual. We have weekly check-ins, RFIs, defects, cashflow data — bundling them into one DOCX (allow-list dependency, already in use) would save engineers an hour every Friday.

**Scope:**
- New service function `weekly_checkin_service.export_status_docx(project_id) -> Path`
- Bundles:
  - Latest weekly check-in note
  - Open RFI summary (count by status, top 5 overdue with details)
  - Open defect summary (count by severity, top 5 critical/high)
  - Procurement cashflow snapshot (next 30/60/90 day windows)
  - Recent canonical conflicts pending review
- Renders to `outputs/status_reports/{project_id}/{YYYY-MM-DD}_status.docx`
- Audit event `status_report_export`
- Button in Project Knowledge → Weekly Check-In tab: "Generate weekly status DOCX"

**Dependencies:** None. `python-docx` is already in `requirements.txt`.

**Estimated scope:** Small-to-moderate. One service function, one button, one new audit event type, ≥80% test coverage.

---

## Phase 5 — Floating Page-Aware AI Chat Bubble

**Source:** Original brainstorm (C4)

**Why:** Project Knowledge Chat exists but it is its own page. A floating chat bubble in the bottom-right of every page that knows the current page context (selected RFI, current document, current tag) would let engineers ask "what does this mean?" without leaving the page.

**Scope:**
- New component `src/ui/_chat_bubble.py` — fixed-position chat widget
- Reads page context from session state (current page, selected entity)
- Routes questions through `project_knowledge_service` with the page context as additional evidence weighting
- Responses cite `[K#]` evidence the same way the dedicated chat page does
- Uses the streaming AI handler from Phase 1 (T10) so responses appear progressively

**Dependencies:** Phase 1 streaming handler (T10) must be done first.

**Estimated scope:** Moderate. Streamlit does not natively support floating widgets — likely needs a custom HTML/CSS injection via `st.markdown(unsafe_allow_html=True)`, or a sidebar-bottom variant. Worth a small spike before committing to the design.

---

## Items considered and skipped

These came up in brainstorming and were explicitly skipped — recording them so they do not re-surface as new ideas:

| Idea | Source | Why skipped |
|------|--------|-------------|
| Bulk metadata fix on documents | Codex, Gemini | Niche use, moderate effort. Defer until a user requests it. |
| Saved Views (named filter sets) | Codex | Sticky filters from Phase 1 cover ~80% of the value at ~10% of the cost. |
| Confidence Badges Everywhere audit | Codex | `status_badge(kind=...)` semantic system already exists. Apply per-case as new features land; do not do a sweeping audit. |
| Stateful expander pass globally | Gemini | Solve case-by-case where annoying (already done for prefill-triggered create forms). Not a project. |
| Universal CSV/Excel exports | Gemini | `st.dataframe` already provides built-in download. Audit for missing cases as part of Phase 2 review queue work, not standalone. |
| Unified color system audit | Gemini | Subjective polish; existing system is consistent enough. Defer indefinitely. |
| Clickable equipment tag inline links (entire app) | Gemini | Where-used drawer (Phase 1 T6) + deep-link buttons (Phase 1 T5) provide the same value with better UX and lower implementation cost. Streamlit does not have first-class clickable text in dataframes anyway. |
| Change Impact Pack | Codex | Compare already has "Save selected to Action Register". Revisit after canonical wiring spreads further; the impact pack will be much smarter once Phase 2 review queue exists. |
| Document Preview Side-Panel | Gemini | **Already shipped.** Register inspector previews PDF/image/CSV/Excel/text inline. |

---

## Decision log

- **Replaced original C1+C6 (proactive change digest + sidebar conflict badge) with Phase 2 (Unified Review Queue + Project Health Inbox).** Codex's framing is broader and addresses the same need plus three more (Gemini's needs-attention panel, recent activity feed, stale data warnings). One bigger feature beats four overlapping small ones.
- **Replaced part of A3 (deep links) with Where-Used Drawer (Phase 1 T6).** Deep-link buttons stay as fast-create shortcuts; the drawer adds the 360° view that engineers actually need when investigating a tag. Both ship in Phase 1.
- **Streaming AI moved INTO Phase 1.** Originally this was on a "later" list. Codex's brainstorm reinforced how much it improves the perceived speed of every AI panel; pulling it forward costs minimal effort and benefits every existing panel immediately.
- **CITC canonical-aware was a no-op patch.** Reviewed the existing `CITC_ITP_AI_TASK_DELEGATION.md` (lines 28, 121, 236-248, 426-440) and confirmed Antigravity's CITC build already pulls canonical values. Codex's recommendation #1 is already baked in; no patch needed.
