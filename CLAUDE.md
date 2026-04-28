# CLAUDE.md — DocSync Scheduler build log

Living state for anyone (Claude or human) picking up this project. Keep short.
Authoritative specs live in `_specs/` (gitignored — read-only inputs).

## Playbook rules (condensed)

1. One module per session per Playbook §4 build order.
2. Mirror signatures from API Contract §7 exactly — no drift.
3. No new dependencies beyond Architecture §2 allow-list.
4. Every state-changing branch emits an audit event; audit row shares the
   primary transaction so it rolls back together (Playbook rule 7).
5. Tests first, target ≥80 % per-module line coverage; acceptance tests from
   `08_Acceptance-Tests.docx` mapped by ID (AT-1, AT-9, …).
6. AU locale in UI (`dd/mm/yyyy`, `$`), ISO-8601 UTC at every boundary.
7. No invented `.docx` content — if a spec is silent, flag it in *Open
   questions* below rather than guessing.

## Module status

| # | Module                   | Status  | Tests    | Coverage         |
|---|--------------------------|---------|----------|------------------|
| 1 | `project_service` + Home | ✅ done | 9 green  | 94 % service     |
| 2 | `register_service` + Register page | ✅ done | 32 green | 96 % service, 91 % parsing |
| 3 | `compare_service` + Compare page | ✅ done | 17 green | 94 % service     |
| 4 | `tag_service` + Tag Reconciliation page | ✅ done | 39 green (20 svc + 19 matching) | 100 % service, 95 % matching, 93 % tag_io |
| 5 | `commissioning_service` + Commissioning page | ✅ done | 21 green | 94 % service, 93 % checklist |
| 6 | `procurement_service`    | ⏳ next | —        | —                |
| 7 | `audit_service` (list + rollback) | partial | via service tests | 93 % |
| 8 | P1 — equipment / rfis / defects   | ⏳ | — | — |

Overall suite: 118 passed, 68 % total (UI modules untested — deliberate; smoke
test via `streamlit run app.py`).

## Decision log

- **Python 3.13 used locally; spec pins 3.11.** All deps support 3.13, so no
  behavioural deviation. `.python-version` stays `3.11` to match the spec.
  Flag for reviewer. Enums converted to `StrEnum` (3.11+) per ruff UP042.
- **Dropped `pydantic-settings` and `python-dotenv`** — neither is on the
  Architecture §2 allow-list. `src/config.py` reads env with plain `os.getenv`
  and has a frozen `@dataclass` Settings; `load_settings()` is re-callable for
  tests.
- **`from src import config`, never `from src.config import settings`.**
  Tests monkeypatch `config.settings` at runtime; importing the attribute
  directly captures a stale reference. Applied in `db.py`, `file_store.py`,
  `logging_utils.py`.
- **Audit-first via shared `conn`.** `audit_service.record(..., conn=conn)`
  joins the caller's transaction so a failed write rolls the audit row back.
  Used in `create_project`; pattern for every future write.
- **Only shipped pages wired in `app.py`.** Other pages in `PAGES` dict stay
  commented out until their service ships — avoids broken UI links during demos.
- **Filename parser pre-extracts hyphen-joined tokens.** ISO dates
  (`2026-03-15`) and equipment tags (`AHU-L03-01`) are detected by regex
  against the whole stem before the `-/_/.` split, otherwise they'd be shredded
  and misclassified. See `src/domain/parsing.py`.
- **`DocumentPatch` reused for upload overrides.** Avoids a second near-identical
  DTO; `manual_override=1` only flips when any override field is non-None.
- **Stored path is `{uploads}/{document_id}_{filename}`.** Prevents collision
  across users who re-upload the same filename; `document_id` is the stable key.
- **`pdf_tools` imported as a module, not by name.** `compare_service` does
  `from src.infrastructure import pdf_tools` so tests can monkeypatch
  `svc.pdf_tools.extract_text` without swapping a captured reference. Same
  reason we avoid `from src.config import settings`.
- **`compare_run` audit event emitted even without export.** FR-9.1 only lists
  `compare_export`, but Playbook rule 7 requires every state-changing write to
  emit an audit row. Added `EventType.COMPARE_RUN`; flag for reviewer.
- **Compare summary persisted as `outputs/compare/{compare_id}/summary.json`**
  so `export_compare` can regenerate HTML + CSV without re-extracting PDFs and
  without round-tripping through the DB. Full text-diff preview lives there,
  not in `CompareResult` (keeps the Pydantic response lightweight).
- **Tag separator regex preserves trailing `.`/`,`.** Step 3 of the
  normalisation pipeline (SRS §5.3) only converts internal `.` (between
  non-whitespace tokens) to `-` so trailing punctuation reaches step 6 and
  gets recorded under the `strip_trailing_punct` rule rather than vanishing
  inside `normalize_separator`. See `src/domain/matching.py`.
- **`reconcile` writes DB rows but no files; `approve` is the only writer.**
  AT-4 enforces this contract explicitly. The `outputs/tags/{run_id}/` folder
  may not even exist after a dry-run.
- **Re-approval snapshots prior outputs into `snapshots/<UTC>/`** before
  overwriting (FR-6.7). Folder name uses `%Y%m%dT%H%M%SZ` (no colons) so it's
  Windows-safe.
- **`PackAttachment.checklist_item` added to bind attachments to checklist
  rows.** API §6 omits this field but FR-7.4 (missing-item detection) is
  unimplementable without it — the service has no other way to know which
  item an attachment satisfies. Flag for reviewer: confirm the field stays in
  the public DTO surface.
- **Pack file copies, not moves.** Attachments stay at their source path;
  the pack folder gets `shutil.copy2` copies into the FR-7.5 category
  subfolder. Filename collisions get an `_N` suffix.
- **`pdf_tools.merge_pdfs` is crash-proof like `extract_text`.** Non-PDFs
  (`.docx`, etc.), missing files, and unreadable PDFs go into
  `MergeResult.skipped` with a reason; the function never raises. If zero
  PDFs merge, `output_path=None` and the manifest records the skip list.

## Open questions (to raise with supervisor)

- PDF text extraction for compare (FR-3): pypdf is in allow-list but OCR is
  not. `TextDiffStatus.SKIPPED` reason vocab needs confirmation.
- Equipment tag CSV schema (P1): spec shows columns but not header-casing
  rules — will default to snake_case + case-insensitive match on import.
- Business calendar for NSW (FR-6 procurement): stdlib only. Plan is a
  hardcoded NSW public-holiday table seeded for 2025-2027; needs sign-off.

## Next up

Module 6 — `procurement_service` (FR-8). Item-level procurement plan:
back-calculate `order_by_date` from `need_date`, `lead_days`, and `buffer_days`
using a NSW business calendar; produce deposit/delivery cashflow events;
detect negative cumulative-balance windows and emit a per-item `risk_flag` +
`mitigation_prompt`. Outputs a JSON plan + chart-ready cashflow series. AT-7
covers the deposit-precedes-inflow risk path. Procurement Planner UI page
wires on the same session.
