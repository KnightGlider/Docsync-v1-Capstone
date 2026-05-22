"""Equipment Schedule page — UI/UX §5.7.

Layout:
  1. Toolbar: Import CSV / Add row / Download CSV.
  2. Editable grid (`st.data_editor`, `num_rows="dynamic"`) over current rows.
  3. Save button → `equipment_service.import_schedule(...)` upserts on tag.

Linked-records panel shows RFIs and defects for the selected equipment tag.
Commissioning-pack cross-link remains deferred because packs are keyed by
area/system rather than tag in the current API.
"""

from __future__ import annotations

import csv
import io
from datetime import date
from html import escape
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from src import config
from src.domain.errors import AppError
from src.domain.models import EquipmentItem
from src.infrastructure.equipment_io import read_equipment_csv
from src.infrastructure.fmt import fmt_date_au
from src.services import (
    ai_workflow_service,
    canonical_equipment_service,
    defect_service,
    equipment_service,
    rfi_service,
)
from src.ui import _ai
from src.ui._components import navigate_with_prefill
from src.ui._drawers import show_tag_360

_EDITABLE_COLUMNS = (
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
        <section class="ds-page-head">
          <div class="ds-page-head-body">
            <div class="ds-page-icon">
                <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                    <circle cx="12" cy="12" r="3"/>
                    <path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>
                    <path d="M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>
                    <circle cx="12" cy="12" r="7" opacity="0.20"/>
                </svg>
            </div>
            <div style="flex: 1; min-width: 0;">
              <div class="ds-page-kicker">Equipment Schedule</div>
              <h1>Equipment tag command board</h1>
              <div class="ds-page-copy">
                Maintain HVAC equipment tags, normalize supplier schedules, and
                inspect linked RFIs and defects without leaving the schedule view.
              </div>
            </div>
          </div>
          <aside class="ds-page-meta">
            <strong>Upsert by tag</strong><br/>
            CSV import and grid saves update matching tags while preserving the
            audit trail.
          </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_panel_title(title: str, detail: str) -> None:
    st.markdown(
        f"""
        <div class="ds-equip-title-row">
          <div>
            <h3>{escape(title)}</h3>
            <span>{escape(detail)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_summary(current: list[EquipmentItem]) -> None:
    total_capacity = sum(float(item.capacity_kw or 0) for item in current)
    refrigerant_assets = sum(1 for item in current if item.refrigerant_type)
    missing_model = sum(1 for item in current if not item.model)
    locations = len({item.location for item in current if item.location})
    stats = [
        ("Tags", str(len(current)), "in schedule", False),
        ("Capacity", f"{total_capacity:g} kW", "known load", False),
        ("Refrigerant", str(refrigerant_assets), "tracked assets", False),
        ("Missing model", str(missing_model), "needs cleanup", missing_model > 0),
        ("Locations", str(locations), "site zones", False),
    ]
    html = ["<div class='ds-equip-summary'>"]
    for label, value, detail, is_risk in stats:
        tone = " risk" if is_risk else ""
        html.append(
            f"<div class='ds-equip-stat{tone}'>"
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


def _items_to_df(items: list[EquipmentItem]) -> pd.DataFrame:
    if not items:
        return pd.DataFrame(
            {
                c: pd.Series(
                    dtype=(
                        "float64"
                        if c in {"capacity_kw", "refrigerant_charge_kg"}
                        else "object"
                    )
                )
                for c in _EDITABLE_COLUMNS
            }
        )
    return pd.DataFrame([i.model_dump() for i in items])[list(_EDITABLE_COLUMNS)]


def _df_to_items(df: pd.DataFrame) -> list[EquipmentItem]:
    out: list[EquipmentItem] = []
    for _, row in df.iterrows():
        tag = row.get("tag")
        if pd.isna(tag) or not str(tag).strip():
            continue
        payload: dict = {"tag": str(tag).strip()}
        for col in _EDITABLE_COLUMNS[1:]:
            value = row.get(col)
            if value is None or pd.isna(value):
                continue
            text = str(value).strip()
            if not text:
                continue
            if col in ("capacity_kw", "refrigerant_charge_kg"):
                try:
                    payload[col] = float(text)
                except ValueError:
                    st.warning(
                        f"Skipping non-numeric {col} on tag {tag!r}: {text!r}"
                    )
                    continue
            else:
                payload[col] = text
        try:
            out.append(EquipmentItem(**payload))
        except Exception as exc:  # noqa: BLE001
            st.warning(f"Skipping invalid row for tag {tag!r}: {exc}")
    return out


def _csv_export_bytes(items: list[EquipmentItem]) -> bytes:
    """UTF-8 with BOM (UI/UX §4.5 — Excel-friendly)."""
    buf = io.StringIO()
    buf.write("﻿")
    writer = csv.DictWriter(buf, fieldnames=list(_EDITABLE_COLUMNS))
    writer.writeheader()
    for item in items:
        row = item.model_dump()
        writer.writerow({c: ("" if row.get(c) is None else row[c]) for c in _EDITABLE_COLUMNS})
    return buf.getvalue().encode("utf-8")


def _toolbar(current: list[EquipmentItem]) -> None:
    col_template, col_download, col_note = st.columns([1.15, 1.2, 3])
    col_template.download_button(
        "Download template",
        data=_csv_export_bytes([]),
        file_name="equipment_schedule_template.csv",
        mime="text/csv",
        key="equip_template_dl",
        use_container_width=True,
    )
    col_download.download_button(
        "Download CSV",
        data=_csv_export_bytes(current),
        file_name="equipment_schedule.csv",
        mime="text/csv",
        key="equip_dl",
        disabled=not current,
        use_container_width=True,
    )
    col_note.caption("Required column: `tag`. Header matching is case-insensitive.")


def _render_tag_normalisation_preview(df: pd.DataFrame) -> None:
    """Show a preview of tag normalisation changes before import."""
    from rapidfuzz import fuzz
    issues = []
    for tag in df["tag"].dropna():
        # Check for common issues: lowercase, spaces, mixed separators
        normalised = tag.strip().upper().replace(" ", "-")
        if normalised != tag:
            issues.append({"Original": tag, "Normalised": normalised})
    if not issues:
        return
    st.warning(f"⚠️ {len(issues)} tag(s) will be normalised on import:")
    st.dataframe(issues[:20], use_container_width=True, hide_index=True)
    st.caption("Tags are stored as entered. Normalisation is shown for reference only.")


def _import_csv_panel(project_id: str, current: list[EquipmentItem]) -> None:
    with st.expander("Import equipment CSV", expanded=False):
        uploaded = st.file_uploader(
            "Choose a CSV file",
            type=["csv"],
            key="equip_csv_uploader",
        )
        if uploaded is None:
            st.caption(
                "Required column: `tag`. All other columns optional. "
                "Header matching is case-insensitive."
            )
            return
        # Stash to disk so the CSV reader (which expects a path) can run.
        stash = Path(config.settings.data_dir) / "tmp" / uploaded.name
        stash.parent.mkdir(parents=True, exist_ok=True)
        stash.write_bytes(uploaded.getvalue())
        try:
            items, info = read_equipment_csv(stash)
        except AppError as exc:
            st.error(exc.message)
            return
        st.success(
            f"Parsed {len(items)} row(s) from {uploaded.name}. "
            f"Skipped {len(info['bad_rows'])} blank-tag row(s)."
        )
        if info["unknown_columns"]:
            st.caption(
                "Unknown columns ignored: "
                f"{', '.join(info['unknown_columns'])}"
            )

        # E-3 tag normalisation preview
        if items:
            df_preview = pd.DataFrame([{"tag": item.tag} for item in items])
            _render_tag_normalisation_preview(df_preview)

        if st.button(
            "Import these rows (upsert by tag)",
            type="primary",
            key="equip_csv_apply",
        ):
            try:
                existing_tags = {item.tag for item in current}
                inserted = sum(1 for item in items if item.tag.strip() not in existing_tags)
                updated = sum(1 for item in items if item.tag.strip() in existing_tags)
                skipped = len(info["bad_rows"])

                touched = equipment_service.import_schedule(
                    project_id, items, actor=config.settings.default_actor
                )
                st.success(
                    f"✅ Import complete: {inserted} created, {updated} updated, {skipped} skipped."
                )
                if info["unknown_columns"]:
                    st.warning(f"Unknown columns ignored: {', '.join(info['unknown_columns'])}")
            except AppError as exc:
                st.error(exc.message)
                return
            st.session_state.pop("equip_grid_df", None)
            st.rerun()


def _normalisation_panel(project_id: str, current: list[EquipmentItem]) -> None:
    state_key = "equip_ai_normalisation"
    meta_key = f"{state_key}_meta"

    _render_panel_title(
        "AI normalisation",
        "Map supplier columns to DocSync fields before you edit or import.",
    )
    with st.expander("AI: equipment schedule normalisation", expanded=True):
        st.caption(
            "Compares a supplier schedule against the DocSync equipment fields "
            "and current project tags. Advisory only — import/save remains manual."
        )
        ready = _ai.render_ai_status(compact=True)
        if not ready:
            return

        uploaded = st.file_uploader(
            "Supplier schedule CSV",
            type=["csv"],
            key="equip_norm_uploader",
        )
        pasted = st.text_area(
            "Or paste supplier schedule CSV text",
            key="equip_norm_text",
            height=140,
            placeholder="Tag,Description,Duty,Location\nAHU-01,Supply air unit,...",
        )
        supplier_text = ""
        if uploaded is not None:
            supplier_text = uploaded.getvalue().decode("utf-8-sig", errors="replace")
        elif pasted.strip():
            supplier_text = pasted

        col_gen, col_clear = st.columns([2, 1])
        has_draft = bool(st.session_state.get(state_key))
        run = col_gen.button(
            "Regenerate normalisation"
            if has_draft
            else "Analyse supplier schedule",
            key=f"{state_key}_generate",
            disabled=not supplier_text.strip(),
            use_container_width=True,
        )
        if col_clear.button(
            "Clear",
            key=f"{state_key}_clear",
            disabled=not has_draft,
            use_container_width=True,
        ):
            st.session_state.pop(state_key, None)
            st.session_state.pop(meta_key, None)
            st.rerun()

        if run:
            context = _equipment_normalisation_context(current, supplier_text)
            try:
                with st.spinner(f"Asking {config.settings.local_ai_model}..."):
                    result = ai_workflow_service.equipment_schedule_normalisation(
                        project_id,
                        context,
                        actor=config.settings.default_actor,
                    )
            except AppError as exc:
                st.error(exc.message)
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected local AI error: {exc}")
                return
            parsed = ai_workflow_service.parse_equipment_schedule_normalisation(
                result.content
            )
            st.session_state[state_key] = parsed
            st.session_state[meta_key] = {
                "model": result.model,
                "audit_id": result.audit_id,
            }
            st.toast(
                "Normalisation draft generated. Review before editing/importing."
            )

        parsed = st.session_state.get(state_key)
        if not parsed:
            st.caption(
                "Upload or paste a supplier schedule, then generate an advisory "
                "mapping. Nothing is imported automatically."
            )
            return

        meta = st.session_state.get(meta_key) or {}
        if meta:
            st.caption(
                "Draft-only AI assist recorded (no records or files saved): "
                f"model `{meta.get('model', '—')}` · audit "
                f"`{meta.get('audit_id', '—')}`"
            )

        mappings = parsed.get("column_mappings") or []
        matches = parsed.get("equipment_matches") or []
        if mappings:
            st.markdown("**Suggested column mappings**")
            st.dataframe(mappings, use_container_width=True, hide_index=True)
        if matches:
            st.markdown("**Suggested equipment matches**")
            st.dataframe(matches, use_container_width=True, hide_index=True)
        _render_bullets(
            "Unmatched supplier rows", parsed.get("unmatched_supplier_rows") or []
        )
        _render_bullets(
            "Normalisation notes", parsed.get("normalisation_notes") or []
        )
        st.json(parsed, expanded=False)


def _equipment_normalisation_context(
    current: list[EquipmentItem],
    supplier_text: str,
) -> dict[str, Any]:
    columns: list[str] = []
    rows: list[dict[str, str]] = []
    try:
        reader = csv.DictReader(io.StringIO(supplier_text))
        columns = list(reader.fieldnames or [])
        for idx, row in enumerate(reader):
            if idx >= 40:
                break
            rows.append(
                {str(k): str(v or "").strip() for k, v in row.items() if k}
            )
    except csv.Error:
        rows = []

    return {
        "docsync_fields": list(_EDITABLE_COLUMNS),
        "current_equipment": [
            item.model_dump(exclude_none=True) for item in current[:100]
        ],
        "supplier_columns": columns,
        "supplier_rows": rows,
        "supplier_text_preview": supplier_text[:6000],
    }


def _render_bullets(label: str, values: list[str]) -> None:
    if not values:
        return
    st.markdown(f"**{label}**")
    for value in values:
        st.markdown(f"- {value}")


def _grid_editor(project_id: str, current: list[EquipmentItem]) -> None:
    _render_panel_title(
        f"Equipment rows ({len(current)})",
        "Editable register with stable tag identity and row hover scan path.",
    )
    df = st.session_state.get("equip_grid_df")
    if df is None:
        df = _items_to_df(current)
        st.session_state["equip_grid_df"] = df

    edited = st.data_editor(
        df,
        num_rows="dynamic",
        use_container_width=True,
        column_config={
            "tag": st.column_config.TextColumn("Tag", required=True),
            "equipment_type": st.column_config.TextColumn("Type"),
            "manufacturer": st.column_config.TextColumn("Manufacturer"),
            "model": st.column_config.TextColumn("Model"),
            "serial_no": st.column_config.TextColumn("Serial #"),
            "location": st.column_config.TextColumn("Location"),
            "duty_description": st.column_config.TextColumn("Duty"),
            "capacity_kw": st.column_config.NumberColumn(
                "Capacity (kW)", min_value=0.0, step=0.5
            ),
            "refrigerant_type": st.column_config.TextColumn("Refrigerant"),
            "refrigerant_charge_kg": st.column_config.NumberColumn(
                "Charge (kg)", min_value=0.0, step=0.1
            ),
        },
        key="equip_grid_editor",
    )
    st.session_state["equip_grid_df"] = edited

    col_save, note_col = st.columns([1.35, 4])
    if col_save.button(
        "Save changes",
        type="primary",
        key="equip_save",
        use_container_width=True,
    ):
        items = _df_to_items(edited)
        try:
            touched = equipment_service.import_schedule(
                project_id, items, actor=config.settings.default_actor
            )
        except AppError as exc:
            st.error(exc.message)
            return
        st.success(f"Saved {touched} row(s).")
        st.session_state.pop("equip_grid_df", None)
        st.rerun()
    note_col.caption("Save writes reviewed grid rows only; AI output is advisory.")

    if current:
        st.download_button(
            "Export schedule as CSV",
            data=_csv_export_bytes(current),
            file_name=f"equipment_schedule_{date.today().isoformat()}.csv",
            mime="text/csv",
            key="eq_export_csv",
        )


def _linked_records_panel(
    project_id: str,
    current: list[EquipmentItem],
    conflict_tags: set[str] | None = None,
) -> None:
    if not current:
        return
    _render_panel_title(
        "Linked records",
        "RFIs and defects connected to the selected equipment tag.",
    )
    conflict_tags = conflict_tags or set()
    tag_labels = {
        item.tag: f"Red conflict - {item.tag}" if item.tag in conflict_tags else item.tag
        for item in current
    }
    tag = st.selectbox(
        "Equipment tag",
        options=[item.tag for item in current],
        format_func=lambda value: tag_labels.get(value, value),
        key="equip_linked_tag",
    )
    if tag in conflict_tags:
        st.error("This tag has an open equipment evidence conflict.")
    c1, c2, c3, c4, c5 = st.columns(5)
    if c1.button("+ RFI", key=f"equip_rfi_{tag}", use_container_width=True):
        navigate_with_prefill(
            "RFIs",
            "rfi_create_prefill",
            {
                "title": f"Equipment query: {tag}",
                "related_equipment_tag": tag,
            },
        )
    if c2.button("+ Defect", key=f"equip_def_{tag}", use_container_width=True):
        navigate_with_prefill(
            "Defects",
            "defect_create_prefill",
            {
                "title": f"Defect: {tag}",
                "equipment_tag": tag,
            },
        )
    if c3.button("+ Action", key=f"equip_act_{tag}", use_container_width=True):
        navigate_with_prefill(
            "Action Register",
            "action_create_prefill",
            {
                "title": f"Action: {tag}",
                "description": f"Follow up equipment tag {tag}.",
            },
        )
    if c4.button(
        "🔍",
        key=f"equip_drawer_{tag}",
        help=f"Show everything about {tag}",
        use_container_width=True,
    ):
        show_tag_360(project_id, tag)
    if c5.button(
        "Search docs",
        key=f"eq_search_{tag}",
        use_container_width=True,
    ):
        navigate_with_prefill(
            "Equipment Document Search",
            "eqdoc_prefill",
            {"equipment_tag": tag},
        )
    try:
        rfis = [
            r for r in rfi_service.list(project_id)
            if r.get("related_equipment_tag") == tag
        ]
        defects = [
            d for d in defect_service.list(project_id)
            if d.get("equipment_tag") == tag
        ]
    except AppError as exc:
        st.error(exc.message)
        return

    col_rfi, col_defect = st.columns(2)
    with col_rfi:
        st.caption(f"RFIs ({len(rfis)})")
        if rfis:
            st.dataframe(
                [
                    {
                        "#": r.get("number") or r["rfi_id"],
                        "Title": r["title"],
                        "Status": r["status"],
                        "Due": _fmt_raw_date(r.get("response_due_date")),
                    }
                    for r in rfis
                ],
                hide_index=True,
                use_container_width=True,
            )
        else:
            st.caption("No linked RFIs.")
    with col_defect:
        st.caption(f"Defects ({len(defects)})")
        if defects:
            st.dataframe(
                [
                    {
                        "Location": d.get("location") or "",
                        "Description": d["description"],
                        "Severity": d["severity"],
                        "Status": d["status"],
                    }
                    for d in defects
                ],
                hide_index=True,
                use_container_width=True,
            )
        else:
            st.caption("No linked defects.")


def _render_coverage_gaps(project_id: str) -> None:
    """Cross-reference schedule tags against document facts to show coverage gaps."""
    from src.services import equipment_service, register_service
    from src.persistence.db import get_conn
    import sqlalchemy as sa

    with get_conn() as conn:
        sched_tags = {r[0] for r in conn.execute(
            sa.text("SELECT DISTINCT tag FROM equipment_schedule WHERE project_id=:pid AND tag IS NOT NULL"),
            {"pid": project_id}
        ).fetchall()}
        doc_tags = {r[0] for r in conn.execute(
            sa.text("SELECT DISTINCT equipment_tag FROM equipment_document_facts WHERE project_id=:pid AND equipment_tag IS NOT NULL"),
            {"pid": project_id}
        ).fetchall()}

    in_sched_not_docs = sched_tags - doc_tags
    in_docs_not_sched = doc_tags - sched_tags

    with st.expander(f"📊 Coverage gaps ({len(in_sched_not_docs)+len(in_docs_not_sched)} items)", expanded=False):
        if in_sched_not_docs:
            st.markdown(f"**In schedule but not found in any document ({len(in_sched_not_docs)}):**")
            st.write(", ".join(sorted(in_sched_not_docs)[:20]))
            if st.button("Create action for missing documentation", key="eq_action_missing"):
                from src.services import action_service
                from src.domain.models import ActionCreate
                from src import config
                action_service.create(project_id, ActionCreate(
                    title=f"Locate documents for {len(in_sched_not_docs)} unindexed equipment items",
                    description=f"Equipment in schedule with no document evidence: {', '.join(sorted(in_sched_not_docs)[:10])}",
                    priority="Medium",
                ), actor=config.settings.default_actor)
                st.success("Action created in Action Register.")
        if in_docs_not_sched:
            st.markdown(f"**Found in documents but not in schedule ({len(in_docs_not_sched)}):**")
            st.write(", ".join(sorted(in_docs_not_sched)[:20]))


def render() -> None:
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return

    try:
        current = equipment_service.list_equipment(project_id)
        conflicts = canonical_equipment_service.get_open_conflicts(project_id)
    except AppError as exc:
        st.error(exc.message)
        return
    conflict_tags = {c.equipment_tag for c in conflicts}

    with st.container(border=True):
        _render_panel_title(
            "Schedule controls",
            "Import, export, then review and save the editable schedule.",
        )
        _toolbar(current)
        _import_csv_panel(project_id, current)

    _render_summary(current)

    if current:
        conflict_count = len([item for item in current if item.tag in conflict_tags])
        st.markdown(
            f"**{len(current)}** equipment items · "
            f"{'🔴 ' if conflict_count else ''}"
            f"**{conflict_count}** with open conflicts",
            help="Open conflicts = equipment with disagreeing values across documents",
        )

    grid_col, ai_col = st.columns([1.55, 1])
    with grid_col:
        with st.container(border=True):
            _grid_editor(project_id, current)
    with ai_col:
        with st.container(border=True):
            _normalisation_panel(project_id, current)

    if not current and st.session_state.get("equip_grid_df") is None:
        st.markdown(
            """
            <div class="ds-empty-command">
              <strong>No equipment rows yet.</strong><br/>
              Import a CSV above or add rows in the grid. Every row needs a
              unique tag before it can be saved.
            </div>
            """,
            unsafe_allow_html=True,
        )
    if current:
        with st.container(border=True):
            _linked_records_panel(project_id, current, conflict_tags)
    _render_coverage_gaps(project_id)
