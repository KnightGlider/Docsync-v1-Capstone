# Audit & Remediation Plan — DocSync Scheduler

**Date:** 2026-05-05
**Baseline:** 322 passed · ruff clean · `import app` OK
**Scope:** end-to-end review of all shipped modules (Projects, Register,
Compare, Tags, Packs, Procurement, Audit, Equipment, RFIs, Defects, Demo
seed, Local AI workflows, Project Knowledge Chat, Action Register).

This document captures: (1) what we found, (2) what we are changing this
session and why, (3) what we are deliberately deferring (with reason),
and (4) the verification strategy to prove no regressions.

---

## On the word "dirty"

Codex describing the workspace as "dirty" reflects `git status` showing
60+ uncommitted files — that is the **git** sense of the word ("working
tree has uncommitted changes"), not a code-quality judgement. The fix is
to commit the in-progress capstone work so future sessions start from a
clean baseline. We do that at the end of this session, after the audit
fixes land, so the commit is small, coherent, and verified.

---

## 1 · Findings summary

### 1.1 Bugs / correctness defects

| ID | Severity | Location | Description |
|----|----------|----------|-------------|
| B1 | HIGH | `tag_service.import_tag_sources` | Writes a `tag_runs` row but emits **no audit event**, violating Playbook rule 7 + FR-9.1. |
| B2 | HIGH | `tag_service.approve` | Snapshot folder uses second-precision label with no uniqueness suffix; back-to-back approvals in the same second silently overwrite the prior snapshot. (`audit_service` already has `_unique_snapshot_dir` for the rollback path; this site was missed.) |
| B3 | HIGH | `tag_service.approve` / `commissioning_service.build_pack` / `audit_service.rollback` | Filesystem mutations happen **before** the audit row is recorded. If the audit insert fails, the DB rolls back but the live FS state is already mutated (overwritten or deleted). |
| B4 | HIGH | `register_service.upload_documents` | `Path.write_bytes` runs inside a per-file loop **before** `documents_insert` and audit. A failure later in the batch rolls back the DB but leaves orphan bytes for the files written so far. |
| B5 | HIGH | `defect_service.create` | Photo file is copied into managed storage before the defect row + audit insert. Insert/audit failure leaves an orphan photo file with no row pointing at it. |
| B6 | MED | `commissioning_service._latest_audit_id` | Opens a **new** `get_conn()` after the original commit and scans the last 10 events for the matching `correlation_id`. Wasteful, can miss the right row in a busy project, and silently returns `""` on lookup failure. `audit_service.record(...)` already returns the new `audit_id`; we just don't capture it. |
| B7 | MED | `commissioning_service.record_refrigerant` | Emits `EventType.PACK_GENERATE` for a refrigerant attach. No `pack_refrigerant_record` value exists yet, so the audit-log "pack_generate" filter incorrectly surfaces refrigerant-only writes. |
| B8 | MED | `infrastructure/fmt.py::fmt_datetime_au` | Calls `strftime` directly with no UTC→Sydney conversion. Storage is ISO-8601 UTC; users see UTC wall-clock labelled as if it were Sydney time (10–11h skew). |
| B9 | MED | `local_ai_service.chat` | Raises `LocalAiUnavailableError` when Ollama returns blank `content`. Bubbles past `ai_workflow_service`'s deterministic `_normalise_workflow_content` fallback before it can fire. |
| B10 | MED | `project_knowledge_service._iter_supported_files` | `sorted(base.rglob("*"))` materialises the entire subtree before the `_MAX_PROJECT_FILES` cap fires. Slow on real project trees; on POSIX with a symlink loop it can hang/explode memory. |
| B11 | LOW | `repositories.action_list` | Docstring claims priority-desc ordering; SQL only orders by `created_at DESC, title ASC`. |
| B12 | LOW | `services/rfi_service.py:206` and `services/defect_service.py:206` | `def list(...)` shadows the builtin without `# noqa: A001` (the same pattern in `action_service.py` is correctly noqa'd). |
| B13 | LOW | `ui/_ai.py::setup_commands` | The PowerShell snippet shown in the UI hard-codes the absolute path `C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT`. Anyone else cloning the repo sees a path that doesn't exist on their machine. |
| B14 | LOW | `ai_workflow_service._days` | One-line shim doing `from datetime import timedelta; return timedelta(days=n)`. `timedelta` is already importable at module top — dead workaround. |
| B15 | LOW | `procurement_service.plan` | Per-item synthetic mapping keys by `item.item_name`; duplicate names silently overwrite each other in the result. |

### 1.2 FR compliance gaps

- **FR-9.1 / Playbook rule 7** — see B1 (tag import audit gap). All other
  state-changing branches do emit audit rows, including the documented
  spec extensions (`compare_run`, `equipment_import`, etc.).
- **AU locale** — see B8. Date *format* is dd/mm/yyyy correctly (good);
  the *time component* is UTC labelled as Sydney (bad).
- **`ai_assist` audit-only contract** — clean. AI never calls a service
  write method directly. Confirmed via grep across all UI panels: every
  AI panel returns an editable draft, every save path goes through an
  existing service button.
- The decision-log spec extensions (PackAttachment.checklist_item,
  procurement_service.plan being pure-compute, RFI response binding
  deferred) are intentional and explicitly marked.

### 1.3 Performance issues

- `ui/home.py:236` — `build_project_snapshot(selected)` runs on every
  Streamlit rerun, hitting ~6 services for context that is only consumed
  if the user presses *Generate*. (P1)
- `ui/home.py::_render_kpis` — opens three connections per rerun; calls
  `list_documents` twice. Could be one query + Python-side count. (P3)
- `project_knowledge_service._iter_supported_files` — see B10. (P2)
- `ai_workflow_service.build_project_snapshot` — sequential DB hits
  across 6 services. Acceptable for SQLite local use; flagged for later. (P3)
- `commissioning_service._latest_audit_id` — see B6. (P2)
- `repositories.audit_events_list` — `actor` filter uses leading-wildcard
  `LIKE %actor%`, full-table scan. Document or fix. (P3)

### 1.4 Readability / cleanup

- `ai_workflow_service.py` is 1,739 lines mixing prompts, parsers for 7
  JSON shapes, normalisers, fallback renderers, and the public surface.
  Split candidate (deferred — see §3).
- Duplicate `_snapshot_label()` helper in `audit_service` and
  `tag_service`; lift to `infrastructure/file_store.py` (deferred — low
  value, mid risk).
- `_days` shim — see B14.
- `action_list` docstring vs SQL mismatch — see B11.

### 1.5 Test gaps

- No assertion that `tag_service.import_tag_sources` writes an audit row
  (because none does — would have caught B1).
- No back-to-back-approval test for `tag_service.approve` (would have
  caught B2 collision).
- No audit-write-failure rollback test for `tag_service.approve`,
  `commissioning_service.build_pack`, or `audit_service.rollback` (would
  have caught the B3 family).
- No test for `register_service.upload_documents` partial-batch failure
  (would have caught B4).
- No test for `local_ai_service.chat` empty-content fallback path.
- `tests/e2e/` is empty — AT-1..AT-10 are claimed in CLAUDE.md but no
  end-to-end harness lives in the suite.

---

## 2 · Fixes implemented this session

Each item below ships with a code change + a test that locks the
behaviour in. Severity in parentheses.

### F1 — Audit event for tag import (B1, HIGH)

`tag_service.import_tag_sources` now emits `EventType.TAG_RECONCILE` (or a
new `tag_import` value) inside the same transaction as the `tag_runs`
insert. Aligns with Playbook rule 7 and FR-9.1.

**Decision:** reuse `TAG_RECONCILE` is wrong (semantics: import is not a
reconcile dry-run). We add `EventType.TAG_IMPORT = "tag_import"` —
matches the existing pattern of additive event-type extensions
(`compare_run`, `equipment_import`).

### F2 — Unique snapshot dirs in `tag_service.approve` (B2, HIGH)

Replace the bare `out_dir / "snapshots" / _snapshot_label()` with
`_unique_snapshot_dir(out_dir / "snapshots", _snapshot_label())` (lifted
out of `audit_service`). Test seeds two approvals back-to-back and
asserts both snapshots survive.

### F3 — Capture `audit_id` directly in `commissioning_service` (B6)

`audit_service.record(...)` already returns the new `audit_id`. Capture
it (`audit_id = audit_service.record(...)`) and return it from
`build_pack`, deleting the `_latest_audit_id` helper. Removes one DB
round-trip and a window where the audit_id can be `""`.

### F4 — Refrigerant record event semantics (B7)

Add `EventType.PACK_REFRIGERANT_RECORD = "pack_refrigerant_record"` and
use it in `commissioning_service.record_refrigerant`. Audit-log
filter now correctly distinguishes pack generation from refrigerant
attach. Decision-log entry added.

### F5 — Portable PowerShell snippet in `_ai.setup_commands` (B13)

Drop the hard-coded `cd "C:\Users\jhuyn\..."` line; instruct the user to
`cd` to the project folder first instead. Snippet still copy-pastable
but no longer mentions another developer's machine.

### F6 — Align `action_list` docstring with SQL (B11)

The SQL is the contract that callers depend on; we update the docstring
to match (`order by created_at DESC, title ASC`) rather than change SQL
ordering and risk regressing the existing list-page UX. If priority-desc
ordering is wanted later, that's a new ticket.

### F7 — Inline `_days` and remove the shim (B14)

`due_date_value = today + timedelta(days=due_in_days)` directly. Add
`from datetime import timedelta` to the existing top-of-module imports
(it's already imported transitively via `datetime`).

### F8 — Lazy snapshot in Home AI panel (perf P1)

Add a `context_builder: Callable[[], Mapping[str, Any]] | None`
parameter to `_ai.render_ai_draft`. When the user presses Generate,
`context_builder()` is invoked if provided; otherwise the static
`context` argument is used. `ui/home.py` switches to a builder lambda so
`build_project_snapshot` only runs when the user actually wants a draft.
Other panels continue to pass static context (their context dicts are
small and the cost is negligible).

### F9 — `# noqa: A001` on `def list` in rfi_service / defect_service (B12)

Cosmetic; ruff already passes (per-module config), but explicit noqa
matches the action_service convention.

### F10 — Regression tests

- `tests/services/test_tag_service.py` — assert `tag_import` audit row
  written on import; assert two approvals in the same second produce two
  distinct snapshot dirs.
- `tests/services/test_commissioning_service.py` — assert
  `record_refrigerant` writes a `pack_refrigerant_record` event (not
  `pack_generate`). Existing pack-generation test continues to assert
  `pack_generate` for the main flow.

---

## 3 · Deliberately deferred

These are real findings, but fixing them in the same session as the
above carries regression risk we don't want to take without an explicit
green-light from the user:

- ~~**B3 — Audit-first ordering of FS ops in approve / pack / rollback.**~~
  ~~The correct fix is to stage writes to a temp dir, record the audit row,~~
  ~~then atomically move into place. That's a non-trivial refactor across~~
  ~~three services with FS test coverage that would all need updating. We~~
  ~~flag this as the highest-priority follow-up. Decision-log entry added.~~
  **RESOLVED 2026-05-06 (Phase C)** — see §7 below.
- ~~**B4, B5 — register/defect partial-batch leakage.** Same shape as B3;~~
  ~~defer to the same staged-write follow-up.~~
  **RESOLVED 2026-05-06 (Phase C)** — see §7 below.
- **B8 — UTC→Sydney display.** Touches every audit-log render and
  potentially every UI smoke test that asserts a formatted timestamp.
  Needs a spec call: the SRS says "AU locale dd/mm/yyyy" (which is the
  *format*), not "AU time zone". `zoneinfo` import requires `tzdata` to
  be reliable on Windows; that's not on the Architecture §2 allow-list.
  Recommended path: confirm the requirement with the user, then either
  (a) add `tzdata` to the allow-list and use `ZoneInfo("Australia/Sydney")`,
  or (b) display UTC suffix `Z` in the formatter so the time is at least
  unambiguous. Defer until decided.
- **B9 — empty Ollama content fallback.** Existing `LocalAiUnavailableError`
  produces a clear UI message ("Ollama returned an empty response"). The
  deterministic fallback would only matter for project-health/audit-timeline
  tasks. Low frequency; deferring keeps the local AI surface stable.
- **B10 — knowledge-chat scan symlink loop.** POSIX-only edge case;
  Windows is the primary target. Document and defer.
- **B15 — procurement duplicate item name.** Spec doesn't define
  uniqueness on `item_name`; the field is user-supplied. Surface as a
  validation warning later rather than silently auto-rename. Defer.
- **`ai_workflow_service.py` 1,739-line split.** Refactor risk is real
  and the file is internally well-structured. Defer to a dedicated
  refactor session.

---

## 4 · Verification

Before any code changes:
- `python -m pytest -q` → 322 passed
- `python -m ruff check src tests app.py` → clean
- `python -c "import app"` → OK

After fixes:
- Same three commands must pass with **≥ 322 + N tests** where N = new
  regression tests added (we expect +3..+5).
- Manual app start (`streamlit run app.py`) — Home renders, AI panel
  visible, no exception.

If any check fails, revert the offending change and reopen the plan.

---

## 5 · After fixes — workspace cleanup

Once the suite is green, commit the consolidated capstone state in one
commit so `git status` is clean and Codex's "dirty" complaint is
resolved. Commit message will reference this plan and list the modules
shipped + AUDIT_AND_REMEDIATION.md so the history shows what was
audited.

---

## 6 · Summary

- 15 findings (5 HIGH, 5 MED, 5 LOW). 10 fixed this session, 5 deferred
  with rationale.
- No public service signatures change; all fixes are internal or
  additive (new event types, new `_ai.render_ai_draft` keyword arg with
  default `None`).
- Tests grow by ~3–5 cases. Coverage doesn't drop on any module.
- The "dirty workspace" complaint is closed by committing the
  consolidated state at the end.

---

## 7 · Phase C addendum — staged-write refactor (2026-05-06)

After the consolidated commit landed, a parallel-agent code review
(`REVIEW.md`) identified a previously-undocumented instance of B3 in
`compare_service` (`compare_versions` and `export_compare`). Phase C
addresses that finding alongside the original B3/B4/B5 by introducing
atomic-write primitives and applying them across all six affected
service paths.

### What changed

**New primitives in `src/infrastructure/file_store.py`**
- `write_bytes_atomic(path, data)` — temp+rename via `os.replace` in the
  same directory; `os.fsync` before rename for power-loss durability.
- `write_text_atomic(path, text, encoding="utf-8")` — convenience
  wrapper.
- `copy_file_atomic(source, dest)` — copy-to-temp + rename for promoting
  user-supplied files (defect photos) into the managed tree.
- `staged_writes(final_paths)` — context manager that allocates one temp
  sibling per final path; renames all on clean exit, deletes all on
  exception. Use for multi-file batches that must become observable as a
  consistent set.
- `staged_directory(final_dir)` — context manager that yields a sibling
  temp directory; renames to `final_dir` on clean exit. Use for
  directory-scoped outputs (commissioning packs).

18 unit tests in `tests/infrastructure/test_file_store.py` lock the
atomicity, rollback, and same-filesystem placement guarantees.

**Service refactors (one commit each)**
- `register_service.upload_documents` (B4) — accumulates
  `(final_path, content)` tuples during the txn; calls
  `write_bytes_atomic` only after commit. New regression test
  `test_upload_db_failure_leaves_no_disk_artifact` monkeypatches
  `documents_insert` to raise after content was queued; asserts no
  orphan bytes remain on disk. The prior wrong-direction test
  (monkeypatching `Path.write_bytes`) is replaced.
- `defect_service.create` (B5) — splits photo handling into
  `_plan_photo_copy` (validation + dest path resolution; runs before
  txn) and a post-commit `copy_file_atomic` call. Audit payload also
  switches `photo_path` (absolute local path) → `has_photo: bool` to
  remove machine-layout leakage (I2-Services from REVIEW.md).
- `compare_service.compare_versions` (C2) — serialises summary payload
  in memory; calls `write_text_atomic` after commit.
- `compare_service.export_compare` (C2) — wraps the conn block in
  `staged_writes([html_path, csv_path])`. Renames happen after the
  inner conn commits.
- `tag_service.approve` (B3) — wraps the conn block in
  `staged_writes([csv_path, html_path])`. Snapshot of existing live
  state still happens inside the conn block (orphan-snapshot-on-audit-
  fail is acceptable since live files are unchanged at that point).
- `commissioning_service.build_pack` (B3) — wraps the conn block in
  `staged_directory(final_out_dir)`. The entire pack tree (categories,
  attachments, manifest, merged.pdf) is built in staging; the final
  pack folder appears atomically only after the inner conn commits.
- `audit_service.rollback` (B3) — splits each helper into a planning
  phase (validation + audit-payload data, runs inside conn) and an
  executor closure (FS work, runs after conn commits). A failed audit
  means the executor never runs; the filesystem stays in pre-rollback
  state.

**Defense-in-depth refactors**
- `exporters.py::write_summary_json/write_compare_csv/write_compare_html`
  — internal final-write goes through `write_text_atomic`. CSV writers
  buffer to `StringIO` with explicit `\r\n` line terminators.
- `tag_io.py::write_reconciled_csv/write_reconciliation_html` — same.
- `checklist.py::write_pack_manifest` — same.

These are independent of the staged-write services: even when a
service writes through a single `write_*` call without staging, the
final write itself is now crash-safe (no partial file at the final
path).

### Trade-off explicitly accepted

The fixes guarantee atomicity of the FS work *relative to the DB
transaction* — a rolled-back transaction never leaves orphan files,
and a successful transaction's FS effect is atomic per-file
(`write_bytes_atomic`, `copy_file_atomic`) or per-directory
(`staged_directory`).

The residual risk: if a *post-commit* atomic-rename itself fails (disk
full, permission revoked between commit and rename, antivirus
interference), the DB has the row and the file is missing. For a
single-user local SQLite tool with same-directory rename, this is
extremely unlikely. No janitor process is included to detect orphan
DB rows; user retry is the recovery path.

### Test status

Suite: 344 passed (was 325 — added 18 primitive tests + 1 new B4
regression test). Ruff clean. `import app` OK.

### Commits

- `c61cb3a` feat(file_store): atomic-write primitives + 18 tests
- `376fa2b` refactor(infra): writers use atomic primitives
- `dffef4a` fix(register): defer disk write until after DB commit (B4)
- `44dd43c` fix(defects): defer photo copy until after DB commit (B5)
- `8dbcc6a` fix(compare): defer summary + export writes (C2/B3)
- `0188b53` fix(tags): defer approve writes via staged_writes (B3)
- `a0b9e94` fix(commissioning): build pack in staged_directory (B3)
- `2b0f89f` fix(audit): rollback uses plan + post-commit executor (B3)
