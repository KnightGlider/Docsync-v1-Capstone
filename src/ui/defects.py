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
from src.ui._components import (
    confirm_dialog,
    empty_state,
    navigate_with_prefill,
    push_undo,
    render_back_breadcrumb,
    render_related_items_panel,
    render_saved_views_toolbar,
    render_undo_toast,
    status_badge,
    render_last_changed,
    render_copy_summary,
    render_ask_about_button,
)
from src.ui._components import get_page_filters, set_page_filters
from src.ui._pickers import equipment_tag_picker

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
        <section class="ds-page-head">
          <div class="ds-page-head-body">
            <div class="ds-page-icon">
                <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                    <path d="M10.3 3.5l-8 13.9A2 2 0 0 0 4 20h16a2 2 0 0 0 1.7-3.1L13.7 3a2 2 0 0 0-3.4.5Z"/>
                    <path d="M12 9v5M12 17v.5" stroke-width="2" stroke-linecap="round"/>
                </svg>
            </div>
            <div style="flex: 1; min-width: 0;">
              <div class="ds-page-kicker">Defects</div>
              <h1>Punch-list control board</h1>
              <div class="ds-page-copy">
                Capture site defects, track severity and close targets, attach
                evidence, and draft resolution notes without bypassing review.
              </div>
            </div>
          </div>
          <aside class="ds-page-meta">
            <strong>Evidence first</strong><br/>
            Photos stay managed in the project folder; close actions remain
            explicit and auditable.
          </aside>
        </section>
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
    prefill = st.session_state.get("defect_create_prefill") or {}
    with st.expander("Create defect", expanded=bool(prefill)):
        _render_panel_title(
            "New defect workspace",
            "Record the defect, optional photo evidence, and target close date.",
        )
        with st.form("defect_create_form", clear_on_submit=False):
            photo = st.file_uploader(
                "Photo (optional - drag or tap to attach)",
                type=["jpg", "jpeg", "png", "webp"],
                key="defect_photo_upload",
            )
            if photo:
                st.image(photo, width=300, caption="Attached photo")
            col_a, col_b = st.columns(2)
            location = col_a.text_input("Location (optional)")
            with col_b:
                equipment_tag = equipment_tag_picker(
                    project_id,
                    key="def_equip_tag_picker",
                    label="Equipment tag (optional)",
                    value=prefill.get("equipment_tag", ""),
                )
            description = st.text_area(
                "Description *",
                value=prefill.get("title", ""),
                height=120,
            )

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
        st.session_state.pop("defect_create_prefill", None)
        st.rerun()


def _rows_to_df(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    today = date.today()
    out = []
    for row in rows:
        raw_raised = row.get("raised_date")
        raised_obj = date.fromisoformat(raw_raised) if raw_raised else None
        is_closed = row["status"] == DefectStatus.CLOSED.value
        days_open = (today - raised_obj).days if raised_obj and not is_closed else None
        out.append(
            {
                "Location": row.get("location") or "",
                "Tag": row.get("equipment_tag") or "",
                "Description": row["description"],
                "Severity": row["severity"],
                "Raised": _fmt_raw_date(row.get("raised_date")),
                "Target": _fmt_raw_date(row.get("target_close_date")),
                "Days open": days_open if days_open is not None else "—",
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
        "photo_filename",
        "closed_date",
        "resolution_notes",
    ]
    buf = io.StringIO()
    buf.write("﻿")
    writer = csv.DictWriter(buf, fieldnames=columns)
    writer.writeheader()
    for row in rows:
        export_row = {col: row.get(col) or "" for col in columns}
        export_row["photo_filename"] = (
            Path(row["photo_path"]).name if row.get("photo_path") else ""
        )
        writer.writerow(export_row)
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
        push_undo(
            "Closed defect",
            lambda did=row["defect_id"], prev=row["status"]: defect_service.patch(
                project_id,
                did,
                DefectPatch(status=prev),
                actor=config.settings.default_actor,
            ),
        )
        st.session_state[f"{key_prefix}_intent"] = False
        st.success("Defect closed.")
        if st.button("→ Back to open defects", key=f"defect_back_open_{row['defect_id']}"):
            set_page_filters("defects", {"filter": "All"})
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
    # Pre-select a specific defect when navigating from Review Queue deep-link.
    _target = st.session_state.pop("_defect_select_target", None)
    if _target and _target in labels:
        if st.button("→ Back to open defects", key=f"defect_back_open_{row['defect_id']}"):
            set_page_filters("defects", {"filter": "All"})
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
    # Pre-select a specific defect when navigating from Review Queue deep-link.
    _target = st.session_state.pop("_defect_select_target", None)
    if _target and _target in labels:
        st.session_state[f"defect_pick_{key}"] = _target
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
            render_last_changed(row.get("closed_date") or row.get("raised_date"), row.get("location"))
            if row.get("equipment_tag"):
                st.caption(f"Equipment tag: `{row['equipment_tag']}`")
            if row.get("location"):
                st.caption(f"Location: {row['location']}")
            if row.get("resolution_notes"):
                st.caption(f"Resolution: {row['resolution_notes']}")
        if row.get("equipment_tag"):
            if st.button(
                "+ Linked RFI",
                key=f"def_rfi_{row['defect_id']}",
                use_container_width=True,
            ):
                navigate_with_prefill(
                    "RFIs",
                    "rfi_create_prefill",
                    {
                        "title": f"RFI linked to defect {row['defect_id']}",
                        "query_text": (
                            f"Defect: {row.get('description', '')}. "
                            f"Equipment: {row.get('equipment_tag') or '—'}."
                        ),
                        "related_equipment_tag": row.get("equipment_tag"),
                    },
                )
        if row.get("status") not in ("Closed",):
            col_act1, col_act2 = st.columns(2)
            with col_act1:
                if st.button(
                    "Create rectification action",
                    key=f"def_rectify_{row['defect_id']}",
                    use_container_width=True,
                ):
                    navigate_with_prefill(
                        "Action Register",
                        "actions_prefill",
                        {
                            "title": f"Rectify defect {row['defect_id']}",
                            "description": f"Rectification action for defect {row['defect_id']}: {row.get('description', '')}",
                            "trade": row.get("trade", "") or "",
                        },
                    )
            with col_act2:
                if st.button(
                    "Create clarifying RFI",
                    key=f"def_clarify_{row['defect_id']}",
                    use_container_width=True,
                ):
                    navigate_with_prefill(
                        "RFIs",
                        "rfis_prefill",
                        {
                            "subject": f"Clarification: Defect {row['defect_id']}",
                            "description": f"Clarifying RFI for defect {row['defect_id']}: {row.get('description', '')}",
                            "trade": row.get("trade", "") or "",
                        },
                    )
            if st.button(
                "Raise RFI from this defect",
                key=f"def_to_rfi_{row['defect_id']}",
            ):
                navigate_with_prefill(
                    "RFIs",
                    "rfis_prefill",
                    {
                        "subject": f"Defect: {row.get('description', row['defect_id'])[:80]}",
                        "description": (
                            f"Raised from defect {row['defect_id']}. "
                            f"{row.get('description', '')}"
                        )[:500],
                        "trade": row.get("trade", ""),
                    },
                )
        if row["status"] != DefectStatus.CLOSED.value:
            with st.popover("Close with note"):
                note = st.text_area(
                    "Resolution note",
                    key=f"defect_inline_note_{row['defect_id']}",
                )
                if st.button(
                    "Confirm close",
                    key=f"defect_inline_close_{row['defect_id']}",
                    type="primary",
                ):
                    try:
                        defect_service.patch(
                            project_id,
                            row["defect_id"],
                            DefectPatch(
                                status=DefectStatus.CLOSED.value,
                                closed_date=date.today(),
                                resolution_notes=note or None,
                            ),
                            actor=config.settings.default_actor,
                        )
                    except AppError as exc:
                        st.error(exc.message)
                        return
                    st.success("Defect closed.")
                    st.rerun()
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
        render_related_items_panel(project_id, "defect", row["defect_id"])
        st.divider()
        render_copy_summary("defect", row)
        render_ask_about_button("defect", row["defect_id"], row.get("description", "this defect")[:60])


def _filter_rows(rows: list[dict]) -> list[dict]:
    # Defensive dedup keyed by defect_id — pins down any duplicate-row
    # reports (test report N-05) regardless of upstream cause. Cheap;
    # `rows` is at most a few hundred items per project.
    seen: set[str] = set()
    deduped: list[dict] = []
    for r in rows:
        did = r.get("defect_id")
        if did and did not in seen:
            seen.add(did)
            deduped.append(r)
    rows = deduped

    prefill = st.session_state.pop("defects_prefill", {}) or {}
    if prefill.get("entity_id"):
        st.session_state["_defect_select_target"] = prefill["entity_id"]
    saved = get_page_filters("defects")
    if prefill.get("status_filter"):
        saved = {**saved, "filter": "All" if prefill["status_filter"] == "All" else "Critical Open"}
        if prefill["status_filter"] == "Open":
            saved = {**saved, "filter": "All"}
        set_page_filters("defects", saved)

    options = ["All", "Critical Open", "Past Due", "By Trade"]
    default = saved.get("filter", "All")
    if default not in options:
        default = "All"
    filter_val = st.radio(
        "Filter",
        options,
        index=options.index(default),
        horizontal=True,
        key="defects_status_chip",
    )
    if st.button("✕ Clear filters", key="defects_clear_filters"):
        st.session_state.pop("defects_status_chip", None)
        st.session_state.pop("defects_trade_filter", None)
        set_page_filters("defects", {})
        st.rerun()

    trade = None
    if filter_val == "By Trade":
        trades = sorted({row.get("trade") for row in rows if row.get("trade")})
        trade = st.selectbox("Trade", trades or ["(none)"], key="defects_trade_filter")
    set_page_filters("defects", {"filter": filter_val, "trade": trade})
    def _load_saved_defect_filters(filters: dict) -> None:
        st.session_state["defects_status_chip"] = filters.get("filter", "All")
        if filters.get("trade"):
            st.session_state["defects_trade_filter"] = filters["trade"]
        set_page_filters("defects", filters)
        st.rerun()

    render_saved_views_toolbar(
        "defects",
        st.session_state.get("sel_project_id", ""),
        {"filter": filter_val, "trade": trade},
        _load_saved_defect_filters,
    )

    today = date.today()
    if filter_val == "Critical Open":
        return [
            row
            for row in rows
            if row["severity"] == DefectSeverity.CRITICAL.value
            and row["status"] == DefectStatus.OPEN.value
        ]
    if filter_val == "Past Due":
        return [
            row
            for row in rows
            if row["status"] == DefectStatus.OPEN.value
            and (target := _date_from_iso(row.get("target_close_date")))
            and target < today
        ]
    if filter_val == "By Trade" and trade and trade != "(none)":
        return [row for row in rows if row.get("trade") == trade]
    return rows


def _render_grouped_tabs(project_id: str, rows: list[dict]) -> None:
    group_by = st.selectbox(
        "Group by",
        ["None", "Trade", "Area", "Equipment Tag"],
        key="defects_group_by",
    )
    field_map = {
        "Trade": "trade",
        "Area": "location",
        "Equipment Tag": "equipment_tag",
    }
    if group_by == "None":
        _render_tab(project_id, rows, "filtered")
        return
    field = field_map[group_by]
    sorted_rows = sorted(rows, key=lambda row: row.get(field) or "Unassigned")
    group_names = []
    for row in sorted_rows:
        name = row.get(field) or "Unassigned"
        if name not in group_names:
            group_names.append(name)
    for name in group_names:
        group_rows = [row for row in sorted_rows if (row.get(field) or "Unassigned") == name]
        with st.expander(f"{name} ({len(group_rows)})", expanded=True):
            _render_tab(project_id, group_rows, f"{field}_{name}")


def _render_tab(project_id: str, rows: list[dict], key: str) -> None:
    table_col, detail_col = st.columns([1.45, 1])
    with table_col:
        with st.container(border=True):
            _render_panel_title(
                "Defect register",
                "Scan severity, target dates, status, and linked equipment.",
            )
            if rows:
                for row in rows:
                    with st.container(border=True):
                        col_img, col_desc, col_meta = st.columns([1, 4, 2])
                        with col_img:
                            photo_path = row.get("photo_path")
                            if photo_path and Path(photo_path).exists():
                                st.image(photo_path, width=70, caption=None)
                            else:
                                st.markdown("<div style='text-align: center; font-size: 24px; color: #ccc; padding-top: 15px;'>📷</div>", unsafe_allow_html=True)
                        with col_desc:
                            st.markdown(f"**{escape(row.get('description', '')[:100])}**")
                            col_b1, col_b2 = st.columns(2)
                            status_val = row["status"]
                            sev_val = row["severity"]
                            with col_b1:
                                status_badge(status_val, _STATUS_KIND.get(status_val, "info"))
                            with col_b2:
                                status_badge(sev_val, _SEVERITY_KIND.get(sev_val, "info"))
                            
                            meta_parts = []
                            if row.get("location"):
                                meta_parts.append(f"📍 {row['location']}")
                            if row.get("equipment_tag"):
                                meta_parts.append(f"🏷️ `{row['equipment_tag']}`")
                            if meta_parts:
                                st.caption(" • ".join(meta_parts))
                                
                            if st.button("Inspect", key=f"inspect_{row['defect_id']}_{key}"):
                                st.session_state[f"defect_pick_{key}"] = row["defect_id"]
                                st.rerun()
                                
                        with col_meta:
                            raw_raised = row.get("raised_date")
                            raised_obj = date.fromisoformat(raw_raised) if raw_raised else None
                            is_closed = row["status"] == DefectStatus.CLOSED.value
                            today = date.today()
                            days_open = (today - raised_obj).days if raised_obj and not is_closed else None
                            
                            if days_open is not None:
                                st.caption(f"📅 Age: {days_open} days")
                            else:
                                st.caption("📅 Closed")
                            
                            raw_target = row.get("target_close_date")
                            target_obj = date.fromisoformat(raw_target) if raw_target else None
                            is_overdue = False
                            if not is_closed and target_obj and target_obj < today:
                                is_overdue = True
                                
                            if raw_target:
                                target_str = _fmt_raw_date(raw_target)
                                if is_overdue:
                                    st.markdown(f"<span style='color: red; font-weight: bold;'>⚠️ Overdue (Due: {target_str})</span>", unsafe_allow_html=True)
                                else:
                                    st.caption(f"Due: {target_str}")
                                    
                with st.expander("Bulk select visible defects", expanded=False):
                    selected_ids = []
                    for row in rows:
                        if st.checkbox(
                            row.get("description", row["defect_id"])[:80],
                            key=f"sel_defect_{row['defect_id']}",
                        ):
                            selected_ids.append(row["defect_id"])
                    if selected_ids:
                        st.caption(f"{len(selected_ids)} selected")
                        col_ip, col_close, col_clear = st.columns(3)
                        if col_ip.button("Mark In Progress", key="bulk_defect_ip"):
                            defect_service.patch_many(
                                project_id,
                                selected_ids,
                                DefectPatch(status=DefectStatus.IN_PROGRESS.value),
                                actor=config.settings.default_actor,
                            )
                            for did in selected_ids:
                                st.session_state.pop(f"sel_defect_{did}", None)
                            st.toast(f"{len(selected_ids)} defect(s) updated.")
                            st.rerun()
                        if col_close.button("Mark Closed", key="bulk_defect_close"):
                            defect_service.patch_many(
                                project_id,
                                selected_ids,
                                DefectPatch(status=DefectStatus.CLOSED.value),
                                actor=config.settings.default_actor,
                            )
                            for did in selected_ids:
                                st.session_state.pop(f"sel_defect_{did}", None)
                            st.toast(f"{len(selected_ids)} defect(s) closed.")
                            st.rerun()
                        if col_clear.button("Clear selection", key="bulk_defect_clear"):
                            for did in selected_ids:
                                st.session_state.pop(f"sel_defect_{did}", None)
                            st.rerun()
            else:
                empty_state(
                    "!",
                    "No defects logged yet",
                    "Log defects on-site as you find them. Use the create form above to get started.",
                )
    with detail_col:
        _render_detail(project_id, rows, key)


def render() -> None:
    _render_page_header()
    render_undo_toast()
    render_back_breadcrumb()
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

    visible_rows = _filter_rows(all_rows)

    col_count, col_download = st.columns([3, 1])
    col_count.markdown(f"**{len(visible_rows)} defect(s) visible**")
    col_download.download_button(
        "Download CSV",
        data=_csv_export_bytes(visible_rows),
        file_name=f"defects_{project_id}_{date.today():%Y%m%d}.csv",
        mime="text/csv",
        disabled=not visible_rows,
        use_container_width=True,
        key="defect_download_csv",
    )

    _render_grouped_tabs(project_id, visible_rows)
