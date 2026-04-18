"""Document Register page. UI/UX §5.2.

Upload flow: multi-select file input → register_service.upload_documents.
Override UX: after parse, user can flip fields via the detail panel; saving
sets manual_override=True. Supersede: two-step confirm dialog.
"""

from __future__ import annotations

import streamlit as st

from src import config
from src.domain.enums import DocStatus
from src.domain.errors import AppError
from src.domain.models import DocumentFilters, DocumentPatch
from src.infrastructure.fmt import fmt_datetime_au
from src.services import register_service
from src.ui._components import status_badge

_STATUS_BADGE_KIND = {
    DocStatus.DRAFT: "muted",
    DocStatus.FOR_REVIEW: "info",
    DocStatus.ISSUED: "info",
    DocStatus.FOR_CONSTRUCTION: "success",
    DocStatus.SUPERSEDED: "warning",
    DocStatus.VOID: "critical",
}


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _render_upload(project_id: str) -> None:
    with st.expander("⬆ Register documents", expanded=False):
        files = st.file_uploader(
            "Choose one or more files",
            accept_multiple_files=True,
            key="register_uploader",
        )
        if st.button(
            "Upload", type="primary", disabled=not files, key="register_upload_btn"
        ):
            payload = [(f.name, f.getvalue()) for f in files]
            try:
                reads = register_service.upload_documents(
                    project_id, payload, actor=config.settings.default_actor
                )
            except AppError as exc:
                st.error(f"{exc.code}: {exc.message}")
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected error: {exc}")
                return
            st.success(f"Registered {len(reads)} document(s).")
            st.rerun()


def _build_filters() -> DocumentFilters:
    col_status, col_disc, col_search = st.columns([1, 1, 2])
    status_opts = ["(any)"] + [s.value for s in DocStatus]
    status_pick = col_status.selectbox("Status", status_opts, key="reg_f_status")
    discipline = col_disc.text_input(
        "Discipline", placeholder="e.g. HVAC", key="reg_f_disc"
    )
    search = col_search.text_input(
        "Search title / filename", key="reg_f_search"
    )
    return DocumentFilters(
        status=DocStatus(status_pick) if status_pick != "(any)" else None,
        discipline=discipline or None,
        search=search or None,
        limit=200,
    )


def _render_register_table(project_id: str, filters: DocumentFilters) -> None:
    try:
        docs = register_service.list_documents(project_id, filters)
    except AppError as exc:
        st.error(f"{exc.code}: {exc.message}")
        return

    if not docs:
        st.caption("No documents match the current filter.")
        return

    rows = [
        {
            "Fam": d.family_id or "",
            "Title": d.title or "",
            "Rev": d.current_rev or "",
            "Level": d.level or "",
            "Disc": d.discipline or "",
            "Status": d.status.value,
            "Filename": d.filename,
            "Updated": fmt_datetime_au(d.updated_at),
            "_id": d.document_id,
        }
        for d in docs
    ]
    st.dataframe(
        rows,
        use_container_width=True,
        hide_index=True,
        column_config={"_id": None},
    )

    # Detail panel — select by document_id
    label_for = {d.document_id: f"{d.filename} ({d.current_rev or '—'})" for d in docs}
    picked = st.selectbox(
        "Select a document to edit / supersede",
        options=["(none)"] + list(label_for.keys()),
        format_func=lambda k: "(none)" if k == "(none)" else label_for[k],
        key="reg_selected_doc",
    )
    if picked != "(none)":
        chosen = next(d for d in docs if d.document_id == picked)
        _render_detail_panel(project_id, chosen, docs)


def _render_detail_panel(project_id: str, doc, all_docs) -> None:
    st.divider()
    st.subheader(doc.filename)
    col_a, col_b = st.columns(2)

    with col_a:
        st.caption("Metadata")
        title = st.text_input("Title", value=doc.title or "", key="det_title")
        family_id = st.text_input(
            "Family ID", value=doc.family_id or "", key="det_family"
        )
        rev = st.text_input(
            "Revision", value=doc.current_rev or "", key="det_rev", max_chars=6
        )
        status_pick = st.selectbox(
            "Status",
            options=[s.value for s in DocStatus],
            index=[s.value for s in DocStatus].index(doc.status.value),
            key="det_status",
        )
        level = st.text_input("Level", value=doc.level or "", key="det_level")
        discipline = st.text_input(
            "Discipline", value=doc.discipline or "", key="det_disc"
        )
        if st.button("💾 Save changes", type="primary", key="det_save"):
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
                st.error(f"{exc.code}: {exc.message}")

    with col_b:
        st.caption("Status & history")
        status_badge(doc.status.value, _STATUS_BADGE_KIND.get(doc.status, "info"))
        st.write(f"**Manual override:** {'Yes' if doc.manual_override else 'No'}")
        st.write(f"**Stored path:** `{doc.stored_path}`")

        st.markdown("---")
        st.caption("Supersede")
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
                key="det_supersede_target",
            )
            intent_key = f"supersede_intent_{doc.document_id}"
            if st.session_state.get(intent_key):
                st.warning(
                    f"Confirm: **{target_map[target]}** will be marked Superseded."
                )
                if st.button("✅ Confirm supersede", type="primary", key="det_sup_confirm"):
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
                        st.error(f"{exc.code}: {exc.message}")
            else:
                if st.button("Mark as superseded by this…", key="det_sup_intent"):
                    st.session_state[intent_key] = True
                    st.rerun()


def render() -> None:
    st.header("Document Register")
    project_id = _require_project()
    if not project_id:
        return
    _render_upload(project_id)
    filters = _build_filters()
    _render_register_table(project_id, filters)
