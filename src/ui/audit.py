"""Audit Log page — UI/UX §5.10.

Layout:
  1. Toolbar — filters: event type (multi-select), date range, free-text actor.
  2. Table   — reverse-chronological: Event type · When · Actor · Summary · Corr id.
  3. Row detail expander — full payload (JSON pretty-print).

Rollback actions for tag and commissioning runs live on their respective
pages (Tag Reconciliation / Commissioning Pack), not here. This page is
read-only by design.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, timedelta
from html import escape

import pandas as pd
import streamlit as st

from src.domain.enums import EventType
from src.infrastructure.fmt import fmt_datetime_au
from src.services import ai_workflow_service, audit_service
from src.ui import _ai

_DEFAULT_LIMIT = 200
_EVENT_TYPE_OPTIONS = [e.value for e in EventType]


def _summary_for(event_type: str, payload: dict) -> str:
    """Compact one-line summary so the table doesn't show raw JSON."""
    if not payload:
        return "—"
    if event_type.endswith("_patch") and (
        isinstance(payload.get("before"), dict) or isinstance(payload.get("after"), dict)
    ):
        return _plain_english_diff_summary(payload)
    if event_type == EventType.AI_ASSIST.value:
        return _ai_privacy_label(payload)
    keys_of_interest = (
        "name",                        # project_create
        "filename",                    # document_upload
        "document_id",                 # document_patch
        "compare_id",                  # compare_run / compare_export
        "run_id",                      # tag_reconcile / tag_approve
        "pack_id",                     # pack_generate
        "plan_id",                     # procurement_plan
        "rfi_id",                      # rfi_create / rfi_patch
        "defect_id",                   # defect_create / defect_patch
        "target_run_id",               # rollback
    )
    parts: list[str] = []
    for key in keys_of_interest:
        if key in payload and payload[key] not in (None, ""):
            parts.append(f"{key}={payload[key]}")
    if not parts:
        # Fall back to first 2 scalar fields.
        for k, v in payload.items():
            if isinstance(v, str | int | float | bool):
                parts.append(f"{k}={v}")
                if len(parts) >= 2:
                    break
    return " · ".join(parts) if parts else "—"


_AI_ASSIST_TYPES = [EventType.AI_ASSIST.value]
_APPROVAL_TYPES = [
    EventType.TAG_APPROVE.value,
    EventType.PACK_GENERATE.value,
    EventType.COMPARE_EXPORT.value,
]
_ROLLBACK_TYPES = [EventType.ROLLBACK.value]


_FRIENDLY_SUMMARIES = {
    "rfi_create": lambda p: f"RFI created: {p.get('title','') or p.get('rfi_id','')}",
    "rfi_patch": lambda p: f"RFI updated: status → {p.get('new_status','')}",
    "defect_create": lambda p: f"Defect logged: {str(p.get('description',''))[:60]}",
    "defect_patch": lambda p: f"Defect updated: status → {p.get('new_status','')}",
    "action_create": lambda p: f"Action created: {p.get('title','')}",
    "action_patch": lambda p: f"Action updated: {', '.join(p.get('changes',[]))}",
    "document_upload": lambda p: f"Document uploaded: {p.get('filename','')}",
    "equipment_canonical_set": lambda p: f"Canonical value set: {p.get('equipment_tag','')} {p.get('attribute','')} = {p.get('value','')}",
    "tag_approve": lambda p: f"Tag reconciliation approved: {p.get('approved_count','')} mappings",
    "compare_run": lambda p: "Revision compare run",
    "ai_assist": lambda p: f"AI assisted: {p.get('task','')} ({p.get('model','')})",
    "rollback": lambda p: f"Rollback: {p.get('event_type','')} event {p.get('target_audit_id','')}",
}


def _friendly_summary(event_type: str, payload: dict) -> str:
    fn = _FRIENDLY_SUMMARIES.get(event_type)
    if fn:
        try:
            return fn(payload)
        except Exception:
            pass
    return event_type.replace("_", " ").title()


_FIELD_LABELS = {
    "ai_priority": "AI suggested priority",
    "assignee": "Assignee",
    "description": "Description",
    "due_date": "Due date",
    "filename": "Filename",
    "manual_override": "Manual override",
    "priority": "Priority",
    "review_status": "Review status",
    "status": "Status",
    "stored_path": "Stored file path",
    "title": "Title",
}

_PATH_KEY_RE = re.compile(r"(path|file|folder|directory|uri|url)$", re.IGNORECASE)
_WINDOWS_ABS_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]")
_UNIX_ABS_PATH_RE = re.compile(r"^/(?:home|mnt|tmp|Users|var|opt)/")


def _friendly_field_name(key: str) -> str:
    return _FIELD_LABELS.get(key, key.replace("_", " ").title())


def _looks_like_local_path(key: str, value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    return bool(
        _PATH_KEY_RE.search(key)
        or _WINDOWS_ABS_PATH_RE.match(value)
        or _UNIX_ABS_PATH_RE.match(value)
    )


def _privacy_safe_value(key: str, value: object) -> str:
    if value in (None, ""):
        return "blank"
    if _looks_like_local_path(key, value):
        filename = str(value).replace("\\", "/").rstrip("/").split("/")[-1]
        return f"[local path hidden: {filename or 'folder'}]"
    return _sanitise_payload_display(str(value))


def _diff_rows_for_display(before: dict | None, after: dict | None) -> list[dict[str, str]]:
    all_keys = sorted(set(before or {}) | set(after or {}))
    return [
        {
            "Field": _friendly_field_name(key),
            "Before": _privacy_safe_value(key, (before or {}).get(key)),
            "After": _privacy_safe_value(key, (after or {}).get(key)),
        }
        for key in all_keys
        if (before or {}).get(key) != (after or {}).get(key)
    ]


def _plain_english_diff_summary(payload: dict) -> str:
    before = payload.get("before") if isinstance(payload.get("before"), dict) else {}
    after = payload.get("after") if isinstance(payload.get("after"), dict) else {}
    changed = [
        _friendly_field_name(key)
        for key in sorted(set(before) | set(after))
        if before.get(key) != after.get(key)
    ]
    if not changed:
        return "No field changes recorded."
    if len(changed) == 1:
        return f"Updated {changed[0]}."
    return f"Updated {', '.join(changed[:-1])} and {changed[-1]}."


def _ai_privacy_label(payload: dict) -> str:
    task = payload.get("task") or "AI draft"
    model = payload.get("model") or "model not recorded"
    return (
        f"AI draft generated for {task} using {model}. "
        "Audit stores metadata only, not the prompt or generated answer."
    )


def _ai_privacy_detail(payload: dict) -> str:
    context_keys = payload.get("context_keys") or []
    context_counts = payload.get("context_counts") or {}
    context_count = len(context_keys) or len(context_counts)
    return (
        "Privacy: this audit row records the task name, model, and context counts "
        f"for traceability. It does not store the full prompt, source text, or AI draft. "
        f"Context groups recorded: {context_count}."
    )


def _rollback_impact_preview(payload: dict) -> list[str]:
    target_type = payload.get("event_type") or payload.get("target_event_type") or "the selected event"
    target_id = payload.get("target_audit_id") or payload.get("target_run_id") or payload.get("target_pack_id")
    lines = [
        f"Rollback target: {target_type}" + (f" ({target_id})" if target_id else ""),
        "Expected impact: restores files or records from the latest snapshot captured for that target.",
        "Safety note: the state before rollback is preserved as another snapshot, so reviewers can trace what changed.",
    ]
    snapshot = payload.get("snapshot_path") or payload.get("snapshot_dir")
    if snapshot:
        lines.append(f"Snapshot location: {_privacy_safe_value('snapshot_path', snapshot)}")
    return lines


def _sanitise_payload_display(payload_str: str) -> str:
    """Replace absolute file paths with relative equivalents for display."""
    # First, handle double backslashes (JSON string style)
    cleaned = re.sub(r'[A-Za-z]:\\\\+(?:[^"\\]+\\\\+)*(data|outputs|uploads)\\\\+', r'<project>\\\\\1\\\\', payload_str)
    # Second, handle single backslashes (raw/display string style)
    cleaned = re.sub(r'[A-Za-z]:\\+(?:[^"\\]+\\+)*(data|outputs|uploads)\\+', r'<project>\\\1\\', cleaned)
    # Third, handle Unix style
    cleaned = re.sub(r'/home/[^/]+/[^"]+/(data|outputs|uploads)/', r'<project>/\1/', cleaned)
    return cleaned



def _render_page_header() -> None:
    st.markdown(
        """
        <section class="ds-page-head">
          <div class="ds-page-head-body">
            <div class="ds-page-icon">
                <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                    <path d="M12 2l2.4 5.5h5.6l-4.5 3.5 1.7 5.5L12 13.5l-5.2 3 1.7-5.5L4 7.5h5.6Z"/>
                    <circle cx="12" cy="13.5" r="1.5" opacity="0.5"/>
                    <path d="M12 16v5M9 21h6" opacity="0.4"/>
                </svg>
            </div>
            <div style="flex: 1; min-width: 0;">
              <div class="ds-page-kicker">Audit Log</div>
              <h1>Governance event console</h1>
              <div class="ds-page-copy">
                Review the immutable timeline of uploads, approvals, exports,
                rollback-sensitive actions, and local AI assists with reviewer-ready
                context kept close to the raw JSON payload.
              </div>
            </div>
          </div>
          <aside class="ds-page-meta">
            <strong>Read-only ledger</strong><br>
            <span>Filters, detail inspection, and draft-only AI timeline notes.</span>
          </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_panel_title(title: str, detail: str) -> None:
    st.markdown(
        f"""
        <div class="ds-audit-title-row">
          <div>
            <h3>{escape(title)}</h3>
            <span>{escape(detail)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_summary(events) -> None:
    ai_count = sum(e.event_type == EventType.AI_ASSIST.value for e in events)
    approval_count = sum(e.event_type in _APPROVAL_TYPES for e in events)
    rollback_count = sum(e.event_type in _ROLLBACK_TYPES for e in events)
    actors = {e.actor for e in events if e.actor}
    latest = fmt_datetime_au(events[0].occurred_at) if events else "No events"
    st.markdown(
        f"""
        <div class="ds-audit-summary">
          <div class="ds-audit-stat">
            <span>Filtered events</span>
            <strong>{len(events)}</strong>
            <em>Most recent first</em>
          </div>
          <div class="ds-audit-stat ai">
            <span>AI assists</span>
            <strong>{ai_count}</strong>
            <em>Draft generations</em>
          </div>
          <div class="ds-audit-stat">
            <span>Approvals / exports</span>
            <strong>{approval_count}</strong>
            <em>Governance outputs</em>
          </div>
          <div class="ds-audit-stat risk">
            <span>Rollbacks</span>
            <strong>{rollback_count}</strong>
            <em>Snapshot-sensitive</em>
          </div>
          <div class="ds-audit-stat">
            <span>Actors</span>
            <strong>{len(actors)}</strong>
            <em>{escape(latest)}</em>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _apply_preset(preset_types: list[str]) -> None:
    """Set the Event type multiselect's session state and rerun.

    Streamlit instantiates the multiselect from `audit_event_type_filter` on the next
    rerun, so we mutate the key here and let the page redraw with the
    preset already applied.
    """
    st.session_state["audit_event_type_filter"] = list(preset_types)
    st.rerun()


def _filters_toolbar() -> dict:
    _render_panel_title(
        "Audit filters",
        "Quick presets narrow the table to a common review lens; use the fields below to fine-tune.",
    )
    col_p1, col_p2, col_p3, col_p4 = st.columns(4)
    if col_p1.button(
        "AI assists only",
        key="audit_preset_ai",
        use_container_width=True,
        help=(
            "Show only `ai_assist` audit rows — every successful local-AI "
            "draft generation."
        ),
    ):
        _apply_preset(_AI_ASSIST_TYPES)
    if col_p2.button(
        "Approvals & exports",
        key="audit_preset_approvals",
        use_container_width=True,
        help="tag_approve · pack_generate · compare_export",
    ):
        _apply_preset(_APPROVAL_TYPES)
    if col_p3.button(
        "Rollbacks",
        key="audit_preset_rollbacks",
        use_container_width=True,
        help="Surface every rollback event for governance review.",
    ):
        _apply_preset(_ROLLBACK_TYPES)
    if col_p4.button(
        "Clear filters",
        key="audit_preset_clear",
        use_container_width=True,
        help="Reset event-type filter and actor search.",
    ):
        st.session_state["audit_event_type_filter"] = []
        st.session_state["audit_f_actor"] = ""
        st.session_state.pop("audit_date_from", None)
        st.session_state.pop("audit_date_to", None)
        st.rerun()

    col_type, col_actor = st.columns([3, 2])
    selected_types = col_type.multiselect(
        "Event type",
        options=_EVENT_TYPE_OPTIONS,
        default=[],
        placeholder="(all event types)",
        key="audit_event_type_filter",
    )
    actor = col_actor.text_input(
        "Actor (substring match)", value="", key="audit_f_actor"
    )

    today = date.today()
    col_from, col_to = st.columns(2)
    use_range = st.checkbox(
        "Constrain by date range", value=False, key="audit_f_use_range"
    )
    occurred_after: datetime | None = None
    occurred_before: datetime | None = None
    if use_range:
        date_from = col_from.date_input(
            "From",
            value=today - timedelta(days=30),
            format="DD/MM/YYYY",
            key="audit_date_from",
        )
        date_to = col_to.date_input(
            "To", value=today, format="DD/MM/YYYY", key="audit_date_to"
        )
        if date_from > date_to:
            st.error("'From' must be on or before 'To'.")
        else:
            occurred_after = datetime.combine(
                date_from, datetime.min.time(), tzinfo=UTC
            )
            occurred_before = datetime.combine(
                date_to, datetime.max.time(), tzinfo=UTC
            )
    if st.button("✕ Clear filters", key="audit_clear_filters"):
        for k in (
            "audit_event_type_filter",
            "audit_f_actor",
            "audit_date_from",
            "audit_date_to",
            "audit_f_use_range",
        ):
            st.session_state.pop(k, None)
        from src.ui._components import set_page_filters
        set_page_filters("audit", {})
        st.rerun()

    return {
        "event_types": selected_types or None,
        "actor": actor or None,
        "occurred_after": occurred_after,
        "occurred_before": occurred_before,
    }


def _events_to_df(events) -> pd.DataFrame:
    rows = []
    for e in events:
        rows.append(
            {
                "When": fmt_datetime_au(e.occurred_at),
                "Event type": ("🔴 " if e.event_type in _ROLLBACK_TYPES else "") + e.event_type,
                "Actor": e.actor,
                "Summary": _summary_for(e.event_type, e.payload),
                "Correlation": (e.correlation_id or "")[:12],
                "_audit_id": e.audit_id,
            }
        )
    return pd.DataFrame(rows)


def _ai_context_summary(payload: dict) -> str | None:
    keys = payload.get("context_keys") or []
    counts = payload.get("context_counts") or {}
    if not keys and not counts:
        return None

    ordered = [str(k) for k in keys] if keys else sorted(str(k) for k in counts)
    parts: list[str] = []
    for key in ordered:
        count = counts.get(key)
        parts.append(f"{key} ({count})" if count is not None else key)
    return "Context fed to AI: " + " · ".join(parts)


_ISO_TS_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$"
)


def _payload_for_display(value):
    """Recursively format any ISO-8601 timestamp string into AU locale.

    Leaves all other values untouched. JSON-safe (strings stay strings).
    """
    if isinstance(value, str) and _ISO_TS_RE.match(value):
        try:
            return fmt_datetime_au(value)
        except Exception:
            return value
    if isinstance(value, dict):
        return {k: _payload_for_display(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_payload_for_display(v) for v in value]
    return value


def render() -> None:
    _render_page_header()
    project_id = st.session_state.get("sel_project_id")
    if not project_id:
        st.info("Select or create a project first (Home).", icon="📁")
        return

    # Reset filter widget state when the selected project changes — otherwise
    # a preset like "AI Assists" applied on project A persists into project B
    # and shows an empty table with no explanation (test report N-01).
    last_pid = st.session_state.get("audit_last_project_id")
    if last_pid != project_id:
        for k in (
            "audit_event_type_filter",
            "audit_f_actor",
            "audit_date_from",
            "audit_date_to",
            "audit_f_use_range",
        ):
            st.session_state.pop(k, None)
        st.session_state["audit_last_project_id"] = project_id

    with st.container(border=True):
        filters = _filters_toolbar()

    events = audit_service.list_events(
        project_id=project_id,
        limit=_DEFAULT_LIMIT,
        event_types=filters["event_types"],
        actor=filters["actor"],
        occurred_after=filters["occurred_after"],
        occurred_before=filters["occurred_before"],
    )

    if not events:
        st.info(
            "No audit events match the current filters. "
            "Reduce the filter scope or perform an action that emits an event.",
            icon="🧾",
        )
        return

    df = _events_to_df(events)
    _render_summary(events)

    # Quick actor filter chips from the loaded event set
    unique_actors = sorted({e.actor for e in events if e.actor})
    if unique_actors:
        st.caption("Quick actor filter:")
        actor_cols = st.columns(min(len(unique_actors), 6))
        for i, actor_name in enumerate(unique_actors[:6]):
            if actor_cols[i].button(actor_name, key=f"audit_actor_chip_{actor_name}", use_container_width=True):
                st.session_state["audit_f_actor"] = actor_name
                st.rerun()

    with st.container(border=True):
        _render_panel_title(
            "Event table",
            f"{len(events)} event(s), reverse chronological. Select a row by audit ID in the detail inspector below.",
        )
        st.dataframe(
            df.drop(columns=["_audit_id"]),
            use_container_width=True,
            hide_index=True,
        )
        if st.button("📥 Export filtered events as CSV", key="audit_export_csv"):
            import io

            import pandas as pd
            rows_to_export = []
            for e in events:
                occurred_str = ""
                if e.occurred_at:
                    if hasattr(e.occurred_at, "isoformat"):
                        occurred_str = e.occurred_at.isoformat()
                    else:
                        occurred_str = str(e.occurred_at)
                rows_to_export.append({
                    "occurred_at": occurred_str,
                    "event_type": e.event_type or "",
                    "actor": e.actor or "",
                    "summary": _friendly_summary(e.event_type or "", e.payload or {}),
                })
            df_export = pd.DataFrame(rows_to_export)
            csv_buf = io.StringIO()
            df_export.to_csv(csv_buf, index=False)
            st.download_button(
                "Download CSV",
                data=csv_buf.getvalue(),
                file_name=f"audit_{project_id}_{date.today().isoformat()}.csv",
                mime="text/csv",
                key="audit_download_csv",
            )

    ai_col, detail_col = st.columns([1, 1])
    with ai_col:
        with st.container(border=True):
            _render_panel_title(
                "AI timeline explainer",
                "Draft-only reviewer narrative based on the currently filtered events.",
            )
            _ai.render_ai_draft(
                project_id=project_id,
                task=ai_workflow_service.AiWorkflowTask.AUDIT_TIMELINE_EXPLAINER,
                context={
                    "filters": filters,
                    "events": [
                        {
                            "audit_id": e.audit_id,
                            "event_type": e.event_type,
                            "actor": e.actor,
                            "occurred_at": e.occurred_at.isoformat(),
                            "payload": e.payload,
                            "correlation_id": e.correlation_id,
                        }
                        for e in events[:50]
                    ],
                },
                key=f"ai_audit_timeline_{project_id}",
                title="AI: audit timeline explainer",
                output_label="Editable audit explanation draft",
                helper_text=(
                    "Reads the filtered events above and narrates them for a reviewer "
                    "— useful before signing off a milestone or pre-rollback."
                ),
            )

    # Detail expander — pick by audit_id.
    with detail_col:
        with st.container(border=True):
            _render_panel_title(
                "Event detail",
                "Inspect the selected event payload, correlation ID, and AI context metadata.",
            )
            options = {
                e.audit_id: f"{fmt_datetime_au(e.occurred_at)} · "
                f"{e.event_type} · {e.actor}"
                for e in events
            }
            selected = st.selectbox(
                "Pick an event to inspect its payload",
                options=list(options.keys()),
                format_func=lambda k: options[k],
                key="audit_detail_pick",
            )
            chosen = next((e for e in events if e.audit_id == selected), None)
            if chosen is None:
                st.info(
                    "The previously selected event is no longer in the current filter. "
                    "Select an event above to inspect its payload.",
                    icon="ℹ️",
                )
                return
            summary_str = _friendly_summary(chosen.event_type or "", chosen.payload or {})
            st.markdown(f"**{summary_str}**")
            payload = chosen.payload or {}
            display_payload = _payload_for_display(payload)
            before = display_payload.get("before") if isinstance(display_payload.get("before"), dict) else None
            after = display_payload.get("after") if isinstance(display_payload.get("after"), dict) else None

            if chosen.event_type == EventType.AI_ASSIST.value:
                st.info(_ai_privacy_detail(payload))
                summary = _ai_context_summary(payload)
                if summary:
                    st.info(summary)
            elif before is not None or after is not None:
                st.caption(_plain_english_diff_summary(display_payload))
                diff_rows = _diff_rows_for_display(before, after)
                if diff_rows:
                    st.dataframe(diff_rows, use_container_width=True, hide_index=True)
                else:
                    st.info("This patch event did not record any changed fields.")
                extra = {k: v for k, v in display_payload.items() if k not in ("before", "after")}
                if extra:
                    st.caption(
                        "Other audit metadata is hidden from the main summary when it is technical. "
                        "Open the raw JSON below for the complete record."
                    )
            elif chosen.event_type == EventType.ROLLBACK.value:
                st.warning("Rollback impact preview")
                for line in _rollback_impact_preview(display_payload):
                    st.markdown(f"- {escape(line)}")
            else:
                readable = _summary_for(chosen.event_type or "", display_payload)
                st.caption(readable)

            st.caption(
                f"audit_id `{chosen.audit_id}` · "
                f"correlation `{chosen.correlation_id or '—'}`"
            )
            with st.expander("Raw JSON payload (complete audit record)", expanded=False):
                st.caption(
                    "May include local machine paths or technical identifiers. "
                    "Collapsed by default for privacy; retained for audit traceability."
                )
                payload_str = json.dumps(payload, indent=2, default=str)
                st.code(payload_str, language="json")
