# DocSync Scheduler Ease-of-Life Improvement Ideas

## Purpose

This note captures practical quality-of-life improvements for DocSync Scheduler, with a focus on making the app more coherent, easier to review, and less fragmented across separate pages.

## High-Value Ideas

| Idea | Problem It Solves | Value |
|---|---|---|
| Unified Review Queue | Issues are currently spread across Document Register, Revision Compare, Tag Reconciliation, Equipment Document Search, and Action Register. A single queue would show all items needing human review. | Very high |
| Equipment Truth Hub | The app needs one central place for verified equipment data such as airflow, water flow, locations, source documents, conflicts, and confidence status. | Very high |
| Smart Upload Preview | Before saving an uploaded document, show detected title, revision, series, placeholder, supersede target, and extracted equipment facts. The user can approve or correct these before commit. | Very high |
| Where-Used Drawer | Clicking any equipment tag should show every drawing, schedule, schematic, RFI, defect, action, compare result, and source document linked to that tag. | Very high |
| Verified Data Flow | When a user checks or edits AI-extracted values, those verified values should feed a central truth layer instead of staying isolated on that page. | Very high |
| Project Health Inbox | The Home page should surface a concise inbox such as: `5 conflicts`, `3 missing revisions`, `2 AI suggestions awaiting review`, `4 overdue actions`. | High |
| Change Impact Pack | After a revision compare, generate a review bundle showing changed equipment, affected documents, suggested actions, and manual verification checklist items. | High |
| Confidence Badges Everywhere | Every extracted or verified value should show a clear state: `Verified`, `AI suggested`, `Conflict`, `Needs review`, or `Missing`. | High |
| Bulk Metadata Fix | Select multiple documents and update series, discipline, level, status, or placeholder in one operation. | Medium-high |
| Saved Views | Let users save useful filters, such as `Open RFIs`, `AHU documents`, `Unverified airflow facts`, or `Rev B drawings`. | Medium |

## Core System Problem

The biggest improvement is probably not another standalone tab. The app needs a central evidence and verification layer.

Right now, multiple pages can detect useful information or problems:

- Document Register extracts equipment facts.
- Revision Compare detects changes.
- Tag Reconciliation compares document sources.
- Equipment Document Search shows where equipment appears.
- Action Register tracks follow-up work.
- CITC and ITP workflows may later depend on verified equipment data.

However, there is no single governed place where the verified project truth lives after a human checks or corrects the data.

This creates a systematic issue: reviewing data on one page does not necessarily improve the rest of the project record. The app can detect problems, but the corrected answers do not always flow back into a durable, shared source of truth.

## Proposed Better Model

The preferred workflow should be:

1. User uploads a document.
2. AI extracts equipment facts from the document.
3. User reviews, corrects, deletes, or approves those facts.
4. Approved facts are written to the Equipment Truth Hub.
5. Conflicts are detected against existing verified facts.
6. All relevant pages read from the same verified truth layer:
   - Revision Compare
   - Tag Reconciliation
   - Equipment Document Search
   - CITC generation
   - ITP drafting
   - Action Register
   - Project Knowledge Chat
   - Project Health Dashboard

This would make the app feel like one coherent QA system instead of several separate tools.

## Suggested Feature Request For Claude

Design and implement a central Review Queue and Equipment Truth Hub architecture.

The goal is that all AI-extracted, manually verified, conflicting, and missing equipment data flows into one governed place. Checking or correcting data in any page should update the central verified project record, and every page should read from that same record.

## Key Design Requirements

- The AI must remain draft-only.
- Human approval is required before extracted values become verified truth.
- Verified values should retain source evidence.
- Conflicts should be visible and traceable.
- Manual corrections should be audit logged.
- Pages should not each maintain their own isolated interpretation of equipment truth.
- The Review Queue should make it obvious what needs human attention next.

## Practical Example

If `AHU-LG-08` appears in:

- an air schematic,
- an AHU schedule,
- a drawing,
- a revision compare result,
- and a commissioning checklist,

then the user should be able to click `AHU-LG-08` and see:

- all documents it appears in,
- all extracted values,
- which values agree,
- which values conflict,
- which values have been manually verified,
- what source evidence supports each value,
- what actions or RFIs exist for that equipment,
- and what still needs review.

## Expected Outcome

This feature would turn DocSync Scheduler from a collection of useful review screens into a governed document-control and commissioning QA system.

It would also make future Gemma features more reliable because Gemma would be reading from verified project memory instead of scattered page-specific outputs.
