"""Commissioning Pack Builder page. UI/UX §5.5.

Four-step flow:
  1. Scope — area/system + checklist template selection.
  2. Checklist — per-item attach widgets (register lookup OR file upload).
  3. ARC refrigerant record — optional expander.
  4. Generate — merge toggle, generate button, result panel with missing list.

Per-item attachment state lives in `st.session_state['comm_*']` and is
discarded after a successful build.
"""

from __future__ import annotations

from datetime import date
from html import escape
from pathlib import Path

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
from src.services import ai_workflow_service, commissioning_service, register_service
from src.ui import _ai

_TEMPLATE_DIR = Path(config.settings.data_dir) / "templates" / "commissioning"
_REFRIG_TYPES = ("R32", "R410A", "R134a", "R290", "R744 (CO₂)", "Other")


def _render_page_header() -> None:
    st.markdown(
        """
        <section class="ds-page-head">
            <div>
                <div class="ds-page-kicker">Handover readiness</div>
                <h1>Commissioning Pack Builder</h1>
                <div class="ds-page-copy">
                    Build a scoped commissioning pack from checklist evidence,
                    registered documents, browsed attachments, and optional ARC
                    refrigerant records. Missing items stay visible before export.
                </div>
            </div>
            <aside class="ds-page-meta">
                <div class="ds-doc-meta-label">Workflow</div>
                <div class="ds-doc-meta-value">Scope → Checklist → ARC → Generate</div>
            </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )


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


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _list_templates() -> list[Path]:
    if not _TEMPLATE_DIR.exists():
        return []
    return sorted(_TEMPLATE_DIR.glob("commissioning_template_*.csv"))


def _step_one_scope() -> tuple[str, str | None]:
    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Scope</h3>
            <span class="ds-motion-note">Step transition glow on selection</span>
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
            "No checklist templates under "
            "`data/templates/commissioning/`. "
            "Add at least one CSV to use this page."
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
            <span class="ds-badge" style="background:#FFF1D2;color:#90610C">
                Missing items stay visible
            </span>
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
    register_options = {d.document_id: f"{d.filename} ({d.current_rev or '—'})" for d in register_docs}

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
            <div class="ds-tag-stat"><span>Register docs</span><strong>{len(register_docs)}</strong></div>
            <div class="ds-tag-stat"><span>Template</span><strong>Active</strong></div>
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

            # Register source
            if register_options:
                doc_choice = col_reg.selectbox(
                    "From register",
                    options=["(none)"] + list(register_options.keys()),
                    format_func=lambda k: "(none)" if k == "(none)" else register_options[k],
                    index=(
                        list(register_options.keys()).index(current.get("document_id")) + 1
                        if current.get("source") == "register" and current.get("document_id") in register_options
                        else 0
                    ),
                    key=f"comm_reg_{item.item}",
                )
                if doc_choice != "(none)":
                    attachments_state[item.item] = {
                        "source": "register",
                        "document_id": doc_choice,
                    }
                elif current.get("source") == "register":
                    attachments_state.pop(item.item, None)
            else:
                col_reg.caption("No documents registered.")

            # Browse source
            uploaded = col_browse.file_uploader(
                "Browse",
                type=None,
                key=f"comm_browse_{item.item}",
                label_visibility="collapsed",
            )
            if uploaded is not None:
                # Persist to a transient location so the path is stable across reruns.
                stash = (
                    Path(config.settings.data_dir)
                    / "projects"
                    / project_id
                    / "_pack_uploads"
                    / uploaded.name
                )
                stash.parent.mkdir(parents=True, exist_ok=True)
                stash.write_bytes(uploaded.getvalue())
                attachments_state[item.item] = {
                    "source": "browse",
                    "path": str(stash),
                }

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
            <span class="ds-badge" style="background:#E8ECEF;color:#50606E">
                Optional
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    with st.expander("Capture ARC refrigerant record", expanded=False):
        col_a, col_b = st.columns(2)
        rtype = col_a.selectbox(
            "Refrigerant type", _REFRIG_TYPES, key="comm_rtype"
        )
        charge = col_b.number_input(
            "Charge (kg)",
            min_value=0.0,
            max_value=500.0,
            step=0.1,
            value=0.0,
            key="comm_charge",
        )
        col_c, col_d = st.columns(2)
        arc_no = col_c.text_input(
            "ARC licence no.", placeholder="ARC1234567", key="comm_arc_no"
        )
        tech = col_d.text_input("Technician name", key="comm_tech_name")
        rdate = st.date_input(
            "Record date",
            value=date.today(),
            format="DD/MM/YYYY",
            key="comm_rdate",
        )

        capture = st.checkbox(
            "Persist this refrigerant record with the pack",
            value=False,
            key="comm_arc_persist",
        )
        if not capture:
            return None
        if charge <= 0 or not arc_no.strip() or not tech.strip():
            st.caption(
                "Charge, ARC licence no., and technician name are required to "
                "persist a refrigerant record."
            )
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
            <span class="ds-badge" style="background:#DCF3E5;color:#246B43">
                Human-triggered
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    merge = st.checkbox(
        "Merge attached PDFs into merged.pdf",
        value=True,
        key="comm_merge_flag",
    )

    attachments_state: dict[str, dict] = st.session_state.get(
        "comm_attachments", {}
    )
    payload_attachments: list[PackAttachment] = []
    for item, att in attachments_state.items():
        if att.get("source") == "register":
            payload_attachments.append(
                PackAttachment(
                    source="register",
                    document_id=att.get("document_id"),
                    checklist_item=item,
                )
            )
        elif att.get("source") == "browse":
            payload_attachments.append(
                PackAttachment(
                    source="browse",
                    path=att.get("path"),
                    checklist_item=item,
                )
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
            st.warning(
                f"⚠️ {len(result.missing_items)} required item(s) still missing:"
            )
            for it in result.missing_items:
                st.markdown(f"- {it}")
        if result.refrigerant_record_id:
            st.caption(
                f"ARC refrigerant record saved (id `{result.refrigerant_record_id}`)."
            )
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


def render() -> None:
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return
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
