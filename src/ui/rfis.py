"""RFIs page — UI/UX §5.8."""

from __future__ import annotations

from datetime import date
from html import escape

import pandas as pd
import streamlit as st

from src import config
from src.domain.enums import RfiStatus
from src.domain.errors import AppError
from src.domain.models import RfiCreate, RfiPatch
from src.infrastructure.fmt import fmt_date_au
from src.services import ai_workflow_service, rfi_service
from src.ui import _ai
from src.ui._components import confirm_dialog, status_badge

_STATUS_KIND = {
    RfiStatus.OPEN.value: "warning",
    RfiStatus.IN_PROGRESS.value: "info",
    RfiStatus.ANSWERED.value: "success",
    RfiStatus.CLOSED.value: "success",
}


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
            <div class="ds-page-kicker">RFIs</div>
            <h1>Query control board</h1>
            <div class="ds-page-copy">
              Raise, triage, and close RFIs with due-date pressure, linked
              equipment or drawing context, and a draft-only AI query assistant.
            </div>
          </div>
          <div class="ds-page-meta">
            <strong>Human-owned register</strong><br/>
            AI drafts text only; status changes and close actions stay explicit.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_panel_title(title: str, detail: str) -> None:
    st.markdown(
        f"""
        <div class="ds-rfi-title-row">
          <div>
            <h3>{escape(title)}</h3>
            <span>{escape(detail)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_summary(
    all_rows: list[dict],
    open_rows: list[dict],
    overdue_rows: list[dict],
    closed_rows: list[dict],
) -> None:
    answered = sum(1 for row in all_rows if row["status"] == RfiStatus.ANSWERED.value)
    linked = sum(
        1
        for row in all_rows
        if row.get("related_equipment_tag") or row.get("related_drawing_id")
    )
    stats = [
        ("Open", str(len(open_rows)), "active RFIs", bool(open_rows)),
        ("Overdue", str(len(overdue_rows)), "needs chase", bool(overdue_rows)),
        ("Answered", str(answered), "ready to close", False),
        ("Closed", str(len(closed_rows)), "resolved", False),
        ("Linked", str(linked), "tag/drawing refs", False),
    ]
    html = ["<div class='ds-rfi-summary'>"]
    for label, value, detail, is_risk in stats:
        tone = " risk" if is_risk and label == "Overdue" else ""
        html.append(
            f"<div class='ds-rfi-stat{tone}'>"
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
    prefill = st.session_state.get("rfi_create_prefill") or {}
    with st.expander("Create RFI", expanded=bool(prefill)):
        _render_panel_title(
            "New RFI workspace",
            "Draft the query, review source context, then create the row manually.",
        )
        if prefill:
            st.info(
                "Draft fields were copied from document analysis. Review and "
                "edit before creating the RFI.",
            )
            if st.button("Clear RFI draft fields", key="rfi_prefill_clear"):
                st.session_state.pop("rfi_create_prefill", None)
                st.rerun()
        _ai.render_ai_draft(
            project_id=project_id,
            task=ai_workflow_service.AiWorkflowTask.RFI_DRAFT,
            context_builder=lambda: ai_workflow_service.build_project_snapshot(
                project_id
            ),
            key=f"ai_rfi_draft_{project_id}",
            title="AI: RFI draft",
            output_label="Editable RFI query draft",
            helper_text=(
                "Returns one Title + Query + References block. Copy the parts "
                "you want into the form below — the AI never assigns RFI "
                "numbers or saves the row itself."
            ),
        )
        with st.form("rfi_create_form", clear_on_submit=False):
            col_a, col_b = st.columns([1, 2])
            number = col_a.text_input("Number (optional)", placeholder="RFI-001")
            title = col_b.text_input("Title *", value=prefill.get("title", ""))

            col_c, col_d, col_e = st.columns(3)
            raised_date = col_c.date_input(
                "Raised date", value=date.today(), format="DD/MM/YYYY"
            )
            has_due = col_d.checkbox("Set response due date", value=True)
            response_due_date = (
                col_d.date_input(
                    "Response due date", value=date.today(), format="DD/MM/YYYY"
                )
                if has_due
                else None
            )
            raised_by = col_e.text_input("Raised by (optional)")

            col_f, col_g = st.columns(2)
            related_drawing_id = col_f.text_input(
                "Related drawing id (optional)",
                value=prefill.get("related_drawing_id", ""),
                placeholder="doc_...",
            )
            related_equipment_tag = col_g.text_input(
                "Related equipment tag (optional)",
                placeholder="AHU-L03-01",
            )
            query_text = st.text_area(
                "Query text (optional)",
                value=prefill.get("query_text", ""),
                height=120,
            )
            submitted = st.form_submit_button("Create RFI", type="primary")

        if not submitted:
            return
        try:
            rfi_id = rfi_service.create(
                project_id,
                RfiCreate(
                    number=number or None,
                    title=title,
                    raised_date=raised_date,
                    raised_by=raised_by or None,
                    query_text=query_text or None,
                    related_drawing_id=related_drawing_id or None,
                    related_equipment_tag=related_equipment_tag or None,
                    response_due_date=response_due_date,
                ),
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        st.success(f"Created RFI `{rfi_id}`.")
        st.session_state.pop("rfi_create_prefill", None)
        st.rerun()


def _rows_to_df(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    out = []
    for row in rows:
        related = row.get("related_equipment_tag") or row.get("related_drawing_id")
        out.append(
            {
                "#": row.get("number") or row["rfi_id"],
                "Title": row["title"],
                "Raised": _fmt_raw_date(row.get("raised_date")),
                "Due": _fmt_raw_date(row.get("response_due_date")),
                "Related": related or "",
                "Status": row["status"],
                "Flag": "OVERDUE" if row.get("is_overdue") else "",
                "_id": row["rfi_id"],
            }
        )
    return pd.DataFrame(out)


def _render_status_update(project_id: str, row: dict, key_scope: str) -> None:
    if row["status"] == RfiStatus.CLOSED.value:
        return
    _render_panel_title("Status", "Move the RFI through the response workflow.")
    current = row["status"]
    options = [
        RfiStatus.OPEN.value,
        RfiStatus.IN_PROGRESS.value,
        RfiStatus.ANSWERED.value,
    ]
    status_pick = st.selectbox(
        "Set status",
        options=options,
        index=options.index(current) if current in options else 0,
        key=f"rfi_status_{key_scope}_{row['rfi_id']}",
    )
    if st.button(
        "Update status",
        key=f"rfi_status_save_{key_scope}_{row['rfi_id']}",
    ):
        if status_pick == current:
            st.info("Status is unchanged.")
            return
        try:
            rfi_service.patch(
                project_id,
                row["rfi_id"],
                RfiPatch(status=status_pick),
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        st.success("Status updated.")
        st.rerun()


def _render_close_panel(project_id: str, row: dict, key_scope: str) -> None:
    if row["status"] == RfiStatus.CLOSED.value:
        return
    _render_panel_title("Close RFI", "Close only after the response has been reviewed.")
    col_a, col_b = st.columns(2)
    closed_date = col_a.date_input(
        "Closed date",
        value=date.today(),
        format="DD/MM/YYYY",
        key=f"rfi_closed_date_{key_scope}_{row['rfi_id']}",
    )
    closed_by = col_b.text_input(
        "Closed by",
        value=config.settings.default_actor,
        key=f"rfi_closed_by_{key_scope}_{row['rfi_id']}",
    )
    key_prefix = f"rfi_close_{key_scope}_{row['rfi_id']}"
    if confirm_dialog(
        "Close RFI",
        "This will move the RFI to the Closed tab.",
        key_prefix,
    ):
        try:
            rfi_service.patch(
                project_id,
                row["rfi_id"],
                RfiPatch(
                    status=RfiStatus.CLOSED.value,
                    closed_date=closed_date,
                    closed_by=closed_by,
                ),
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        st.session_state[f"{key_prefix}_intent"] = False
        st.success("RFI closed.")
        st.rerun()


def _render_detail(project_id: str, rows: list[dict], key: str) -> None:
    if not rows:
        st.caption("No RFIs in this view.")
        return
    labels = {
        r["rfi_id"]: f"{r.get('number') or r['rfi_id']} · {r['title']}"
        for r in rows
    }
    picked = st.selectbox(
        "Inspect RFI",
        options=list(labels.keys()),
        format_func=lambda k: labels[k],
        key=f"rfi_pick_{key}",
    )
    row = next(r for r in rows if r["rfi_id"] == picked)
    with st.container(border=True):
        _render_panel_title("RFI detail", "Selected query, links, and close controls.")
        col_status, col_due = st.columns([1, 3])
        with col_status:
            status_badge(row["status"], _STATUS_KIND.get(row["status"], "info"))
            if row.get("is_overdue"):
                status_badge("OVERDUE", "critical")
        col_due.write(f"**Due:** {_fmt_raw_date(row.get('response_due_date'))}")
        st.write(row.get("query_text") or "No query text recorded.")
        if row.get("related_equipment_tag"):
            st.caption(f"Equipment tag: `{row['related_equipment_tag']}`")
        if row.get("related_drawing_id"):
            st.caption(f"Drawing id: `{row['related_drawing_id']}`")
        _render_status_update(project_id, row, key)
        _render_close_panel(project_id, row, key)


def _render_tab(project_id: str, rows: list[dict], key: str) -> None:
    df = _rows_to_df(rows)
    table_col, detail_col = st.columns([1.45, 1])
    with table_col:
        with st.container(border=True):
            _render_panel_title(
                "RFI register",
                "Compact list for scanning due dates, links, status, and overdue flags.",
            )
            if not df.empty:
                st.dataframe(
                    df.drop(columns=["_id"]),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption("No RFIs in this view.")
    with detail_col:
        _render_detail(project_id, rows, key)


def render() -> None:
    st.header("RFIs")
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return

    with st.container(border=True):
        _create_form(project_id)

    try:
        all_rows = rfi_service.list(project_id)
        overdue_rows = rfi_service.list(project_id, only_overdue=True)
    except AppError as exc:
        st.error(exc.message)
        return

    open_rows = [r for r in all_rows if r["status"] != RfiStatus.CLOSED.value]
    closed_rows = [r for r in all_rows if r["status"] == RfiStatus.CLOSED.value]
    _render_summary(all_rows, open_rows, overdue_rows, closed_rows)

    tab_open, tab_overdue, tab_closed = st.tabs(["Open", "Overdue", "Closed"])
    with tab_open:
        _render_tab(project_id, open_rows, "open")
    with tab_overdue:
        _render_tab(project_id, overdue_rows, "overdue")
    with tab_closed:
        _render_tab(project_id, closed_rows, "closed")
