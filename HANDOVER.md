# HANDOVER — Workspace Consolidation

Latest continuation handoff for Claude: read `CLAUDE_HANDOVER.md` first.

This root workspace is now the single source of truth:

`C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT`

Claude previously worked in a separate nested git worktree:

`.claude/worktrees/fervent-ardinghelli-3cb58c`

The useful demo seed assets and implementation have been merged into the root
workspace. Do not continue in the nested worktree. Future Claude and Codex work
must happen in the root path above unless the user explicitly requests a
separate experimental branch or worktree.

Notes on the merge:

- Demo CSVs, the demo seed service, tests, and the Home "Load demo data" flow
  are present in root.
- The nested worktree's older combined `src/ui/hvac_ops.py` page was not ported;
  root already has split Equipment, RFIs, and Defects pages.
- The nested worktree's procurement persistence/schema/export draft was not
  ported; root intentionally keeps `procurement_service.plan()` pure compute +
  audit for the MVP, as recorded in `CLAUDE.md`.
- The nested worktree's NSW holiday calendar draft was not ported; root uses the
  MVP Mon-Fri business calendar documented in `src/infrastructure/business_calendar.py`.

Before editing:

1. Change directory to the root workspace.
2. Read `CLAUDE.md` and `AGENTS.md`.
3. Run `git status --short`.
4. Preserve existing edits from either assistant; do not overwrite or revert
   work you did not make.

Current verification baseline after consolidation:

- `python -m pytest -q` -> 322 passed
- `python -m ruff check src tests app.py` -> clean
- `python -c "import app; print('app imports OK')"` -> app imports OK
- `python -m pytest tests\services\test_ai_workflow_service.py -q` -> 47 passed
- `python -m pytest tests\services\test_register_service.py -q` -> 25 passed
- `python -m pytest tests\services\test_action_service.py -q` -> 21 passed
- `python -m pytest tests\services\test_project_service.py -q` -> 10 passed
- `python -m pytest tests\services\test_project_knowledge_service.py -q` -> 8 passed
- `python -m pytest tests\ui\test_home_ai_panel.py -q` -> 3 passed
- `python -m pytest tests\ui\test_audit_ai_panel.py -q` -> 1 passed
- `python -m pytest tests\ui\test_compare_ai_panel.py -q` -> 1 passed
- `python -m pytest tests\ui\test_tags_ai_panel.py -q` -> 1 passed
- `python -m pytest tests\ui\test_procurement_ai_panel.py -q` -> 1 passed
- `python -m pytest tests\ui\test_rfis_ai_panel.py -q` -> 1 passed
- `python -m pytest tests\ui\test_defects_ai_panel.py -q` -> 1 passed
- `python -m pytest tests\ui\test_commissioning_ai_panel.py -q` -> 1 passed
- `python -m pytest tests\ui\test_ai_assistant_panel.py -q` -> 2 passed
- `python -m pytest tests\ui\test_project_knowledge_chat.py -q` -> 1 passed
- `python -m pytest tests\ui\test_register_ai_analysis.py -q` -> 1 passed
- `python -m pytest tests\ui\test_register_detail_keys.py -q` -> 1 passed
- `python -m pytest tests\ui\test_equipment_ai_normalisation.py -q` -> 1 passed
- `python -m pytest tests\ui\test_tender_ai_panel.py -q` -> 1 passed

Optional local AI is implemented through Ollama/Gemma and embedded into
workflows as draft-only support:

- Service: `src/services/local_ai_service.py`
- Workflow layer: `src/services/ai_workflow_service.py`
- Project knowledge layer: `src/services/project_knowledge_service.py`
- Shared UI helper: `src/ui/_ai.py`
- Pages: Home, Local AI Assistant, Register, Compare, Tags, Procurement,
  Equipment, Tender Quote Review, RFIs, Defects, Commissioning, Project
  Knowledge Chat, Audit
- Setup is user-local only; install Ollama and run `ollama pull gemma4:e4b`
  for Project Knowledge Chat (`gemma3:4b` remains the lower-spec fallback).
- Successful AI generations emit `ai_assist` audit rows with task/model/context
  counts only; prompts and responses are not stored by default.
- Manual `gemma3:4b` walkthrough has been run with Ollama. Prompt rails now add
  response contracts, AU date formatting, context digests, final output gates,
  and malformed-output fallbacks for project health and audit timeline drafts.
- Project Knowledge Chat provides evidence search plus cited local AI answers
  across project records, extractable registered files, compare summaries, tag
  runs, packs, equipment, RFIs, defects, audit rows, and an optional capped scan
  of supported files under the project base folder.
- Home shows an `AI assists` KPI with lifetime count plus `+N in last 30 days`
  delta, both covered by `tests/ui/test_home_ai_panel.py`.
- Home KPI layout has been browser-reviewed with demo data. The app sidebar now
  uses responsive `auto` mode and Home wraps the five KPI tiles as `3 + 2` for
  tablet/narrow readability.
- Stage 2 document analysis is now shipped on the Register page. It adds
  strict-JSON AI tasks for gap/risk scan, document priority, and HVAC scope
  extraction; uses the Project Knowledge Chat text extractor; renders JSON
  drafts; pre-fills RFI/Action forms from gap rows; and applies reviewed
  document priority only after the user clicks the register save button.
- Manual `gemma4:e4b` Stage 2 walkthrough was run in temp data directories.
  Prompt/parser refinements from that run now lock exact `Gap`/`Risk` typing,
  priority restraint for dimension/coordination gaps, extracted `document_refs`
  in Register context, and real source-text evidence for HVAC scope rows.
- Latest Codex bugfix pass closed four review concerns: Register detail widget
  keys are document-scoped, Register metadata blanks can clear nullable fields,
  Action nullable fields can be cleared with explicit `None`, and
  `create_project` no longer masks unexpected failures with a logging
  `LogRecord.name` collision.
- Stage 3 Gemma workflows are now shipped: Compare has `AI: schedule impact
  predictor`, Equipment has `AI: equipment schedule normalisation`, and the new
  Tender Quote Review page has `AI: tender quote compliance`. These are
  strict-JSON, draft-only, and covered by parser/prompt tests plus unavailable
  Ollama UI smoke tests. Manual Stage 3 Gemma walkthrough remains pending.
