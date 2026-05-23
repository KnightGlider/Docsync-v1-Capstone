"""Action Register page — Stage 1 of the Gemma feature brief.

The Action Register is the bridge between document control and scheduling:
revisions, RFIs, defects, and procurement events generate work items, and
this page is where the user reviews / edits / closes them.

AI never writes here automatically. The Compare page hosts an
``AI: action register draft`` panel that proposes a batch; users approve
the subset they want and the existing form (here or there) saves them
through ``action_service``.
"""

from __future__ import annotations

import io as _io
from datetime import date
from datetime import date as _d
from html import escape

import pandas as pd
import streamlit as st

from src import config
from src.domain.enums import ActionPriority, ActionStatus
from src.domain.errors import AppError
from src.domain.models import ActionCreate, ActionPatch
from src.infrastructure.fmt import fmt_date_au, is_overdue
from src.services import action_service, timeline_service
from src.ui._components import (
    get_page_filters,
    navigate_with_prefill,
    render_ask_about_button,
    render_copy_summary,
    render_last_changed,
    render_record_health_strip,
    set_page_filters,
    status_badge,
)
from src.ui._pickers import person_picker

_STATUS_KIND = {
    ActionStatus.OPEN.value: "warning",
    ActionStatus.IN_PROGRESS.value: "info",
    ActionStatus.DONE.value: "success",
    ActionStatus.CANCELLED.value: "muted",
}
_PRIORITY_KIND = {
    ActionPriority.CRITICAL.value: "critical",
    ActionPriority.HIGH.value: "warning",
    ActionPriority.MEDIUM.value: "info",
    ActionPriority.LOW.value: "muted",
}
_PRIORITY_OPTIONS = [p.value for p in ActionPriority]
_STATUS_OPTIONS = [s.value for s in ActionStatus]
_TRADE_OPTIONS = (
    "Mechanical",
    "Electrical",
    "Hydraulic",
    "Fire",
    "Controls/BMS",
    "Commissioning",
    "Procurement",
    "Other",
)
_OPEN_ACTION_STATUSES = {ActionStatus.OPEN.value, ActionStatus.IN_PROGRESS.value}


def _detect_timeline_drift(action: dict, task: dict) -> list[str]:
    """Return user-visible differences between an action and linked task."""
    diffs: list[str] = []
    if (action.get("title") or "").strip() != (task.get("title") or "").strip():
        diffs.append("title")
    action_due = (action.get("due_date") or "")[:10]
    task_end = (task.get("end_date") or "")[:10]
    if action_due and task_end and action_due != task_end:
        diffs.append("due date")
    if (action.get("priority") or "Medium") != (task.get("priority") or "Medium"):
        diffs.append("priority")
    action_trade = action.get("trade") or "Other"
    task_trade = task.get("trade") or "Other"
    if action_trade != task_trade:
        diffs.append("trade")
    return diffs


def _timeline_sync_state(project_id: str, action: dict) -> dict:
    linked_tasks = timeline_service.list_tasks_for_action(project_id, action["action_id"])
    if not linked_tasks:
        return {
            "label": "Not on timeline",
            "kind": "warning",
            "tasks": [],
            "diffs": [],
        }
    diffs = sorted({d for task in linked_tasks for d in _detect_timeline_drift(action, task)})
    if diffs:
        return {
            "label": "Timeline task out of date",
            "kind": "critical",
            "tasks": linked_tasks,
            "diffs": diffs,
        }
    return {"label": "Synced", "kind": "success", "tasks": linked_tasks, "diffs": []}


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _render_page_header() -> None:
    st.markdown(
        """
        <div class="ds-page-head">
          <div class="ds-page-head-body">
            <div class="ds-page-icon">
                <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                    <path d="M13 2L4 14h8l-1 8 9-12h-8Z"/>
                    <path d="M4 14h8" opacity="0.4"/>
                </svg>
            </div>
            <div>
              <div class="ds-page-kicker">Action Register</div>
              <h1>Work item control board</h1>
              <div class="ds-page-copy">
                Convert design changes, RFIs, defects, and procurement impacts into
                owned actions with priority, trade, due date, and source traceability.
              </div>
            </div>
          </div>
          <div class="ds-page-meta">
            <strong>Review before save</strong><br/>
            AI can draft action lists elsewhere, but this register only changes
            through explicit create and update controls.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_panel_title(title: str, detail: str) -> None:
    st.markdown(
        f"""
        <div class="ds-action-title-row">
          <div>
            <h3>{escape(title)}</h3>
            <span>{escape(detail)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_summary(rows: list[dict], sync_by_action: dict[str, dict] | None = None) -> None:
    open_rows = [row for row in rows if row["status"] == ActionStatus.OPEN.value]
    due_rows = [row for row in rows if row.get("due_date")]
    critical = sum(1 for row in rows if row["priority"] == ActionPriority.CRITICAL.value)
    high = sum(1 for row in rows if row["priority"] == ActionPriority.HIGH.value)
    sourced = sum(1 for row in rows if row.get("source_compare_id") or row.get("source_document_id"))
    not_on_timeline = 0
    out_of_date = 0
    if sync_by_action:
        not_on_timeline = sum(
            1 for state in sync_by_action.values() if state["label"] == "Not on timeline"
        )
        out_of_date = sum(
            1
            for state in sync_by_action.values()
            if state["label"] == "Timeline task out of date"
        )
    stats = [
        ("Actions", str(len(rows)), "matching filters", False),
        ("Open", str(len(open_rows)), "active work", bool(open_rows)),
        ("Critical", str(critical), "priority", critical > 0),
        ("High", str(high), "priority", high > 0),
        ("Due dated", str(len(due_rows)), "scheduled", False),
        ("Sourced", str(sourced), "traceable", False),
        ("Not on timeline", str(not_on_timeline), "open actions", not_on_timeline > 0),
        ("Timeline drift", str(out_of_date), "needs review", out_of_date > 0),
    ]
    html = ["<div class='ds-action-summary'>"]
    for label, value, detail, is_risk in stats:
        tone = " risk" if is_risk else ""
        html.append(
            f"<div class='ds-action-stat{tone}'>"
            f"<span>{escape(label)}</span>"
            f"<strong>{escape(value)}</strong>"
            f"<em>{escape(detail)}</em>"
            "</div>"
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def _date_from_iso(raw: str | None) -> date | None:
    return date.fromisoformat(raw) if raw else None


def _fmt_raw_date(raw: str | None) -> str:
    return fmt_date_au(_date_from_iso(raw))


def _urgency_dot(due_date: str | None, status: str) -> str:
    """Return coloured dot emoji based on due date urgency."""
    if status in ("Done", "Closed"):
        return "✅"
    if not due_date:
        return "⚪"
    try:
        diff = (_d.fromisoformat(due_date[:10]) - _d.today()).days
        if diff < 0:
            return "🔴"   # overdue
        elif diff <= 7:
            return "🟡"   # due soon
        elif diff <= 30:
            return "🟢"   # due this month
        return "⚪"
    except Exception:
        return "⚪"


def _create_form(project_id: str) -> None:
    prefill = st.session_state.get("action_create_prefill") or {}
    with st.expander("Create action", expanded=bool(prefill)):
        _render_panel_title(
            "New action workspace",
            "Create reviewed work items with owner, trade, priority, and source context.",
        )
        if prefill:
            st.info(
                "Draft fields were copied from document analysis. Review and "
                "edit before creating the action.",
            )
            if st.button("Clear action draft fields", key="action_prefill_clear"):
                st.session_state.pop("action_create_prefill", None)
                st.rerun()
        from datetime import timedelta
        # Quick set buttons for creation
        st.caption("Quick set due date:")
        col_today, col_week, col_next = st.columns(3)
        if col_today.button("Today", key="due_today_create"):
            st.session_state["actions_create_has_due"] = True
            st.session_state["actions_create_due_date"] = date.today()
            st.rerun()
        if col_week.button("This week", key="due_week_create"):
            today = date.today()
            days_to_friday = (4 - today.weekday()) % 7
            st.session_state["actions_create_has_due"] = True
            st.session_state["actions_create_due_date"] = today + timedelta(days=days_to_friday or 7)
            st.rerun()
        if col_next.button("Next week", key="due_next_create"):
            today = date.today()
            days_to_next_fri = (4 - today.weekday()) % 7 + 7
            st.session_state["actions_create_has_due"] = True
            st.session_state["actions_create_due_date"] = today + timedelta(days=days_to_next_fri)
            st.rerun()

        with st.form("action_create_form", clear_on_submit=True):
            title = st.text_input(
                "Title *",
                value=prefill.get("title", ""),
                placeholder="e.g. Confirm revised AHU duty",
            )
            description = st.text_area(
                "Description (optional)",
                value=prefill.get("description", ""),
                height=120,
                placeholder=(
                    "What needs to happen and why. Reference revision, "
                    "drawing, or equipment if relevant."
                ),
            )
            col_a, col_b, col_c = st.columns(3)
            trade_default = prefill.get("trade")
            trade_index = (
                _TRADE_OPTIONS.index(trade_default)
                if trade_default in _TRADE_OPTIONS
                else 0
            )
            trade = col_a.selectbox(
                "Trade",
                options=_TRADE_OPTIONS,
                index=trade_index,
            )
            priority_default = prefill.get("priority", ActionPriority.MEDIUM.value)
            priority_index = (
                _PRIORITY_OPTIONS.index(priority_default)
                if priority_default in _PRIORITY_OPTIONS
                else _PRIORITY_OPTIONS.index(ActionPriority.MEDIUM.value)
            )
            priority = col_b.selectbox(
                "Priority",
                options=_PRIORITY_OPTIONS,
                index=priority_index,
            )
            status = col_c.selectbox(
                "Status",
                options=_STATUS_OPTIONS,
                index=_STATUS_OPTIONS.index(ActionStatus.OPEN.value),
            )
            col_d, col_e = st.columns(2)
            with col_d:
                assignee = person_picker(
                    project_id,
                    key="act_assignee_picker",
                    label="Assignee (optional)",
                    value=prefill.get("assignee", ""),
                )
            has_due = col_e.checkbox("Set due date", key="actions_create_has_due")
            due_date = (
                col_e.date_input(
                    "Due date",
                    value=st.session_state.get("actions_create_due_date", date.today()),
                    format="DD/MM/YYYY",
                    key="actions_create_due_date"
                )
                if has_due
                else None
            )
            notes = st.text_area(
                "Notes (optional)", value=prefill.get("notes", ""), height=80
            )
            submitted = st.form_submit_button("Create action", type="primary")

        if not submitted:
            return
        try:
            action_id = action_service.create(
                project_id,
                ActionCreate(
                    title=title,
                    description=description or None,
                    trade=trade,
                    priority=priority,
                    status=status,
                    assignee=assignee or None,
                    due_date=due_date,
                    notes=notes or None,
                    source_document_id=prefill.get("source_document_id"),
                ),
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        st.success(f"Created action `{action_id}`.")
        st.session_state.pop("action_create_prefill", None)
        st.rerun()


def _filters_toolbar() -> dict:
    _render_panel_title(
        "Filters",
        "Narrow by status, priority, trade, and assignee without losing the detail panel.",
    )
    prefill = st.session_state.pop("actions_prefill", {}) or {}
    if prefill.get("entity_id"):
        st.session_state["_action_select_target"] = prefill["entity_id"]
    saved = get_page_filters("actions")
    if prefill.get("status_filter"):
        saved = {**saved, "status_filter": prefill["status_filter"]}
        set_page_filters("actions", saved)
    col_c1, col_c2, col_c3 = st.columns(3)
    show_mine = col_c1.checkbox(
        f"Show only mine ({config.settings.default_actor})",
        key="actions_f_mine",
    )
    f_no_owner = col_c2.checkbox("No owner assigned", key="actions_f_no_owner")
    f_orphan = col_c3.checkbox("Not linked to anything", key="actions_f_orphan")

    col_status, col_priority, col_trade, col_assignee = st.columns(4)
    status_options = ("(any)", *_STATUS_OPTIONS)
    status_default = saved.get("status_filter", "(any)")
    status_index = status_options.index(status_default) if status_default in status_options else 0
    status_filter = col_status.selectbox(
        "Status",
        options=status_options,
        index=status_index,
        key="act_status_filter",
    )
    priority_filter = col_priority.selectbox(
        "Priority", options=("(any)", *_PRIORITY_OPTIONS), key="actions_f_priority"
    )
    trade_filter = col_trade.selectbox(
        "Trade", options=("(any)", *_TRADE_OPTIONS), key="actions_f_trade"
    )
    with col_assignee:
        if show_mine:
            st.text_input(
                "Assignee",
                value=config.settings.default_actor,
                disabled=True,
                key="act_owner_filter_mine",
            )
            assignee_filter: str | None = config.settings.default_actor
        else:
            assignee_filter = person_picker(
                st.session_state.get("sel_project_id", ""),
                key="act_owner_filter",
                label="Assignee",
            )
    source_filter = st.radio(
        "Source",
        ["All", "From Compare", "From Document", "Manual"],
        horizontal=True,
        key="actions_source_chip",
    )

    if st.button("✕ Clear filters", key="actions_clear_filters"):
        for k in ["actions_f_mine", "actions_f_no_owner", "actions_f_orphan", "act_status_filter", "actions_f_priority", "actions_f_trade", "act_owner_filter", "actions_source_chip", "act_owner_filter_mine"]:
            st.session_state.pop(k, None)
        set_page_filters("actions", {})
        st.rerun()

    set_page_filters(
        "actions",
        {
            "status_filter": status_filter,
            "source": source_filter,
        },
    )
    return {
        "status_filter": None if status_filter == "(any)" else status_filter,
        "priority_filter": None if priority_filter == "(any)" else priority_filter,
        "trade_filter": None if trade_filter == "(any)" else trade_filter,
        "assignee_filter": assignee_filter or None,
        "source_filter": source_filter,
        "f_no_owner": f_no_owner,
        "f_orphan": f_orphan,
    }


def _rows_to_df(rows: list[dict], sync_by_action: dict[str, dict] | None = None) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    out = []
    for row in rows:
        due_display = _fmt_raw_date(row.get("due_date"))
        dot = _urgency_dot(row.get("due_date"), row["status"])
        due_display = f"{dot} {due_display}" if due_display else dot
        out.append(
            {
                "Title": row["title"],
                "Trade": row.get("trade") or "—",
                "Priority": row["priority"],
                "Status": row["status"],
                "Assignee": row.get("assignee") or "—",
                "Due": due_display,
                "Timeline sync": (
                    sync_by_action.get(row["action_id"], {}).get("label", "Not checked")
                    if sync_by_action
                    else "Not checked"
                ),
                "Source": (
                    f"compare={row['source_compare_id']}"
                    if row.get("source_compare_id")
                    else (
                        f"doc={row['source_document_id']}"
                        if row.get("source_document_id")
                        else "—"
                    )
                ),
                "_id": row["action_id"],
            }
        )
    return pd.DataFrame(out)


def _render_detail(
    project_id: str,
    rows: list[dict],
    sync_by_action: dict[str, dict] | None = None,
) -> None:
    if not rows:
        return
    _render_panel_title("Action detail", "Selected item, context, and update controls.")
    options = {row["action_id"]: row["title"] for row in rows}
    # Pre-select a specific action when navigating from Review Queue deep-link.
    _target = st.session_state.pop("_action_select_target", None)
    if _target and _target in options:
        st.session_state["actions_detail_pick"] = _target
    selected_id = st.selectbox(
        "Select an action to edit",
        options=list(options.keys()),
        format_func=lambda k: options[k],
        key="actions_detail_pick",
    )
    selected = next(r for r in rows if r["action_id"] == selected_id)
    sync_state = (
        sync_by_action.get(selected_id)
        if sync_by_action
        else _timeline_sync_state(project_id, selected)
    )

    with st.container(border=True):
        from src.services import audit_service, links_service
        related = links_service.related_items(project_id, "action", selected_id)
        audit_count = len(audit_service.list_events(project_id, limit=500))
        render_record_health_strip(
            open_issue_count=len([r for r in related.get("defects",[]) if r.get("status") != "Closed"]),
            linked_doc_count=len(related.get("documents",[])),
            linked_action_count=len(related.get("actions",[])),
            audit_event_count=audit_count,
        )
        st.divider()

        col_a, col_b = st.columns([1, 3])
        with col_a:
            status_badge(
                selected["status"],
                _STATUS_KIND.get(selected["status"], "info"),
            )
            status_badge(
                selected["priority"],
                _PRIORITY_KIND.get(selected["priority"], "info"),
            )
            status_badge(sync_state["label"], sync_state["kind"])
        with col_b:
            st.write(f"**{selected['title']}**")
            if selected.get("description"):
                st.write(selected["description"])
            meta_lines = []
            if selected.get("trade"):
                meta_lines.append(f"Trade: `{selected['trade']}`")
            if selected.get("assignee"):
                meta_lines.append(f"Assignee: `{selected['assignee']}`")
            if selected.get("due_date"):
                meta_lines.append(
                    f"Due: {_fmt_raw_date(selected['due_date'])}"
                )
            if selected.get("source_compare_id"):
                meta_lines.append(
                    f"Source compare: `{selected['source_compare_id']}`"
                )
            if selected.get("source_document_id"):
                meta_lines.append(
                    f"Source document: `{selected['source_document_id']}`"
                )
            if meta_lines:
                st.caption(" · ".join(meta_lines))
            if selected.get("notes"):
                st.caption(f"Notes: {selected['notes']}")

            render_last_changed(selected.get("due_date"), selected.get("assignee"))
            render_ask_about_button("action", selected["action_id"], selected.get("title", "this action"))
            render_copy_summary("action", selected)

        if selected.get("source_compare_id"):
            with st.expander("Origin: Compare result", expanded=False):
                cmp_raw = st.session_state.get(f"cmp_last_result_{project_id}")
                if cmp_raw and cmp_raw.get("compare_id") == selected["source_compare_id"]:
                    st.write(
                        f"**Left:** {cmp_raw.get('left_label', '—')} | "
                        f"**Right:** {cmp_raw.get('right_label', '—')}"
                    )
                    st.write(f"**Status:** {cmp_raw.get('diff_status', '—')}")
                else:
                    st.caption(
                        f"Compare ID: `{selected['source_compare_id']}` "
                        "(load Compare page to see full result)"
                    )
                if st.button(
                    "Open in Compare",
                    key=f"action_open_cmp_{selected['action_id']}",
                ):
                    navigate_with_prefill(
                        "Revision Compare",
                        "cmp_prefill",
                        {"compare_id": selected["source_compare_id"]},
                    )
        if selected.get("source_document_id"):
            with st.expander("Origin: Document", expanded=False):
                st.caption(f"Document ID: `{selected['source_document_id']}`")
                if st.button(
                    "Open in Register",
                    key=f"action_open_doc_{selected['action_id']}",
                ):
                    navigate_with_prefill(
                        "Document Register",
                        "register_prefill",
                        {"document_id": selected["source_document_id"]},
                    )
        # Linked Timeline Tasks — show existing links or offer to create one.
        linked_tasks = sync_state["tasks"]
        with st.expander(
            f"Timeline sync: {sync_state['label']} ({len(linked_tasks)} linked)",
            expanded=bool(linked_tasks) or selected["status"] in _OPEN_ACTION_STATUSES,
        ):
            if linked_tasks:
                if sync_state["diffs"]:
                    st.warning(
                        "The linked timeline task may be out of date. Check: "
                        + ", ".join(sync_state["diffs"])
                        + ".",
                        icon="⚠️",
                    )
                for task in linked_tasks:
                    tcol_a, tcol_b = st.columns([3, 1])
                    tcol_a.write(
                        f"📅 **{task['title']}** "
                        f"({task['start_date']} → {task['end_date']}) "
                        f"· {task['status']}"
                    )
                    if tcol_b.button(
                        "Go to Timeline",
                        key=f"action_goto_tl_{task['task_id']}",
                        use_container_width=True,
                    ):
                        navigate_with_prefill(
                            "Project Timeline",
                            "timeline_prefill",
                            {"task_id": task["task_id"]},
                        )
            else:
                st.caption("No timeline task is linked to this action yet.")
                st.markdown("**Preview task to create**")
                st.write(f"Title: `{selected['title']}`")
                st.write(f"Trade: `{selected.get('trade') or 'Other'}`")
                st.write(f"Priority: `{selected.get('priority') or 'Medium'}`")
                st.write(
                    "Due/end date: "
                    f"`{_fmt_raw_date(selected.get('due_date')) or 'Timeline form default'}`"
                )
                st.caption(
                    "Use the existing Create linked timeline task button below "
                    "when you are ready to send this action to the timeline."
                )

        if st.button("Convert to RFI", key=f"action_to_rfi_{selected['action_id']}"):
            navigate_with_prefill(
                "RFIs",
                "rfis_prefill",
                {
                    "subject": selected["title"],
                    "description": selected.get("description") or "",
                    "trade": selected.get("trade") or "",
                },
            )

        action_id = selected["action_id"]
        st.divider()
        if not linked_tasks and st.button(
            "📅 Create linked timeline task from this action",
            key=f"action_to_timeline_{action_id}",
        ):
            navigate_with_prefill("Project Timeline", "timeline_prefill", {
                "source_action_id": action_id,
                "title": selected.get("title",""),
                "priority": selected.get("priority","Medium"),
                "trade": selected.get("trade") or "Other",
                "due_date": selected.get("due_date"),
            })

        _render_patch_panel(project_id, selected)


def _render_kanban(rows: list[dict]) -> None:
    st.caption(
        "ℹ️ Drag-and-drop is not supported — change status using the **Edit** form "
        "below or in the Action detail panel."
    )
    today = date.today()
    closed = (ActionStatus.DONE.value, ActionStatus.CANCELLED.value)
    col_open, col_progress, col_done = st.columns(3)
    buckets = {
        ActionStatus.OPEN.value: col_open,
        ActionStatus.IN_PROGRESS.value: col_progress,
        ActionStatus.DONE.value: col_done,
    }
    for label, col in [
        ("Open", col_open),
        ("In Progress", col_progress),
        ("Done", col_done),
    ]:
        col.markdown(f"**{label}**")
    for action in rows:
        target = buckets.get(action["status"], col_open)
        overdue = is_overdue(
            action.get("due_date"), action["status"], closed_statuses=closed, today=today
        )
        title_prefix = "🔴 " if overdue else ""
        with target:
            with st.container(border=True):
                st.markdown(f"**{title_prefix}{action['title']}**")
                st.caption(
                    f"Due: {_fmt_raw_date(action.get('due_date')) or '—'} · "
                    f"{action.get('assignee') or 'Unassigned'}"
                )
                status_badge(
                    action["priority"],
                    _PRIORITY_KIND.get(action["priority"], "muted"),
                )


def _render_patch_panel(project_id: str, row: dict) -> None:
    action_id = row['action_id']
    from datetime import timedelta

    existing_due = _date_from_iso(row.get("due_date"))
    has_due_key = f"actions_patch_has_due_{action_id}"
    due_key = f"actions_patch_due_{action_id}"

    if has_due_key not in st.session_state:
        st.session_state[has_due_key] = existing_due is not None
    if due_key not in st.session_state:
        st.session_state[due_key] = existing_due or date.today()

    st.caption("Quick set due date:")
    col_today, col_week, col_next = st.columns(3)
    if col_today.button("Today", key=f"due_today_{action_id}"):
        st.session_state[has_due_key] = True
        st.session_state[due_key] = date.today()
        st.rerun()
    if col_week.button("This week", key=f"due_week_{action_id}"):
        today = date.today()
        days_to_friday = (4 - today.weekday()) % 7
        st.session_state[has_due_key] = True
        st.session_state[due_key] = today + timedelta(days=days_to_friday or 7)
        st.rerun()
    if col_next.button("Next week", key=f"due_next_{action_id}"):
        today = date.today()
        days_to_next_fri = (4 - today.weekday()) % 7 + 7
        st.session_state[has_due_key] = True
        st.session_state[due_key] = today + timedelta(days=days_to_next_fri)
        st.rerun()

    with st.form(f"actions_patch_form_{row['action_id']}"):
        _render_panel_title("Update", "Only changed fields are sent to the service.")
        col_a, col_b, col_c = st.columns(3)
        new_status = col_a.selectbox(
            "Status",
            options=_STATUS_OPTIONS,
            index=_STATUS_OPTIONS.index(row["status"]),
            key=f"actions_patch_status_{row['action_id']}",
        )
        new_priority = col_b.selectbox(
            "Priority",
            options=_PRIORITY_OPTIONS,
            index=_PRIORITY_OPTIONS.index(row["priority"]),
            key=f"actions_patch_priority_{row['action_id']}",
        )
        new_trade = col_c.selectbox(
            "Trade",
            options=_TRADE_OPTIONS,
            index=(
                _TRADE_OPTIONS.index(row["trade"])
                if row.get("trade") in _TRADE_OPTIONS
                else _TRADE_OPTIONS.index("Other")
            ),
            key=f"actions_patch_trade_{row['action_id']}",
        )
        col_d, col_e = st.columns(2)
        new_assignee = col_d.text_input(
            "Assignee",
            value=row.get("assignee") or "",
            key=f"actions_patch_assignee_{row['action_id']}",
        )
        has_due = col_e.checkbox(
            "Has due date",
            key=has_due_key,
        )
        new_due = (
            col_e.date_input(
                "Due date",
                format="DD/MM/YYYY",
                key=due_key,
            )
            if has_due
            else None
        )
        new_notes = st.text_area(
            "Notes",
            value=row.get("notes") or "",
            key=f"actions_patch_notes_{row['action_id']}",
            height=80,
        )
        submitted = st.form_submit_button("Save changes", type="primary")

    if not submitted:
        return
    patch_kwargs: dict = {}
    if new_status != row["status"]:
        patch_kwargs["status"] = new_status
    if new_priority != row["priority"]:
        patch_kwargs["priority"] = new_priority
    if new_trade != (row.get("trade") or "Other"):
        patch_kwargs["trade"] = new_trade
    if (new_assignee or None) != (row.get("assignee") or None):
        patch_kwargs["assignee"] = new_assignee or None
    if has_due:
        if new_due is not None and new_due.isoformat() != (row.get("due_date") or ""):
            patch_kwargs["due_date"] = new_due
    elif row.get("due_date"):
        patch_kwargs["due_date"] = None
    if (new_notes or None) != (row.get("notes") or None):
        patch_kwargs["notes"] = new_notes or None

    if not patch_kwargs:
        st.info("No fields changed.", icon="ℹ️")
        return

    try:
        action_service.patch(
            project_id,
            row["action_id"],
            ActionPatch(**patch_kwargs),
            actor=config.settings.default_actor,
        )
    except AppError as exc:
        st.error(exc.message)
        return
    st.success("Action updated.")
    st.rerun()


def render() -> None:
    _render_page_header()
    project_id = _require_project()
    if project_id is None:
        return

    prefill = st.session_state.pop("actions_prefill", {}) or {}
    create_prefill = {}
    for k, v in prefill.items():
        norm_key = k[8:] if k.startswith("prefill_") else k
        create_prefill[norm_key] = v
        create_prefill[k] = v

    if "title" not in create_prefill and "prefill_title" in prefill:
        create_prefill["title"] = prefill["prefill_title"]
    if "description" not in create_prefill and "prefill_description" in prefill:
        create_prefill["description"] = prefill["prefill_description"]
    if "priority" not in create_prefill and "prefill_priority" in prefill:
        create_prefill["priority"] = prefill["prefill_priority"]
    if "trade" not in create_prefill and "prefill_trade" in prefill:
        create_prefill["trade"] = prefill["prefill_trade"]
    if "assignee" not in create_prefill and "prefill_assignee" in prefill:
        create_prefill["assignee"] = prefill["prefill_assignee"]

    if create_prefill:
        st.session_state["action_create_prefill"] = {
            **st.session_state.get("action_create_prefill", {}),
            **create_prefill,
        }

    with st.container(border=True):
        _create_form(project_id)

    with st.container(border=True):
        filters = _filters_toolbar()

    source_filter = filters.pop("source_filter", "All")
    f_no_owner = filters.pop("f_no_owner", False)
    f_orphan = filters.pop("f_orphan", False)
    rows = action_service.list(project_id, **filters)
    if source_filter == "From Compare":
        rows = [row for row in rows if row.get("source_compare_id")]
    elif source_filter == "From Document":
        rows = [row for row in rows if row.get("source_document_id")]
    elif source_filter == "Manual":
        rows = [
            row
            for row in rows
            if not row.get("source_compare_id") and not row.get("source_document_id")
        ]
    if f_no_owner:
        rows = [row for row in rows if not row.get("assignee")]
    if f_orphan:
        rows = [row for row in rows if not row.get("source_compare_id") and not row.get("source_document_id")]
    sync_by_action = {
        row["action_id"]: _timeline_sync_state(project_id, row)
        for row in rows
    }
    _render_summary(rows, sync_by_action)
    if not rows:
        st.info(
            "No actions match the current filters. Create one above, or "
            "draft a batch from the Revision Compare page.",
        )
        return

    st.markdown(f"**{len(rows)} action(s)**")
    view = st.radio("View", ["Table", "Kanban"], horizontal=True, key="actions_view_toggle")
    if view == "Kanban":
        _render_kanban(rows)
        return

    df = _rows_to_df(rows, sync_by_action)
    table_col, detail_col = st.columns([1.45, 1])
    with table_col:
        with st.container(border=True):
            _render_panel_title(
                "Action register",
                "Scan owners, priority, due date, and source traceability.",
            )
            st.dataframe(
                df.drop(columns=["_id"]),
                use_container_width=True,
                hide_index=True,
            )
            for action in rows:
                src_cols = st.columns([1, 1, 3])
                if action.get("source_compare_id") and src_cols[0].button(
                    "Compare",
                    key=f"action_src_cmp_{action['action_id']}",
                    use_container_width=True,
                ):
                    navigate_with_prefill(
                        "Revision Compare",
                        "cmp_prefill",
                        {"compare_id": action["source_compare_id"]},
                    )
                if action.get("source_document_id") and src_cols[1].button(
                    "Document",
                    key=f"action_src_doc_{action['action_id']}",
                    use_container_width=True,
                ):
                    navigate_with_prefill(
                        "Document Register",
                        "register_prefill",
                        {"document_id": action["source_document_id"]},
                    )
    with detail_col:
        _render_detail(project_id, rows, sync_by_action)

    with st.expander("Export actions as CSV"):
        if st.button("Generate CSV", key="act_csv_btn"):
            export_rows = [
                {
                    "action_id": r.get("action_id", ""),
                    "title": r.get("title", ""),
                    "priority": r.get("priority", ""),
                    "status": r.get("status", ""),
                    "owner": r.get("assignee", ""),
                    "due_date": r.get("due_date", ""),
                    "area": r.get("area", ""),
                    "trade": r.get("trade", ""),
                    "source_compare_id": r.get("source_compare_id", ""),
                    "source_document_id": r.get("source_document_id", ""),
                }
                for r in rows
            ]
            df_export = pd.DataFrame(export_rows)
            buf = _io.BytesIO()
            df_export.to_csv(buf, index=False)
            st.download_button(
                "Download CSV",
                data=buf.getvalue(),
                file_name=f"actions_{_d.today().isoformat()}.csv",
                mime="text/csv",
                key="act_csv_dl",
            )
