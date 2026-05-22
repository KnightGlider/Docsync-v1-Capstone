"""RFIs page — UI/UX §5.8."""

from __future__ import annotations

from datetime import date, timedelta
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
from src.ui._components import (
    confirm_dialog,
    get_page_filters,
    set_page_filters,
    status_badge,
    render_last_changed,
    render_copy_summary,
    render_ask_about_button,
    render_record_health_strip,
)
from src.ui._pickers import equipment_tag_picker, person_picker

_STATUS_KIND = {
    RfiStatus.OPEN.value: "warning",
    RfiStatus.IN_PROGRESS.value: "info",
    RfiStatus.ANSWERED.value: "success",
    RfiStatus.CLOSED.value: "success",
}


def _rfi_age_label(created_at: str | None) -> str:
    if not created_at:
        return ""
    try:
        dt = date.fromisoformat(created_at[:10])
        days = (date.today() - dt).days
        return f"{days}d open"
    except Exception:  # noqa: BLE001
        return ""


def _is_overdue(due_date: str | None, status: str) -> bool:
    if status in ("Closed", "Answered") or not due_date:
        return False
    try:
        return date.fromisoformat(due_date[:10]) < date.today()
    except Exception:  # noqa: BLE001
        return False


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _render_page_header() -> None:
    st.markdown(
        """
        <section class="ds-page-head">
          <div class="ds-page-head-body">
            <div class="ds-page-icon">
                <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                    <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2Z"/>
                    <path d="M12 8v1M12 12v4" stroke-width="2" stroke-linecap="round"/>
                    <circle cx="12" cy="7.5" r=".8" fill="currentColor" stroke="none" opacity="0.7"/>
                </svg>
            </div>
            <div style="flex: 1; min-width: 0;">
              <div class="ds-page-kicker">RFIs</div>
              <h1>Query control board</h1>
              <div class="ds-page-copy">
                Raise, triage, and close RFIs with due-date pressure, linked
                equipment or drawing context, and a draft-only AI query assistant.
              </div>
            </div>
          </div>
          <aside class="ds-page-meta">
            <strong>Human-owned register</strong><br/>
            AI drafts text only; status changes and close actions stay explicit.
          </aside>
        </section>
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
    _render_panel_title(
        "New RFI workspace",
        "Draft the query, review source context, then create the row manually.",
    )
    if prefill:
        st.info(
            "Draft fields were copied from another workflow. Review and edit "
            "before creating the RFI.",
        )
        if st.button("Clear RFI draft fields", key="rfi_prefill_clear"):
            st.session_state.pop("rfi_create_prefill", None)
            st.rerun()
    with st.expander("AI draft helper", expanded=False):
        if prefill:
            st.caption("Prefilled fields stay editable below; AI output is not saved.")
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
        title = col_b.text_input(
            "Title *",
            value=prefill.get("title") or prefill.get("subject", ""),
        )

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
        with col_e:
            raised_by = person_picker(
                project_id,
                key="rfi_raised_by_picker",
                label="Raised by (optional)",
                value=prefill.get("raised_by", ""),
            )

        col_f, col_g = st.columns(2)
        related_drawing_id = col_f.text_input(
            "Related drawing id (optional)",
            value=prefill.get("related_drawing_id", ""),
            placeholder="doc_...",
        )
        with col_g:
            related_equipment_tag = equipment_tag_picker(
                project_id,
                key="rfi_equip_tag_picker",
                label="Related equipment tag (optional)",
                value=prefill.get("related_equipment_tag", ""),
            )
        query_text = st.text_area(
            "Query text (optional)",
            value=prefill.get("query_text") or prefill.get("description", ""),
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
    today = date.today()
    out = []
    for row in rows:
        related = row.get("related_equipment_tag") or row.get("related_drawing_id")
        raised_obj = _date_from_iso(row.get("raised_date"))
        is_closed = row["status"] == RfiStatus.CLOSED.value
        days_open = (today - raised_obj).days if raised_obj and not is_closed else None
        out.append(
            {
                "#": row.get("number") or row["rfi_id"],
                "Title": row["title"],
                "Raised": _fmt_raw_date(row.get("raised_date")),
                "Due": _fmt_raw_date(row.get("response_due_date")),
                "Days open": days_open if days_open is not None else "—",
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
    with col_b:
        closed_by = person_picker(
            project_id,
            key=f"rfi_closed_by_{key_scope}_{row['rfi_id']}",
            label="Closed by",
            value=config.settings.default_actor,
        )
    
    rfi_id = row["rfi_id"]
    response_summary = st.text_area(
        "Response summary (required to close)*",
        key=f"rfi_close_summary_{key_scope}_{rfi_id}",
        placeholder="Briefly describe the designer's response and any action taken...",
        help="This summary is stored in the audit log and shown in the RFI detail."
    )
    
    if not response_summary.strip():
        st.warning("A response summary is required to close an RFI.")
        st.button("Close RFI", key=f"rfi_close_btn_disabled_{key_scope}_{rfi_id}", disabled=True)
    else:
        key_prefix = f"rfi_close_{key_scope}_{row['rfi_id']}"
        if confirm_dialog(
            "Close RFI",
            "This will move the RFI to the Closed tab.",
            key_prefix,
        ):
            try:
                st.session_state[f"rfi_response_{rfi_id}"] = response_summary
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
            
            # RI-3: Create Action from response button after successful close
            if st.button("➕ Create action from this response", key=f"rfi_create_action_{rfi_id}"):
                from src.ui._components import navigate_with_prefill
                navigate_with_prefill("Action Register", "actions_prefill", {
                    "prefill_title": f"Follow up: {row.get('title','')}",
                    "prefill_description": f"Action from RFI closure: {row.get('title','')}",
                    "prefill_source_document": row.get("rfi_id"),
                })
            
            if st.button("→ Back to open RFIs", key=f"rfi_back_open_{row['rfi_id']}"):
                set_page_filters("rfis", {"status_filter": "Open"})
                st.rerun()
def _render_email_draft(row: dict) -> None:
    if row["status"] == RfiStatus.CLOSED.value:
        return
    if st.button("Draft email", key=f"rfi_email_{row['rfi_id']}"):
        due = _fmt_raw_date(row.get("response_due_date")) or "as soon as possible"
        body = (
            f"Subject: RFI - {row['title']}\n\n"
            "Dear Engineer,\n\n"
            "We raise the following RFI for your response:\n\n"
            f"{row.get('query_text') or row['title']}\n\n"
            f"Please respond by {due}.\n\n"
            "Regards,\n[Your name]"
        )
        st.session_state[f"rfi_email_draft_{row['rfi_id']}"] = body
        st.rerun()

    draft = st.session_state.get(f"rfi_email_draft_{row['rfi_id']}")
    if draft:
        st.text_area(
            "Email draft (copy manually)",
            value=draft,
            height=200,
            key=f"rfi_email_ta_{row['rfi_id']}",
        )


def _render_detail(project_id: str, rows: list[dict], key: str) -> None:
    if not rows:
        st.caption("No RFIs in this view.")
        return
    labels = {
        r["rfi_id"]: f"{r.get('number') or r['rfi_id']} · {r['title']}"
        for r in rows
    }
    # Pre-select a specific RFI when navigating from Review Queue deep-link.
    _target = st.session_state.pop("_rfi_select_target", None)
    if _target and _target in labels:
        st.session_state[f"rfi_pick_{key}"] = _target
    picked = st.selectbox(
        "Inspect RFI",
        options=list(labels.keys()),
        format_func=lambda k: labels[k],
        key=f"rfi_pick_{key}",
    )
    row = next(r for r in rows if r["rfi_id"] == picked)
    with st.container(border=True):
        _render_panel_title("RFI detail", "Selected query, links, and close controls.")
        from src.services import audit_service, links_service
        related = links_service.related_items(project_id, "rfi", row["rfi_id"])
        audit_count = len(audit_service.list_events(project_id, limit=500))
        render_record_health_strip(
            open_issue_count=len([r for r in related.get("defects", []) if r.get("status") != "Closed"]),
            linked_doc_count=len(related.get("documents", [])),
            linked_action_count=len(related.get("actions", [])),
            audit_event_count=audit_count,
        )
        
        subject = row.get("title", row.get("rfi_id", ""))
        if _is_overdue(row.get("response_due_date"), row["status"]):
            st.markdown(
                f'<span style="color:#C0392B;font-weight:bold">{escape(subject)}</span>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(f"**{escape(subject)}**", unsafe_allow_html=True)
        age = _rfi_age_label(row.get("raised_date"))
        if age:
            st.caption(age)
        col_status, col_due = st.columns([1, 3])
        with col_status:
            status_badge(row["status"], _STATUS_KIND.get(row["status"], "info"))
            if row.get("is_overdue"):
                status_badge("OVERDUE", "critical")
        render_last_changed(
            row.get("closed_date") or row.get("raised_date"),
            row.get("closed_by") or row.get("raised_by"),
        )
        col_due.write(f"**Due:** {_fmt_raw_date(row.get('response_due_date'))}")
        
        if row.get("status") not in ("Closed", "Answered") and not row.get("response_due_date"):
            st.warning("⚠️ No response due date set. Set a due date to track this RFI in the Review Queue.")

        st.write(row.get("query_text") or "No query text recorded.")
        if row.get("related_equipment_tag"):
            st.caption(f"Equipment tag: `{row['related_equipment_tag']}`")
        if row.get("related_drawing_id"):
            st.caption(f"Drawing id: `{row['related_drawing_id']}`")

        # Show the response summary note when closed
        rfi_id = row["rfi_id"]
        response_summary = st.session_state.get(f"rfi_response_{rfi_id}")
        if response_summary:
            st.info(f"**Response Summary:**\n{response_summary}")

        # Quick status chips — one-click transitions
        _rfi_status = row["status"]
        _rfi_id = row["rfi_id"]
        _chip_cols = st.columns(3)
        if _rfi_status == "Open" and _chip_cols[0].button(
            "▶ In Progress", key=f"rfi_chip_ip_{_rfi_id}", use_container_width=True
        ):
            try:
                rfi_service.patch_rfi(
                    project_id, _rfi_id,
                    RfiPatch(status="In Progress"),
                    actor=config.settings.default_actor,
                )
                st.rerun()
            except AppError as exc:
                st.error(exc.message)
        if _rfi_status == "In Progress" and _chip_cols[1].button(
            "✅ Answered", key=f"rfi_chip_ans_{_rfi_id}", use_container_width=True
        ):
            try:
                rfi_service.patch_rfi(
                    project_id, _rfi_id,
                    RfiPatch(status="Answered"),
                    actor=config.settings.default_actor,
                )
                st.rerun()
            except AppError as exc:
                st.error(exc.message)
        if _rfi_status not in ("Closed", "Answered") and _chip_cols[2].button(
            "🔒 Close", key=f"rfi_chip_close_{_rfi_id}", use_container_width=True
        ):
            try:
                rfi_service.patch_rfi(
                    project_id, _rfi_id,
                    RfiPatch(
                        status="Closed",
                        closed_date=date.today(),
                        closed_by=config.settings.default_actor,
                    ),
                    actor=config.settings.default_actor,
                )
                st.rerun()
            except AppError as exc:
                st.error(exc.message)

        _render_email_draft(row)
        _render_status_update(project_id, row, key)
        _render_close_panel(project_id, row, key)

        st.divider()
        render_copy_summary("rfi", row)
        render_ask_about_button("rfi", row["rfi_id"], row.get("title", "this RFI"))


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
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return

    prefill = st.session_state.pop("rfis_prefill", {}) or {}
    if prefill.get("entity_id"):
        st.session_state["_rfi_select_target"] = prefill["entity_id"]
    saved_filters = get_page_filters("rfis")
    if prefill.get("status_filter"):
        saved_filters = {**saved_filters, "status_filter": prefill["status_filter"]}
        set_page_filters("rfis", saved_filters)
    create_prefill = {
        key: value
        for key, value in prefill.items()
        if key in {"subject", "description", "trade", "title", "query_text"}
    }
    if create_prefill:
        st.session_state["rfi_create_prefill"] = {
            **st.session_state.get("rfi_create_prefill", {}),
            **create_prefill,
        }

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

    saved = get_page_filters("rfis")
    options = ["All", "Open", "Overdue", "This Week"]
    default = saved.get("status_filter", "Open")
    if default not in options:
        default = "Open"
    status_filter = st.radio(
        "Filter",
        options,
        index=options.index(default),
        horizontal=True,
        key="rfis_status_chip",
    )
    set_page_filters("rfis", {"status_filter": status_filter})

    if st.button("✕ Clear filters", key="rfis_clear_filters"):
        st.session_state.pop("rfis_status_chip", None)
        set_page_filters("rfis", {})
        st.rerun()

    today = date.today()
    if status_filter == "All":
        visible_rows = all_rows
    elif status_filter == "Open":
        visible_rows = open_rows
    elif status_filter == "Overdue":
        visible_rows = overdue_rows
    else:
        week_end = today + timedelta(days=7)
        visible_rows = [
            row
            for row in open_rows
            if (due := _date_from_iso(row.get("response_due_date")))
            and today <= due <= week_end
        ]

    _render_tab(project_id, visible_rows, status_filter.lower().replace(" ", "_"))

    import io as _io

    with st.expander("Export RFI summary as CSV"):
        if st.button("Generate CSV", key="rfi_export_csv_btn"):
            export_rows = [
                {
                    "rfi_id": r.get("rfi_id", ""),
                    "title": r.get("title", ""),
                    "status": r.get("status", ""),
                    "raised_date": r.get("raised_date", ""),
                    "response_due_date": r.get("response_due_date", ""),
                    "raised_by": r.get("raised_by", ""),
                    "is_overdue": r.get("is_overdue", ""),
                    "created_at": r.get("created_at", ""),
                }
                for r in visible_rows
            ]
            df_export = pd.DataFrame(export_rows)
            buf = _io.BytesIO()
            df_export.to_csv(buf, index=False)
            st.download_button(
                "Download CSV",
                data=buf.getvalue(),
                file_name=f"rfis_{date.today().isoformat()}.csv",
                mime="text/csv",
                key="rfi_csv_download",
            )
