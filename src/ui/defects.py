"""Defects / punch-list page — UI/UX §5.9."""

from __future__ import annotations

import csv
import io
from datetime import date
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

from src import config
from src.domain.enums import DefectSeverity, DefectStatus
from src.domain.errors import AppError
from src.domain.models import DefectCreate, DefectPatch
from src.infrastructure.file_store import ensure_dir, project_dir
from src.infrastructure.fmt import fmt_date_au
from src.services import ai_workflow_service, defect_service
from src.ui import _ai
from src.ui._components import confirm_dialog, status_badge

_STATUS_KIND = {
    DefectStatus.OPEN.value: "warning",
    DefectStatus.IN_PROGRESS.value: "info",
    DefectStatus.CLOSED.value: "success",
}

_SEVERITY_KIND = {
    DefectSeverity.LOW.value: "muted",
    DefectSeverity.MEDIUM.value: "warning",
    DefectSeverity.HIGH.value: "warning",
    DefectSeverity.CRITICAL.value: "critical",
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
            <div class="ds-page-kicker">Defects</div>
            <h1>Punch-list control board</h1>
            <div class="ds-page-copy">
              Capture site defects, track severity and close targets, attach
              evidence, and draft resolution notes without bypassing review.
            </div>
          </div>
          <div class="ds-page-meta">
            <strong>Evidence first</strong><br/>
            Photos stay managed in the project folder; close actions remain
            explicit and auditable.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_panel_title(title: str, detail: str) -> None:
    st.markdown(
        f"""
        <div class="ds-defect-title-row">
          <div>
            <h3>{escape(title)}</h3>
            <span>{escape(detail)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_summary(all_rows: list[dict], open_rows: list[dict], closed_rows: list[dict]) -> None:
    high_or_critical = sum(
        1
        for row in open_rows
        if row["severity"] in {DefectSeverity.HIGH.value, DefectSeverity.CRITICAL.value}
    )
    with_photos = sum(1 for row in all_rows if row.get("photo_path"))
    linked = sum(1 for row in all_rows if row.get("equipment_tag"))
    stats = [
        ("Total", str(len(all_rows)), "defect(s)", False),
        ("Open", str(len(open_rows)), "active items", bool(open_rows)),
        ("High/Critical", str(high_or_critical), "priority defects", high_or_critical > 0),
        ("Closed", str(len(closed_rows)), "resolved", False),
        ("Photos", str(with_photos), "evidence files", False),
        ("Linked", str(linked), "equipment refs", False),
    ]
    html = ["<div class='ds-defect-summary'>"]
    for label, value, detail, is_risk in stats:
        tone = " risk" if is_risk else ""
        html.append(
            f"<div class='ds-defect-stat{tone}'>"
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


def _stash_upload(project_id: str, uploaded) -> str | None:
    if uploaded is None:
        return None
    incoming = ensure_dir(project_dir(project_id) / "_incoming" / "defects")
    path = incoming / uploaded.name
    path.write_bytes(uploaded.getvalue())
    return path.as_posix()


def _create_form(project_id: str) -> None:
    with st.expander("Create defect", expanded=False):
        _render_panel_title(
            "New defect workspace",
            "Record the defect, optional photo evidence, and target close date.",
        )
        with st.form("defect_create_form", clear_on_submit=False):
            col_a, col_b = st.columns(2)
            location = col_a.text_input("Location (optional)")
            equipment_tag = col_b.text_input(
                "Equipment tag (optional)", placeholder="FCU-L03-12"
            )
            description = st.text_area("Description *", height=120)

            col_c, col_d, col_e = st.columns(3)
            severity = col_c.selectbox(
                "Severity",
                options=[s.value for s in DefectSeverity],
                index=2,
            )
            raised_date = col_d.date_input(
                "Raised date", value=date.today(), format="DD/MM/YYYY"
            )
            has_target = col_e.checkbox("Set target close date", value=True)
            target_close_date = (
                col_e.date_input(
                    "Target close date", value=date.today(), format="DD/MM/YYYY"
                )
                if has_target
                else None
            )
            photo = st.file_uploader(
                "Photo (optional)",
                type=["jpg", "jpeg", "png", "webp"],
                key="defect_photo_upload",
            )
            submitted = st.form_submit_button("Create defect", type="primary")

        if not submitted:
            return
        try:
            photo_path = _stash_upload(project_id, photo)
            defect_id = defect_service.create(
                project_id,
                DefectCreate(
                    location=location or None,
                    equipment_tag=equipment_tag or None,
                    description=description,
                    severity=severity,
                    raised_date=raised_date,
                    target_close_date=target_close_date,
                    photo_path=photo_path,
                ),
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        st.success(f"Created defect `{defect_id}`.")
        st.rerun()


def _rows_to_df(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    out = []
    for row in rows:
        out.append(
            {
                "Location": row.get("location") or "",
                "Tag": row.get("equipment_tag") or "",
                "Description": row["description"],
                "Severity": row["severity"],
                "Raised": _fmt_raw_date(row.get("raised_date")),
                "Target": _fmt_raw_date(row.get("target_close_date")),
                "Status": row["status"],
                "_id": row["defect_id"],
            }
        )
    return pd.DataFrame(out)


def _csv_export_bytes(rows: list[dict]) -> bytes:
    columns = [
        "defect_id",
        "location",
        "equipment_tag",
        "description",
        "severity",
        "raised_date",
        "target_close_date",
        "status",
        "photo_path",
        "closed_date",
        "resolution_notes",
    ]
    buf = io.StringIO()
    buf.write("﻿")
    writer = csv.DictWriter(buf, fieldnames=columns)
    writer.writeheader()
    for row in rows:
        writer.writerow({col: row.get(col) or "" for col in columns})
    return buf.getvalue().encode("utf-8")


def _render_status_update(project_id: str, row: dict) -> None:
    if row["status"] == DefectStatus.CLOSED.value:
        return
    _render_panel_title("Status", "Move the defect into active remediation.")
    current = row["status"]
    options = [DefectStatus.OPEN.value, DefectStatus.IN_PROGRESS.value]
    status_pick = st.selectbox(
        "Set status",
        options=options,
        index=options.index(current) if current in options else 0,
        key=f"defect_status_{row['defect_id']}",
    )
    if st.button("Update status", key=f"defect_status_save_{row['defect_id']}"):
        if status_pick == current:
            st.info("Status is unchanged.")
            return
        try:
            defect_service.patch(
                project_id,
                row["defect_id"],
                DefectPatch(status=status_pick),
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        st.success("Status updated.")
        st.rerun()


def _render_close_panel(project_id: str, row: dict) -> None:
    if row["status"] == DefectStatus.CLOSED.value:
        return
    _render_panel_title("Close defect", "Capture verified resolution before closing.")
    closed_date = st.date_input(
        "Closed date",
        value=date.today(),
        format="DD/MM/YYYY",
        key=f"defect_closed_date_{row['defect_id']}",
    )
    notes = st.text_area(
        "Resolution notes (optional)",
        key=f"defect_resolution_{row['defect_id']}",
    )
    key_prefix = f"defect_close_{row['defect_id']}"
    if confirm_dialog(
        "Close defect",
        "This will move the defect to the Closed tab.",
        key_prefix,
    ):
        try:
            defect_service.patch(
                project_id,
                row["defect_id"],
                DefectPatch(
                    status=DefectStatus.CLOSED.value,
                    closed_date=closed_date,
                    resolution_notes=notes or None,
                ),
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        st.session_state[f"{key_prefix}_intent"] = False
        st.success("Defect closed.")
        st.rerun()


def _render_photo(row: dict) -> None:
    photo_path = row.get("photo_path")
    if not photo_path:
        st.caption("No photo attached.")
        return
    path = Path(photo_path)
    if not path.exists():
        st.caption(f"Photo missing on disk: `{photo_path}`")
        return
    st.image(str(path), width=260)


def _render_detail(project_id: str, rows: list[dict], key: str) -> None:
    if not rows:
        st.caption("No defects in this view.")
        return
    labels = {
        r["defect_id"]: f"{r.get('equipment_tag') or r.get('location') or r['defect_id']} · "
        f"{r['description'][:60]}"
        for r in rows
    }
    picked = st.selectbox(
        "Inspect defect",
        options=list(labels.keys()),
        format_func=lambda k: labels[k],
        key=f"defect_pick_{key}",
    )
    row = next(r for r in rows if r["defect_id"] == picked)
    with st.container(border=True):
        _render_panel_title("Defect detail", "Selected item, evidence, and close workflow.")
        col_a, col_b = st.columns([1, 3])
        with col_a:
            status_badge(row["status"], _STATUS_KIND.get(row["status"], "info"))
            status_badge(
                row["severity"], _SEVERITY_KIND.get(row["severity"], "info")
            )
            _render_photo(row)
        with col_b:
            st.write(row["description"])
            st.write(f"**Raised:** {_fmt_raw_date(row.get('raised_date'))}")
            st.write(f"**Target:** {_fmt_raw_date(row.get('target_close_date'))}")
            if row.get("equipment_tag"):
                st.caption(f"Equipment tag: `{row['equipment_tag']}`")
            if row.get("location"):
                st.caption(f"Location: {row['location']}")
            if row.get("resolution_notes"):
                st.caption(f"Resolution: {row['resolution_notes']}")
        _render_status_update(project_id, row)
        if row["status"] != DefectStatus.CLOSED.value:
            _ai.render_ai_draft(
                project_id=project_id,
                task=ai_workflow_service.AiWorkflowTask.DEFECT_RESOLUTION_DRAFT,
                context_builder=lambda row=row: {
                    "defect": row,
                    "project_snapshot": ai_workflow_service.build_project_snapshot(
                        project_id
                    ),
                },
                key=f"ai_defect_resolution_{row['defect_id']}",
                title="AI: resolution notes draft",
                output_label="Editable resolution-notes draft",
                helper_text=(
                    "Drafts paste-ready resolution notes plus a verification "
                    "check. Save the defect through the close panel below."
                ),
            )
        _render_close_panel(project_id, row)


def _render_tab(project_id: str, rows: list[dict], key: str) -> None:
    df = _rows_to_df(rows)
    table_col, detail_col = st.columns([1.45, 1])
    with table_col:
        with st.container(border=True):
            _render_panel_title(
                "Defect register",
                "Scan severity, target dates, status, and linked equipment.",
            )
            if not df.empty:
                st.dataframe(
                    df.drop(columns=["_id"]),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption("No defects in this view.")
    with detail_col:
        _render_detail(project_id, rows, key)


def render() -> None:
    st.header("Defects")
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return

    with st.container(border=True):
        _create_form(project_id)

    try:
        all_rows = defect_service.list(project_id)
    except AppError as exc:
        st.error(exc.message)
        return

    open_rows = [r for r in all_rows if r["status"] != DefectStatus.CLOSED.value]
    closed_rows = [r for r in all_rows if r["status"] == DefectStatus.CLOSED.value]
    _render_summary(all_rows, open_rows, closed_rows)

    col_count, col_download = st.columns([3, 1])
    col_count.markdown(f"**{len(all_rows)} defect(s)**")
    col_download.download_button(
        "Download CSV",
        data=_csv_export_bytes(all_rows),
        file_name=f"defects_{project_id}_{date.today():%Y%m%d}.csv",
        mime="text/csv",
        disabled=not all_rows,
        use_container_width=True,
        key="defect_download_csv",
    )

    tab_open, tab_closed = st.tabs(["Open", "Closed"])
    with tab_open:
        _render_tab(project_id, open_rows, "open")
    with tab_closed:
        _render_tab(project_id, closed_rows, "closed")
