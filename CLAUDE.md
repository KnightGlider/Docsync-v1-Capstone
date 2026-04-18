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
| 3 | `compare_service`        | ⏳ next | —        | —                |
| 4 | `tag_service`            | ⏳      | —        | —                |
| 5 | `commissioning_service`  | ⏳      | —        | —                |
| 6 | `procurement_service`    | ⏳      | —        | —                |
| 7 | `audit_service` (list + rollback) | partial | via service tests | 93 % |
| 8 | P1 — equipment / rfis / defects   | ⏳ | — | — |

Overall suite: 41 passed, 73 % total (UI modules untested — deliberate; smoke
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

## Open questions (to raise with supervisor)

- PDF text extraction for compare (FR-3): pypdf is in allow-list but OCR is
  not. `TextDiffStatus.SKIPPED` reason vocab needs confirmation.
- Equipment tag CSV schema (P1): spec shows columns but not header-casing
  rules — will default to snake_case + case-insensitive match on import.
- Business calendar for NSW (FR-6 procurement): stdlib only. Plan is a
  hardcoded NSW public-holiday table seeded for 2025-2027; needs sign-off.

## Next up

Module 3 — `compare_service` (FR-4). Pick two versions, diff metadata, attempt
pypdf text extraction, emit `text_diff_status` with reason, export HTML + CSV
under `outputs/compare/{compare_id}/`. Must never crash on corrupt PDFs
(AT-10). Compare UI page wires on the same session.
