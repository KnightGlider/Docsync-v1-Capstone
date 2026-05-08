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

from datetime import date
from html import escape

import pandas as pd
import streamlit as st

from src import config
from src.domain.enums import ActionPriority, ActionStatus
from src.domain.errors import AppError
from src.domain.models import ActionCreate, ActionPatch
from src.infrastructure.fmt import fmt_date_au
from src.services import action_service
from src.ui._components import status_badge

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
          <div>
            <div class="ds-page-kicker">Action Register</div>
            <h1>Work item control board</h1>
            <div class="ds-page-copy">
              Convert design changes, RFIs, defects, and procurement impacts into
              owned actions with priority, trade, due date, and source traceability.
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


def _render_summary(rows: list[dict]) -> None:
    open_rows = [row for row in rows if row["status"] == ActionStatus.OPEN.value]
    due_rows = [row for row in rows if row.get("due_date")]
    critical = sum(1 for row in rows if row["priority"] == ActionPriority.CRITICAL.value)
    high = sum(1 for row in rows if row["priority"] == ActionPriority.HIGH.value)
    sourced = sum(1 for row in rows if row.get("source_compare_id") or row.get("source_document_id"))
    stats = [
        ("Actions", str(len(rows)), "matching filters", False),
        ("Open", str(len(open_rows)), "active work", bool(open_rows)),
        ("Critical", str(critical), "priority", critical > 0),
        ("High", str(high), "priority", high > 0),
        ("Due dated", str(len(due_rows)), "scheduled", False),
        ("Sourced", str(sourced), "traceable", False),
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
            assignee = col_d.text_input(
                "Assignee (optional)",
                placeholder="Free text — name or role",
            )
            has_due = col_e.checkbox("Set due date", value=False)
            due_date = (
                col_e.date_input("Due date", value=date.today(), format="DD/MM/YYYY")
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
    col_status, col_priority, col_trade, col_assignee = st.columns(4)
    status_filter = col_status.selectbox(
        "Status", options=("(any)", *_STATUS_OPTIONS), key="actions_f_status"
    )
    priority_filter = col_priority.selectbox(
        "Priority", options=("(any)", *_PRIORITY_OPTIONS), key="actions_f_priority"
    )
    trade_filter = col_trade.selectbox(
        "Trade", options=("(any)", *_TRADE_OPTIONS), key="actions_f_trade"
    )
    assignee_filter = col_assignee.text_input(
        "Assignee", placeholder="(any)", key="actions_f_assignee"
    )
    return {
        "status_filter": None if status_filter == "(any)" else status_filter,
        "priority_filter": None if priority_filter == "(any)" else priority_filter,
        "trade_filter": None if trade_filter == "(any)" else trade_filter,
        "assignee_filter": assignee_filter or None,
    }


def _rows_to_df(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    out = []
    for row in rows:
        out.append(
            {
                "Title": row["title"],
                "Trade": row.get("trade") or "—",
                "Priority": row["priority"],
                "Status": row["status"],
                "Assignee": row.get("assignee") or "—",
                "Due": _fmt_raw_date(row.get("due_date")),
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


def _render_detail(project_id: str, rows: list[dict]) -> None:
    if not rows:
        return
    _render_panel_title("Action detail", "Selected item, context, and update controls.")
    options = {row["action_id"]: row["title"] for row in rows}
    selected_id = st.selectbox(
        "Select an action to edit",
        options=list(options.keys()),
        format_func=lambda k: options[k],
        key="actions_detail_pick",
    )
    selected = next(r for r in rows if r["action_id"] == selected_id)

    with st.container(border=True):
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

        _render_patch_panel(project_id, selected)


def _render_patch_panel(project_id: str, row: dict) -> None:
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
        existing_due = _date_from_iso(row.get("due_date"))
        has_due = col_e.checkbox(
            "Has due date",
            value=existing_due is not None,
            key=f"actions_patch_has_due_{row['action_id']}",
        )
        new_due = (
            col_e.date_input(
                "Due date",
                value=existing_due or date.today(),
                format="DD/MM/YYYY",
                key=f"actions_patch_due_{row['action_id']}",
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
    st.header("Action Register")
    _render_page_header()
    project_id = _require_project()
    if project_id is None:
        return

    with st.container(border=True):
        _create_form(project_id)

    with st.container(border=True):
        filters = _filters_toolbar()

    rows = action_service.list(project_id, **filters)
    _render_summary(rows)
    if not rows:
        st.info(
            "No actions match the current filters. Create one above, or "
            "draft a batch from the Revision Compare page.",
        )
        return

    df = _rows_to_df(rows)
    st.markdown(f"**{len(rows)} action(s)**")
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
    with detail_col:
        _render_detail(project_id, rows)
