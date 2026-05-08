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


def _render_page_header() -> None:
    st.markdown(
        """
        <div class="ds-page-head">
          <div>
            <div class="ds-page-kicker">Audit Log</div>
            <h1>Governance event console</h1>
            <div class="ds-page-copy">
              Review the immutable timeline of uploads, approvals, exports,
              rollback-sensitive actions, and local AI assists with reviewer-ready
              context kept close to the raw JSON payload.
            </div>
          </div>
          <div class="ds-page-meta">
            <strong>Read-only ledger</strong><br>
            <span>Filters, detail inspection, and draft-only AI timeline notes.</span>
          </div>
        </div>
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

    Streamlit instantiates the multiselect from `audit_f_types` on the next
    rerun, so we mutate the key here and let the page redraw with the
    preset already applied.
    """
    st.session_state["audit_f_types"] = list(preset_types)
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
        st.session_state["audit_f_types"] = []
        st.session_state["audit_f_actor"] = ""
        st.rerun()

    col_type, col_actor = st.columns([3, 2])
    selected_types = col_type.multiselect(
        "Event type",
        options=_EVENT_TYPE_OPTIONS,
        default=[],
        placeholder="(all event types)",
        key="audit_f_types",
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
            key="audit_f_from",
        )
        date_to = col_to.date_input(
            "To", value=today, format="DD/MM/YYYY", key="audit_f_to"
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
                "Event type": e.event_type,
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


def render() -> None:
    st.header("Audit Log")
    _render_page_header()
    project_id = st.session_state.get("sel_project_id")
    if not project_id:
        st.info("Select or create a project first (Home).", icon="📁")
        return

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
            chosen = next(e for e in events if e.audit_id == selected)
            with st.expander("Payload (JSON)", expanded=True):
                if chosen.event_type == EventType.AI_ASSIST.value:
                    summary = _ai_context_summary(chosen.payload)
                    if summary:
                        st.info(summary)
                st.code(
                    json.dumps(chosen.payload, indent=2, default=str),
                    language="json",
                )
                st.caption(
                    f"audit_id `{chosen.audit_id}` · "
                    f"correlation `{chosen.correlation_id or '—'}`"
                )
                if chosen.event_type == EventType.ROLLBACK.value:
                    st.caption(
                        "Rollback events restore the most recent snapshot. "
                        "The pre-rollback state was preserved as a new snapshot in "
                        "the same `snapshots/` folder so the operation is reversible."
                    )
