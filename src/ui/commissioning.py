"""Commissioning Pack Builder + ITP / Checklist Fill page.

Tabs
----
  📋 Templates     — browse built-in HVAC templates, clone or create custom ones,
                     add / edit / delete checkpoint items.
  ✅ Fill Checklist — create a new fill session from a template, record Pass/Fail/
                     N/A/Comment for every checkpoint, capture measured values.
  📎 Attachments   — upload supporting docs (markups, calibration certs, photos)
                     to a session; delete unwanted uploads.
  📦 Export Pack   — download the filled checklist as a .docx, or download a ZIP
                     archive containing the checklist + all attached documents.
  🔧 Legacy Pack   — original commissioning pack builder (CSV-template → file-copy
                     pipeline) kept for backwards compatibility.
"""

from __future__ import annotations

from datetime import date
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

from src import config
from src.domain.errors import AppError
from src.domain.models import (
    CommissioningPackRequest,
    DocumentFilters,
    PackAttachment,
    RefrigerantRecord,
)
from src.infrastructure.checklist import read_checklist
from src.infrastructure.comm_templates_builtin import (
    CHECKPOINT_CATEGORIES,
    CHECKPOINT_TYPES,
    UPLOAD_CATEGORIES,
)
from src.services import (
    ai_workflow_service,
    canonical_equipment_service,
    citc_service,
    comm_session_service,
    commissioning_service,
    equipment_attachment_service,
    equipment_service,
    register_service,
)
from src.ui import _ai
from src.ui._components import empty_state, navigate_with_prefill, status_badge
from src.ui._drawers import show_tag_360

_TEMPLATE_DIR = Path(config.settings.data_dir) / "templates" / "commissioning"
_REFRIG_TYPES = ("R32", "R410A", "R134a", "R290", "R744 (CO₂)", "Other")

_RESULT_BADGE = {
    "Pass":    ("background:#DCF3E5;color:#246B43", "✅ Pass"),
    "Fail":    ("background:#FBE1DC;color:#9B2D20", "❌ Fail"),
    "N/A":     ("background:#E8ECEF;color:#50606E", "— N/A"),
    "Comment": ("background:#DEEEFF;color:#1A5C8A", "💬 Comment"),
}

_CAT_LABEL = {
    "pre_commissioning": "Pre-Commissioning",
    "mechanical":        "Mechanical",
    "electrical":        "Electrical",
    "controls":          "Controls / BMS",
    "performance":       "Performance",
    "safety":            "Safety",
    "certificates":      "Certificates",
    "general":           "General",
}


# ============================================================= helpers =======

def _render_overview_tab(project_id: str) -> None:
    sessions = comm_session_service.list_sessions(project_id)
    if not sessions:
        st.info("No fill sessions yet. Create one in the Fill Checklist tab.", icon="📋")
        return

    total_sessions = len(sessions)
    complete_sessions = sum(1 for s in sessions if s.get("status") == "complete")
    total_items = sum(s.get("total_items", 0) for s in sessions)
    filled_items = sum(s.get("filled_count", 0) for s in sessions)
    overall_pct = (filled_items / total_items * 100) if total_items else 0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Sessions", total_sessions)
    c2.metric("Complete", f"{complete_sessions}/{total_sessions}")
    c3.metric("Items filled", f"{filled_items}/{total_items}")
    c4.metric("Overall", f"{int(overall_pct)}%")

    st.markdown("#### Session breakdown")
    for s in sessions:
        t = s.get("total_items", 0)
        f = s.get("filled_count", 0)
        pct = int(f / t * 100) if t else 0
        is_complete = s.get("status") == "complete"
        badge = "Complete ✓" if is_complete else f"{pct}% filled"
        kind = "success" if is_complete else ("warning" if pct > 0 else "muted")
        with st.container(border=True):
            col_info, col_badge = st.columns([4, 1])
            with col_info:
                st.markdown(f"**{s.get('area_or_system', '—')}**")
                st.caption(f"Template: {s.get('template_name', '—')}  ·  {f}/{t} filled")
            with col_badge:
                status_badge(badge, kind)
                if st.button(
                    "📋 Duplicate",
                    key=f"dup_sess_{s.get('session_id', '')}",
                    use_container_width=True,
                    help="Copy this session, including answers and reusable uploads, for similar equipment.",
                ):
                    new_name = f"{s.get('area_or_system', 'Session')} (copy)"
                    new_sid = comm_session_service.create_session(
                        project_id=project_id,
                        template_id=s.get("template_id", ""),
                        area_or_system=new_name,
                        technician=s.get("technician") or "",
                        actor=config.settings.default_actor,
                    )
                    copied_results, copied_uploads = _copy_session_payload(
                        s.get("session_id", ""), new_sid
                    )
                    st.success(
                        f"Created duplicate session: {new_name}. "
                        f"Copied {copied_results} answer(s) and {copied_uploads} upload(s)."
                    )
                    st.rerun()


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _badge(text: str, bg: str = "#E8ECEF", fg: str = "#50606E") -> str:
    return (
        f"<span class='ds-badge' style='background:{bg};color:{fg}'>"
        f"{escape(str(text))}</span>"
    )


def _kv(label: str, value: str) -> str:
    return (
        f"<div class='ds-doc-meta-label'>{escape(label)}</div>"
        f"<div class='ds-doc-meta-value'>{escape(str(value))}</div>"
    )


def _result_badge(result_type: str | None) -> str:
    if result_type and result_type in _RESULT_BADGE:
        style, label = _RESULT_BADGE[result_type]
        return f"<span class='ds-badge' style='{style}'>{label}</span>"
    return "<span class='ds-badge' style='background:#FFF1D2;color:#90610C'>⏳ Pending</span>"


def _copy_session_payload(source_session_id: str, target_session_id: str) -> tuple[int, int]:
    """Copy answers and session uploads between sessions with the same template."""
    source = comm_session_service.get_session(source_session_id)
    copied_results = 0
    copied_uploads = 0
    for item in source.get("items", []):
        if item.get("result_type") or item.get("measured_value") or item.get("comment"):
            comm_session_service.save_result(
                session_id=target_session_id,
                item_id=item["item_id"],
                result_type=item.get("result_type"),
                measured_value=item.get("measured_value"),
                comment=item.get("comment"),
            )
            copied_results += 1
    for upload in source.get("uploads", []):
        path = Path(upload.get("stored_path", ""))
        if not path.exists():
            continue
        comm_session_service.upload_attachment(
            session_id=target_session_id,
            filename=upload.get("filename") or path.name,
            file_bytes=path.read_bytes(),
            label=upload.get("label") or "",
            category=upload.get("category") or "other",
            item_id=upload.get("item_id"),
            actor=config.settings.default_actor,
        )
        copied_uploads += 1
    return copied_results, copied_uploads


def _checkpoint_item_options(sess: dict) -> dict[str, str]:
    return {
        item["item_id"]: f"{item['label']} ({_CAT_LABEL.get(item.get('category', ''), item.get('category', ''))})"
        for item in sess.get("items", [])
    }


def _failed_checkpoint_text(sess: dict, item: dict) -> str:
    bits = [
        f"Commissioning failed checkpoint: {item.get('label', '')}.",
        f"Session: {sess.get('area_or_system', '')}.",
        f"Template: {sess.get('template_name', '')}.",
    ]
    if item.get("measured_value"):
        bits.append(f"Measured value: {item['measured_value']}.")
    if item.get("comment"):
        bits.append(f"Comment: {item['comment']}.")
    return " ".join(bits)


# ============================================================= page header ===

def _render_page_header() -> None:
    st.markdown(
        """
        <section class="ds-page-head">
            <div class="ds-page-head-body">
                <div class="ds-page-icon">
                    <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                        <rect x="6" y="2" width="12" height="20" rx="2"/>
                        <path d="M9 2v3h6V2"/>
                        <path d="M9 10l2 2 4-4"/>
                        <path d="M9 15l2 2 4-4"/>
                        <path d="M10 2.5h4" opacity="0.4"/>
                    </svg>
                </div>
                <div>
                    <div class="ds-page-kicker">Handover readiness</div>
                    <h1>Commissioning &amp; ITP Builder</h1>
                    <div class="ds-page-copy">
                        Create and fill commissioning checklists and Inspection &amp; Test Plans
                        from built-in HVAC equipment templates. Record Pass / Fail / N/A for
                        every checkpoint, attach calibration certs and markups, then download
                        a complete signed-off pack.
                    </div>
                </div>
            </div>
            <aside class="ds-page-meta">
                <div class="ds-doc-meta-label">Workflow</div>
                <div class="ds-doc-meta-value">Template → Fill → Attach → Export</div>
            </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )


# ============================================================= TAB: AI Gen ===

def _render_ai_generator_tab(project_id: str) -> None:
    st.markdown("### AI Sheet Generator")
    st.caption("Select equipment to automatically draft functional CITC or ITP sheets.")

    # 1. Gather all tags from equipment schedule.
    schedule = equipment_service.list_equipment(project_id)
    all_tags = sorted({item.tag for item in schedule if item.tag})

    # 2. Gather canonical values to show coverage
    canonical_rows = canonical_equipment_service.get_canonical_values(project_id)
    canonical_tags = set(r.equipment_tag for r in canonical_rows)

    if not all_tags:
        st.info("No equipment tags found. Import an equipment schedule first.")
        return

    # Build multiselect options
    options = {}
    for tag in all_tags:
        if tag in canonical_tags:
            options[tag] = f"{tag}  (✓ Canonical data available)"
        else:
            options[tag] = f"{tag}  (⚠ No canonical data)"

    sel_tags = st.multiselect(
        "Select equipment for commissioning sheets",
        options=all_tags,
        format_func=lambda t: options[t],
        default=[]
    )

    c1, c2 = st.columns(2)

    with c1:
        if st.button("Generate CITC Sheets (DOCX)", type="primary", use_container_width=True, disabled=not sel_tags):
            with st.spinner("Generating CITC..."):
                try:
                    res = citc_service.generate_citc_sheets(project_id, sel_tags)
                    st.session_state[f"ai_citc_result_{project_id}"] = res.model_dump()
                except Exception as e:
                    st.error(f"Failed to generate CITC: {e}")

    with c2:
        if st.button("Generate ITP (DOCX)", type="primary", use_container_width=True, disabled=not sel_tags):
            with st.spinner("Generating ITP..."):
                try:
                    res = citc_service.generate_itp(project_id, sel_tags)
                    st.session_state[f"ai_itp_result_{project_id}"] = res.model_dump()
                except Exception as e:
                    st.error(f"Failed to generate ITP: {e}")

    # Show CITC result if present
    citc_res = st.session_state.get(f"ai_citc_result_{project_id}")
    if citc_res:
        st.success("CITC Sheets generated successfully.")
        _citc_docx_path = citc_res["docx_path"]
        if Path(_citc_docx_path).exists():
            st.download_button(
                label="⬇ Download CITC Sheets (.docx)",
                data=Path(_citc_docx_path).read_bytes(),
                file_name=f"{project_id}_citc.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                key="dl_citc_ai"
            )
        else:
            st.error("Generated file not found — please regenerate.")

        st.markdown("#### Coverage Summary")
        df_cov = pd.DataFrame([
            {
                "Tag": cov["tag"],
                "Template": cov["template_used"],
                "Filled": cov["values_filled"],
                "Missing": cov["values_missing"],
                "Gaps": ", ".join(cov["gap_labels"]) if cov["gap_labels"] else "None"
            }
            for cov in citc_res["coverage"]
        ])
        st.dataframe(df_cov, use_container_width=True, hide_index=True)

        if citc_res["total_values_missing"] > 0:
            st.warning(f"⚠️ {citc_res['total_values_missing']} design values are missing across the generated sheets. Review gaps above.")

        # Stub for Codex
        _ai.render_ai_draft(
            project_id=project_id,
            task="citc_gap_fill", # Task from B1
            context={
                "missing_attributes": ["TODO"],
                "equipment_tag": "TODO",
                "equipment_type": "TODO",
                "design_values_found": {},
                "document_facts_excerpt": [],
                "project_knowledge_excerpt": ""
            },
            key="ai_citc_gap_fill",
            title="AI: CITC Gap Fill",
            output_label="AI Suggestions",
            helper_text="Wait for Codex to implement B1."
        )

    # Show ITP result if present
    itp_res = st.session_state.get(f"ai_itp_result_{project_id}")
    if itp_res:
        st.success("ITP generated successfully.")
        _itp_docx_path = itp_res["docx_path"]
        if Path(_itp_docx_path).exists():
            st.download_button(
                label="⬇ Download ITP (.docx)",
                data=Path(_itp_docx_path).read_bytes(),
                file_name=f"{project_id}_itp.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                key="dl_itp_ai"
            )
        else:
            st.error("Generated file not found — please regenerate.")

        # Stub for Codex
        _ai.render_ai_draft(
            project_id=project_id,
            task="itp_draft", # Task from B2
            context={
                "equipment_list": [],
                "project_name": "TODO",
                "compare_summary_excerpt": "",
                "defect_summary_excerpt": "",
                "project_knowledge_excerpt": ""
            },
            key="ai_itp_draft",
            title="AI: ITP Draft",
            output_label="AI Suggestions",
            helper_text="Wait for Codex to implement B2."
        )

# ============================================================= TAB 1: Templates

def _render_templates_tab(project_id: str) -> None:
    # Seed built-ins if not already present
    comm_session_service.seed_builtin_templates()

    templates = comm_session_service.list_templates(project_id)
    builtin = [t for t in templates if t["is_builtin"]]
    custom = [t for t in templates if not t["is_builtin"]]

    # ---- Create custom template expander ----
    with st.expander("➕ Create custom template", expanded=False):
        c1, c2 = st.columns(2)
        new_name = c1.text_input("Template name", key="ctpl_new_name")
        new_etype = c2.text_input("Equipment type (e.g. Pump, VRF)", key="ctpl_new_etype")
        new_desc = st.text_area("Description (optional)", key="ctpl_new_desc", height=60)
        if st.button("Create template", key="ctpl_create_btn", type="primary"):
            if not new_name.strip():
                st.error("Name required.")
            else:
                try:
                    tid = comm_session_service.create_template(
                        project_id=project_id,
                        name=new_name.strip(),
                        equipment_type=new_etype.strip(),
                        description=new_desc.strip(),
                    )
                    st.success(f"Template created (id: `{tid}`). Add checkpoint items below.")
                    st.rerun()
                except AppError as e:
                    st.error(e.message)

    # ---- Browse built-in templates ----
    st.markdown("#### Built-in HVAC Templates")
    if not builtin:
        st.info("No built-in templates found — check your DB migration.")
        return

    # Group by equipment type
    by_type: dict[str, list] = {}
    for t in builtin:
        etype = t.get("equipment_type") or "Other"
        by_type.setdefault(etype, []).append(t)

    for etype, tpls in sorted(by_type.items()):
        with st.expander(f"**{etype}**  ({len(tpls)} template{'s' if len(tpls)>1 else ''})", expanded=False):
            for tpl in tpls:
                _render_template_card(tpl, project_id, is_builtin=True)

    # ---- Custom templates ----
    if custom:
        st.markdown("#### Your Custom Templates")
        for tpl in custom:
            _render_template_card(tpl, project_id, is_builtin=False)


def _render_template_card(tpl: dict, project_id: str, is_builtin: bool) -> None:
    tid = tpl["template_id"]
    with st.container(border=True):
        col_info, col_actions = st.columns([3, 1])
        with col_info:
            st.markdown(
                f"**{escape(tpl['name'])}** &nbsp;"
                f"{_badge('Built-in', '#DCF3E5', '#246B43') if is_builtin else _badge('Custom', '#DEEEFF', '#1A5C8A')}",
                unsafe_allow_html=True,
            )
            if tpl.get("description"):
                st.caption(tpl["description"])
            st.markdown(
                f"{_badge(str(tpl.get('item_count', 0)) + ' checkpoints')}",
                unsafe_allow_html=True,
            )
        with col_actions:
            if st.button("📋 Clone & Edit", key=f"clone_{tid}", use_container_width=True):
                try:
                    new_tid = comm_session_service.clone_template(
                        template_id=tid,
                        project_id=project_id,
                        new_name=f"{tpl['name']} (custom)",
                    )
                    # Auto-select the new template so the user lands on it immediately
                    st.session_state["comm_select_template"] = new_tid
                    st.toast(f"Cloned as **{tpl['name']} (custom)**. Edit checkpoints below.")
                    st.rerun()
                except AppError as e:
                    st.error(e.message)
            if st.button("✅ Use →Fill", key=f"use_{tid}", type="primary", use_container_width=True):
                st.session_state["comm_prefill_template"] = tid
                # Jump directly to the Fill tab (index 1)
                st.session_state["comm_active_tab"] = 1
                st.rerun()

        # Show items
        full = comm_session_service.get_template(tid)
        if full["items"]:
            with st.expander("View checkpoints", expanded=False):
                prev_cat = None
                for item in full["items"]:
                    cat = item.get("category", "general")
                    if cat != prev_cat:
                        st.markdown(
                            f"<div style='font-weight:600;font-size:0.78rem;"
                            f"color:#50606E;margin-top:8px;text-transform:uppercase;"
                            f"letter-spacing:.05em'>{escape(_CAT_LABEL.get(cat, cat))}</div>",
                            unsafe_allow_html=True,
                        )
                        prev_cat = cat
                    req_html = _badge("Required", "#FBE1DC", "#9B2D20") if item["required"] else _badge("Optional", "#E8ECEF", "#50606E")
                    type_html = _badge(item.get("checkpoint_type", "pass_fail").replace("_", " ").title())
                    ev = f" &middot; Expected: <em>{escape(item['expected_value'])}</em>" if item.get("expected_value") else ""
                    st.markdown(
                        f"<div style='margin:4px 0 2px 8px'>{escape(item['label'])} "
                        f"{req_html} {type_html}{ev}</div>",
                        unsafe_allow_html=True,
                    )
                    if item.get("notes"):
                        st.markdown(
                            f"<div style='margin:0 0 4px 16px;color:#6C757D;font-size:0.78rem'>"
                            f"ℹ️ {escape(item['notes'])}</div>",
                            unsafe_allow_html=True,
                        )

        # Edit items for custom (non-builtin) templates
        if not is_builtin:
            # Auto-expand the edit expander for a freshly cloned template
            _sel = st.session_state.get("comm_select_template")
            _auto_open = _sel == tid
            if _auto_open:
                st.session_state.pop("comm_select_template", None)
            with st.expander("Edit checkpoint items", expanded=_auto_open):
                _render_item_editor(tid)


def _render_item_editor(template_id: str) -> None:
    """Inline editor for custom template items."""
    full = comm_session_service.get_template(template_id)
    items = full["items"]

    # Existing items
    for item in items:
        iid = item["item_id"]
        with st.container(border=True):
            c1, c2, c3 = st.columns([3, 1, 1])
            new_label = c1.text_input("Label", value=item["label"], key=f"eil_{iid}")
            new_cat = c2.selectbox(
                "Category",
                CHECKPOINT_CATEGORIES,
                index=CHECKPOINT_CATEGORIES.index(item["category"])
                if item["category"] in CHECKPOINT_CATEGORIES else 0,
                key=f"eicat_{iid}",
            )
            new_type = c3.selectbox(
                "Type",
                CHECKPOINT_TYPES,
                index=CHECKPOINT_TYPES.index(item["checkpoint_type"])
                if item["checkpoint_type"] in CHECKPOINT_TYPES else 0,
                key=f"eitype_{iid}",
            )
            c4, c5, c6 = st.columns([2, 1, 1])
            new_ev = c4.text_input("Expected value", value=item.get("expected_value") or "", key=f"eiev_{iid}")
            new_req = c5.checkbox("Required", value=bool(item["required"]), key=f"eirq_{iid}")
            col_save, col_del = c6.columns(2)
            if col_save.button("💾", key=f"eisave_{iid}", help="Save changes"):
                comm_session_service.update_template_item(iid, {
                    "label": new_label,
                    "category": new_cat,
                    "checkpoint_type": new_type,
                    "expected_value": new_ev or None,
                    "required": new_req,
                })
                st.success("Saved.")
                st.rerun()
            if col_del.button("🗑️", key=f"eidel_{iid}", help="Delete item"):
                comm_session_service.delete_template_item(iid)
                st.rerun()

    st.markdown("---")
    st.markdown("**Add new checkpoint**")
    na1, na2, na3 = st.columns([3, 1, 1])
    new_ilabel = na1.text_input("Label", key=f"newitem_label_{template_id}")
    new_icat = na2.selectbox("Category", CHECKPOINT_CATEGORIES, key=f"newitem_cat_{template_id}")
    new_itype = na3.selectbox("Type", CHECKPOINT_TYPES, key=f"newitem_type_{template_id}")
    na4, na5 = st.columns([3, 1])
    new_iev = na4.text_input("Expected value (optional)", key=f"newitem_ev_{template_id}")
    new_ireq = na5.checkbox("Required", value=True, key=f"newitem_req_{template_id}")
    if st.button("Add checkpoint", key=f"newitem_add_{template_id}"):
        if not new_ilabel.strip():
            st.error("Label required.")
        else:
            try:
                comm_session_service.add_template_item(template_id, {
                    "label": new_ilabel,
                    "category": new_icat,
                    "checkpoint_type": new_itype,
                    "expected_value": new_iev or None,
                    "required": new_ireq,
                })
                st.success("Checkpoint added.")
                st.rerun()
            except AppError as e:
                st.error(e.message)


# ============================================================= TAB 2: Fill ===

def _render_fill_tab(project_id: str) -> None:
    sessions = comm_session_service.list_sessions(project_id)

    # ---- New session form ----
    with st.expander("➕ Start new fill session", expanded=not sessions):
        comm_session_service.seed_builtin_templates()
        all_tpls = comm_session_service.list_templates(project_id)
        if not all_tpls:
            st.warning("No templates available. Go to the Templates tab first.")
            return

        tpl_options = {t["template_id"]: f"{t.get('equipment_type', '')} — {t['name']}" for t in all_tpls}
        prefill_id = st.session_state.pop("comm_prefill_template", None)
        prefill_idx = (
            list(tpl_options.keys()).index(prefill_id)
            if prefill_id and prefill_id in tpl_options
            else 0
        )
        sel_tpl_id = st.selectbox(
            "Template",
            options=list(tpl_options.keys()),
            format_func=lambda k: tpl_options[k],
            index=prefill_idx,
            key="new_sess_tpl",
        )
        c1, c2 = st.columns(2)
        # Populate the equipment tag from the project's equipment schedule
        _eq_schedule = equipment_service.list_equipment(project_id)
        _eq_tags = sorted({item.tag for item in _eq_schedule if item.tag})
        if _eq_tags:
            area_val = c1.selectbox(
                "Equipment tag",
                options=_eq_tags,
                key="new_sess_area_sel",
                help="Select the equipment tag this session covers. Tags come from your Equipment Schedule.",
            )
        else:
            area_val = c1.text_input(
                "Area / system tag",
                placeholder="AHU-L03-01",
                key="new_sess_area",
                help="Import equipment into the Equipment Schedule page first to get a dropdown here.",
            )
        tech_val = c2.text_input("Technician name", key="new_sess_tech")

        if st.button("Start session", type="primary", key="new_sess_btn"):
            if not area_val.strip():
                st.error("Area / system tag required.")
            else:
                try:
                    sid = comm_session_service.create_session(
                        project_id=project_id,
                        template_id=sel_tpl_id,
                        area_or_system=area_val,
                        technician=tech_val,
                    )
                    st.session_state["comm_active_session"] = sid
                    st.success(f"Session started (`{sid}`).")
                    st.rerun()
                except AppError as e:
                    st.error(e.message)

    if not sessions:
        empty_state(
            "Checklist",
            "No commissioning sessions yet",
            "Start from a built-in or custom ITP template using the controls above.",
        )
        return

    # ---- Session list ----
    active_sid = st.session_state.get("comm_active_session")
    # Make sure active session belongs to this project
    if active_sid and not any(s["session_id"] == active_sid for s in sessions):
        active_sid = None
        st.session_state.pop("comm_active_session", None)

    # Session selector
    sess_labels = {
        s["session_id"]: (
            f"{s['area_or_system']}  ·  {s['template_name']}  "
            f"·  {s['filled_count']}/{s['total_items']} filled  "
            f"·  {'✅ Complete' if s['status']=='complete' else '🔄 Draft'}"
        )
        for s in sessions
    }
    sel_sid = st.selectbox(
        "Session",
        options=list(sess_labels.keys()),
        format_func=lambda k: sess_labels[k],
        index=(
            list(sess_labels.keys()).index(active_sid)
            if active_sid and active_sid in sess_labels
            else 0
        ),
        key="comm_session_sel",
    )
    st.session_state["comm_active_session"] = sel_sid

    if sel_sid:
        active_session = next((s for s in sessions if s["session_id"] == sel_sid), None)
        if active_session and st.button(
            "Duplicate selected session with answers",
            key=f"dup_fill_sess_{sel_sid}",
            help="Creates a new draft session from the same template and copies saved answers/uploads for similar equipment.",
        ):
            try:
                new_sid = comm_session_service.create_session(
                    project_id=project_id,
                    template_id=active_session["template_id"],
                    area_or_system=f"{active_session['area_or_system']} (copy)",
                    technician=active_session.get("technician") or "",
                    actor=config.settings.default_actor,
                )
                copied_results, copied_uploads = _copy_session_payload(sel_sid, new_sid)
            except AppError as e:
                st.error(e.message)
            else:
                st.session_state["comm_active_session"] = new_sid
                st.success(
                    f"Duplicate session created (`{new_sid}`). "
                    f"Copied {copied_results} answer(s) and {copied_uploads} upload(s)."
                )
                st.rerun()
        _render_fill_session(sel_sid)


def _render_fill_session(session_id: str) -> None:
    try:
        sess = comm_session_service.get_session(session_id)
    except AppError as e:
        st.error(e.message)
        return

    items = sess["items"]
    pass_c = sum(1 for i in items if i.get("result_type") == "Pass")
    fail_c = sum(1 for i in items if i.get("result_type") == "Fail")
    na_c   = sum(1 for i in items if i.get("result_type") == "N/A")
    pend_c = sum(1 for i in items if not i.get("result_type"))
    total_items = len(items)
    answered_items = total_items - pend_c
    if total_items > 0:
        pct = answered_items / total_items
        st.progress(
            min(pct, 1.0),
            text=f"{answered_items}/{total_items} checkpoints completed ({int(pct * 100)}%)",
        )

    # Stats banner
    st.markdown(
        f"""
        <div class="ds-tag-summary">
            <div class="ds-tag-stat"><span>Total</span><strong>{len(items)}</strong></div>
            <div class="ds-tag-stat" style="color:#246B43"><span>Pass</span><strong>{pass_c}</strong></div>
            <div class="ds-tag-stat" style="color:#9B2D20"><span>Fail</span><strong>{fail_c}</strong></div>
            <div class="ds-tag-stat" style="color:#50606E"><span>N/A</span><strong>{na_c}</strong></div>
            <div class="ds-tag-stat" style="color:#90610C"><span>Pending</span><strong>{pend_c}</strong></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Complete session button
    if sess["status"] == "draft":
        with st.expander("Review before completing session", expanded=pend_c == 0):
            st.write(f"**{answered_items}/{total_items}** checkpoints answered.")
            if pend_c:
                st.warning(f"{pend_c} checkpoint(s) still pending.")
            else:
                st.success("All checkpoints have an answer.")
            btn_col, bulk_col = st.columns([1, 1])
            if pend_c == 0 and btn_col.button(
                "Confirm and complete session",
                key=f"complete_{session_id}",
            ):
                comm_session_service.complete_session(
                    session_id,
                    actor=config.settings.default_actor,
                )
                st.success("Session marked complete.")
                st.rerun()
            if pend_c > 0:
                st.caption(
                    f"{pend_c} item(s) still pending - fill all items before completing."
                )
                if bulk_col.button(
                    f"Mark {pend_c} unanswered as N/A",
                    key=f"bulk_na_{session_id}",
                    help="Sets all pending checkpoints to N/A in one click.",
                ):
                    pending_items = [i for i in items if not i.get("result_type")]
                    for item in pending_items:
                        comm_session_service.save_result(
                            session_id=session_id,
                            item_id=item["item_id"],
                            result_type="N/A",
                        )
                    st.success(f"Marked {len(pending_items)} item(s) as N/A.")
                    st.rerun()

    # ---- Quick save all ----
    if sess["status"] == "draft" and items:
        if st.button(
            "💾 Save all answers",
            key=f"save_all_{session_id}",
            use_container_width=True,
            help="Saves every checkpoint's current radio / text values in one click.",
        ):
            _saved = 0
            for _item in items:
                _iid = _item["item_id"]
                _cktype = _item.get("checkpoint_type", "pass_fail")
                if _cktype == "comment_only":
                    _cmt = str(st.session_state.get(f"cmt_{_iid}", _item.get("comment") or "")).strip()
                    comm_session_service.save_result(
                        session_id=session_id,
                        item_id=_iid,
                        result_type="Comment" if _cmt else None,
                        comment=_cmt or None,
                    )
                else:
                    _res = st.session_state.get(f"res_{_iid}") or _item.get("result_type") or "Pass"
                    _mval = str(st.session_state.get(f"mval_{_iid}", _item.get("measured_value") or "")).strip()
                    _cmt = str(st.session_state.get(f"cmt_{_iid}", _item.get("comment") or "")).strip()
                    comm_session_service.save_result(
                        session_id=session_id,
                        item_id=_iid,
                        result_type=_res,
                        measured_value=_mval or None,
                        comment=_cmt or None,
                    )
                _saved += 1
            st.success(f"✅ Saved {_saved} checkpoint(s).")
            st.rerun()

    # ---- Checkpoint items grouped by category ----
    prev_cat = None
    for item in items:
        cat = item.get("category", "general")
        if cat != prev_cat:
            st.markdown(
                f"<div class='ds-register-title-row'>"
                f"<h4 style='margin:12px 0 4px'>{escape(_CAT_LABEL.get(cat, cat))}</h4>"
                f"</div>",
                unsafe_allow_html=True,
            )
            prev_cat = cat

        iid = item["item_id"]
        cktype = item.get("checkpoint_type", "pass_fail")
        req_badge = (
            _badge("Required", "#FBE1DC", "#9B2D20")
            if item.get("required")
            else _badge("Optional", "#E8ECEF", "#50606E")
        )
        result_html = _result_badge(item.get("result_type"))
        ev_hint = f" &middot; Expected: <em>{escape(item['expected_value'])}</em>" if item.get("expected_value") else ""
        notes_html = (
            f"<div style='font-size:0.78rem;color:#6C757D'>ℹ️ {escape(item['notes'])}</div>"
            if item.get("notes") else ""
        )

        with st.container(border=True):
            st.markdown(
                f"**{escape(item['label'])}** &nbsp; {req_badge} {result_html}{ev_hint}",
                unsafe_allow_html=True,
            )
            if notes_html:
                st.markdown(notes_html, unsafe_allow_html=True)

            if cktype == "comment_only":
                # Just a text area
                cmt_val = st.text_area(
                    "Comment / reference",
                    value=item.get("comment") or "",
                    height=60,
                    key=f"cmt_{iid}",
                    label_visibility="collapsed",
                    placeholder="Enter comment or reference document…",
                )
                if st.button("Save", key=f"save_{iid}"):
                    comm_session_service.save_result(
                        session_id=session_id,
                        item_id=iid,
                        result_type="Comment" if cmt_val.strip() else None,
                        comment=cmt_val.strip() or None,
                    )
                    st.rerun()
            else:
                c_res, c_mval, c_cmt, c_save = st.columns([1.8, 1.5, 2, 0.8])
                result_choice = c_res.radio(
                    "Result",
                    options=["Pass", "Fail", "N/A"],
                    index=(
                        ["Pass", "Fail", "N/A"].index(item["result_type"])
                        if item.get("result_type") in ["Pass", "Fail", "N/A"]
                        else 0
                    ),
                    horizontal=True,
                    key=f"res_{iid}",
                    label_visibility="collapsed",
                )
                mval = c_mval.text_input(
                    "Measured value",
                    value=item.get("measured_value") or "",
                    key=f"mval_{iid}",
                    placeholder="e.g. 1240 l/s" if cktype == "measure" else "",
                    label_visibility="collapsed",
                )
                cmt = c_cmt.text_input(
                    "Comment",
                    value=item.get("comment") or "",
                    key=f"cmt_{iid}",
                    placeholder="Optional comment…",
                    label_visibility="collapsed",
                )
                if c_save.button("💾", key=f"save_{iid}", help="Save result"):
                    comm_session_service.save_result(
                        session_id=session_id,
                        item_id=iid,
                        result_type=result_choice,
                        measured_value=mval.strip() or None,
                        comment=cmt.strip() or None,
                    )
                    st.rerun()

            # Equipment history shortcut
            _item_eq_tag = (item.get("equipment_tag") or "").strip()
            if _item_eq_tag:
                if st.button(
                    "📋 View equipment history",
                    key=f"eq_hist_{iid}",
                    help=f"Open Equipment 360° for {_item_eq_tag}",
                ):
                    show_tag_360(sess["project_id"], _item_eq_tag.upper())

            if item.get("result_type") == "Fail":
                st.warning("Failed checkpoint: create a follow-up record if this needs tracking.")
                action_col, defect_col = st.columns(2)
                fail_text = _failed_checkpoint_text(sess, item)
                if action_col.button(
                    "Create action from failure",
                    key=f"fail_action_{iid}",
                    use_container_width=True,
                ):
                    navigate_with_prefill(
                        "Action Register",
                        "actions_prefill",
                        {
                            "title": f"Resolve commissioning failure: {item.get('label', '')}",
                            "description": fail_text,
                            "trade": "Commissioning",
                            "priority": "High",
                        },
                    )
                if defect_col.button(
                    "Log defect from failure",
                    key=f"fail_defect_{iid}",
                    use_container_width=True,
                ):
                    navigate_with_prefill(
                        "Defects",
                        "defect_create_prefill",
                        {
                            "title": fail_text,
                            "equipment_tag": sess.get("area_or_system", ""),
                        },
                    )


# ============================================================= TAB 3: Attachments

def _render_attachments_tab(project_id: str) -> None:
    sessions = comm_session_service.list_sessions(project_id)
    if not sessions:
        st.info("Start a fill session first (Fill Checklist tab).", icon="📋")
        return

    active_sid = st.session_state.get("comm_active_session")
    sess_labels = {
        s["session_id"]: f"{s['area_or_system']}  ·  {s['template_name']}"
        for s in sessions
    }
    sel_sid = st.selectbox(
        "Session",
        options=list(sess_labels.keys()),
        format_func=lambda k: sess_labels[k],
        index=(
            list(sess_labels.keys()).index(active_sid)
            if active_sid and active_sid in sess_labels
            else 0
        ),
        key="att_session_sel",
    )

    try:
        sess = comm_session_service.get_session(sel_sid)
    except AppError as e:
        st.error(e.message)
        return

    uploads = sess.get("uploads", [])
    item_options = _checkpoint_item_options(sess)

    # ---- Upload form ----
    st.markdown("#### Upload supporting document")
    up_file = st.file_uploader(
        "Choose file",
        type=["pdf", "docx", "doc", "xlsx", "xls", "png", "jpg", "jpeg", "csv", "txt"],
        key=f"att_upload_{sel_sid}",
    )
    c1, c2, c3 = st.columns([1.4, 1, 1.3])
    up_label = c1.text_input("Label (e.g. Calibration cert — AHU fan pitot)", key=f"att_label_{sel_sid}")
    up_cat = c2.selectbox("Category", UPLOAD_CATEGORIES, key=f"att_cat_{sel_sid}")
    up_item = c3.selectbox(
        "Checklist item (optional)",
        options=[""] + list(item_options.keys()),
        format_func=lambda k: "Whole session / reusable evidence" if not k else item_options[k],
        key=f"att_item_{sel_sid}",
        help="Link evidence to a specific required checkpoint so export preflight can show what is still missing.",
    )
    if up_file and st.button("Attach document", type="primary", key=f"att_btn_{sel_sid}"):
        try:
            uid = comm_session_service.upload_attachment(
                session_id=sel_sid,
                filename=up_file.name,
                file_bytes=up_file.read(),
                label=up_label,
                category=up_cat,
                item_id=up_item or None,
                actor=config.settings.default_actor,
            )
            st.success(f"Attached `{up_file.name}` (id: `{uid}`).")
            st.rerun()
        except AppError as e:
            st.error(e.message)

    # ---- Link from project calibration cert library ----
    with st.expander("📂 Or pick from project calibration cert library"):
        proj_certs = equipment_attachment_service.list(project_id)
        if not proj_certs:
            st.info(
                "No project-level calibration certs yet. "
                "Add them in **Equipment Attachments** → Project Calibration Certs.",
                icon="📂",
            )
        else:
            cert_labels = {
                c["attachment_id"]: f"{c['instrument_name']}  ({c['category']})"
                + (f"  ·  expires {c['expiry_date']}" if c.get("expiry_date") else "")
                for c in proj_certs
            }
            sel_cert_id = st.selectbox(
                "Select instrument cert",
                options=list(cert_labels.keys()),
                format_func=lambda k: cert_labels[k],
                key=f"att_lib_sel_{sel_sid}",
            )
            cert_item = st.selectbox(
                "Link cert to checklist item (optional)",
                options=[""] + list(item_options.keys()),
                format_func=lambda k: "Whole session / reusable evidence" if not k else item_options[k],
                key=f"att_lib_item_{sel_sid}",
            )
            if st.button("Link this cert", key=f"att_lib_link_{sel_sid}", type="primary"):
                cert_rec = equipment_attachment_service.get(sel_cert_id)
                if cert_rec:
                    cert_bytes = equipment_attachment_service.get_file_bytes(sel_cert_id)
                    if cert_bytes:
                        try:
                            uid = comm_session_service.upload_attachment(
                                session_id=sel_sid,
                                filename=cert_rec["filename"],
                                file_bytes=cert_bytes,
                                label=cert_rec["instrument_name"],
                                category="certificates",
                                item_id=cert_item or None,
                                actor=config.settings.default_actor,
                            )
                            st.success(f"Linked **{cert_rec['instrument_name']}** (upload id: `{uid}`).")
                            st.rerun()
                        except AppError as e:
                            st.error(e.message)
                    else:
                        st.error("Cert file not found on disk.")

    st.markdown("---")

    if not uploads:
        st.info("No documents attached yet.")
        return

    st.markdown(f"#### Attached documents ({len(uploads)})")
    for upl in uploads:
        with st.container(border=True):
            c_info, c_del = st.columns([4, 1])
            with c_info:
                label_html = _badge(upl["label"]) if upl.get("label") else ""
                cat_html = _badge(upl.get("category", ""), "#E8ECEF", "#50606E")
                st.markdown(
                    f"📄 **{escape(upl['filename'])}** &nbsp; {label_html} {cat_html}",
                    unsafe_allow_html=True,
                )
                if upl.get("item_id") in item_options:
                    st.caption(f"Linked checkpoint: {item_options[upl['item_id']]}")
                else:
                    st.caption("Reusable session-level evidence.")
                path = Path(upl["stored_path"])
                exists = path.exists()
                st.caption(f"{'✅ File on disk' if exists else '⚠️ File missing on disk'} &nbsp;·&nbsp; {upl.get('created_at', '')[:10]}")
                # Preview: images inline, PDFs and others download
                if exists:
                    suffix = path.suffix.lower()
                    if suffix in {".png", ".jpg", ".jpeg"}:
                        with st.expander("Preview image"):
                            st.image(str(path))
                    elif suffix == ".pdf":
                        with st.expander("Download PDF"):
                            st.download_button(
                                label=f"⬇ Download {upl['filename']}",
                                data=path.read_bytes(),
                                file_name=upl["filename"],
                                mime="application/pdf",
                                key=f"dl_att_{upl['upload_id']}",
                            )
            if c_del.button("🗑️ Remove", key=f"del_att_{upl['upload_id']}"):
                comm_session_service.delete_attachment(upl["upload_id"])
                st.rerun()


# ============================================================= TAB 4: Export ==

def _render_export_tab(project_id: str) -> None:
    sessions = comm_session_service.list_sessions(project_id)
    if not sessions:
        st.info("Start a fill session first (Fill Checklist tab).", icon="📋")
        return

    active_sid = st.session_state.get("comm_active_session")
    sess_labels = {
        s["session_id"]: (
            f"{s['area_or_system']}  ·  {s['template_name']}  "
            f"·  {s['filled_count']}/{s['total_items']} filled  "
            f"·  {'✅ Complete' if s['status']=='complete' else '🔄 Draft'}"
        )
        for s in sessions
    }
    sel_sid = st.selectbox(
        "Session to export",
        options=list(sess_labels.keys()),
        format_func=lambda k: sess_labels[k],
        index=(
            list(sess_labels.keys()).index(active_sid)
            if active_sid and active_sid in sess_labels
            else 0
        ),
        key="export_session_sel",
    )

    try:
        sess = comm_session_service.get_session(sel_sid)
    except AppError as e:
        st.error(e.message)
        return

    items = sess["items"]
    uploads = sess.get("uploads", [])
    pass_c = sum(1 for i in items if i.get("result_type") == "Pass")
    fail_c = sum(1 for i in items if i.get("result_type") == "Fail")
    na_c   = sum(1 for i in items if i.get("result_type") == "N/A")
    pend_c = sum(1 for i in items if not i.get("result_type"))

    st.markdown(
        f"""
        <div class="ds-tag-summary">
            <div class="ds-tag-stat"><span>Template</span><strong>{escape(sess.get('template_name',''))}</strong></div>
            <div class="ds-tag-stat"><span>Pass</span><strong>{pass_c}</strong></div>
            <div class="ds-tag-stat" style="color:#9B2D20"><span>Fail</span><strong>{fail_c}</strong></div>
            <div class="ds-tag-stat"><span>N/A</span><strong>{na_c}</strong></div>
            <div class="ds-tag-stat" style="color:#90610C"><span>Pending</span><strong>{pend_c}</strong></div>
            <div class="ds-tag-stat"><span>Attachments</span><strong>{len(uploads)}</strong></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    total_items = len(items)
    if total_items > 0:
        pct = (total_items - pend_c) / total_items
        if pct == 1.0 and fail_c == 0:
            status_badge("Complete ✓", "success")
        elif pct == 1.0 and fail_c > 0:
            status_badge(f"Complete — {fail_c} failed", "warning")
        elif pct > 0:
            status_badge(f"{int(pct * 100)}% filled", "warning")
        else:
            status_badge("Empty", "muted")

    if fail_c:
        st.warning(f"⚠️ {fail_c} failed checkpoint(s) — review before distributing this pack.")
    if pend_c:
        st.info(f"ℹ️ {pend_c} checkpoint(s) still pending.")

    area_slug = sess.get("area_or_system", "session").replace(" ", "_").replace("/", "-")[:30]

    # Export preflight: flag unanswered required checkpoints (visibility nudge only)
    unanswered_required = [
        i for i in items
        if i.get("required") and not i.get("result_type")
    ]
    if unanswered_required:
        st.warning(
            f"⚠️ **{len(unanswered_required)} required checkpoint(s) are unanswered** — "
            "the checklist will export with gaps."
        )
        with st.expander(f"Show {len(unanswered_required)} unanswered required item(s)"):
            for i in unanswered_required:
                st.caption(f"• {i.get('label', '?')} [{i.get('category', '?')}]")

    item_options = _checkpoint_item_options(sess)
    attachments_by_item: dict[str, list[dict]] = {}
    session_level_uploads: list[dict] = []
    missing_required_attachments: list[dict] = []
    for upload in uploads:
        item_id = upload.get("item_id")
        if item_id:
            attachments_by_item.setdefault(item_id, []).append(upload)
        else:
            session_level_uploads.append(upload)
    for item in items:
        if item.get("required") and item["item_id"] not in attachments_by_item:
            missing_required_attachments.append(item)

    if missing_required_attachments:
        st.warning(
            f"⚠️ **{len(missing_required_attachments)} required checkpoint(s) have no linked evidence.** "
            "Attach files in the Attachments tab and choose the matching checklist item."
        )
        with st.expander("Show required items missing linked evidence"):
            for item in missing_required_attachments:
                st.caption(
                    f"• {item.get('label', '?')} [{_CAT_LABEL.get(item.get('category', ''), item.get('category', '?'))}]"
                )

    st.markdown("#### Export manifest preview")
    manifest_rows = [
        {
            "Pack path": f"ITP_{area_slug}.docx",
            "Source": "Generated checklist",
            "Linked checkpoint": "All checklist results",
            "Status": "Will generate",
        }
    ]
    for upload in uploads:
        path = Path(upload.get("stored_path", ""))
        linked_item = item_options.get(upload.get("item_id", ""), "Whole session / reusable evidence")
        manifest_rows.append(
            {
                "Pack path": f"attachments/{upload.get('filename', '')}",
                "Source": upload.get("category") or "other",
                "Linked checkpoint": linked_item,
                "Status": "Ready" if path.exists() else "Missing file on disk",
            }
        )
    st.dataframe(pd.DataFrame(manifest_rows), use_container_width=True, hide_index=True)
    if session_level_uploads:
        st.caption(
            f"{len(session_level_uploads)} upload(s) are reusable session-level evidence rather than tied to one checkpoint."
        )

    col_docx, col_zip = st.columns(2)

    with col_docx:
        st.markdown("##### 📄 Filled Checklist (.docx)")
        st.caption(
            "Download the completed ITP / commissioning checklist as a Word document. "
            "Includes all checkpoint results, measured values, and an attachments index."
        )
        if st.button("Generate DOCX", key=f"gen_docx_{sel_sid}", type="primary"):
            with st.spinner("Generating checklist document…"):
                docx_bytes = comm_session_service.export_docx(sel_sid)
            st.download_button(
                label="⬇ Download checklist.docx",
                data=docx_bytes,
                file_name=f"ITP_{area_slug}.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                key=f"dl_docx_{sel_sid}",
            )

    with col_zip:
        st.markdown("##### 📦 Full Pack (.zip)")
        st.caption(
            "Download a ZIP archive containing the filled checklist DOCX plus "
            f"all {len(uploads)} attached document(s). "
            "Hand this ZIP to the client as the complete commissioning pack."
        )
        if st.button("Generate ZIP pack", key=f"gen_zip_{sel_sid}", type="primary"):
            with st.spinner("Assembling pack…"):
                zip_bytes = comm_session_service.export_zip(sel_sid)
            st.download_button(
                label="⬇ Download pack.zip",
                data=zip_bytes,
                file_name=f"CommPack_{area_slug}.zip",
                mime="application/zip",
                key=f"dl_zip_{sel_sid}",
            )

    # Preview table
    with st.expander("Preview checklist results"):
        if items:
            df = pd.DataFrame(
                [
                    {
                        "Category": _CAT_LABEL.get(i.get("category", ""), i.get("category", "")),
                        "Checkpoint": i["label"],
                        "Required": "Yes" if i.get("required") else "No",
                        "Result": i.get("result_type") or "Pending",
                        "Measured Value": i.get("measured_value") or "",
                        "Comment": i.get("comment") or "",
                    }
                    for i in items
                ]
            )
            st.dataframe(df, use_container_width=True, hide_index=True)


# ============================================================= TAB 5: Legacy ==

def _render_legacy_tab(project_id: str) -> None:
    """Original CSV-template commissioning pack builder — kept for backwards compatibility."""
    st.caption("Legacy mode — uses CSV checklist templates and copies attached documents into a pack folder.")

    if st.session_state.get("comm_last_project_id") != project_id:
        st.session_state.pop("comm_attachments", None)
        st.session_state["comm_last_project_id"] = project_id

    with st.container(border=True):
        area, template_path = _step_one_scope()

    attachment_count = len(st.session_state.get("comm_attachments", {}))
    has_result = bool(st.session_state.get(f"comm_last_result_{project_id}"))
    _render_stepper(template_path is not None, attachment_count, has_result)
    if not template_path:
        return

    checklist_col, action_col = st.columns([1.45, 1])
    with checklist_col:
        _step_two_checklist(project_id, template_path)
    with action_col:
        refrigerant = _step_three_refrigerant()
        _step_four_generate(project_id, area, template_path, refrigerant)


# ============================================================= legacy helpers =

def _render_stepper(has_template: bool, attachment_count: int, has_result: bool) -> None:
    steps = [
        (1, "Select scope", "done" if has_template else "active"),
        (2, "Checklist", "done" if attachment_count else ("active" if has_template else "")),
        (3, "Attachments", "done" if attachment_count else ""),
        (4, "Generate", "done" if has_result else ("active" if attachment_count else "")),
    ]
    html = ["<div class='ds-stepper'>"]
    for idx, label, state in steps:
        html.append(
            f"<div class='ds-step {state}'><div class='ds-step-index'>{idx}</div>"
            f"<div class='ds-step-label'>{escape(label)}</div></div>"
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def _list_templates() -> list[Path]:
    if not _TEMPLATE_DIR.exists():
        return []
    return sorted(_TEMPLATE_DIR.glob("commissioning_template_*.csv"))


def _step_one_scope() -> tuple[str, str | None]:
    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Scope</h3>
        </div>
        """,
        unsafe_allow_html=True,
    )
    col_area, col_tpl = st.columns([2, 3])
    area = col_area.text_input(
        "Area / system",
        value=st.session_state.get("comm_area", "AHU-L03-01"),
        key="comm_area",
    )
    templates = _list_templates()
    if not templates:
        col_tpl.warning(
            "No CSV checklist templates under `data/templates/commissioning/`. "
            "Add at least one CSV to use the legacy pack builder."
        )
        return area, None
    labels = {t.as_posix(): t.name for t in templates}
    selected = col_tpl.selectbox(
        "Template",
        options=list(labels.keys()),
        format_func=lambda k: labels[k],
        key="comm_template",
    )
    return area, selected


def _step_two_checklist(project_id: str, template_path: str) -> None:
    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Checklist</h3>
        </div>
        """,
        unsafe_allow_html=True,
    )
    try:
        items = read_checklist(template_path)
    except AppError as exc:
        st.error(exc.message)
        return

    register_docs = register_service.list_documents(
        project_id, DocumentFilters(limit=200)
    )
    register_options = {
        d.document_id: f"{d.filename} ({d.current_rev or '—'})"
        for d in register_docs
    }
    attachments_state: dict[str, dict] = st.session_state.setdefault(
        "comm_attachments", {}
    )
    required_count = sum(1 for item in items if item.required)
    attached_count = sum(1 for item in items if item.item in attachments_state)
    missing_count = sum(
        1 for item in items if item.required and item.item not in attachments_state
    )
    st.markdown(
        f"""
        <div class="ds-tag-summary">
            <div class="ds-tag-stat"><span>Total items</span><strong>{len(items)}</strong></div>
            <div class="ds-tag-stat"><span>Required</span><strong>{required_count}</strong></div>
            <div class="ds-tag-stat"><span>Attached</span><strong>{attached_count}</strong></div>
            <div class="ds-tag-stat"><span>Missing</span><strong>{missing_count}</strong></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    for item in items:
        with st.container(border=True):
            badge = "Required" if item.required else "Optional"
            kind = (
                "critical"
                if item.required and item.item not in attachments_state
                else "success" if item.item in attachments_state else "muted"
            )
            st.markdown(
                f"**{item.item}** &middot; "
                f"<span class='ds-badge' style='background:"
                f"{'#FBE1DC' if kind == 'critical' else '#DCF3E5' if kind == 'success' else '#E8ECEF'};"
                f"color:{'#9B2D20' if kind == 'critical' else '#246B43' if kind == 'success' else '#50606E'}'>"
                f"{item.category} · {badge}</span>",
                unsafe_allow_html=True,
            )
            if item.notes:
                st.caption(item.notes)

            col_reg, col_browse = st.columns(2)
            current = attachments_state.get(item.item, {})

            if register_options:
                doc_choice = col_reg.selectbox(
                    "From register",
                    options=["(none)"] + list(register_options.keys()),
                    format_func=lambda k: "(none)" if k == "(none)" else register_options[k],
                    index=(
                        list(register_options.keys()).index(current.get("document_id")) + 1
                        if current.get("source") == "register"
                        and current.get("document_id") in register_options
                        else 0
                    ),
                    key=f"comm_reg_{item.item}",
                )
                if doc_choice != "(none)":
                    attachments_state[item.item] = {"source": "register", "document_id": doc_choice}
                elif current.get("source") == "register":
                    attachments_state.pop(item.item, None)
            else:
                col_reg.caption("No documents registered.")

            uploaded = col_browse.file_uploader(
                "Browse",
                type=None,
                key=f"comm_browse_{item.item}",
                label_visibility="collapsed",
            )
            if uploaded is not None:
                stash = (
                    Path(config.settings.data_dir)
                    / "projects"
                    / st.session_state.get("sel_project_id", "unknown")
                    / "_pack_uploads"
                    / uploaded.name
                )
                stash.parent.mkdir(parents=True, exist_ok=True)
                stash.write_bytes(uploaded.getvalue())
                attachments_state[item.item] = {"source": "browse", "path": str(stash)}

            cur = attachments_state.get(item.item)
            if cur:
                label = (
                    register_options.get(cur.get("document_id", ""), "(register)")
                    if cur["source"] == "register"
                    else Path(cur["path"]).name
                )
                st.success(f"Attached: {label}")
            elif item.required:
                st.warning("MISSING — required item has no attachment.")


def _step_three_refrigerant() -> RefrigerantRecord | None:
    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>ARC refrigerant record</h3>
            <span class="ds-badge" style="background:#E8ECEF;color:#50606E">Optional</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    with st.expander("Capture ARC refrigerant record", expanded=False):
        col_a, col_b = st.columns(2)
        rtype = col_a.selectbox("Refrigerant type", _REFRIG_TYPES, key="comm_rtype")
        charge = col_b.number_input(
            "Charge (kg)", min_value=0.0, max_value=500.0, step=0.1, value=0.0, key="comm_charge"
        )
        col_c, col_d = st.columns(2)
        arc_no = col_c.text_input("ARC licence no.", placeholder="ARC1234567", key="comm_arc_no")
        tech = col_d.text_input("Technician name", key="comm_tech_name")
        rdate = st.date_input("Record date", value=date.today(), format="DD/MM/YYYY", key="comm_rdate")
        capture = st.checkbox("Persist this refrigerant record with the pack", value=False, key="comm_arc_persist")
        if not capture:
            return None
        if charge <= 0 or not arc_no.strip() or not tech.strip():
            st.caption("Charge, ARC licence no., and technician name are required.")
            return None
        return RefrigerantRecord(
            refrigerant_type=rtype,
            charge_kg=float(charge),
            arc_licence_no=arc_no.strip(),
            technician_name=tech.strip(),
            record_date=rdate,
        )


def _step_four_generate(
    project_id: str,
    area: str,
    template_path: str,
    refrigerant: RefrigerantRecord | None,
) -> None:
    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Generate pack</h3>
        </div>
        """,
        unsafe_allow_html=True,
    )
    merge = st.checkbox("Merge attached PDFs into merged.pdf", value=True, key="comm_merge_flag")
    attachments_state: dict[str, dict] = st.session_state.get("comm_attachments", {})
    payload_attachments: list[PackAttachment] = []
    for item, att in attachments_state.items():
        if att.get("source") == "register":
            payload_attachments.append(
                PackAttachment(source="register", document_id=att.get("document_id"), checklist_item=item)
            )
        elif att.get("source") == "browse":
            payload_attachments.append(
                PackAttachment(source="browse", path=att.get("path"), checklist_item=item)
            )

    if st.button("Generate pack", type="primary", key="comm_generate"):
        try:
            result = commissioning_service.build_pack(
                project_id,
                CommissioningPackRequest(
                    area_or_system=area,
                    checklist_template=template_path,
                    attachments=payload_attachments,
                    merge_pdfs=merge,
                    refrigerant_record=refrigerant,
                ),
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Unexpected error: {exc}")
            return

        st.success(
            f"✅ Pack generated under `{result.output_path}` "
            f"({len(payload_attachments)} attachment(s))."
        )
        if result.merged_pdf:
            st.caption(f"Merged PDF: `{result.merged_pdf}`")
        if result.missing_items:
            st.warning(f"⚠️ {len(result.missing_items)} required item(s) still missing:")
            for it in result.missing_items:
                st.markdown(f"- {it}")
        if result.refrigerant_record_id:
            st.caption(f"ARC refrigerant record saved (id `{result.refrigerant_record_id}`).")
        st.session_state[f"comm_last_result_{project_id}"] = result.model_dump()
        st.session_state["comm_last_area"] = area
        st.session_state["comm_last_attachment_count"] = len(payload_attachments)

    last_result = st.session_state.get(f"comm_last_result_{project_id}")
    if not last_result:
        return
    missing = last_result.get("missing_items") or []
    if missing:
        _ai.render_ai_draft(
            project_id=project_id,
            task=ai_workflow_service.AiWorkflowTask.COMMISSIONING_MISSING_ITEMS_SUMMARY,
            context={
                "area_or_system": st.session_state.get("comm_last_area", area),
                "pack": last_result,
                "attachment_count": st.session_state.get(
                    "comm_last_attachment_count", len(payload_attachments)
                ),
            },
            key=f"ai_commissioning_{last_result.get('pack_id')}",
            title="AI: missing-items chase note",
            output_label="Editable supplier-chasing draft",
            helper_text=(
                "Drafts a chase note for the missing items so you can email "
                "the responsible subcontractor or supplier without rewriting "
                "the list by hand."
            ),
        )


# ============================================================= main render ====

def render() -> None:
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return

    # If a "Use → Fill" action requested tab 1, show a banner directing the user
    # (Streamlit has no imperative tab API — we surface the template selection
    # in the Fill tab via comm_prefill_template and show a clear call to action.)
    _active_tab_req = st.session_state.pop("comm_active_tab", None)
    if _active_tab_req == 1:
        st.info(
            "✅ Template selected — open the **✅ Fill Checklist** tab to start filling.",
            icon="👇",
        )

    tab_overview, tab_ai, tab_tpl, tab_fill, tab_att, tab_exp, tab_legacy = st.tabs([
        "📊 Overview",
        "✨ AI Generator",
        "📋 Templates",
        "✅ Fill Checklist",
        "📎 Attachments",
        "📦 Export Pack",
        "🔧 Legacy Pack",
    ])

    with tab_overview:
        _render_overview_tab(project_id)

    with tab_ai:
        _render_ai_generator_tab(project_id)

    with tab_tpl:
        _render_templates_tab(project_id)

    with tab_fill:
        _render_fill_tab(project_id)

    with tab_att:
        _render_attachments_tab(project_id)

    with tab_exp:
        _render_export_tab(project_id)

    with tab_legacy:
        _render_legacy_tab(project_id)
