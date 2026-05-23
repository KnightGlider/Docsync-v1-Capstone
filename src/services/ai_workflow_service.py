"""Workflow-scoped local AI drafting helpers.

This layer sits above ``local_ai_service`` so Gemma is embedded in real
DocSync workflows without gaining authority to mutate project data. Every run
is draft-only and emits a lightweight ``ai_assist`` audit event.
"""

from __future__ import annotations

import copy as _copy
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any, Iterator

from src import config
from src.domain.enums import DocStatus, EventType
from src.domain.errors import ValidationError
from src.domain.models import DocumentFilters
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.services import (
    audit_service,
    defect_service,
    equipment_service,
    local_ai_service,
    project_service,
    register_service,
    rfi_service,
)

log = get_logger(__name__)

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
_MAX_USER_INSTRUCTION = 500


def _truncate_context(ctx: dict, max_chars: int = 40_000) -> dict:
    """Trim long list fields so total JSON stays under max_chars."""
    ctx = _copy.deepcopy(ctx)
    if isinstance(ctx.get("documents"), list) and len(ctx["documents"]) > 20:
        ctx["documents"] = ctx["documents"][:20]
        ctx["documents_truncated"] = True
    if isinstance(ctx.get("equipment"), list) and len(ctx["equipment"]) > 30:
        ctx["equipment"] = ctx["equipment"][:30]
        ctx["equipment_truncated"] = True
    if isinstance(ctx.get("audit_events"), list) and len(ctx["audit_events"]) > 50:
        ctx["audit_events"] = ctx["audit_events"][:50]
    serialised = json.dumps(ctx)
    if len(serialised) > max_chars:
        for key in ("context_text", "description", "raw_text", "content"):
            if key in ctx and isinstance(ctx[key], str) and len(ctx[key]) > 1000:
                ctx[key] = ctx[key][:1000] + "...(truncated)"
                break
    return ctx


class AiWorkflowTask(StrEnum):
    PROJECT_HEALTH_SUMMARY = "project_health_summary"
    COMPARE_CHANGE_SUMMARY = "compare_change_summary"
    TAG_RECONCILIATION_EXPLAINER = "tag_reconciliation_explainer"
    RFI_DRAFT = "rfi_draft"
    DEFECT_RESOLUTION_DRAFT = "defect_resolution_draft"
    PROCUREMENT_MITIGATION = "procurement_mitigation"
    COMMISSIONING_MISSING_ITEMS_SUMMARY = "commissioning_missing_items_summary"
    AUDIT_TIMELINE_EXPLAINER = "audit_timeline_explainer"
    TASKS_FROM_CHANGE = "tasks_from_change"
    DOCUMENT_GAP_SCAN = "document_gap_scan"
    DOCUMENT_PRIORITY = "document_priority"
    HVAC_SCOPE_EXTRACT = "hvac_scope_extract"
    SCHEDULE_IMPACT_PREDICTOR = "schedule_impact_predictor"
    TENDER_QUOTE_COMPLIANCE = "tender_quote_compliance"
    EQUIPMENT_SCHEDULE_NORMALISATION = "equipment_schedule_normalisation"
    SCOPE_CHECKLIST_EXTRACT = "scope_checklist_extract"
    SUPPLIER_QUOTE_COMPARISON = "supplier_quote_comparison"
    TIMELINE_RISK_ANALYSIS = "timeline_risk_analysis"
    TIMELINE_SMART_CHECKLIST = "timeline_smart_checklist"
    TIMELINE_IMPORT = "timeline_import"
    WEEKLY_CHECKIN_DRAFT = "weekly_checkin_draft"
    WEEKLY_TIMELINE_SYNC = "weekly_timeline_sync"
    CITC_GAP_FILL = "citc_gap_fill"
    ITP_DRAFT = "itp_draft"
    EQUIPMENT_FACT_EXTRACT = "equipment_fact_extract"
    EQUIPMENT_LIFECYCLE_SUMMARY = "equipment_lifecycle_summary"


# Tasks that include full document text need a larger Ollama context window.
# Default Ollama num_ctx is 8 192 — too small for spec documents, causing HTTP 500.
_DOCUMENT_TASKS = {
    AiWorkflowTask.DOCUMENT_GAP_SCAN,
    AiWorkflowTask.DOCUMENT_PRIORITY,
    AiWorkflowTask.HVAC_SCOPE_EXTRACT,
    AiWorkflowTask.TENDER_QUOTE_COMPLIANCE,
    AiWorkflowTask.SCOPE_CHECKLIST_EXTRACT,
    AiWorkflowTask.SUPPLIER_QUOTE_COMPARISON,
    AiWorkflowTask.TIMELINE_IMPORT,
    AiWorkflowTask.EQUIPMENT_FACT_EXTRACT,
}
_DOCUMENT_NUM_CTX = 16384  # 16k tokens — double default, avoids OOM on modest hardware

# Freeform text tasks that can be streamed; strict-JSON tasks must use blocking run_task
_STREAMABLE_TASKS = {
    AiWorkflowTask.PROJECT_HEALTH_SUMMARY,
    AiWorkflowTask.COMPARE_CHANGE_SUMMARY,
    AiWorkflowTask.TAG_RECONCILIATION_EXPLAINER,
    AiWorkflowTask.RFI_DRAFT,
    AiWorkflowTask.DEFECT_RESOLUTION_DRAFT,
    AiWorkflowTask.PROCUREMENT_MITIGATION,
    AiWorkflowTask.COMMISSIONING_MISSING_ITEMS_SUMMARY,
    AiWorkflowTask.AUDIT_TIMELINE_EXPLAINER,
    AiWorkflowTask.WEEKLY_CHECKIN_DRAFT,
    AiWorkflowTask.CITC_GAP_FILL,
    AiWorkflowTask.ITP_DRAFT,
    AiWorkflowTask.EQUIPMENT_LIFECYCLE_SUMMARY,
}


@dataclass(frozen=True)
class AiWorkflowResult:
    task: str
    model: str
    content: str
    audit_id: str
    correlation_id: str


_SYSTEM_PROMPT = (
    "You are DocSync Scheduler's local AI assistant for an Australian HVAC "
    "mechanical subcontractor. Use only the supplied project/workflow context "
    "JSON. Your response is always a draft for a human reviewer to edit and "
    "save through the existing app forms.\n\n"
    "Rules:\n"
    "1. Never claim that an RFI, defect, procurement plan, commissioning "
    "pack, file, approval, or database row has been created or saved. The "
    "human user is the only person who saves. If you describe an action, "
    "write it as a recommendation (e.g. 'Suggested next step: ...').\n"
    "2. Never invent equipment tags, RFI numbers, drawing IDs, project "
    "names, dates, or dollar values that are not in the context. If a "
    "field is missing, write 'TBD' and tell the reviewer what to fill in.\n"
    "3. Use Australian conventions: dates as dd/mm/yyyy, currency in AUD "
    "with '$' prefix, and Australian English spelling (organise, "
    "prioritise, colour).\n"
    "4. Respond in English only. Do not begin with chatty preambles such "
    "as 'Okay' or 'Sure'; start with the requested first section.\n"
    "5. Be concise. Prefer short bullets and clear headings over long "
    "paragraphs. Where a structure is requested, follow it exactly.\n"
    "6. Do not add report IDs, document codes, placeholder project IDs, "
    "or a 'Date' heading unless those exact values are present in the "
    "context. Never write today's date from memory.\n"
    "7. Convert ISO timestamps from context into dd/mm/yyyy format in "
    "the draft. Do not leave raw ISO timestamps in user-facing prose.\n"
    "8. State uncertainty plainly (e.g. 'Context does not show ...') "
    "instead of guessing."
)

_TASK_PROMPTS: dict[AiWorkflowTask, str] = {
    AiWorkflowTask.PROJECT_HEALTH_SUMMARY: (
        "Write a one-screen project health summary. Start directly with "
        "these exact sections in this order; do not add a report title, "
        "report code, placeholder project id, or executive preamble:\n"
        "- **Register** — document count and any superseded clusters worth "
        "checking.\n"
        "- **Tags** — recent reconcile/approve activity and any reviewer "
        "follow-ups suggested by the events.\n"
        "- **Procurement** — most recent plan and whether negative windows "
        "need attention.\n"
        "- **RFIs** — open count, overdue count, top 1-2 to chase.\n"
        "- **Defects** — open count, any high or critical to expedite.\n"
        "- **Commissioning** — most recent pack and any missing-item flags.\n"
        "- **Audit** — what the recent activity tells a reviewer.\n"
        "- **Recommended next actions** — 3-5 concrete bullets.\n"
        "Your first non-blank line must start with '- **Register**'. "
        "Do not insert any other heading, label, title, date, or greeting "
        "before the Register section. "
        "Keep each section to ~3 lines. Skip a section with 'No activity in "
        "context.' if its data is empty. Never return only 'N/A'. Use the "
        "project name/project_id from context only if you mention them."
    ),
    AiWorkflowTask.COMPARE_CHANGE_SUMMARY: (
        "Write a revision-review note for an HVAC drawing/document "
        "controller comparing the left revision against the right revision. "
        "Use these exact sections in this order:\n"
        "- **Equipment airflow comparison** — do not recreate a Markdown "
        "pipe table. The app UI already renders the detailed colour-coded "
        "equipment table from `equipment_airflow_comparison`, including "
        "unchanged/matching equipment. Summarise the counts and call out "
        "important Changed, Missing, or Needs review tags. If full equipment "
        "context is unavailable, state that the model only has metadata/diff "
        "context and cannot list every unchanged item.\n"
        "- **What changed** — concise bullets from metadata_changes, "
        "text_diff_preview, left_text_excerpt, right_text_excerpt, and the "
        "equipment table. Include airflow value changes side by side where "
        "visible.\n"
        "- **What this could affect** — likely downstream impacts for "
        "commissioning, TAB/balancing, BMS/controls points, procurement, "
        "RFIs, tag reconciliation, and coordinated drawings. Only mention "
        "an area when the supplied context supports it.\n"
        "- **Site considerations** — practical reviewer/site checks, such as "
        "whether the equipment needs rebalance/retest, commissioning sheet "
        "updates, or supervisor confirmation.\n"
        "- **Documents to cross-check** — concrete document classes/tags to "
        "manually check for consistency.\n"
        "Rules: compare left-to-right; never invent equipment tags, airflow "
        "figures, or document numbers; use TBD where a value is unclear. If "
        "text_diff_status is 'skipped' or 'failed', say so and lean on the "
        "metadata changes."
    ),
    AiWorkflowTask.TAG_RECONCILIATION_EXPLAINER: (
        "Explain the tag-reconciliation suggestions to a reviewer. Use:\n"
        "- **Likely causes** — patterns in the mismatches (e.g. zero-pad, "
        "case difference, missing source).\n"
        "- **Approval cautions** — suggestions that look risky and why.\n"
        "- **Reviewer QA notes** — 2-4 bullets ready to paste into a QA log "
        "before approving."
    ),
    AiWorkflowTask.RFI_DRAFT: (
        "Draft ONE RFI ready for a human to refine and save. Use exactly:\n"
        "- **Title** — a single concise line, ≤ 80 characters.\n"
        "- **Query** — 2-4 sentences stating what is unclear and what "
        "answer is required.\n"
        "- **References** — bullet the related drawing id and/or "
        "equipment_tag *only* if supplied in context; otherwise omit.\n"
        "- **Answer required by** — write 'TBD' for the reviewer to set.\n"
        "Do not invent RFI numbers; the form will assign one."
    ),
    AiWorkflowTask.DEFECT_RESOLUTION_DRAFT: (
        "Draft notes the user can paste into the defect close form. Use:\n"
        "- **Resolution notes** — 1-3 sentences describing the corrective "
        "action.\n"
        "- **Verification check** — one line on how the fix should be "
        "confirmed (e.g. retest, photo, sign-off).\n"
        "- **Follow-up** — any associated RFI or further site action, or "
        "'None' if not needed."
    ),
    AiWorkflowTask.PROCUREMENT_MITIGATION: (
        "Draft a procurement/cashflow mitigation plan for the flagged "
        "negative windows. Do not add a Date heading unless a date field in "
        "the context is explicitly labelled as the report date; convert any "
        "item/event/window dates you cite to dd/mm/yyyy. Pick from these "
        "canonical levers and explain how "
        "each applies (or note 'Not applicable here.'):\n"
        "1. Negotiate a later deposit with the supplier.\n"
        "2. Bring forward the next progress claim.\n"
        "3. Increase the buffer_days on the affected items.\n"
        "Then close with **Recommended sequence** — the 1-3 actions to take "
        "first, in order. Keep wording suitable for a project manager."
    ),
    AiWorkflowTask.COMMISSIONING_MISSING_ITEMS_SUMMARY: (
        "Summarise the missing commissioning pack items as a chase note for "
        "a subcontractor or supplier. Use:\n"
        "- **Subject** — one short subject line.\n"
        "- **Body** — 3-5 bullets, each naming the missing item, who "
        "typically owns it, and the evidence needed (certificate, TAB "
        "report, etc.).\n"
        "- **Priority** — flag any items that block handover.\n"
        "Keep the tone professional and ready to send."
    ),
    AiWorkflowTask.AUDIT_TIMELINE_EXPLAINER: (
        "Explain the filtered audit timeline for a reviewer. Use:\n"
        "- **Sequence of key events** — chronological narrative of the "
        "most important rows (creates, approves, rollbacks, AI assists), "
        "with occurred_at converted to dd/mm/yyyy HH:MM.\n"
        "- **Rollback-sensitive actions** — call out any tag_approve, "
        "pack_generate, or rollback events worth re-checking. Only these "
        "three event types belong in this section; do not classify rfi_patch "
        "or defect_patch as rollback-sensitive. Do not include any other "
        "event type, including procurement_plan or equipment_import. If "
        "there are no `tag_approve`, `pack_generate`, or `rollback` rows in "
        "context, write '- None in this filtered timeline.' for this "
        "section.\n"
        "- **What to verify next** — 2-3 reviewer follow-ups.\n"
        "Your first non-blank line must start with "
        "'- **Sequence of key events**'. Do not add an overall title. Cite "
        "event types in backticks (e.g. `tag_approve`)."
    ),
    AiWorkflowTask.TASKS_FROM_CHANGE: (
        "You will receive a Compare result (metadata_changes, optional "
        "text_diff_preview) and project context. Propose a SHORT list of "
        "draft action items the user can review and save into the Action "
        "Register. Output STRICT JSON only — no Markdown, no commentary, "
        "no code fences. Schema:\n"
        "[\n"
        "  {\n"
        "    \"title\": str,        # imperative, <= 80 characters\n"
        "    \"description\": str,  # 1-3 sentences of what + why\n"
        "    \"trade\": str,        # one of: Mechanical, Electrical, "
        "Hydraulic, Fire, Controls/BMS, Commissioning, Procurement, Other\n"
        "    \"priority\": str,     # one of: Critical, High, Medium, Low\n"
        "    \"due_in_days\": int   # 1..180 or null if not time-bound\n"
        "  }, ...\n"
        "]\n"
        "Constraints:\n"
        "- 3 to 6 items maximum. Skip ones that are not implied by the "
        "supplied changes.\n"
        "- Never invent equipment tags, drawing IDs, supplier names, or "
        "dates. If a field has no support in context, leave the relevant "
        "detail out of the description rather than fabricating it.\n"
        "- Use the trade vocabulary above exactly; map ambiguous changes to "
        "'Other' rather than guessing.\n"
        "- Choose priority by likely site impact: Critical = blocks "
        "construction or safety; High = procurement / commissioning lead "
        "time risk; Medium = coordination / pricing impact; Low = "
        "administrative.\n"
        "- Reply with the JSON array only, starting with '[' on the first "
        "non-blank line. Do not wrap it in ```json fences."
    ),
    AiWorkflowTask.DOCUMENT_GAP_SCAN: (
        "Scan ONE registered document for gaps and risks that may need an "
        "RFI, action item, or reviewer follow-up. Output STRICT JSON only "
        "-- no Markdown, no commentary, no code fences. Schema:\n"
        "[\n"
        "  {\n"
        "    \"type\": str,        # exactly Gap or Risk; choose one\n"
        "    \"title\": str,       # concise, <= 100 characters\n"
        "    \"description\": str, # what is missing/unclear/risky\n"
        "    \"trade\": str,       # one of: Mechanical, Electrical, "
        "Hydraulic, Fire, Controls/BMS, Commissioning, Procurement, Other\n"
        "    \"priority\": str,    # one of: Critical, High, Medium, Low\n"
        "    \"evidence\": str,    # short quote/section cue from context, "
        "or TBD if text is unavailable\n"
        "    \"suggested_rfi_title\": str | null,\n"
        "    \"suggested_rfi_query\": str | null\n"
        "  }, ...\n"
        "]\n"
        "Constraints:\n"
        "- Return 0 to 8 rows maximum. Use [] if no supported gaps or risks "
        "are visible in the supplied document context.\n"
        "- The `type` value must be exactly `Gap` or exactly `Risk`. Do not "
        "write combined labels such as `Gap or Risk`.\n"
        "- Do not invent tags, drawing IDs, section numbers, dates, or "
        "contract values. Use TBD when the evidence is absent.\n"
        "- Choose Critical only when the context clearly says the issue "
        "blocks construction, safety, commissioning handover, or procurement "
        "lead time. Dimension/coordination gaps are usually High unless the "
        "blocking impact is explicit.\n"
        "- Reply with the JSON array only, starting with '[' on the first "
        "non-blank line."
    ),
    AiWorkflowTask.DOCUMENT_PRIORITY: (
        "Rank ONE registered document for review priority. Output STRICT "
        "JSON only -- no Markdown, no commentary, no code fences. Schema:\n"
        "{\n"
        "  \"priority\": str,           # one of: Critical, High, Medium, Low\n"
        "  \"reason\": str,             # 1-3 sentences\n"
        "  \"signals\": [str, ...],     # concrete context signals, max 6\n"
        "  \"recommended_action\": str  # what the reviewer should do next\n"
        "}\n"
        "Priority guide: Critical = likely blocks construction/safety/"
        "handover; High = commercial, procurement, or commissioning lead "
        "time risk; Medium = coordination review needed; Low = admin or "
        "record-only. Do not invent unsupported facts. If document text is "
        "unavailable, rank from metadata only and say so in reason. Reply "
        "with the JSON object only, starting with '{' on the first "
        "non-blank line."
    ),
    AiWorkflowTask.HVAC_SCOPE_EXTRACT: (
        "Extract HVAC/mechanical scope from ONE registered document for "
        "review. Output STRICT JSON only -- no Markdown, no commentary, no "
        "code fences. Schema:\n"
        "{\n"
        "  \"scope_items\": [\n"
        "    {\n"
        "      \"item\": str,\n"
        "      \"trade\": str,      # one of: Mechanical, Electrical, "
        "Hydraulic, Fire, Controls/BMS, Commissioning, Procurement, Other\n"
        "      \"equipment_tags\": [str, ...],\n"
        "      \"drawing_refs\": [str, ...],\n"
        "      \"evidence\": str\n"
        "    }\n"
        "  ],\n"
        "  \"exclusions\": [str, ...],\n"
        "  \"assumptions\": [str, ...],\n"
        "  \"clarifications_needed\": [str, ...]\n"
        "}\n"
        "Constraints: cap scope_items at 10 and all other lists at 8; use "
        "empty lists when not visible. Never invent equipment tags or "
        "drawing refs. If Context JSON includes `document_refs`, treat it as "
        "the visible drawing-reference list extracted from the document and "
        "copy those refs exactly into relevant `drawing_refs` arrays; if the "
        "refs are listed generally for the document, include the complete "
        "list on each scope item that lacks a more specific reference. "
        "`evidence` must be a short phrase or sentence from the supplied "
        "context, not a generic label such as 'Scope notes'. Reply with the "
        "JSON object only, starting with '{' on the first non-blank line."
    ),
    AiWorkflowTask.SCHEDULE_IMPACT_PREDICTOR: (
        "Classify the likely schedule/programme impact of a document change "
        "or extracted revision summary. Output STRICT JSON only -- no "
        "Markdown, no commentary, no code fences. Schema:\n"
        "{\n"
        "  \"impact\": str,              # one of: Low, Medium, High, "
        "Requires Review\n"
        "  \"reason\": str,              # 1-3 sentences grounded in context\n"
        "  \"drivers\": [str, ...],      # concrete causes, max 6\n"
        "  \"affected_trades\": [str, ...], # trade vocabulary only\n"
        "  \"programme_risks\": [str, ...], # max 6\n"
        "  \"recommended_actions\": [str, ...] # max 6\n"
        "}\n"
        "Impact guide: High = likely procurement, commissioning, site "
        "sequence, safety, or long-lead effect; Medium = coordination, "
        "pricing, or re-check required; Low = administrative or record-only; "
        "Requires Review = context is too thin or conflicting to classify. "
        "Use only supplied compare/document context. Do not invent dates, "
        "durations, programme float, or equipment tags. Reply with the JSON "
        "object only, starting with '{' on the first non-blank line."
    ),
    AiWorkflowTask.TENDER_QUOTE_COMPLIANCE: (
        "Compare expected HVAC/mechanical scope against a supplier/subcontractor "
        "quote. This is a draft tender review, not a legal or engineering "
        "compliance certification. Output STRICT JSON only -- no Markdown, "
        "no commentary, no code fences. Schema:\n"
        "{\n"
        "  \"overall_risk\": str,     # one of: Low, Medium, High, "
        "Requires Review\n"
        "  \"summary\": str,\n"
        "  \"included_items\": [\n"
        "    {\"item\": str, \"evidence\": str, \"confidence\": str}\n"
        "  ],\n"
        "  \"excluded_items\": [\n"
        "    {\"item\": str, \"evidence\": str, \"confidence\": str}\n"
        "  ],\n"
        "  \"gaps\": [\n"
        "    {\n"
        "      \"item\": str,\n"
        "      \"expected\": str,\n"
        "      \"quote_position\": str,\n"
        "      \"priority\": str,\n"
        "      \"clarification_question\": str\n"
        "    }\n"
        "  ],\n"
        "  \"clarification_questions\": [str, ...]\n"
        "}\n"
        "Constraints: cap each list at 10 rows. Confidence must be one of "
        "High, Medium, Low. Gap priority must be one of Critical, High, "
        "Medium, Low. If quote text does not mention an expected item, mark "
        "it as a gap rather than assuming inclusion. Never invent supplier "
        "names, quote numbers, prices, dates, or exclusions. Reply with the "
        "JSON object only, starting with '{' on the first non-blank line."
    ),
    AiWorkflowTask.EQUIPMENT_SCHEDULE_NORMALISATION: (
        "Suggest how to normalise a supplier equipment schedule into the "
        "DocSync Equipment Schedule fields. Output STRICT JSON only -- no "
        "Markdown, no commentary, no code fences. Schema:\n"
        "{\n"
        "  \"column_mappings\": [\n"
        "    {\n"
        "      \"supplier_column\": str,\n"
        "      \"suggested_field\": str,\n"
        "      \"confidence\": str,\n"
        "      \"reason\": str\n"
        "    }\n"
        "  ],\n"
        "  \"equipment_matches\": [\n"
        "    {\n"
        "      \"supplier_tag\": str,\n"
        "      \"internal_tag\": str | null,\n"
        "      \"confidence\": str,\n"
        "      \"reason\": str\n"
        "    }\n"
        "  ],\n"
        "  \"unmatched_supplier_rows\": [str, ...],\n"
        "  \"normalisation_notes\": [str, ...]\n"
        "}\n"
        "Allowed suggested_field values: tag, equipment_type, manufacturer, "
        "model, serial_no, location, duty_description, capacity_kw, "
        "refrigerant_type, refrigerant_charge_kg, ignore. Confidence must be "
        "High, Medium, or Low. Do not invent internal tags; if no strong "
        "match exists, set internal_tag to null and explain why. The output "
        "is advisory only; the user manually edits/imports rows afterwards. "
        "Reply with the JSON object only, starting with '{' on the first "
        "non-blank line."
    ),
    AiWorkflowTask.SCOPE_CHECKLIST_EXTRACT: (
        "Analyse the supplied scope of works document for an HVAC or mechanical "
        "services project and produce a structured allowance checklist. Each "
        "checklist item should represent something a tenderer must price and "
        "allow for. Output STRICT JSON only -- no Markdown, no commentary, no "
        "code fences. Schema:\n"
        "{\n"
        "  \"checklist\": [\n"
        "    {\n"
        "      \"item\": str,\n"
        "      \"category\": str,\n"
        "      \"priority\": str,\n"
        "      \"notes\": str\n"
        "    }\n"
        "  ],\n"
        "  \"summary\": str\n"
        "}\n"
        "Category must be one of: Supply & Install, Commissioning, BMS/Controls, "
        "Hydraulic, Electrical, Fire, Documentation, Compliance, Other. "
        "Priority must be one of: Critical, High, Medium, Low. "
        "Cap the checklist at 25 items. Do not invent items not evidenced in "
        "the document text. Reply with the JSON object only, starting with '{' "
        "on the first non-blank line."
    ),
    AiWorkflowTask.SUPPLIER_QUOTE_COMPARISON: (
        "Compare multiple supplier or subcontractor quotes for HVAC/mechanical "
        "work. For each supplier analyse their allowances, exclusions, price "
        "signals, and risks. Then recommend the best overall value based on "
        "completeness of scope coverage, stated exclusions, and any price "
        "signals. Output STRICT JSON only -- no Markdown, no commentary, no "
        "code fences. Schema:\n"
        "{\n"
        "  \"recommendation\": str,\n"
        "  \"recommendation_reason\": str,\n"
        "  \"suppliers\": [\n"
        "    {\n"
        "      \"label\": str,\n"
        "      \"trade\": str,\n"
        "      \"overall_score\": str,\n"
        "      \"allowances\": [str],\n"
        "      \"exclusions\": [str],\n"
        "      \"price_signal\": str,\n"
        "      \"risks\": [str],\n"
        "      \"notes\": str\n"
        "    }\n"
        "  ],\n"
        "  \"comparison_notes\": [str]\n"
        "}\n"
        "overall_score must be one of: Strong, Acceptable, Weak, Incomplete. "
        "price_signal must be one of: Competitive, Mid-range, High, Unknown. "
        "Cap allowances, exclusions, risks per supplier at 8 items each. "
        "Cap comparison_notes at 5 items. Do not invent supplier names, quote "
        "numbers, or prices beyond what is stated. If only one supplier is "
        "provided, still score it and note what is missing. "
        "Reply with the JSON object only, starting with '{' on the first "
        "non-blank line."
    ),
    AiWorkflowTask.TIMELINE_RISK_ANALYSIS: (
        "You are an experienced Australian HVAC construction project scheduler. "
        "Analyse the project timeline tasks supplied in context and identify "
        "schedule risks, sequencing issues, bottlenecks, delivery gaps, and "
        "critical-path concerns. Output STRICT JSON only -- no Markdown, no "
        "prose, no code fences. Schema:\n"
        "{\n"
        "  \"overall_health\": str,\n"
        "  \"summary\": str,\n"
        "  \"risks\": [\n"
        "    {\n"
        "      \"title\": str,\n"
        "      \"task_titles\": [str],\n"
        "      \"severity\": str,\n"
        "      \"risk_type\": str,\n"
        "      \"detail\": str,\n"
        "      \"recommendation\": str\n"
        "    }\n"
        "  ],\n"
        "  \"positive_observations\": [str],\n"
        "  \"next_7_days_focus\": [str]\n"
        "}\n"
        "overall_health must be one of: On Track, At Risk, Critical. "
        "severity must be one of: Critical, High, Medium, Low. "
        "risk_type must be one of: Bottleneck, Sequencing, Duration, Delivery, Resource, Access. "
        "Cap risks at 10, positive_observations at 5, next_7_days_focus at 5. "
        "Convert dates to dd/mm/yyyy. Do not invent tasks, dates, or names not "
        "in the context. Reply with the JSON object only, starting with '{'."
    ),
    AiWorkflowTask.TIMELINE_SMART_CHECKLIST: (
        "You are an experienced Australian HVAC installation foreman. "
        "Generate a detailed, practical installation checklist for the task "
        "described in the context. Each item should be a specific, actionable "
        "step that a site installer can tick off. Output STRICT JSON only -- no "
        "Markdown, no prose, no code fences. Schema:\n"
        "{\n"
        "  \"checklist_items\": [\n"
        "    {\n"
        "      \"label\": str,\n"
        "      \"category\": str\n"
        "    }\n"
        "  ]\n"
        "}\n"
        "category must be one of: Preparation, Safety, Installation, Testing, "
        "Commissioning, Documentation, Inspection, Handover. "
        "Cap checklist_items at 20. Include safety checks, tool/material "
        "staging, quality inspection steps, and sign-off steps. Be specific "
        "to the trade if stated. Do not invent equipment tags or specifications "
        "not in the context. Reply with the JSON object only, starting with '{'."
    ),
    AiWorkflowTask.TIMELINE_IMPORT: (
        "You are an experienced Australian HVAC construction scheduler. "
        "Read the supplied document text and extract a complete project "
        "schedule. Group tasks by team/discipline into separate timelines. "
        "Output STRICT JSON only -- no Markdown, no commentary, no code "
        "fences. Schema:\n"
        "{\n"
        "  \"timelines\": [\n"
        "    {\n"
        "      \"name\": str,\n"
        "      \"description\": str | null,\n"
        "      \"tasks\": [\n"
        "        {\n"
        "          \"title\": str,\n"
        "          \"trade\": str | null,\n"
        "          \"task_type\": str,\n"
        "          \"start_date\": str,\n"
        "          \"end_date\": str,\n"
        "          \"status\": str,\n"
        "          \"priority\": str,\n"
        "          \"location\": str | null,\n"
        "          \"description\": str | null,\n"
        "          \"blocking_note\": str | null,\n"
        "          \"expected_unblock_date\": str | null,\n"
        "          \"checklist\": [str]\n"
        "        }\n"
        "      ]\n"
        "    }\n"
        "  ],\n"
        "  \"import_notes\": str\n"
        "}\n"
        "Constraints:\n"
        "- task_type must be one of: task, milestone, delivery, bottleneck. "
        "Use 'delivery' for equipment/material deliveries, 'milestone' for "
        "key dates, 'bottleneck' for tasks blocked by other trades.\n"
        "- status must be one of: Not Started, In Progress, Done, Blocked.\n"
        "- priority must be one of: Critical, High, Medium, Low. Infer from "
        "urgency language in the document.\n"
        "- trade must be one of: Mechanical, Electrical, Hydraulic, Fire, "
        "Controls/BMS, Commissioning, Procurement, Other — or null.\n"
        "- All dates as ISO YYYY-MM-DD. Infer from document context. If no "
        "specific date is mentioned, estimate relative to today's date "
        "supplied in context using reasonable HVAC project durations.\n"
        "- checklist: 3-8 practical installation sub-steps for task types; "
        "empty list for milestones/deliveries.\n"
        "- Cap tasks per timeline at 20. Cap timelines at 6.\n"
        "- If the document mentions a specific team, crew, or discipline, "
        "make that the timeline name.\n"
        "- Do not invent tasks not evidenced in the document. If the document "
        "is too vague, put everything in one timeline named 'General'.\n"
        "- import_notes: 1-2 sentences summarising what was found and any "
        "gaps or assumptions made.\n"
        "Reply with the JSON object only, starting with '{'."
    ),
    AiWorkflowTask.WEEKLY_CHECKIN_DRAFT: (
        "Act as the weekly project check-in assistant for an Australian HVAC "
        "construction team. Use the current check-in update, prior weekly "
        "notes, and project evidence summary to draft structured meeting "
        "memory. Output STRICT JSON only -- no Markdown, no commentary, no "
        "code fences. Schema:\n"
        "{\n"
        "  \"follow_up_questions\": [str, ...],\n"
        "  \"weekly_summary\": str,\n"
        "  \"decisions\": [str, ...],\n"
        "  \"risks\": [str, ...],\n"
        "  \"carry_over_items\": [str, ...],\n"
        "  \"recommended_actions\": [\n"
        "    {\n"
        "      \"title\": str,\n"
        "      \"description\": str,\n"
        "      \"trade\": str,\n"
        "      \"priority\": str,\n"
        "      \"due_in_days\": int | null,\n"
        "      \"notes\": str | null\n"
        "    }\n"
        "  ]\n"
        "}\n"
        "Ask 2-5 useful follow-up questions. trade must be one of: "
        "Mechanical, Electrical, Hydraulic, Fire, Controls/BMS, "
        "Commissioning, Procurement, Other. priority must be one of: "
        "Critical, High, Medium, Low. Cap recommended_actions at 8. "
        "Recommend only actions grounded in the supplied check-in or prior "
        "notes. Do not claim anything has been saved or assigned. Reply with "
        "the JSON object only, starting with '{'."
    ),
    AiWorkflowTask.WEEKLY_TIMELINE_SYNC: (
        "Act as a project schedule analyst for an Australian HVAC construction team. "
        "You are given:\n"
        "  (A) The team's weekly check-in update — status, upcoming work, risks.\n"
        "  (B) A list of current open timeline tasks with their IDs, titles, "
        "timelines, trade, status, and due dates.\n"
        "  (C) Open Action Register items — tasks that have been logged but may not "
        "yet have a corresponding timeline entry.\n\n"
        "Your job is to produce TWO outputs:\n"
        "1. mark_done — task_ids from list B whose work is clearly described as "
        "COMPLETED in the status_update field of the check-in. "
        "Only include tasks where there is explicit evidence of completion. "
        "Do not mark tasks done based on vague progress statements.\n"
        "2. new_tasks — tasks that should be CREATED from TWO sources:\n"
        "   (i)  Upcoming work, carry_over_items, decisions, and risks from the "
        "check-in that are NOT already covered by an existing task in list B.\n"
        "   (ii) Open Action Register items from list C that do NOT already have a "
        "matching timeline task in list B. For each such action, create a timeline "
        "task that mirrors its title, priority, due_date, and trade. "
        "Set '_source' to 'action_register' for these tasks; set '_source' to "
        "'checkin' for tasks derived from the check-in text.\n\n"
        "Output STRICT JSON only -- no Markdown, no commentary, no code fences. "
        "Schema:\n"
        "{\n"
        "  \"mark_done\": [\"task_id_str\", ...],\n"
        "  \"new_tasks\": [\n"
        "    {\n"
        "      \"timeline_name\": str,\n"
        "      \"title\": str,\n"
        "      \"description\": str | null,\n"
        "      \"trade\": str,\n"
        "      \"task_type\": str,\n"
        "      \"start_date\": \"YYYY-MM-DD\",\n"
        "      \"end_date\": \"YYYY-MM-DD\",\n"
        "      \"priority\": str,\n"
        "      \"status\": \"Not Started\",\n"
        "      \"checklist\": [str, ...],\n"
        "      \"_source\": \"checkin\" | \"action_register\"\n"
        "    }\n"
        "  ],\n"
        "  \"sync_notes\": str\n"
        "}\n"
        "trade must be one of: Mechanical, Electrical, Hydraulic, Fire, "
        "Controls/BMS, Commissioning, Procurement, Other. "
        "task_type must be one of: task, milestone, delivery, bottleneck. "
        "priority must be one of: Low, Medium, High, Critical. "
        "status must always be 'Not Started' for new tasks. "
        "Dates must be ISO YYYY-MM-DD. Use the check-in date as today's date "
        "when estimating durations. If an action_register item has a due_date, "
        "use it as the end_date. Cap new_tasks at 20. "
        "Cap mark_done to task_ids that actually appear in the provided list. "
        "Do not invent task_ids. Reply with the JSON object only, starting with '{'."
    ),
    AiWorkflowTask.CITC_GAP_FILL: (
        "Act as a commissioning QA assistant filling missing Certificate of "
        "Installation and Test Completion (CITC) equipment attributes. You are "
        "given one equipment tag, the missing attribute names, canonical values "
        "already approved for the project, document facts extracted from uploaded "
        "drawings/schedules/schematics, and a short project evidence excerpt.\n\n"
        "Return STRICT JSON only -- no Markdown, no commentary, no code fences. "
        "Schema:\n"
        "{\n"
        "  \"suggestions\": [\n"
        "    {\n"
        "      \"attribute\": str,\n"
        "      \"suggested_value\": str,\n"
        "      \"unit\": str | null,\n"
        "      \"confidence\": \"high\" | \"medium\" | \"low\",\n"
        "      \"source\": str,\n"
        "      \"flag\": str | null\n"
        "    }\n"
        "  ],\n"
        "  \"unresolvable\": [str, ...],\n"
        "  \"notes\": str\n"
        "}\n"
        "Rules: suggest values only for attributes listed in "
        "missing_attributes. Prefer canonical_values, then document_facts, then "
        "project evidence. Do not infer values from generic HVAC knowledge. If "
        "the evidence does not clearly support an attribute, put it in "
        "unresolvable instead of guessing. Use the source field to name the "
        "document/evidence used. Use flag for reviewer cautions such as "
        "conflicting evidence or low confidence. Reply with the JSON object only, "
        "starting with '{'."
    ),
    AiWorkflowTask.ITP_DRAFT: (
        "Act as a commissioning method-statement reviewer drafting Inspection "
        "and Test Plan (ITP) adjustments for HVAC equipment. You are given "
        "equipment tags, matched CITC template summaries, recent revision "
        "compare context, open defects, and project evidence.\n\n"
        "Return STRICT JSON only -- no Markdown, no commentary, no code fences. "
        "Schema:\n"
        "{\n"
        "  \"hold_point_overrides\": [\n"
        "    {\n"
        "      \"equipment_tag\": str,\n"
        "      \"checkpoint_label\": str,\n"
        "      \"current\": \"C\" | \"R\" | \"W\" | \"H\",\n"
        "      \"recommended\": \"C\" | \"R\" | \"W\" | \"H\",\n"
        "      \"reason\": str\n"
        "    }\n"
        "  ],\n"
        "  \"custom_items\": [\n"
        "    {\n"
        "      \"equipment_tag\": str,\n"
        "      \"label\": str,\n"
        "      \"category\": \"pre_commissioning\" | \"mechanical\" | "
        "\"electrical\" | \"controls\" | \"performance\" | \"safety\" | "
        "\"certificates\",\n"
        "      \"checkpoint_type\": str,\n"
        "      \"recommended_hold_point\": \"C\" | \"R\" | \"W\" | \"H\",\n"
        "      \"source\": str,\n"
        "      \"notes\": str\n"
        "    }\n"
        "  ],\n"
        "  \"notes\": str\n"
        "}\n"
        "Rules: hold_point_overrides must be upgrades only using H > W > R > C; "
        "never downgrade an existing hold point. Recommend custom items only "
        "when grounded in supplied compare, defect, template, or project "
        "evidence. Do not invent equipment tags. Keep the draft advisory; the "
        "human reviewer decides what is saved. Reply with the JSON object only, "
        "starting with '{'."
    ),
    AiWorkflowTask.EQUIPMENT_FACT_EXTRACT: (
        "You are an HVAC documentation analyst extracting equipment specifications "
        "from raw document text. The context contains 'document_text' (raw extracted "
        "text) and 'known_tags' (list of equipment tags present in this project).\n\n"
        "Rules:\n"
        "- Only extract facts for tags that appear in known_tags. Never invent tags.\n"
        "- Only extract values that are explicitly stated in the text. Never guess.\n"
        "- confidence must be exactly 'high', 'medium', or 'low'.\n"
        "  high = value clearly paired with tag on same line.\n"
        "  medium = value is near the tag but requires inference.\n"
        "  low = association is ambiguous.\n"
        "- Common attributes: supply_airflow, return_airflow, cooling_capacity_kw, "
        "heating_capacity_kw, motor_kw, refrigerant_type.\n"
        "- unit must be the raw unit string from the text (e.g. 'L/S', 'kW') or "
        "omit the field if no unit appears.\n\n"
        "Return STRICT JSON only -- no Markdown, no commentary, no code fences.\n"
        "Schema: [{\"tag\": str, \"attribute\": str, \"value\": str, \"unit\": str|null, "
        "\"confidence\": \"high\"|\"medium\"|\"low\"}]\n"
        "Return [] if nothing can be extracted with confidence."
    ),
    AiWorkflowTask.EQUIPMENT_LIFECYCLE_SUMMARY: (
        "You are an HVAC commissioning engineer writing a sign-off narrative for "
        "one piece of equipment. You are given its canonical values, conflicts, "
        "document facts, open RFIs, defects, actions, compare-run mentions, and "
        "lifecycle notes.\n\n"
        "Write approximately 150 words covering:\n"
        "1. Confirmed specifications (from canonical values and facts).\n"
        "2. Outstanding issues (open RFIs, defects, actions).\n"
        "3. Warranty and defect considerations if any defects are present.\n"
        "4. Current state and readiness for commissioning sign-off.\n\n"
        "Rules:\n"
        "- Write in plain English paragraphs, not bullet points.\n"
        "- Use dd/mm/yyyy for any dates. Use $ AUD for costs.\n"
        "- Do not fabricate values not present in the context.\n"
        "- Label the output 'DRAFT — review before using'.\n"
        "- Do not claim to have saved, recorded, or approved anything."
    ),
}

_RESPONSE_CONTRACT = (
    "Response contract:\n"
    "- Reply in English only.\n"
    "- Start with the first requested task section; no greeting, preamble, "
    "report title, report code, placeholder ID, date heading, or standalone "
    "label before it.\n"
    "- Use only values supplied in Context JSON or Human instruction.\n"
    "- Keep dates in dd/mm/yyyy, or dd/mm/yyyy HH:MM when the task asks for "
    "a timestamp.\n"
    "- Keep the draft advisory. Do not write that anything has been saved, "
    "created, approved, exported, or updated by AI."
)

_STRICT_JSON_TASKS = {
    AiWorkflowTask.TASKS_FROM_CHANGE,
    AiWorkflowTask.DOCUMENT_GAP_SCAN,
    AiWorkflowTask.DOCUMENT_PRIORITY,
    AiWorkflowTask.HVAC_SCOPE_EXTRACT,
    AiWorkflowTask.SCHEDULE_IMPACT_PREDICTOR,
    AiWorkflowTask.TENDER_QUOTE_COMPLIANCE,
    AiWorkflowTask.EQUIPMENT_SCHEDULE_NORMALISATION,
    AiWorkflowTask.TIMELINE_IMPORT,
    AiWorkflowTask.WEEKLY_CHECKIN_DRAFT,
    AiWorkflowTask.WEEKLY_TIMELINE_SYNC,
    AiWorkflowTask.CITC_GAP_FILL,
    AiWorkflowTask.ITP_DRAFT,
}


def build_project_snapshot(project_id: str) -> dict[str, Any]:
    """Build a compact, text-first project context for AI drafting."""
    project = project_service.get_project(project_id)
    docs = register_service.list_documents(project_id, DocumentFilters(limit=200))
    equipment = equipment_service.list_equipment(project_id)
    rfis = rfi_service.list(project_id)
    defects = defect_service.list(project_id)
    events = audit_service.list_events(project_id=project_id, limit=50)

    open_rfis = [r for r in rfis if r.get("status") not in {"Answered", "Closed"}]
    overdue_rfis = [r for r in rfis if r.get("is_overdue")]
    open_defects = [d for d in defects if d.get("status") != "Closed"]
    critical_defects = [
        d for d in open_defects if d.get("severity") in {"High", "Critical"}
    ]
    pack_events = [e for e in events if e.event_type == EventType.PACK_GENERATE.value]
    plan_events = [
        e for e in events if e.event_type == EventType.PROCUREMENT_PLAN.value
    ]
    tag_events = [
        e
        for e in events
        if e.event_type
        in {EventType.TAG_RECONCILE.value, EventType.TAG_APPROVE.value}
    ]

    return {
        "project": {
            "project_id": project.project_id,
            "name": project.name,
            "client": project.client,
            "head_contractor": project.head_contractor,
            "package_code": project.package_code,
        },
        "register": {
            "count": len(docs),
            "superseded_count": sum(
                1 for d in docs if d.status == DocStatus.SUPERSEDED
            ),
            "documents": [
                {
                    "filename": d.filename,
                    "revision": d.current_rev,
                    "status": d.status.value,
                    "discipline": d.discipline,
                    "family_id": d.family_id,
                }
                for d in docs[:20]
            ],
        },
        "equipment": {
            "count": len(equipment),
            "items": [
                {
                    "tag": e.tag,
                    "equipment_type": e.equipment_type,
                    "location": e.location,
                    "manufacturer": e.manufacturer,
                    "model": e.model,
                    "capacity_kw": e.capacity_kw,
                    "refrigerant_type": e.refrigerant_type,
                }
                for e in equipment[:20]
            ],
        },
        "tags": {
            "recent_event_count": len(tag_events),
            "recent_events": [_event_brief(e) for e in tag_events[:8]],
        },
        "procurement": {
            "recent_plan_count": len(plan_events),
            "recent_plans": [_event_brief(e) for e in plan_events[:5]],
        },
        "rfis": {
            "count": len(rfis),
            "open_count": len(open_rfis),
            "overdue_count": len(overdue_rfis),
            "items": [_rfi_brief(r) for r in rfis[:20]],
        },
        "defects": {
            "count": len(defects),
            "open_count": len(open_defects),
            "high_or_critical_open_count": len(critical_defects),
            "items": [_defect_brief(d) for d in defects[:20]],
        },
        "commissioning": {
            "recent_pack_count": len(pack_events),
            "recent_packs": [_event_brief(e) for e in pack_events[:5]],
        },
        "audit": {
            "recent_event_count": len(events),
            "recent_events": [_event_brief(e) for e in events[:20]],
        },
    }


def project_health_summary(
    project_id: str,
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.PROJECT_HEALTH_SUMMARY,
        build_project_snapshot(project_id),
        actor=actor,
    )


def compare_change_summary(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.COMPARE_CHANGE_SUMMARY,
        context,
        actor=actor,
    )


def tag_reconciliation_explainer(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.TAG_RECONCILIATION_EXPLAINER,
        context,
        actor=actor,
    )


def rfi_draft(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(project_id, AiWorkflowTask.RFI_DRAFT, context, actor=actor)


def defect_resolution_draft(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.DEFECT_RESOLUTION_DRAFT,
        context,
        actor=actor,
    )


def procurement_mitigation(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.PROCUREMENT_MITIGATION,
        context,
        actor=actor,
    )


def commissioning_missing_items_summary(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.COMMISSIONING_MISSING_ITEMS_SUMMARY,
        context,
        actor=actor,
    )


def audit_timeline_explainer(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.AUDIT_TIMELINE_EXPLAINER,
        context,
        actor=actor,
    )


def tasks_from_change(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    """Draft a list of action items from a Compare result (Stage 1).

    Output is strict JSON; the consumer should call
    :func:`parse_tasks_from_change` to turn it into a list of
    :class:`~src.domain.models.ActionCreate`-shaped dicts. The user
    reviews the table and saves the approved subset via
    ``action_service.create_many`` — AI never writes Action Register
    rows itself.
    """
    return run_task(
        project_id,
        AiWorkflowTask.TASKS_FROM_CHANGE,
        context,
        actor=actor,
    )


def document_gap_scan(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.DOCUMENT_GAP_SCAN,
        context,
        actor=actor,
    )


def document_priority(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.DOCUMENT_PRIORITY,
        context,
        actor=actor,
    )


def hvac_scope_extract(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.HVAC_SCOPE_EXTRACT,
        context,
        actor=actor,
    )


def schedule_impact_predictor(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.SCHEDULE_IMPACT_PREDICTOR,
        context,
        actor=actor,
    )


def tender_quote_compliance(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.TENDER_QUOTE_COMPLIANCE,
        context,
        actor=actor,
    )


def equipment_schedule_normalisation(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.EQUIPMENT_SCHEDULE_NORMALISATION,
        context,
        actor=actor,
    )


def scope_checklist_extract(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.SCOPE_CHECKLIST_EXTRACT,
        context,
        actor=actor,
    )


def supplier_quote_comparison(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    return run_task(
        project_id,
        AiWorkflowTask.SUPPLIER_QUOTE_COMPARISON,
        context,
        actor=actor,
    )


def timeline_risk_analysis(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    """Analyse all timeline tasks for schedule risks (advisory draft only)."""
    return run_task(
        project_id,
        AiWorkflowTask.TIMELINE_RISK_ANALYSIS,
        context,
        actor=actor,
    )


def timeline_smart_checklist(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    """Generate a smart installation checklist for a task (advisory draft only)."""
    return run_task(
        project_id,
        AiWorkflowTask.TIMELINE_SMART_CHECKLIST,
        context,
        actor=actor,
    )


def timeline_import(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    """Extract timelines and tasks from uploaded document text (advisory draft only).

    Caller should pass ``context["document_text"]`` (capped extracted text)
    and ``context["today"]`` (ISO date string). The response is strict JSON;
    call :func:`parse_timeline_import` to get a normalised import payload.
    The user reviews the preview and presses Import — AI never writes
    timeline rows directly.
    """
    return run_task(
        project_id,
        AiWorkflowTask.TIMELINE_IMPORT,
        context,
        actor=actor,
    )


def weekly_checkin_draft(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    """Draft weekly check-in memory and action proposals; no writes."""
    return run_task(
        project_id,
        AiWorkflowTask.WEEKLY_CHECKIN_DRAFT,
        context,
        actor=actor,
    )


def weekly_timeline_sync(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    """Analyse check-in inputs against current timeline tasks.

    Returns strict JSON identifying which tasks are now Done and which new
    tasks should be created. Caller passes the result to
    :func:`parse_timeline_sync` and must get user approval before calling
    ``timeline_service.apply_checkin_sync``.
    """
    return run_task(
        project_id,
        AiWorkflowTask.WEEKLY_TIMELINE_SYNC,
        context,
        actor=actor,
    )


def citc_gap_fill(
    project_id: str,
    equipment_tag: str,
    missing_attributes: Sequence[str],
    actor: str = "local_user",
) -> dict[str, Any]:
    """Draft missing CITC attribute suggestions from local project evidence.

    The AI response is parsed into review rows only. If the local model is not
    available, callers receive the empty review shape instead of a hard crash.
    """
    context = _build_citc_gap_fill_context(
        project_id,
        equipment_tag,
        missing_attributes,
    )
    try:
        result = run_task(
            project_id,
            AiWorkflowTask.CITC_GAP_FILL,
            context,
            actor=actor,
        )
    except Exception as exc:  # noqa: BLE001 - AI sidecar failures should not block UI
        log.warning(
            "citc_gap_fill_ai_unavailable",
            extra={"project_id": project_id, "error": str(exc)},
        )
        return _empty_citc_gap_fill("Local AI unavailable")
    return parse_citc_gap_fill(result.content)


def itp_draft(
    project_id: str,
    equipment_tags: Sequence[str],
    actor: str = "local_user",
) -> dict[str, Any]:
    """Draft ITP hold-point upgrades and custom items for human review."""
    context = _build_itp_draft_context(project_id, equipment_tags)
    try:
        result = run_task(
            project_id,
            AiWorkflowTask.ITP_DRAFT,
            context,
            actor=actor,
        )
    except Exception as exc:  # noqa: BLE001 - AI sidecar failures should not block UI
        log.warning(
            "itp_draft_ai_unavailable",
            extra={"project_id": project_id, "error": str(exc)},
        )
        return _empty_itp_draft("Local AI unavailable")
    return parse_itp_draft(result.content)


def equipment_fact_extract(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    """Extract equipment facts from document text.

    context must include 'document_text' (str) and 'known_tags' (list[str]).
    Call parse_equipment_facts_extract() on result.content.
    Draft-only: AI never writes facts without user approval.
    """
    return run_task(
        project_id,
        AiWorkflowTask.EQUIPMENT_FACT_EXTRACT,
        context,
        actor=actor,
    )


def equipment_lifecycle_summary(
    project_id: str,
    context: Mapping[str, Any],
    actor: str = "local_user",
) -> AiWorkflowResult:
    """Generate a commissioning sign-off narrative for one equipment tag.

    context = {canonical, conflicts, document_facts, rfis, defects,
               actions, compare_runs, notes}
    Call parse_lifecycle_summary() on result.content.
    Draft-only: output is never auto-saved.
    """
    return run_task(
        project_id,
        AiWorkflowTask.EQUIPMENT_LIFECYCLE_SUMMARY,
        context,
        actor=actor,
    )


_ALLOWED_TASK_TRADES = {
    "Mechanical",
    "Electrical",
    "Hydraulic",
    "Fire",
    "Controls/BMS",
    "Commissioning",
    "Procurement",
    "Other",
}
_ALLOWED_TASK_PRIORITIES = ("Critical", "High", "Medium", "Low")
_ALLOWED_IMPACT_LEVELS = ("Low", "Medium", "High", "Requires Review")
_ALLOWED_CONFIDENCE = ("High", "Medium", "Low")
_EQUIPMENT_FIELDS = (
    "tag",
    "equipment_type",
    "manufacturer",
    "model",
    "serial_no",
    "location",
    "duty_description",
    "capacity_kw",
    "refrigerant_type",
    "refrigerant_charge_kg",
    "ignore",
)
_ALLOWED_GAP_TYPES = ("Gap", "Risk")
_ALLOWED_ITP_CATEGORIES = {
    "pre_commissioning",
    "mechanical",
    "electrical",
    "controls",
    "performance",
    "safety",
    "certificates",
}
_HOLD_POINT_STRENGTH = {"C": 0, "R": 1, "W": 2, "H": 3}
_TRUNCATE_TITLE = 200
_TRUNCATE_DESCRIPTION = 800
_TRUNCATE_EVIDENCE = 500


def _build_citc_gap_fill_context(
    project_id: str,
    equipment_tag: str,
    missing_attributes: Sequence[str],
) -> dict[str, Any]:
    tag = _clean_text(equipment_tag, limit=120).upper()
    missing = [
        _clean_text(attr, limit=120)
        for attr in (missing_attributes if not isinstance(missing_attributes, str) else [])
    ]
    missing = [attr for attr in missing if attr]
    facts = _equipment_fact_briefs(project_id, equipment_tag=tag, limit=40)
    canonical = _canonical_value_briefs(project_id, equipment_tag=tag)
    equipment_type = _clean_text(
        next((fact.get("equipment_type") for fact in facts if fact.get("equipment_type")), ""),
        limit=80,
    ) or _infer_equipment_type(tag)
    return {
        "equipment_tag": tag,
        "equipment_type": equipment_type,
        "missing_attributes": missing,
        "canonical_values": canonical,
        "document_facts": facts,
        "project_evidence_excerpt": _project_knowledge_excerpt(
            project_id,
            char_limit=1500,
        ),
    }


def _build_itp_draft_context(
    project_id: str,
    equipment_tags: Sequence[str],
) -> dict[str, Any]:
    tags = []
    if not isinstance(equipment_tags, str):
        for raw in equipment_tags:
            tag = _clean_text(raw, limit=120).upper()
            if tag and tag not in tags:
                tags.append(tag)

    return {
        "equipment_tags": tags,
        "citc_templates": [_citc_template_brief(tag) for tag in tags],
        "recent_compare_excerpt": _project_knowledge_excerpt(
            project_id,
            char_limit=2000,
            source_types={"compare"},
        ),
        "open_defects": _defect_briefs(project_id, limit=20),
        "project_evidence_excerpt": _project_knowledge_excerpt(
            project_id,
            char_limit=2000,
        ),
    }


def _equipment_fact_briefs(
    project_id: str,
    *,
    equipment_tag: str,
    limit: int,
) -> list[dict[str, Any]]:
    try:
        facts = register_service.search_equipment_documents(
            project_id,
            equipment_tag=equipment_tag,
        )
    except Exception as exc:  # noqa: BLE001 - context gathering should degrade softly
        log.warning(
            "citc_equipment_fact_context_failed",
            extra={"project_id": project_id, "error": str(exc)},
        )
        return []
    out: list[dict[str, Any]] = []
    for fact in facts[:limit]:
        out.append(
            {
                "equipment_tag": getattr(fact, "equipment_tag", ""),
                "equipment_type": getattr(fact, "equipment_type", None),
                "attribute": getattr(fact, "attribute", ""),
                "value": getattr(fact, "value", ""),
                "unit": getattr(fact, "unit", None),
                "evidence": getattr(fact, "evidence", None),
                "confidence": getattr(fact, "confidence", None),
                "filename": getattr(fact, "filename", None),
                "revision": getattr(fact, "revision", None),
                "series": getattr(fact, "series_name", None),
            }
        )
    return out


def _canonical_value_briefs(
    project_id: str,
    *,
    equipment_tag: str,
) -> list[dict[str, Any]]:
    try:
        from src.services import canonical_equipment_service

        values = canonical_equipment_service.get_canonical_values(project_id)
    except Exception as exc:  # noqa: BLE001 - context gathering should degrade softly
        log.warning(
            "citc_canonical_context_failed",
            extra={"project_id": project_id, "error": str(exc)},
        )
        return []
    out: list[dict[str, Any]] = []
    for row in values:
        if getattr(row, "equipment_tag", "").upper() != equipment_tag:
            continue
        out.append(
            {
                "attribute": getattr(row, "attribute", ""),
                "value": getattr(row, "value", ""),
                "unit": getattr(row, "unit", None),
                "source_filename": getattr(row, "source_filename", None),
                "source_revision": getattr(row, "source_revision", None),
                "source_note": getattr(row, "source_note", None),
            }
        )
    return out


def _project_knowledge_excerpt(
    project_id: str,
    *,
    char_limit: int,
    source_types: set[str] | None = None,
) -> str:
    try:
        from src.services import project_knowledge_service

        sources = project_knowledge_service.collect_sources(
            project_id,
            include_project_files=False,
        )
    except Exception as exc:  # noqa: BLE001 - context gathering should degrade softly
        log.warning(
            "ai_project_knowledge_context_failed",
            extra={"project_id": project_id, "error": str(exc)},
        )
        return ""

    chunks: list[str] = []
    total = 0
    for idx, source in enumerate(sources, start=1):
        if source_types and source.source_type not in source_types:
            continue
        text = _clean_text(source.text, limit=600).replace("\n\n", "\n")
        if not text:
            continue
        chunk = f"[K{idx}] {source.citation}\n{text}"
        if total + len(chunk) > char_limit:
            remaining = max(char_limit - total, 0)
            if remaining <= 80:
                break
            chunk = chunk[:remaining]
        chunks.append(chunk)
        total += len(chunk)
        if total >= char_limit:
            break
    return "\n\n".join(chunks)


def _citc_template_brief(equipment_tag: str) -> dict[str, Any]:
    brief: dict[str, Any] = {
        "equipment_tag": equipment_tag,
        "template_name": "TBD",
        "hold_point_counts": {"H": 0, "W": 0, "R": 0, "C": 0},
    }
    try:
        from src.services import citc_service

        matcher = getattr(citc_service, "_match_template", None)
        if not callable(matcher):
            return brief
        template = matcher(equipment_tag)
        if not isinstance(template, Mapping):
            return brief
        brief["template_name"] = (
            _clean_text(
                template.get("name")
                or template.get("template_name")
                or template.get("equipment_type"),
                limit=160,
            )
            or "TBD"
        )
        items = template.get("items", [])
        brief["hold_point_counts"] = _template_hold_point_counts(items)
    except Exception:  # noqa: BLE001 - Antigravity may be editing CITC service in parallel
        return brief
    return brief


def _template_hold_point_counts(items: Any) -> dict[str, int]:
    counts = {"H": 0, "W": 0, "R": 0, "C": 0}
    if not isinstance(items, Sequence) or isinstance(items, str | bytes):
        return counts
    for item in items:
        if not isinstance(item, Mapping):
            continue
        hold_point = _normalise_hold_point(
            item.get("hold_point") or item.get("checkpoint_type") or "C"
        )
        counts[hold_point] += 1
    return counts


def _defect_briefs(project_id: str, *, limit: int) -> list[dict[str, Any]]:
    try:
        defects = defect_service.list(project_id, status_filter="Open")
    except Exception as exc:  # noqa: BLE001 - context gathering should degrade softly
        log.warning(
            "itp_defect_context_failed",
            extra={"project_id": project_id, "error": str(exc)},
        )
        return []
    return [
        {
            "defect_id": defect.get("defect_id"),
            "title": defect.get("title"),
            "area": defect.get("area"),
            "severity": defect.get("severity"),
            "equipment_tag": defect.get("equipment_tag"),
            "description": _clean_text(defect.get("description"), limit=300),
        }
        for defect in defects[:limit]
    ]


def _infer_equipment_type(equipment_tag: str) -> str:
    if not equipment_tag:
        return "TBD"
    prefix = re.split(r"[-_/]", equipment_tag, maxsplit=1)[0]
    return prefix or "TBD"


def parse_tasks_from_change(content: str) -> list[dict[str, Any]]:
    """Parse Gemma's raw JSON-array reply into normalised draft tasks.

    Returns at most six dicts shaped like the ``ActionCreate`` model so
    the UI can hand each row straight to ``action_service.create_many``
    after the user approves it. If parsing fails or the array contains
    no usable rows the function returns ``[]`` so the caller can show a
    "no draft tasks were extracted" message rather than crashing.

    Defence-in-depth normalisation:
    - strips Markdown ``json`` code fences if Gemma forgot the rule
    - clamps title / description length
    - validates trade against the controlled vocabulary; falls back to
      "Other"
    - validates priority; falls back to "Medium"
    - parses ``due_in_days`` into a ``date`` (today + N) and stashes it
      in ``due_date``; null / out-of-range values become ``None``
    """
    text = (content or "").strip()
    if not text:
        return []
    text = _strip_json_fences(text)

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        # Try to recover an array embedded in surrounding prose.
        start = text.find("[")
        end = text.rfind("]")
        if start == -1 or end == -1 or end <= start:
            return []
        try:
            payload = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return []

    if not isinstance(payload, list):
        return []

    today = date.today()
    out: list[dict[str, Any]] = []
    for raw in payload[:6]:
        if not isinstance(raw, Mapping):
            continue
        title = str(raw.get("title") or "").strip()
        if not title:
            continue
        title = title[:80]
        description = str(raw.get("description") or "").strip()[
            :_TRUNCATE_DESCRIPTION
        ] or None

        trade = str(raw.get("trade") or "").strip() or "Other"
        if trade not in _ALLOWED_TASK_TRADES:
            trade = "Other"

        priority = str(raw.get("priority") or "").strip().capitalize()
        if priority not in _ALLOWED_TASK_PRIORITIES:
            priority = "Medium"

        due_date_value: date | None = None
        due_in_days = raw.get("due_in_days")
        if isinstance(due_in_days, bool):
            due_in_days = None  # don't let True/False slip past int check
        if isinstance(due_in_days, int) and 1 <= due_in_days <= 180:
            due_date_value = today + timedelta(days=due_in_days)

        out.append(
            {
                "title": title,
                "description": description,
                "trade": trade,
                "priority": priority,
                "status": "Open",
                "assignee": None,
                "due_date": due_date_value,
                "notes": None,
            }
        )
    return out


def parse_document_gap_scan(content: str) -> list[dict[str, Any]]:
    """Parse document gap/risk JSON into review rows.

    The UI treats these rows as drafts only. Buttons beside each row copy
    fields into the RFI or Action Register forms; this parser never writes.
    """
    payload = _load_json_payload(content, expected="array")
    if not isinstance(payload, list):
        return []

    out: list[dict[str, Any]] = []
    for raw in payload[:8]:
        if not isinstance(raw, Mapping):
            continue
        title = _clean_text(raw.get("title"), limit=100)
        if not title:
            continue
        issue_type = _normalise_gap_type(
            raw.get("type"),
            title=title,
            description=_clean_text(
                raw.get("description"), limit=_TRUNCATE_DESCRIPTION
            ),
        )
        trade = _normalise_trade(raw.get("trade"))
        priority = _normalise_priority(raw.get("priority"))
        out.append(
            {
                "type": issue_type,
                "title": title,
                "description": _clean_text(
                    raw.get("description"), limit=_TRUNCATE_DESCRIPTION
                ),
                "trade": trade,
                "priority": priority,
                "evidence": _clean_text(
                    raw.get("evidence"), limit=_TRUNCATE_EVIDENCE
                )
                or "TBD",
                "suggested_rfi_title": _clean_text(
                    raw.get("suggested_rfi_title"), limit=120
                )
                or None,
                "suggested_rfi_query": _clean_text(
                    raw.get("suggested_rfi_query"), limit=1000
                )
                or None,
            }
        )
    return out


def parse_document_priority(content: str) -> dict[str, Any]:
    """Parse one document-priority JSON object."""
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return {}
    return {
        "priority": _normalise_priority(payload.get("priority")),
        "reason": _clean_text(payload.get("reason"), limit=_TRUNCATE_DESCRIPTION),
        "signals": _string_list(payload.get("signals"), limit=6, item_limit=180),
        "recommended_action": _clean_text(
            payload.get("recommended_action"), limit=_TRUNCATE_DESCRIPTION
        ),
    }


def parse_hvac_scope_extract(content: str) -> dict[str, Any]:
    """Parse HVAC scope extraction JSON into normalised draft sections."""
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return {
            "scope_items": [],
            "exclusions": [],
            "assumptions": [],
            "clarifications_needed": [],
        }

    scope_items: list[dict[str, Any]] = []
    raw_items = payload.get("scope_items")
    if isinstance(raw_items, Sequence) and not isinstance(raw_items, str | bytes):
        for raw in raw_items[:10]:
            if not isinstance(raw, Mapping):
                continue
            item = _clean_text(raw.get("item"), limit=200)
            if not item:
                continue
            scope_items.append(
                {
                    "item": item,
                    "trade": _normalise_trade(raw.get("trade")),
                    "equipment_tags": _string_list(
                        raw.get("equipment_tags"), limit=8, item_limit=80
                    ),
                    "drawing_refs": _string_list(
                        raw.get("drawing_refs"), limit=8, item_limit=80
                    ),
                    "evidence": _clean_text(
                        raw.get("evidence"), limit=_TRUNCATE_EVIDENCE
                    )
                    or "TBD",
                }
            )

    return {
        "scope_items": scope_items,
        "exclusions": _string_list(payload.get("exclusions"), limit=8),
        "assumptions": _string_list(payload.get("assumptions"), limit=8),
        "clarifications_needed": _string_list(
            payload.get("clarifications_needed"), limit=8
        ),
    }


def parse_schedule_impact_predictor(content: str) -> dict[str, Any]:
    """Parse one schedule-impact JSON object."""
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return {}
    return {
        "impact": _normalise_impact(payload.get("impact")),
        "reason": _clean_text(payload.get("reason"), limit=_TRUNCATE_DESCRIPTION),
        "drivers": _string_list(payload.get("drivers"), limit=6, item_limit=180),
        "affected_trades": _trade_list(payload.get("affected_trades"), limit=8),
        "programme_risks": _string_list(
            payload.get("programme_risks"), limit=6, item_limit=220
        ),
        "recommended_actions": _string_list(
            payload.get("recommended_actions"), limit=6, item_limit=220
        ),
    }


def parse_tender_quote_compliance(content: str) -> dict[str, Any]:
    """Parse tender quote compliance JSON into review tables."""
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return _empty_tender_quote_compliance()
    return {
        "overall_risk": _normalise_impact(payload.get("overall_risk")),
        "summary": _clean_text(payload.get("summary"), limit=_TRUNCATE_DESCRIPTION),
        "included_items": _quote_item_list(payload.get("included_items")),
        "excluded_items": _quote_item_list(payload.get("excluded_items")),
        "gaps": _tender_gap_list(payload.get("gaps")),
        "clarification_questions": _string_list(
            payload.get("clarification_questions"), limit=10, item_limit=260
        ),
    }


def parse_equipment_schedule_normalisation(content: str) -> dict[str, Any]:
    """Parse supplier schedule normalisation JSON into advisory rows."""
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return _empty_equipment_normalisation()

    mappings: list[dict[str, Any]] = []
    raw_mappings = payload.get("column_mappings")
    if isinstance(raw_mappings, Sequence) and not isinstance(
        raw_mappings, str | bytes
    ):
        for raw in raw_mappings[:20]:
            if not isinstance(raw, Mapping):
                continue
            supplier_column = _clean_text(raw.get("supplier_column"), limit=120)
            if not supplier_column:
                continue
            mappings.append(
                {
                    "supplier_column": supplier_column,
                    "suggested_field": _normalise_equipment_field(
                        raw.get("suggested_field")
                    ),
                    "confidence": _normalise_confidence(raw.get("confidence")),
                    "reason": _clean_text(raw.get("reason"), limit=260),
                }
            )

    matches: list[dict[str, Any]] = []
    raw_matches = payload.get("equipment_matches")
    if isinstance(raw_matches, Sequence) and not isinstance(raw_matches, str | bytes):
        for raw in raw_matches[:20]:
            if not isinstance(raw, Mapping):
                continue
            supplier_tag = _clean_text(raw.get("supplier_tag"), limit=120)
            if not supplier_tag:
                continue
            internal_tag = _clean_text(raw.get("internal_tag"), limit=120) or None
            matches.append(
                {
                    "supplier_tag": supplier_tag,
                    "internal_tag": internal_tag,
                    "confidence": _normalise_confidence(raw.get("confidence")),
                    "reason": _clean_text(raw.get("reason"), limit=260),
                }
            )

    return {
        "column_mappings": mappings,
        "equipment_matches": matches,
        "unmatched_supplier_rows": _string_list(
            payload.get("unmatched_supplier_rows"), limit=20, item_limit=160
        ),
        "normalisation_notes": _string_list(
            payload.get("normalisation_notes"), limit=10, item_limit=260
        ),
    }


def parse_citc_gap_fill(content: str) -> dict[str, Any]:
    """Parse CITC gap-fill JSON into reviewable suggestions."""
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return _empty_citc_gap_fill("Parse error")

    suggestions: list[dict[str, Any]] = []
    raw_suggestions = payload.get("suggestions")
    if isinstance(raw_suggestions, Sequence) and not isinstance(
        raw_suggestions,
        str | bytes,
    ):
        for raw in raw_suggestions[:30]:
            if not isinstance(raw, Mapping):
                continue
            attribute = _clean_text(raw.get("attribute"), limit=120)
            suggested_value = _clean_text(raw.get("suggested_value"), limit=200)
            if not attribute or not suggested_value:
                continue
            suggestions.append(
                {
                    "attribute": attribute,
                    "suggested_value": suggested_value,
                    "unit": _clean_text(raw.get("unit"), limit=40) or None,
                    "confidence": _normalise_citc_confidence(
                        raw.get("confidence")
                    ),
                    "source": _clean_text(raw.get("source"), limit=200),
                    "flag": _clean_text(raw.get("flag"), limit=200) or None,
                }
            )

    return {
        "suggestions": suggestions,
        "unresolvable": _string_list(
            payload.get("unresolvable"),
            limit=30,
            item_limit=200,
        ),
        "notes": _clean_text(payload.get("notes"), limit=300),
    }


def parse_itp_draft(content: str) -> dict[str, Any]:
    """Parse ITP draft JSON, keeping only safe reviewable proposals."""
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return _empty_itp_draft("Parse error")

    overrides: list[dict[str, str]] = []
    raw_overrides = payload.get("hold_point_overrides")
    if isinstance(raw_overrides, Sequence) and not isinstance(
        raw_overrides,
        str | bytes,
    ):
        for raw in raw_overrides[:30]:
            if not isinstance(raw, Mapping):
                continue
            equipment_tag = _clean_text(raw.get("equipment_tag"), limit=120).upper()
            checkpoint_label = _clean_text(raw.get("checkpoint_label"), limit=200)
            current = _normalise_hold_point(raw.get("current"))
            recommended = _normalise_hold_point(raw.get("recommended"))
            if (
                not equipment_tag
                or not checkpoint_label
                or _HOLD_POINT_STRENGTH[recommended]
                <= _HOLD_POINT_STRENGTH[current]
            ):
                continue
            overrides.append(
                {
                    "equipment_tag": equipment_tag,
                    "checkpoint_label": checkpoint_label,
                    "current": current,
                    "recommended": recommended,
                    "reason": _clean_text(raw.get("reason"), limit=300),
                }
            )

    custom_items: list[dict[str, str]] = []
    raw_items = payload.get("custom_items")
    if isinstance(raw_items, Sequence) and not isinstance(raw_items, str | bytes):
        for raw in raw_items[:30]:
            if not isinstance(raw, Mapping):
                continue
            label = _clean_text(raw.get("label"), limit=200)
            category = _normalise_itp_category(raw.get("category"))
            source = _clean_text(raw.get("source"), limit=200)
            if not label or not category or not source:
                continue
            # Normalise checkpoint_type to one of the three valid values;
            # AI sometimes invents strings like "Trap Verification".
            _cktype_raw = _clean_text(raw.get("checkpoint_type"), limit=80).lower()
            _VALID_CKTYPE = {"pass_fail", "measure", "comment_only"}
            _type_corrected = _cktype_raw not in _VALID_CKTYPE
            _cktype = _cktype_raw if not _type_corrected else "comment_only"
            item_dict: dict[str, Any] = {
                "equipment_tag": _clean_text(
                    raw.get("equipment_tag"), limit=120
                ).upper(),
                "label": label,
                "category": category,
                "checkpoint_type": _cktype,
                "recommended_hold_point": _normalise_hold_point(
                    raw.get("recommended_hold_point")
                ),
                "source": source,
                "notes": _clean_text(raw.get("notes"), limit=300),
            }
            if _type_corrected:
                item_dict["_type_was_corrected"] = True
            custom_items.append(item_dict)

    return {
        "hold_point_overrides": overrides,
        "custom_items": custom_items,
        "notes": _clean_text(payload.get("notes"), limit=300),
    }


_ALLOWED_CONFIDENCE_LOWER = {"high", "medium", "low"}


def parse_equipment_facts_extract(response: str) -> list[dict]:
    """Parse AI JSON array of equipment facts. Returns [] on any error. Never raises.

    Each returned dict: {tag, attribute, value, unit, confidence, source="ai"}
    confidence is normalised to "high"/"medium"/"low"; unknown values → "medium".
    """
    text = (response or "").strip()
    if not text:
        return []
    text = _strip_json_fences(text)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("["), text.rfind("]")
        if start == -1 or end == -1 or end <= start:
            return []
        try:
            payload = json.loads(text[start: end + 1])
        except json.JSONDecodeError:
            return []
    if not isinstance(payload, list):
        return []
    out: list[dict] = []
    for raw in payload:
        if not isinstance(raw, Mapping):
            continue
        tag = str(raw.get("tag") or "").strip().upper()
        if not tag:
            continue
        attribute = str(raw.get("attribute") or "mentioned").strip() or "mentioned"
        value = str(raw.get("value") or "").strip()
        if not value:
            continue
        unit_raw = raw.get("unit")
        unit = str(unit_raw).strip().upper() if unit_raw else None
        confidence_raw = str(raw.get("confidence") or "medium").strip().lower()
        confidence = confidence_raw if confidence_raw in _ALLOWED_CONFIDENCE_LOWER else "medium"
        out.append({
            "tag": tag,
            "attribute": attribute,
            "value": value,
            "unit": unit,
            "confidence": confidence,
            "source": "ai",
        })
    return out


def parse_lifecycle_summary(response: str) -> str:
    """Return cleaned lifecycle narrative. Falls back to 'No summary generated.' on empty."""
    text = (response or "").strip()
    if not text:
        return "No summary generated."
    return text


def _load_json_payload(content: str, *, expected: str) -> Any:
    text = _strip_json_fences((content or "").strip())
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        bounds = ("[", "]") if expected == "array" else ("{", "}")
        start = text.find(bounds[0])
        end = text.rfind(bounds[1])
        if start == -1 or end == -1 or end <= start:
            return None
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None


def _clean_text(value: Any, *, limit: int) -> str:
    text = str(value or "").strip()
    return text[:limit]


def _normalise_trade(value: Any) -> str:
    trade = _clean_text(value, limit=80) or "Other"
    return trade if trade in _ALLOWED_TASK_TRADES else "Other"


def _normalise_priority(value: Any) -> str:
    priority = _clean_text(value, limit=20).capitalize()
    return priority if priority in _ALLOWED_TASK_PRIORITIES else "Medium"


def _normalise_impact(value: Any) -> str:
    text = _clean_text(value, limit=40).lower().replace("_", " ").replace("-", " ")
    if text in {"requires review", "review", "needs review", "unclear"}:
        return "Requires Review"
    for level in ("Low", "Medium", "High"):
        if text == level.lower():
            return level
    return "Requires Review"


def _normalise_confidence(value: Any) -> str:
    confidence = _clean_text(value, limit=20).capitalize()
    return confidence if confidence in _ALLOWED_CONFIDENCE else "Medium"


def _normalise_citc_confidence(value: Any) -> str:
    confidence = _clean_text(value, limit=20).lower()
    return confidence if confidence in {"high", "medium", "low"} else "low"


def _normalise_hold_point(value: Any) -> str:
    hold_point = _clean_text(value, limit=10).upper()
    return hold_point if hold_point in _HOLD_POINT_STRENGTH else "C"


def _normalise_itp_category(value: Any) -> str:
    category = _clean_text(value, limit=80).lower().replace(" ", "_").replace("-", "_")
    return category if category in _ALLOWED_ITP_CATEGORIES else ""


def _normalise_equipment_field(value: Any) -> str:
    field = _clean_text(value, limit=80).strip().lower().replace(" ", "_")
    return field if field in _EQUIPMENT_FIELDS else "ignore"


def _normalise_gap_type(value: Any, *, title: str, description: str) -> str:
    issue_type = _clean_text(value, limit=40).lower()
    if issue_type == "gap":
        return "Gap"
    if issue_type == "risk":
        return "Risk"
    text = f"{title} {description}".lower()
    gap_markers = (
        "missing",
        "not shown",
        "not confirmed",
        "unconfirmed",
        "unclear",
        "tbc",
        "tbd",
    )
    return "Gap" if any(marker in text for marker in gap_markers) else "Risk"


def _trade_list(value: Any, *, limit: int) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        return []
    out: list[str] = []
    for raw in value[:limit]:
        trade = _normalise_trade(raw)
        if trade not in out:
            out.append(trade)
    return out


def _string_list(value: Any, *, limit: int, item_limit: int = 200) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        return []
    out: list[str] = []
    for raw in value[:limit]:
        item = _clean_text(raw, limit=item_limit)
        if item:
            out.append(item)
    return out


def _empty_citc_gap_fill(notes: str = "") -> dict[str, Any]:
    return {"suggestions": [], "unresolvable": [], "notes": notes}


def _empty_itp_draft(notes: str = "") -> dict[str, Any]:
    return {"hold_point_overrides": [], "custom_items": [], "notes": notes}


def _quote_item_list(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        return []
    out: list[dict[str, str]] = []
    for raw in value[:10]:
        if not isinstance(raw, Mapping):
            continue
        item = _clean_text(raw.get("item"), limit=200)
        if not item:
            continue
        out.append(
            {
                "item": item,
                "evidence": _clean_text(raw.get("evidence"), limit=400) or "TBD",
                "confidence": _normalise_confidence(raw.get("confidence")),
            }
        )
    return out


def _tender_gap_list(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        return []
    out: list[dict[str, str]] = []
    for raw in value[:10]:
        if not isinstance(raw, Mapping):
            continue
        item = _clean_text(raw.get("item"), limit=200)
        if not item:
            continue
        out.append(
            {
                "item": item,
                "expected": _clean_text(raw.get("expected"), limit=400),
                "quote_position": _clean_text(
                    raw.get("quote_position"), limit=400
                )
                or "TBD",
                "priority": _normalise_priority(raw.get("priority")),
                "clarification_question": _clean_text(
                    raw.get("clarification_question"), limit=500
                ),
            }
        )
    return out


def parse_scope_checklist_extract(content: str) -> dict[str, Any]:
    """Parse scope checklist extraction JSON into a structured allowance list."""
    _ALLOWED_CHECKLIST_CATEGORIES = {
        "Supply & Install", "Commissioning", "BMS/Controls",
        "Hydraulic", "Electrical", "Fire", "Documentation", "Compliance", "Other",
    }
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return _empty_scope_checklist()
    rows: list[dict[str, str]] = []
    raw_list = payload.get("checklist")
    if isinstance(raw_list, Sequence) and not isinstance(raw_list, str | bytes):
        for raw in raw_list[:25]:
            if not isinstance(raw, Mapping):
                continue
            item = _clean_text(raw.get("item"), limit=200)
            if not item:
                continue
            category = _clean_text(raw.get("category"), limit=80)
            if category not in _ALLOWED_CHECKLIST_CATEGORIES:
                category = "Other"
            rows.append({
                "item": item,
                "category": category,
                "priority": _normalise_priority(raw.get("priority")),
                "notes": _clean_text(raw.get("notes"), limit=400),
            })
    return {
        "checklist": rows,
        "summary": _clean_text(payload.get("summary"), limit=_TRUNCATE_DESCRIPTION),
    }


def parse_supplier_quote_comparison(content: str) -> dict[str, Any]:
    """Parse multi-supplier quote comparison JSON into comparison tables."""
    _ALLOWED_SCORES = {"Strong", "Acceptable", "Weak", "Incomplete"}
    _ALLOWED_PRICE_SIGNALS = {"Competitive", "Mid-range", "High", "Unknown"}
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return _empty_supplier_comparison()
    suppliers: list[dict[str, Any]] = []
    raw_suppliers = payload.get("suppliers")
    if isinstance(raw_suppliers, Sequence) and not isinstance(raw_suppliers, str | bytes):
        for raw in raw_suppliers[:10]:
            if not isinstance(raw, Mapping):
                continue
            label = _clean_text(raw.get("label"), limit=120) or "Supplier"
            score = _clean_text(raw.get("overall_score"), limit=40)
            if score not in _ALLOWED_SCORES:
                score = "Incomplete"
            price_signal = _clean_text(raw.get("price_signal"), limit=40)
            if price_signal not in _ALLOWED_PRICE_SIGNALS:
                price_signal = "Unknown"
            suppliers.append({
                "label": label,
                "trade": _normalise_trade(raw.get("trade")),
                "overall_score": score,
                "allowances": _string_list(raw.get("allowances"), limit=8, item_limit=260),
                "exclusions": _string_list(raw.get("exclusions"), limit=8, item_limit=260),
                "price_signal": price_signal,
                "risks": _string_list(raw.get("risks"), limit=8, item_limit=260),
                "notes": _clean_text(raw.get("notes"), limit=500),
            })
    return {
        "recommendation": _clean_text(payload.get("recommendation"), limit=200),
        "recommendation_reason": _clean_text(
            payload.get("recommendation_reason"), limit=_TRUNCATE_DESCRIPTION
        ),
        "suppliers": suppliers,
        "comparison_notes": _string_list(
            payload.get("comparison_notes"), limit=5, item_limit=260
        ),
    }


def _empty_scope_checklist() -> dict[str, Any]:
    return {"checklist": [], "summary": ""}


def _empty_supplier_comparison() -> dict[str, Any]:
    return {
        "recommendation": "",
        "recommendation_reason": "",
        "suppliers": [],
        "comparison_notes": [],
    }


def parse_timeline_risk_analysis(content: str) -> dict[str, Any]:
    """Parse timeline risk analysis JSON into a structured risk report."""
    _ALLOWED_HEALTH = {"On Track", "At Risk", "Critical"}
    _ALLOWED_SEVERITY = {"Critical", "High", "Medium", "Low"}
    _ALLOWED_RISK_TYPES = {
        "Bottleneck", "Sequencing", "Duration", "Delivery", "Resource", "Access"
    }
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return _empty_timeline_risk_analysis()
    health = _clean_text(payload.get("overall_health"), limit=20)
    if health not in _ALLOWED_HEALTH:
        health = "At Risk"
    risks: list[dict[str, Any]] = []
    raw_risks = payload.get("risks")
    if isinstance(raw_risks, Sequence) and not isinstance(raw_risks, str | bytes):
        for raw in raw_risks[:10]:
            if not isinstance(raw, Mapping):
                continue
            title = _clean_text(raw.get("title"), limit=120)
            if not title:
                continue
            severity = _clean_text(raw.get("severity"), limit=20)
            if severity not in _ALLOWED_SEVERITY:
                severity = "Medium"
            risk_type = _clean_text(raw.get("risk_type"), limit=40)
            if risk_type not in _ALLOWED_RISK_TYPES:
                risk_type = "Resource"
            risks.append({
                "title": title,
                "task_titles": _string_list(raw.get("task_titles"), limit=5, item_limit=200),
                "severity": severity,
                "risk_type": risk_type,
                "detail": _clean_text(raw.get("detail"), limit=_TRUNCATE_DESCRIPTION),
                "recommendation": _clean_text(raw.get("recommendation"), limit=_TRUNCATE_DESCRIPTION),
            })
    return {
        "overall_health": health,
        "summary": _clean_text(payload.get("summary"), limit=_TRUNCATE_DESCRIPTION),
        "risks": risks,
        "positive_observations": _string_list(
            payload.get("positive_observations"), limit=5, item_limit=200
        ),
        "next_7_days_focus": _string_list(
            payload.get("next_7_days_focus"), limit=5, item_limit=200
        ),
    }


def parse_timeline_smart_checklist(content: str) -> list[dict[str, str]]:
    """Parse smart checklist JSON into a list of label/category dicts."""
    _ALLOWED_CATEGORIES = {
        "Preparation", "Safety", "Installation", "Testing",
        "Commissioning", "Documentation", "Inspection", "Handover",
    }
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return []
    out: list[dict[str, str]] = []
    raw_items = payload.get("checklist_items")
    if not isinstance(raw_items, Sequence) or isinstance(raw_items, str | bytes):
        return []
    for raw in raw_items[:20]:
        if not isinstance(raw, Mapping):
            continue
        label = _clean_text(raw.get("label"), limit=300)
        if not label:
            continue
        category = _clean_text(raw.get("category"), limit=40)
        if category not in _ALLOWED_CATEGORIES:
            category = "Installation"
        out.append({"label": label, "category": category})
    return out


def parse_timeline_import(content: str) -> dict[str, Any]:
    """Parse Gemma's TIMELINE_IMPORT JSON into a normalised import payload.

    Returns a dict with keys:
      timelines: list of dicts with keys name, description, tasks
      import_notes: str summary
    Each task has: title, trade, task_type, start_date, end_date,
    status, priority, location, description, blocking_note,
    expected_unblock_date, checklist (list of str).

    Returns ``{"timelines": [], "import_notes": ""}`` on any parse failure.
    """
    _ALLOWED_TYPES = {"task", "milestone", "delivery", "bottleneck"}
    _ALLOWED_STATUSES = {"Not Started", "In Progress", "Done", "Blocked"}
    _ALLOWED_PRIORITIES = {"Critical", "High", "Medium", "Low"}
    _ALLOWED_TRADES = {
        "Mechanical", "Electrical", "Hydraulic", "Fire",
        "Controls/BMS", "Commissioning", "Procurement", "Other",
    }
    _ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

    def _safe_date(val: Any) -> str | None:
        s = _clean_text(val, limit=10) or ""
        return s if _ISO_RE.match(s) else None

    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return {"timelines": [], "import_notes": ""}

    raw_timelines = payload.get("timelines")
    if not isinstance(raw_timelines, Sequence) or isinstance(raw_timelines, str | bytes):
        return {"timelines": [], "import_notes": ""}

    import_notes = _clean_text(payload.get("import_notes"), limit=500) or ""
    out_timelines: list[dict[str, Any]] = []

    for tl in raw_timelines[:6]:
        if not isinstance(tl, Mapping):
            continue
        tl_name = _clean_text(tl.get("name"), limit=120)
        if not tl_name:
            continue
        tl_desc = _clean_text(tl.get("description"), limit=500) or None

        raw_tasks = tl.get("tasks")
        if not isinstance(raw_tasks, Sequence) or isinstance(raw_tasks, str | bytes):
            raw_tasks = []

        out_tasks: list[dict[str, Any]] = []
        for t in raw_tasks[:20]:
            if not isinstance(t, Mapping):
                continue
            title = _clean_text(t.get("title"), limit=200)
            if not title:
                continue
            task_type = _clean_text(t.get("task_type"), limit=20) or "task"
            if task_type not in _ALLOWED_TYPES:
                task_type = "task"
            status = _clean_text(t.get("status"), limit=20) or "Not Started"
            if status not in _ALLOWED_STATUSES:
                status = "Not Started"
            priority = _clean_text(t.get("priority"), limit=20) or "Medium"
            if priority not in _ALLOWED_PRIORITIES:
                priority = "Medium"
            trade = _clean_text(t.get("trade"), limit=40) or None
            if trade and trade not in _ALLOWED_TRADES:
                trade = "Other"
            start_date = _safe_date(t.get("start_date"))
            end_date = _safe_date(t.get("end_date"))
            # Must have both dates to be usable
            if not start_date or not end_date:
                continue
            # end must be >= start
            if end_date < start_date:
                end_date = start_date
            location = _clean_text(t.get("location"), limit=200) or None
            description = _clean_text(t.get("description"), limit=800) or None
            blocking_note = _clean_text(t.get("blocking_note"), limit=500) or None
            expected_unblock_date = _safe_date(t.get("expected_unblock_date"))
            raw_checklist = t.get("checklist")
            checklist: list[str] = []
            if isinstance(raw_checklist, Sequence) and not isinstance(raw_checklist, str | bytes):
                for item in raw_checklist[:10]:
                    s = _clean_text(item, limit=300)
                    if s:
                        checklist.append(s)
            out_tasks.append({
                "title": title,
                "trade": trade,
                "task_type": task_type,
                "start_date": start_date,
                "end_date": end_date,
                "status": status,
                "priority": priority,
                "location": location,
                "description": description,
                "blocking_note": blocking_note,
                "expected_unblock_date": expected_unblock_date,
                "checklist": checklist,
            })

        if out_tasks:
            out_timelines.append({
                "name": tl_name,
                "description": tl_desc,
                "tasks": out_tasks,
            })

    return {"timelines": out_timelines, "import_notes": import_notes}


def parse_weekly_checkin_draft(content: str) -> dict[str, Any]:
    """Parse weekly check-in JSON into reviewed note/action draft sections."""
    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return _empty_weekly_checkin_draft()
    actions = []
    raw_actions = payload.get("recommended_actions")
    if isinstance(raw_actions, Sequence) and not isinstance(raw_actions, str | bytes):
        today = date.today()
        for raw in raw_actions[:8]:
            if not isinstance(raw, Mapping):
                continue
            title = _clean_text(raw.get("title"), limit=120)
            if not title:
                continue
            due_date_value: date | None = None
            due_in_days = raw.get("due_in_days")
            if isinstance(due_in_days, bool):
                due_in_days = None
            if isinstance(due_in_days, int) and 1 <= due_in_days <= 180:
                due_date_value = today + timedelta(days=due_in_days)
            actions.append(
                {
                    "title": title,
                    "description": _clean_text(
                        raw.get("description"), limit=_TRUNCATE_DESCRIPTION
                    ),
                    "trade": _normalise_trade(raw.get("trade")),
                    "priority": _normalise_priority(raw.get("priority")),
                    "status": "Open",
                    "assignee": None,
                    "due_date": due_date_value,
                    "notes": _clean_text(raw.get("notes"), limit=400),
                }
            )
    return {
        "follow_up_questions": _string_list(
            payload.get("follow_up_questions"), limit=5, item_limit=220
        ),
        "weekly_summary": _clean_text(payload.get("weekly_summary"), limit=1500),
        "decisions": _string_list(payload.get("decisions"), limit=8, item_limit=260),
        "risks": _string_list(payload.get("risks"), limit=8, item_limit=260),
        "carry_over_items": _string_list(
            payload.get("carry_over_items"), limit=10, item_limit=260
        ),
        "recommended_actions": actions,
    }


def _empty_weekly_checkin_draft() -> dict[str, Any]:
    return {
        "follow_up_questions": [],
        "weekly_summary": "",
        "decisions": [],
        "risks": [],
        "carry_over_items": [],
        "recommended_actions": [],
    }


def parse_timeline_sync(
    content: str,
    valid_task_ids: set[str],
) -> dict[str, Any]:
    """Parse ``weekly_timeline_sync`` JSON into a reviewable sync payload.

    Args:
        content:        Raw string returned by the AI call.
        valid_task_ids: Set of task_ids currently in the project — used to
                        prevent Gemma from hallucinating IDs.

    Returns a dict::

        {
          "mark_done": [{"task_id": str, "title": str}, ...],
          "new_tasks": [
            {
              "timeline_name": str,
              "title": str,
              "description": str | None,
              "trade": str,
              "task_type": str,
              "start_date": str (YYYY-MM-DD),
              "end_date": str (YYYY-MM-DD),
              "priority": str,
              "status": "Not Started",
              "checklist": [str],
            }, ...
          ],
          "sync_notes": str,
        }
    """
    _VALID_TYPES = {"task", "milestone", "delivery", "bottleneck"}
    _VALID_STATUSES = {"Not Started", "In Progress", "Done", "Blocked"}
    _VALID_PRIORITIES = {"Low", "Medium", "High", "Critical"}
    _ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    today_iso = date.today().isoformat()

    payload = _load_json_payload(content, expected="object")
    if not isinstance(payload, Mapping):
        return {"mark_done": [], "new_tasks": [], "sync_notes": ""}

    # --- mark_done: validate every ID against live task list -----------------
    mark_done: list[str] = []
    raw_done = payload.get("mark_done")
    if isinstance(raw_done, Sequence) and not isinstance(raw_done, str | bytes):
        for tid in raw_done:
            tid_s = str(tid or "").strip()
            if tid_s and tid_s in valid_task_ids:
                mark_done.append(tid_s)

    # --- new_tasks -----------------------------------------------------------
    new_tasks: list[dict[str, Any]] = []
    raw_new = payload.get("new_tasks")
    if isinstance(raw_new, Sequence) and not isinstance(raw_new, str | bytes):
        for raw in raw_new[:15]:
            if not isinstance(raw, Mapping):
                continue
            title = _clean_text(raw.get("title"), limit=120)
            if not title:
                continue
            tl_name = _clean_text(raw.get("timeline_name"), limit=80) or "General"
            description = _clean_text(raw.get("description"), limit=500)
            trade = _normalise_trade(raw.get("trade"))
            task_type = str(raw.get("task_type") or "task").strip().lower()
            if task_type not in _VALID_TYPES:
                task_type = "task"
            priority = _normalise_priority(raw.get("priority"))
            start_raw = str(raw.get("start_date") or today_iso).strip()
            end_raw = str(raw.get("end_date") or today_iso).strip()
            if not _ISO_DATE_RE.match(start_raw):
                start_raw = today_iso
            if not _ISO_DATE_RE.match(end_raw):
                end_raw = start_raw
            if end_raw < start_raw:
                end_raw = start_raw
            checklist: list[str] = []
            raw_cl = raw.get("checklist")
            if isinstance(raw_cl, Sequence) and not isinstance(raw_cl, str | bytes):
                for ci in raw_cl[:10]:
                    ci_s = _clean_text(ci, limit=200)
                    if ci_s:
                        checklist.append(ci_s)
            source = str(raw.get("_source") or "checkin").strip()
            if source not in {"checkin", "action_register"}:
                source = "checkin"
            new_tasks.append({
                "timeline_name": tl_name,
                "title": title,
                "description": description,
                "trade": trade,
                "task_type": task_type,
                "start_date": start_raw,
                "end_date": end_raw,
                "priority": priority,
                "status": "Not Started",
                "checklist": checklist,
                "_source": source,
            })

    sync_notes = _clean_text(payload.get("sync_notes"), limit=800) or ""
    return {"mark_done": mark_done, "new_tasks": new_tasks, "sync_notes": sync_notes}


def _empty_timeline_risk_analysis() -> dict[str, Any]:
    return {
        "overall_health": "At Risk",
        "summary": "",
        "risks": [],
        "positive_observations": [],
        "next_7_days_focus": [],
    }


def _empty_tender_quote_compliance() -> dict[str, Any]:
    return {
        "overall_risk": "Requires Review",
        "summary": "",
        "included_items": [],
        "excluded_items": [],
        "gaps": [],
        "clarification_questions": [],
    }


def _empty_equipment_normalisation() -> dict[str, Any]:
    return {
        "column_mappings": [],
        "equipment_matches": [],
        "unmatched_supplier_rows": [],
        "normalisation_notes": [],
    }


def _strip_json_fences(text: str) -> str:
    """Remove ```json ... ``` or ``` ... ``` wrappers if Gemma added them."""
    stripped = text.strip()
    if stripped.startswith("```"):
        # Drop the opening fence line + the closing fence.
        first_nl = stripped.find("\n")
        if first_nl != -1:
            stripped = stripped[first_nl + 1 :]
        if stripped.rstrip().endswith("```"):
            stripped = stripped.rstrip()[: -len("```")]
    return stripped.strip()


def run_task(
    project_id: str,
    task: AiWorkflowTask | str,
    context: Mapping[str, Any],
    *,
    actor: str = "local_user",
    user_instruction: str | None = None,
) -> AiWorkflowResult:
    """Run one named Gemma workflow and audit the draft-generation action."""
    task_id = _coerce_task(task)
    if not isinstance(context, Mapping):
        raise ValidationError("context must be a mapping.", {"field": "context"})

    # Validates the selected project before any AI or audit side effect.
    project_service.get_project(project_id)
    if user_instruction and len(user_instruction) > _MAX_USER_INSTRUCTION:
        user_instruction = user_instruction[:_MAX_USER_INSTRUCTION]
    messages = build_messages(task_id, context, user_instruction=user_instruction)
    num_ctx = _DOCUMENT_NUM_CTX if task_id in _DOCUMENT_TASKS else 16384
    response = local_ai_service.chat(
        messages,
        model=config.settings.local_ai_model,
        temperature=0.2,
        num_ctx=num_ctx,
    )
    content = _normalise_workflow_content(task_id, response.content, context)

    correlation_id = new_correlation_id()
    audit_id = audit_service.record(
        event_type=EventType.AI_ASSIST.value,
        project_id=project_id,
        actor=actor,
        payload={
            "task": task_id.value,
            "model": response.model,
            "draft_only": True,
            "context_keys": sorted(str(k) for k in context),
            "context_counts": _context_counts(context),
            "generated_at_utc": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "correlation_id": correlation_id,
        },
        correlation_id=correlation_id,
    )
    log.info(
        "ai_assist",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "task": task_id.value,
        },
    )
    return AiWorkflowResult(
        task=task_id.value,
        model=response.model,
        content=content,
        audit_id=audit_id,
        correlation_id=correlation_id,
    )


def run_task_stream(
    project_id: str,
    task: AiWorkflowTask | str,
    context: Mapping[str, Any],
    *,
    actor: str = "local_user",
    user_instruction: str | None = None,
) -> Iterator[str]:
    """Streaming variant of run_task(). Yields text chunks for freeform tasks only.

    For strict-JSON tasks (gap scan, priority, scope extract, etc.), falls back
    to blocking run_task() and yields the complete result as a single chunk.
    Emits a single ai_assist audit event at the end with the joined text.
    """
    task_id = _coerce_task(task)
    if not isinstance(context, Mapping):
        raise ValidationError("context must be a mapping.", {"field": "context"})

    # Validates the selected project before any AI or audit side effect.
    project_service.get_project(project_id)
    if user_instruction and len(user_instruction) > _MAX_USER_INSTRUCTION:
        user_instruction = user_instruction[:_MAX_USER_INSTRUCTION]

    # Non-streamable tasks fall back to blocking run_task
    if task_id not in _STREAMABLE_TASKS:
        result = run_task(
            project_id,
            task_id,
            context,
            actor=actor,
            user_instruction=user_instruction,
        )
        yield result.content
        return

    messages = build_messages(task_id, context, user_instruction=user_instruction)
    num_ctx = _DOCUMENT_NUM_CTX if task_id in _DOCUMENT_TASKS else 16384

    # Stream from local_ai_service.chat_stream (Ollama only)
    response_iterator = local_ai_service.chat_stream(
        messages,
        model=config.settings.local_ai_model,
        temperature=0.2,
        num_ctx=num_ctx,
    )

    collected_chunks = []
    selected_model = None
    try:
        for chunk in response_iterator:
            collected_chunks.append(chunk)
            yield chunk
            # On first chunk, try to infer model from response metadata
            if selected_model is None:
                status = local_ai_service.check_status()
                selected_model = status.model
    except Exception:
        # If streaming fails mid-flight, still emit audit with partial content
        content = "".join(collected_chunks)
        if not content:
            raise

    content = "".join(collected_chunks)
    content = _normalise_workflow_content(task_id, content, context)

    if selected_model is None:
        status = local_ai_service.check_status()
        selected_model = status.model

    correlation_id = new_correlation_id()
    audit_service.record(
        event_type=EventType.AI_ASSIST.value,
        project_id=project_id,
        actor=actor,
        payload={
            "task": task_id.value,
            "model": selected_model,
            "draft_only": True,
            "context_keys": sorted(str(k) for k in context),
            "context_counts": _context_counts(context),
            "generated_at_utc": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "correlation_id": correlation_id,
        },
        correlation_id=correlation_id,
    )
    log.info(
        "ai_assist_stream",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "task": task_id.value,
        },
    )


def build_messages(
    task: AiWorkflowTask | str,
    context: Mapping[str, Any],
    *,
    user_instruction: str | None = None,
) -> list[dict[str, str]]:
    """Build deterministic Ollama chat messages for a workflow task."""
    task_id = _coerce_task(task)
    prompt_context = _format_context_for_prompt(context)
    if isinstance(prompt_context, dict):
        prompt_context = _truncate_context(prompt_context)
    context_json = json.dumps(
        prompt_context, indent=2, default=str, ensure_ascii=False
    )
    context_digest = _context_digest_for_task(task_id, prompt_context)
    digest_block = f"\n\n{context_digest}" if context_digest else ""
    final_gate = _final_output_gate(task_id)
    final_gate_block = f"\n\n{final_gate}" if final_gate else ""
    return_instruction = _return_instruction(task_id)
    extra = (
        f"\n\nHuman instruction:\n{user_instruction.strip()}"
        if user_instruction and user_instruction.strip()
        else ""
    )
    return [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Task: {task_id.value}\n\n"
                f"{_RESPONSE_CONTRACT}\n\n"
                f"Instructions:\n{_TASK_PROMPTS[task_id]}\n\n"
                f"{digest_block.lstrip()}\n\n"
                "Context JSON:\n"
                f"{context_json}"
                f"{extra}"
                f"{final_gate_block}\n\n"
                f"{return_instruction}"
            ),
        },
    ]


def _coerce_task(task: AiWorkflowTask | str) -> AiWorkflowTask:
    try:
        return task if isinstance(task, AiWorkflowTask) else AiWorkflowTask(task)
    except ValueError as exc:
        raise ValidationError(
            f"Unsupported AI workflow task {task!r}.",
            {"field": "task", "allowed": [t.value for t in AiWorkflowTask]},
        ) from exc


def _format_context_for_prompt(value: Any) -> Any:
    """Return a prompt-only copy with dates already in AU display format.

    Storage/API values stay ISO elsewhere; this only changes the JSON Gemma
    sees so the model is less likely to echo raw ISO dates into user-facing
    drafts.
    """
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=UTC)
        return dt.astimezone(UTC).strftime("%d/%m/%Y %H:%M")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, Mapping):
        return {str(k): _format_context_for_prompt(v) for k, v in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, str | bytes):
        return [_format_context_for_prompt(v) for v in value]
    if isinstance(value, str):
        if _ISO_DATETIME_RE.match(value):
            try:
                dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return value
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            return dt.astimezone(UTC).strftime("%d/%m/%Y %H:%M")
        if _ISO_DATE_RE.match(value):
            try:
                return date.fromisoformat(value).strftime("%d/%m/%Y")
            except ValueError:
                return value
    return value


def _normalise_workflow_content(
    task: AiWorkflowTask,
    content: str,
    context: Mapping[str, Any],
) -> str:
    text = _strip_markdown_fence(content.strip())
    if task == AiWorkflowTask.PROJECT_HEALTH_SUMMARY and not text.lower().startswith(
        "- **register**"
    ):
        return _fallback_project_health_summary(_format_context_for_prompt(context))
    if task == AiWorkflowTask.AUDIT_TIMELINE_EXPLAINER and not text.lower().startswith(
        "- **sequence of key events**"
    ):
        return _fallback_audit_timeline(_format_context_for_prompt(context))
    if (
        task == AiWorkflowTask.COMPARE_CHANGE_SUMMARY
        and "**equipment airflow comparison**" not in text.lower()
    ):
        return (
            "- **Equipment airflow comparison** — AI draft unavailable. "
            "Review the extracted compare evidence manually.\n"
            "- **What changed** — Review the metadata changes and text diff "
            "below manually.\n"
            "- **What this could affect** — Assess commissioning, balancing, "
            "BMS/controls, tag reconciliation, and RFI impacts from the "
            "compare report.\n"
            "- **Site considerations** — Confirm whether changed equipment "
            "needs rebalance, retest, or updated commissioning records.\n"
            "- **Documents to cross-check** — See the compare report for "
            "specific drawing, schedule, and tag follow-ups."
        )
    if task == AiWorkflowTask.TAG_RECONCILIATION_EXPLAINER and "**likely causes**" not in text.lower():
        return (
            "- **Likely causes** — AI draft unavailable. Review mismatch patterns manually.\n"
            "- **Approval cautions** — Inspect low-confidence suggestions before bulk approval.\n"
            "- **Reviewer QA notes** — Verify all high-confidence mappings and check for duplicate targets."
        )
    if task == AiWorkflowTask.RFI_DRAFT and "**title**" not in text.lower():
        return (
            "- **Title** — [Draft unavailable — please complete manually]\n"
            "- **Query** — Describe what is unclear and what answer is required.\n"
            "- **References** — Add relevant drawing IDs or equipment tags if known.\n"
            "- **Answer required by** — TBD"
        )
    if task == AiWorkflowTask.DEFECT_RESOLUTION_DRAFT and "**resolution notes**" not in text.lower():
        return (
            "- **Resolution notes** — Draft unavailable. Describe the corrective action taken.\n"
            "- **Verification check** — Describe how the fix should be confirmed (retest, photo, sign-off).\n"
            "- **Follow-up** — None"
        )
    if task == AiWorkflowTask.PROCUREMENT_MITIGATION and "**recommended sequence**" not in text.lower():
        return (
            "AI draft unavailable. Draft the mitigation plan manually using the three canonical levers:\n"
            "1. Negotiate a later deposit with the supplier.\n"
            "2. Bring forward the next progress claim.\n"
            "3. Increase the buffer_days on the affected items.\n\n"
            "**Recommended sequence** — Identify which lever applies first and action it."
        )
    if task == AiWorkflowTask.COMMISSIONING_MISSING_ITEMS_SUMMARY and "**subject**" not in text.lower():
        return (
            "- **Subject** — Missing commissioning pack items — action required\n"
            "- **Body** — Draft unavailable. List each missing item from the pack manifest, its typical owner, and the evidence required.\n"
            "- **Priority** — Review the pack manifest for any items that block handover."
        )
    return text


def _strip_markdown_fence(content: str) -> str:
    lines = content.splitlines()
    if len(lines) >= 2 and lines[0].strip().startswith("```"):
        closing_index = next(
            (
                idx
                for idx in range(len(lines) - 1, 0, -1)
                if lines[idx].strip().startswith("```")
            ),
            None,
        )
        if closing_index:
            return "\n".join(lines[1:closing_index]).strip()
    return content


def _fallback_project_health_summary(context: Mapping[str, Any]) -> str:
    register = _as_mapping(context.get("register"))
    tags = _as_mapping(context.get("tags"))
    procurement = _as_mapping(context.get("procurement"))
    rfis = _as_mapping(context.get("rfis"))
    defects = _as_mapping(context.get("defects"))
    commissioning = _as_mapping(context.get("commissioning"))
    audit = _as_mapping(context.get("audit"))

    rfi_items = [
        item
        for item in rfis.get("items", [])
        if isinstance(item, Mapping) and item.get("status") not in {"Answered", "Closed"}
    ][:2]
    defect_items = [
        item
        for item in defects.get("items", [])
        if isinstance(item, Mapping) and item.get("status") != "Closed"
    ][:2]
    plan_events = [
        event
        for event in procurement.get("recent_plans", [])
        if isinstance(event, Mapping)
    ]
    pack_events = [
        event
        for event in commissioning.get("recent_packs", [])
        if isinstance(event, Mapping)
    ]
    audit_events = [
        event for event in audit.get("recent_events", []) if isinstance(event, Mapping)
    ][:3]

    return "\n".join(
        [
            "- **Register** — "
            f"{_display_count(register.get('count'))} documents in register; "
            f"{_display_count(register.get('superseded_count'))} superseded. "
            "Review superseded clusters before issuing packs.",
            "- **Tags** — "
            f"{_display_count(tags.get('recent_event_count'))} recent reconcile/"
            f"approve {_plural(_display_count(tags.get('recent_event_count')), 'event')}. "
            "Check dry-run mismatches before approval.",
            "- **Procurement** — "
            f"{_display_count(procurement.get('recent_plan_count'))} recent plan "
            f"{_plural(_display_count(procurement.get('recent_plan_count')), 'event')}. "
            f"{_latest_plan_note(plan_events)}",
            "- **RFIs** — "
            f"{_display_count(rfis.get('open_count'))} open; "
            f"{_display_count(rfis.get('overdue_count'))} overdue. "
            f"{_chase_note(rfi_items, 'title')}",
            "- **Defects** — "
            f"{_display_count(defects.get('open_count'))} open; "
            f"{_display_count(defects.get('high_or_critical_open_count'))} "
            f"high/critical open. {_chase_note(defect_items, 'description')}",
            "- **Commissioning** — "
            f"{_display_count(commissioning.get('recent_pack_count'))} recent "
            f"pack {_plural(_display_count(commissioning.get('recent_pack_count')), 'event')}. "
            f"{_latest_pack_note(pack_events)}",
            "- **Audit** — "
            f"{_display_count(audit.get('recent_event_count'))} recent events. "
            f"{_audit_activity_note(audit_events)}",
            "- **Recommended next actions** — "
            f"{_project_health_actions(rfis, defects, procurement, commissioning)}",
        ]
    )


def _fallback_audit_timeline(context: Mapping[str, Any]) -> str:
    raw_events = context.get("events", [])
    events = [event for event in raw_events if isinstance(event, Mapping)]
    rollback_events = [
        event
        for event in events
        if event.get("event_type") in {"tag_approve", "pack_generate", "rollback"}
    ]
    sequence = "\n".join(
        f"  - {_event_line(event)}" for event in events[:12]
    ) or "  - No audit rows supplied in context."
    rollback = "\n".join(
        f"  - {_event_line(event)}" for event in rollback_events
    ) or "  - None in this filtered timeline."

    return "\n".join(
        [
            "- **Sequence of key events**",
            sequence,
            "- **Rollback-sensitive actions**",
            rollback,
            "- **What to verify next**",
            "  - Confirm the selected filters include the full review period.",
            "  - Re-check any approval or rollback evidence before export.",
            "  - Keep AI drafts advisory; use existing app buttons for saves.",
        ]
    )


def _latest_plan_note(events: Sequence[Mapping[str, Any]]) -> str:
    if not events:
        return "No procurement plan activity in context."
    payload = _as_mapping(events[0].get("payload"))
    count = payload.get("negative_window_count")
    if isinstance(count, int):
        return f"Latest plan shows {count} negative window(s) to review."
    return "Latest plan needs reviewer confirmation for negative windows."


def _latest_pack_note(events: Sequence[Mapping[str, Any]]) -> str:
    if not events:
        return "No commissioning pack activity in context."
    payload = _as_mapping(events[0].get("payload"))
    missing = payload.get("missing_items")
    if isinstance(missing, int):
        return f"Latest pack shows {missing} missing item(s)."
    return "Latest pack should be checked for missing-item flags."


def _chase_note(items: Sequence[Mapping[str, Any]], field: str) -> str:
    labels = [str(item.get(field)) for item in items if item.get(field)]
    if not labels:
        return "No top chase item shown in context."
    return "Top chase: " + "; ".join(labels) + "."


def _audit_activity_note(events: Sequence[Mapping[str, Any]]) -> str:
    types = [str(event.get("event_type")) for event in events if event.get("event_type")]
    if not types:
        return "No recent audit activity in context."
    return "Recent activity includes " + ", ".join(types) + "."


def _project_health_actions(
    rfis: Mapping[str, Any],
    defects: Mapping[str, Any],
    procurement: Mapping[str, Any],
    commissioning: Mapping[str, Any],
) -> str:
    actions: list[str] = []
    if _display_count(defects.get("high_or_critical_open_count")):
        actions.append("expedite high/critical defects")
    if _display_count(rfis.get("overdue_count")):
        actions.append("chase overdue RFIs")
    if _display_count(procurement.get("recent_plan_count")):
        actions.append("review negative cashflow windows")
    if _display_count(commissioning.get("recent_pack_count")):
        actions.append("chase commissioning missing items")
    actions.append("keep AI drafts human-reviewed before saving")
    return "; ".join(actions[:5]) + "."


def _event_line(event: Mapping[str, Any]) -> str:
    event_type = _display_value(event.get("event_type"))
    actor = _display_value(event.get("actor"))
    occurred_at = _display_value(event.get("occurred_at"))
    payload = _as_mapping(event.get("payload"))
    task = payload.get("task")
    suffix = f" ({task})" if task else ""
    return f"{occurred_at}: `{event_type}` by {actor}{suffix}."


def _plural(count: int, noun: str) -> str:
    return noun if count == 1 else f"{noun}s"


def _context_digest_for_task(
    task: AiWorkflowTask,
    context: Mapping[str, Any],
) -> str:
    if task == AiWorkflowTask.PROJECT_HEALTH_SUMMARY:
        project = _as_mapping(context.get("project"))
        register = _as_mapping(context.get("register"))
        tags = _as_mapping(context.get("tags"))
        procurement = _as_mapping(context.get("procurement"))
        rfis = _as_mapping(context.get("rfis"))
        defects = _as_mapping(context.get("defects"))
        commissioning = _as_mapping(context.get("commissioning"))
        audit = _as_mapping(context.get("audit"))
        return "\n".join(
            [
                "Context digest:",
                f"- Project: {_display_value(project.get('name'))} "
                f"({_display_value(project.get('project_id'))}).",
                f"- Register: {_display_count(register.get('count'))} documents; "
                f"{_display_count(register.get('superseded_count'))} superseded.",
                "- Tags: "
                f"{_display_count(tags.get('recent_event_count'))} recent "
                "tag reconcile/approve events.",
                "- Procurement: "
                f"{_display_count(procurement.get('recent_plan_count'))} recent "
                "procurement plan events.",
                f"- RFIs: {_display_count(rfis.get('open_count'))} open; "
                f"{_display_count(rfis.get('overdue_count'))} overdue.",
                f"- Defects: {_display_count(defects.get('open_count'))} open; "
                f"{_display_count(defects.get('high_or_critical_open_count'))} "
                "high/critical open.",
                "- Commissioning: "
                f"{_display_count(commissioning.get('recent_pack_count'))} recent "
                "pack-generation events.",
                f"- Audit: {_display_count(audit.get('recent_event_count'))} "
                "recent events available.",
                "Use these digest counts to ensure every requested section is "
                "answered; use raw Context JSON only for detail."
            ]
        )

    if task == AiWorkflowTask.AUDIT_TIMELINE_EXPLAINER:
        events = context.get("events", [])
        event_rows = [e for e in events if isinstance(e, Mapping)]
        rollback_sensitive = [
            str(e.get("event_type"))
            for e in event_rows
            if e.get("event_type") in {"tag_approve", "pack_generate", "rollback"}
        ]
        present = ", ".join(rollback_sensitive) if rollback_sensitive else "none"
        return "\n".join(
            [
                "Context digest:",
                f"- Events supplied: {len(event_rows)}.",
                f"- Rollback-sensitive event types present: {present}.",
                "- Only tag_approve, pack_generate, and rollback may appear "
                "under Rollback-sensitive actions."
            ]
        )

    if task == AiWorkflowTask.COMPARE_CHANGE_SUMMARY:
        summary = _as_mapping(context.get("summary"))
        equipment_rows = context.get("equipment_airflow_comparison", [])
        row_count = (
            len(equipment_rows)
            if isinstance(equipment_rows, Sequence)
            and not isinstance(equipment_rows, str | bytes)
            else 0
        )
        return "\n".join(
            [
                "Context digest:",
                f"- Metadata changes: {len(summary.get('metadata_changes', []))}.",
                f"- Text diff status: {_display_value(summary.get('text_diff_status'))}.",
                f"- Extracted equipment/airflow rows: {row_count}.",
                "- If equipment rows are supplied, include every row in the "
                "Equipment airflow comparison section, including matches.",
            ]
        )

    return ""


def _final_output_gate(task: AiWorkflowTask) -> str:
    if task in _STRICT_JSON_TASKS:
        return (
            "Final output gate:\n"
            "- Return strict JSON only.\n"
            "- Do not add a greeting, preamble, title, date line, Markdown, "
            "or code fence.\n"
            "- The first non-blank character must match the requested JSON "
            "schema."
        )
    if task == AiWorkflowTask.PROJECT_HEALTH_SUMMARY:
        return (
            "Final output gate:\n"
            "- The response must begin exactly with '- **Register**'.\n"
            "- Use only the eight requested section bullets.\n"
            "- Do not add a title, report heading, date line, greeting, "
            "executive summary, code fence, or generic project overview.\n"
            "- Do not return only 'N/A'; if a section has no data, write "
            "'No activity in context.' inside that section."
        )
    if task == AiWorkflowTask.AUDIT_TIMELINE_EXPLAINER:
        return (
            "Final output gate:\n"
            "- The response must begin exactly with "
            "'- **Sequence of key events**'.\n"
            "- Do not add a title, report heading, greeting, or code fence.\n"
            "- Under Rollback-sensitive actions, list only tag_approve, "
            "pack_generate, or rollback events; write '- None in this "
            "filtered timeline.' when none are present."
        )
    if task == AiWorkflowTask.COMPARE_CHANGE_SUMMARY:
        return (
            "Final output gate:\n"
            "- The response must begin exactly with "
            "'- **Equipment airflow comparison**'.\n"
            "- Include all five requested sections in order.\n"
            "- Do not add a title, report heading, greeting, date line, "
            "or code fence.\n"
            "- Never invent equipment tags or airflow figures; write TBD "
            "when a value is unclear."
        )
    return (
        "Final output gate:\n"
        "- Do not add a greeting, preamble, title, date line, or code fence.\n"
        "- Start directly with the first requested section."
    )


def _return_instruction(task: AiWorkflowTask) -> str:
    if task in _STRICT_JSON_TASKS:
        return (
            "Return strict JSON only. Keep outputs advisory, draft-only, "
            "and ready for human review."
        )
    return (
        "Return Markdown. Keep outputs advisory, draft-only, and ready for "
        "human review."
    )


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _display_count(value: Any) -> int:
    return value if isinstance(value, int) else 0


def _display_value(value: Any) -> str:
    return "TBD" if value is None or value == "" else str(value)


def _context_counts(context: Mapping[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for key, value in context.items():
        name = str(key)
        if value is None:
            counts[name] = 0
        elif isinstance(value, Mapping):
            counts[name] = len(value)
        elif isinstance(value, Sequence) and not isinstance(value, str | bytes):
            counts[name] = len(value)
        else:
            counts[name] = 1
    return counts


def _event_brief(event) -> dict[str, Any]:
    payload = event.payload or {}
    keys = [
        "document_id",
        "compare_id",
        "run_id",
        "pack_id",
        "plan_id",
        "rfi_id",
        "defect_id",
        "task",
        "status",
        "approved_count",
        "missing_items",
        "negative_window_count",
    ]
    return {
        "event_type": event.event_type,
        "actor": event.actor,
        "occurred_at": event.occurred_at.isoformat(),
        "payload": {k: payload[k] for k in keys if k in payload},
    }


def _rfi_brief(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "number": row.get("number"),
        "title": row.get("title"),
        "status": row.get("status"),
        "response_due_date": row.get("response_due_date"),
        "is_overdue": row.get("is_overdue"),
        "related_equipment_tag": row.get("related_equipment_tag"),
        "related_drawing_id": row.get("related_drawing_id"),
    }


def _defect_brief(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "description": row.get("description"),
        "severity": row.get("severity"),
        "status": row.get("status"),
        "target_close_date": row.get("target_close_date"),
        "equipment_tag": row.get("equipment_tag"),
        "location": row.get("location"),
    }
