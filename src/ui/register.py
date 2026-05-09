"""Document Register page. UI/UX §5.2.

Upload flow: multi-select file input → register_service.upload_documents.
Override UX: after parse, user can flip fields via the detail panel; saving
sets manual_override=True. Supersede: two-step confirm dialog.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from html import escape
from typing import Any

import streamlit as st

from src import config
from src.domain.enums import ActionPriority, DocStatus
from src.domain.errors import AppError
from src.domain.models import DocumentFilters, DocumentPatch
from src.infrastructure.fmt import fmt_datetime_au
from src.services import ai_workflow_service, project_knowledge_service, register_service
from src.ui import _ai
from src.ui._components import status_badge

_STATUS_BADGE_KIND = {
    DocStatus.DRAFT: "muted",
    DocStatus.FOR_REVIEW: "info",
    DocStatus.ISSUED: "info",
    DocStatus.FOR_CONSTRUCTION: "success",
    DocStatus.SUPERSEDED: "warning",
    DocStatus.VOID: "critical",
}
_PRIORITY_OPTIONS = [p.value for p in ActionPriority]
_PRIORITY_FILTERS = ["(any)", "Unranked", *_PRIORITY_OPTIONS]
_DRAWING_REF_RE = re.compile(r"\b[A-Z]{1,4}-\d{2,5}\b")


def _render_page_header() -> None:
    st.markdown(
        """
        <section class="ds-page-head">
            <div>
                <div class="ds-page-kicker">Document control</div>
                <h1>Document Register</h1>
                <div class="ds-page-copy">
                    Upload, classify, inspect, and govern HVAC project documents
                    from one compact register. Human review stays in control;
                    local AI only drafts analysis and handoff text.
                </div>
            </div>
            <aside class="ds-page-meta">
                <div class="ds-doc-meta-label">Workflow</div>
                <div class="ds-doc-meta-value">Upload → Review → Analyse → Supersede</div>
            </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _render_upload(project_id: str) -> None:
    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Upload documents</h3>
            <span class="ds-motion-note">Success toast confirms registration</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    with st.expander("Register documents", expanded=False):
        files = st.file_uploader(
            "Choose one or more files",
            accept_multiple_files=True,
            key="register_uploader",
        )
        if st.button("Upload", type="primary", key="register_upload_btn"):
            if not files:
                st.warning("Select at least one file before uploading.")
                return
            payload = [(f.name, f.getvalue()) for f in files]
            try:
                reads = register_service.upload_documents(
                    project_id, payload, actor=config.settings.default_actor
                )
            except AppError as exc:
                st.error(exc.message)
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected error: {exc}")
                return
            st.success(f"Registered {len(reads)} document(s).")
            st.rerun()


def _build_filters() -> DocumentFilters:
    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Filter register</h3>
            <span class="ds-motion-note">Selected row drives the inspector</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    col_status, col_disc, col_priority, col_search = st.columns([1, 1, 1, 2])
    status_opts = ["(any)"] + [s.value for s in DocStatus]
    status_pick = col_status.selectbox("Status", status_opts, key="reg_f_status")
    discipline = col_disc.text_input(
        "Discipline", placeholder="e.g. HVAC", key="reg_f_disc"
    )
    priority_pick = col_priority.selectbox(
        "AI priority", _PRIORITY_FILTERS, key="reg_f_ai_priority"
    )
    search = col_search.text_input(
        "Search title / filename", key="reg_f_search"
    )
    ai_priority = None
    if priority_pick == "Unranked":
        ai_priority = "__UNRANKED__"
    elif priority_pick != "(any)":
        ai_priority = priority_pick
    return DocumentFilters(
        status=DocStatus(status_pick) if status_pick != "(any)" else None,
        discipline=discipline or None,
        search=search or None,
        ai_priority=ai_priority,
        limit=200,
    )


def _render_register_table(project_id: str, filters: DocumentFilters) -> None:
    try:
        docs = register_service.list_documents(project_id, filters)
    except AppError as exc:
        st.error(exc.message)
        return

    left_col, right_col = st.columns([1.45, 1])
    if not docs:
        with left_col:
            st.markdown(
                """
                <div class="ds-register-empty">
                    <div>
                        <strong>No documents match the current filter.</strong><br>
                        Upload drawings or relax the filters to repopulate the
                        register table.
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with right_col:
            st.markdown(
                """
                <section class="ds-doc-inspector">
                    <div class="ds-doc-title">
                        <h3>Document inspector</h3>
                    </div>
                    <div class="ds-doc-preview"></div>
                    <p style="color:#637184;margin-bottom:0">
                        Select a document to review metadata, status history,
                        supersede controls, and AI document analysis.
                    </p>
                </section>
                """,
                unsafe_allow_html=True,
            )
        return

    rows = [
        {
            "Fam": d.family_id or "",
            "Title": d.title or "",
            "Rev": d.current_rev or "",
            "Level": d.level or "",
            "Disc": d.discipline or "",
            "Status": d.status.value,
            "AI priority": d.ai_priority or "Unranked",
            "Filename": d.filename,
            "Updated": fmt_datetime_au(d.updated_at),
            "_id": d.document_id,
        }
        for d in docs
    ]
    label_for = {d.document_id: f"{d.filename} ({d.current_rev or '—'})" for d in docs}
    picked = st.session_state.get("reg_selected_doc")
    if picked not in label_for:
        picked = docs[0].document_id
        st.session_state["reg_selected_doc"] = picked

    with left_col:
        st.dataframe(
            rows,
            use_container_width=True,
            hide_index=True,
            column_config={"_id": None},
        )

    with right_col:
        picked = st.selectbox(
            "Inspect document",
            options=list(label_for.keys()),
            format_func=lambda k: label_for[k],
            key="reg_selected_doc",
        )
        chosen = next(d for d in docs if d.document_id == picked)
        _render_detail_panel(project_id, chosen, docs)


def _render_detail_panel(project_id: str, doc, all_docs) -> None:
    detail_key = f"det_{doc.document_id}"
    filename = escape(doc.filename)
    title = escape(doc.title or "Untitled document")
    rev = escape(doc.current_rev or "—")
    status = escape(doc.status.value)
    priority = escape(doc.ai_priority or "Unranked")
    stored_path = escape(doc.stored_path)
    st.markdown(
        f"""
        <section class="ds-doc-inspector">
            <div class="ds-doc-title">
                <div>
                    <h3>{filename}</h3>
                    <div class="ds-page-copy" style="font-size:.82rem">{title}</div>
                </div>
                <span class="ds-badge" style="background:#EAF1F7;color:#1E466D">Rev {rev}</span>
            </div>
            <div class="ds-doc-preview"></div>
            <div class="ds-doc-meta-grid">
                <div class="ds-doc-meta">
                    <div class="ds-doc-meta-label">Status</div>
                    <div class="ds-doc-meta-value">{status}</div>
                </div>
                <div class="ds-doc-meta">
                    <div class="ds-doc-meta-label">AI priority</div>
                    <div class="ds-doc-meta-value">{priority}</div>
                </div>
                <div class="ds-doc-meta">
                    <div class="ds-doc-meta-label">Discipline</div>
                    <div class="ds-doc-meta-value">{escape(doc.discipline or "—")}</div>
                </div>
                <div class="ds-doc-meta">
                    <div class="ds-doc-meta-label">Level</div>
                    <div class="ds-doc-meta-value">{escape(doc.level or "—")}</div>
                </div>
            </div>
            <div class="ds-doc-meta">
                <div class="ds-doc-meta-label">Stored path</div>
                <div class="ds-doc-meta-value">{stored_path}</div>
            </div>
        </section>
        """,
        unsafe_allow_html=True,
    )
    status_badge(doc.status.value, _STATUS_BADGE_KIND.get(doc.status, "info"))
    st.caption(f"Manual override: {'Yes' if doc.manual_override else 'No'}")

    with st.expander("Metadata / override", expanded=False):
        title = st.text_input("Title", value=doc.title or "", key=f"{detail_key}_title")
        family_id = st.text_input(
            "Family ID", value=doc.family_id or "", key=f"{detail_key}_family"
        )
        rev = st.text_input(
            "Revision",
            value=doc.current_rev or "",
            key=f"{detail_key}_rev",
            max_chars=6,
        )
        status_pick = st.selectbox(
            "Status",
            options=[s.value for s in DocStatus],
            index=[s.value for s in DocStatus].index(doc.status.value),
            key=f"{detail_key}_status",
        )
        level = st.text_input("Level", value=doc.level or "", key=f"{detail_key}_level")
        discipline = st.text_input(
            "Discipline", value=doc.discipline or "", key=f"{detail_key}_disc"
        )
        if st.button("💾 Save changes", type="primary", key=f"{detail_key}_save"):
            patch = DocumentPatch(
                title=title or None,
                family_id=family_id or None,
                revision=rev or None,
                status=DocStatus(status_pick),
                level=level or None,
                discipline=discipline or None,
            )
            try:
                register_service.patch_document(
                    project_id,
                    doc.document_id,
                    patch,
                    actor=config.settings.default_actor,
                )
                st.success("Saved.")
                st.rerun()
            except AppError as exc:
                st.error(exc.message)

    with st.expander("Status history / supersede", expanded=False):
        siblings = [
            d for d in all_docs
            if d.family_id and d.family_id == doc.family_id and d.document_id != doc.document_id
        ]
        if not siblings:
            st.caption("No other documents in this family.")
        else:
            target_map = {d.document_id: f"{d.filename} ({d.current_rev or '—'})" for d in siblings}
            target = st.selectbox(
                "Document being superseded by this one",
                options=list(target_map.keys()),
                format_func=lambda k: target_map[k],
                key=f"{detail_key}_supersede_target",
            )
            intent_key = f"supersede_intent_{doc.document_id}"
            if st.session_state.get(intent_key):
                st.warning(
                    f"Confirm: **{target_map[target]}** will be marked Superseded."
                )
                if st.button(
                    "✅ Confirm supersede",
                    type="primary",
                    key=f"{detail_key}_sup_confirm",
                ):
                    try:
                        register_service.mark_supersedes(
                            project_id,
                            doc.document_id,
                            target,
                            actor=config.settings.default_actor,
                        )
                        st.success("Marked superseded.")
                        st.session_state[intent_key] = False
                        st.rerun()
                    except AppError as exc:
                        st.error(exc.message)
            else:
                if st.button(
                    "Mark as superseded by this…", key=f"{detail_key}_sup_intent"
                ):
                    st.session_state[intent_key] = True
                    st.rerun()

    _render_document_analysis_panel(project_id, doc)


def _render_document_analysis_panel(project_id: str, doc) -> None:
    open_key = f"ai_doc_analyse_open_{doc.document_id}"
    st.markdown(
        """
        <div class="ds-register-title-row" style="margin-top:.8rem">
            <h3>AI analysis</h3>
            <span class="ds-badge" style="background:#EAF1F7;color:#1E466D">
                Draft
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("Analyse document", key=f"{open_key}_btn", use_container_width=True):
        st.session_state[open_key] = True
    if not st.session_state.get(open_key):
        st.caption(
            "Run local Gemma on this registered document for gaps, priority, "
            "and HVAC scope extraction. Drafts only — nothing is saved unless "
            "you click an existing app button."
        )
        return

    context = _document_analysis_context(doc)
    with st.container(border=True):
        st.caption(
            "Uses the registered file text plus document metadata. AI results "
            "are advisory drafts; RFI and Action buttons only pre-fill forms."
        )
        if not context.get("document_text"):
            st.warning(
                "No extractable text was found for this file. The model will "
                "only see register metadata.",
                icon="⚠️",
            )
        ready = _ai.render_ai_status(compact=True)
        gap_tab, priority_tab, scope_tab = st.tabs(
            ["Gaps + Risks", "Priority", "HVAC Scope"]
        )
        with gap_tab:
            _render_gap_scan_panel(project_id, doc, context, ready)
        with priority_tab:
            _render_priority_panel(project_id, doc, context, ready)
        with scope_tab:
            _render_hvac_scope_panel(project_id, doc, context, ready)


_DOC_TEXT_CHAR_LIMIT = 10_000  # ~2.5k tokens — conservative limit for 8k ctx window


def _document_analysis_context(doc) -> dict[str, Any]:
    text_key = f"ai_doc_text_{doc.document_id}"
    if text_key not in st.session_state:
        st.session_state[text_key] = project_knowledge_service.extract_document_text(
            doc.stored_path
        )
    full_text = st.session_state.get(text_key) or ""
    # Truncate long documents so the prompt fits within Ollama's context window.
    # The full text is kept in session state; only the prompt copy is capped.
    if len(full_text) > _DOC_TEXT_CHAR_LIMIT:
        text = full_text[:_DOC_TEXT_CHAR_LIMIT] + "\n[...document text truncated for AI processing...]"
    else:
        text = full_text
    return {
        "document": {
            "document_id": doc.document_id,
            "filename": doc.filename,
            "title": doc.title,
            "family_id": doc.family_id,
            "revision": doc.current_rev,
            "level": doc.level,
            "discipline": doc.discipline,
            "status": doc.status.value,
            "ai_priority": doc.ai_priority,
        },
        "document_text": text,
        "document_refs": sorted(set(_DRAWING_REF_RE.findall(full_text))),
        "text_extractable": bool(full_text and not full_text.startswith("[PDF text unavailable")),
    }


def _render_gap_scan_panel(
    project_id: str,
    doc,
    context: Mapping[str, Any],
    ready: bool,
) -> None:
    key = f"ai_doc_gap_{doc.document_id}"
    _render_json_task_controls(
        key=key,
        ready=ready,
        generate=lambda: ai_workflow_service.document_gap_scan(
            project_id, context, actor=config.settings.default_actor
        ),
        parser=ai_workflow_service.parse_document_gap_scan,
        button_label="Generate gap/risk scan",
    )
    state = st.session_state.get(key) or {}
    rows = state.get("parsed") or []
    if not rows:
        st.caption("No gap/risk JSON draft yet.")
        return
    for idx, row in enumerate(rows):
        _render_gap_or_risk_row(doc, row, idx)
    st.json(rows, expanded=False)


def _render_priority_panel(
    project_id: str,
    doc,
    context: Mapping[str, Any],
    ready: bool,
) -> None:
    key = f"ai_doc_priority_{doc.document_id}"
    _render_json_task_controls(
        key=key,
        ready=ready,
        generate=lambda: ai_workflow_service.document_priority(
            project_id, context, actor=config.settings.default_actor
        ),
        parser=ai_workflow_service.parse_document_priority,
        button_label="Generate priority ranking",
    )
    state = st.session_state.get(key) or {}
    parsed = state.get("parsed") or {}
    if not parsed:
        st.caption("No priority JSON draft yet.")
        return
    priority = parsed.get("priority") or "Medium"
    st.metric("Draft priority", priority)
    if parsed.get("reason"):
        st.write(parsed["reason"])
    signals = parsed.get("signals") or []
    if signals:
        st.markdown("**Signals**")
        for signal in signals:
            st.markdown(f"- {signal}")
    if parsed.get("recommended_action"):
        st.markdown("**Recommended action**")
        st.write(parsed["recommended_action"])
    apply_disabled = doc.ai_priority == priority
    if st.button(
        "Apply priority to register",
        key=f"{key}_apply",
        disabled=apply_disabled,
    ):
        try:
            register_service.patch_document(
                project_id,
                doc.document_id,
                DocumentPatch(ai_priority=priority),
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        st.success("Document priority updated.")
        st.rerun()
    st.json(parsed, expanded=False)


def _render_hvac_scope_panel(
    project_id: str,
    doc,
    context: Mapping[str, Any],
    ready: bool,
) -> None:
    key = f"ai_doc_scope_{doc.document_id}"
    _render_json_task_controls(
        key=key,
        ready=ready,
        generate=lambda: ai_workflow_service.hvac_scope_extract(
            project_id, context, actor=config.settings.default_actor
        ),
        parser=ai_workflow_service.parse_hvac_scope_extract,
        button_label="Generate HVAC scope",
    )
    state = st.session_state.get(key) or {}
    parsed = state.get("parsed") or {}
    if not parsed:
        st.caption("No HVAC scope JSON draft yet.")
        return
    scope_items = parsed.get("scope_items") or []
    if scope_items:
        st.dataframe(scope_items, use_container_width=True, hide_index=True)
    else:
        st.caption("No scope items extracted.")
    for label, field in (
        ("Exclusions", "exclusions"),
        ("Assumptions", "assumptions"),
        ("Clarifications needed", "clarifications_needed"),
    ):
        values = parsed.get(field) or []
        if values:
            st.markdown(f"**{label}**")
            for value in values:
                st.markdown(f"- {value}")
    st.json(parsed, expanded=False)


def _render_json_task_controls(
    *,
    key: str,
    ready: bool,
    generate: Callable[[], ai_workflow_service.AiWorkflowResult],
    parser: Callable[[str], Any],
    button_label: str,
) -> None:
    has_result = bool(st.session_state.get(key))
    col_generate, col_clear = st.columns([2, 1])
    run = col_generate.button(
        "Regenerate" if has_result else button_label,
        key=f"{key}_generate",
        disabled=not ready,
        use_container_width=True,
    )
    clear = col_clear.button(
        "Clear",
        key=f"{key}_clear",
        disabled=not has_result,
        use_container_width=True,
    )
    if clear:
        st.session_state.pop(key, None)
        st.rerun()
    if not run:
        return
    try:
        with st.spinner(f"Asking {config.settings.local_ai_model}..."):
            result = generate()
            parsed = parser(result.content)
    except AppError as exc:
        st.error(exc.message)
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Unexpected local AI error: {exc}")
        return
    st.session_state[key] = {
        "raw": result.content,
        "parsed": parsed,
        "model": result.model,
        "audit_id": result.audit_id,
    }
    st.toast(
        "Draft generated. Review before using the handoff buttons. Only an "
        "`ai_assist` audit row was written."
    )


def _render_gap_or_risk_row(doc, row: Mapping[str, Any], idx: int) -> None:
    with st.container(border=True):
        col_body, col_actions = st.columns([3, 1])
        with col_body:
            st.markdown(
                f"**{row.get('type', 'Risk')}: {row.get('title', 'Untitled')}**"
            )
            st.caption(
                f"{row.get('trade', 'Other')} · {row.get('priority', 'Medium')} "
                f"· Evidence: {row.get('evidence', 'TBD')}"
            )
            if row.get("description"):
                st.write(row["description"])
        with col_actions:
            if st.button(
                "Draft RFI",
                key=f"ai_doc_gap_{doc.document_id}_{idx}_rfi",
                use_container_width=True,
            ):
                _prefill_rfi_from_gap(doc, row)
            if st.button(
                "Create action",
                key=f"ai_doc_gap_{doc.document_id}_{idx}_action",
                use_container_width=True,
            ):
                _prefill_action_from_gap(doc, row)


def _prefill_rfi_from_gap(doc, row: Mapping[str, Any]) -> None:
    st.session_state["rfi_create_prefill"] = {
        "title": row.get("suggested_rfi_title") or row.get("title") or "",
        "query_text": row.get("suggested_rfi_query")
        or row.get("description")
        or "",
        "related_drawing_id": doc.document_id,
    }
    st.session_state["nav"] = "RFIs"
    st.rerun()


def _prefill_action_from_gap(doc, row: Mapping[str, Any]) -> None:
    st.session_state["action_create_prefill"] = {
        "title": row.get("title") or "",
        "description": row.get("description") or "",
        "trade": row.get("trade") or "Other",
        "priority": row.get("priority") or ActionPriority.MEDIUM.value,
        "source_document_id": doc.document_id,
        "notes": f"Drafted from AI document gap scan evidence: {row.get('evidence', 'TBD')}",
    }
    st.session_state["nav"] = "Action Register"
    st.rerun()


def render() -> None:
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return
    with st.container(border=True):
        _render_upload(project_id)
        filters = _build_filters()
    _render_register_table(project_id, filters)
