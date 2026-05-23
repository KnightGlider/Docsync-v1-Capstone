"""Document Register page. UI/UX §5.2.

Upload flow: multi-select file input → register_service.upload_documents.
Override UX: after parse, user can flip fields via the detail panel; saving
sets manual_override=True. Supersede: two-step confirm dialog.
"""

from __future__ import annotations

import base64
import hashlib
import re
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from src import config
from src.domain.enums import ActionPriority, DocStatus
from src.domain.errors import AppError
from src.domain.models import (
    DocumentFilters,
    DocumentPatch,
    DocumentPlaceholderCreate,
    DocumentPlaceholderRead,
    DocumentSeriesCreate,
    DocumentSeriesRead,
    StagedUpload,
)
from src.infrastructure import excel_tools
from src.services import ai_workflow_service, project_knowledge_service, register_service
from src.ui import _ai
from src.ui._components import (
    get_page_filters,
    navigate_with_prefill,
    set_page_filters,
    status_badge,
)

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
_FLOW_VALUE_RE = re.compile(
    r"\b(\d{1,3}(?:,\d{3})*(?:\.\d+)?)\s*(L/S|LPS|M3/S|M³/S|CFM)\b",
    re.IGNORECASE,
)


def _load_library(project_id: str) -> tuple[list[DocumentSeriesRead], list[DocumentPlaceholderRead]]:
    register_service.ensure_default_series(
        project_id, actor=config.settings.default_actor
    )
    return (
        register_service.list_series(project_id),
        register_service.list_placeholders(project_id),
    )


def _age_label(uploaded_at: str | None) -> str:
    if not uploaded_at:
        return ""
    try:
        s = uploaded_at.replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        days = (datetime.now(timezone.utc) - dt).days
        if days == 0:
            return "Today"
        elif days == 1:
            return "Yesterday"
        elif days < 7:
            return f"{days}d ago"
        elif days < 30:
            return f"{days // 7}w ago"
        else:
            return f"{days // 30}mo ago"
    except Exception:  # noqa: BLE001
        return ""


def _get_library_cached(
    project_id: str,
) -> tuple[list[DocumentSeriesRead], list[DocumentPlaceholderRead]]:
    """Return library tree, rebuilding only when _lib_dirty_{project_id} is flagged."""
    cache_key = f"_lib_cache_{project_id}"
    dirty_key = f"_lib_dirty_{project_id}"
    if cache_key not in st.session_state or st.session_state.get(dirty_key):
        st.session_state[cache_key] = _load_library(project_id)
        st.session_state.pop(dirty_key, None)
    return st.session_state[cache_key]


def _get_docs_cached(project_id: str, filters: "DocumentFilters") -> list:
    """Return document list, re-querying only when filters change or dirty flag is set."""
    filter_hash = hashlib.md5(
        str(sorted(filters.model_dump().items())).encode()
    ).hexdigest()[:8]
    cache_key = f"_docs_cache_{project_id}_{filter_hash}"
    dirty_key = f"_docs_dirty_{project_id}"
    if cache_key not in st.session_state or st.session_state.get(dirty_key):
        st.session_state[cache_key] = register_service.list_documents(project_id, filters)
        st.session_state.pop(dirty_key, None)
    return st.session_state[cache_key]


def _mark_register_dirty(
    project_id: str, *, library: bool = False, documents: bool = True
) -> None:
    """Invalidate Register session caches after a write."""
    if library:
        st.session_state[f"_lib_dirty_{project_id}"] = True
        st.session_state.pop(f"_lib_cache_{project_id}", None)
    if documents:
        st.session_state[f"_docs_dirty_{project_id}"] = True
        prefix = f"_docs_cache_{project_id}_"
        for key in [k for k in st.session_state if str(k).startswith(prefix)]:
            st.session_state.pop(key, None)


def _series_label(
    series_id: str | None,
    series_map: Mapping[str, DocumentSeriesRead],
) -> str:
    if not series_id or series_id not in series_map:
        return "Unfiled"
    row = series_map[series_id]
    if row.parent_series_id and row.parent_series_id in series_map:
        return f"{series_map[row.parent_series_id].name} / {row.name}"
    return row.name


def _placeholder_label(
    placeholder_id: str | None,
    placeholder_map: Mapping[str, DocumentPlaceholderRead],
) -> str:
    if not placeholder_id or placeholder_id not in placeholder_map:
        return "Auto slot"
    return placeholder_map[placeholder_id].title


def _display_revision(revision: str | None) -> str:
    if not revision:
        return ""
    match = re.fullmatch(r"Rev(?:ision)?\s*([A-Z0-9]{1,3})", revision, re.IGNORECASE)
    return match.group(1).upper() if match else revision


def _storage_revision(revision: str | None) -> str | None:
    clean = (revision or "").strip()
    if not clean:
        return None
    if clean.upper().startswith("REV"):
        return clean
    return f"Rev{clean.upper()}"


def _render_page_header() -> None:
    st.markdown(
        """
        <section class="ds-page-head">
            <div class="ds-page-head-body">
                <div class="ds-page-icon">
                    <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                        <path d="M6 4h9l4 4v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1Z"/>
                        <path d="M15 4v4h4"/>
                        <path d="M9 12h6M9 15h4"/>
                        <rect x="3" y="7" width="7" height="9" rx="1" opacity="0.45"/>
                    </svg>
                </div>
                <div>
                    <div class="ds-page-kicker">Document control</div>
                    <h1>Document Register</h1>
                    <div class="ds-page-copy">
                        Organise documents into series and live placeholders, keep
                        superseded revisions mirrored out of the in-use library, and
                        index equipment evidence from every extractable upload.
                    </div>
                </div>
            </div>
            <aside class="ds-page-meta">
                <div class="ds-doc-meta-label">Workflow</div>
                <div class="ds-doc-meta-value">Series → Slot → Current rev → Superseded</div>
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


def _render_upload(
    project_id: str,
    series: list[DocumentSeriesRead],
    placeholders: list[DocumentPlaceholderRead],
) -> None:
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
        series_options = ["__AUTO__"] + [s.series_id for s in series]
        series_map = {s.series_id: s for s in series}
        placeholder_map = {p.placeholder_id: p for p in placeholders}
        target_series = st.selectbox(
            "Target series",
            options=series_options,
            format_func=lambda k: "Auto classify from filename" if k == "__AUTO__" else _series_label(k, series_map),
            key="register_upload_series",
        )
        compatible_placeholders = [
            p
            for p in placeholders
            if target_series == "__AUTO__" or p.series_id == target_series
        ]
        placeholder_options = ["__AUTO__"] + [p.placeholder_id for p in compatible_placeholders]
        target_placeholder = st.selectbox(
            "Target placeholder",
            options=placeholder_options,
            format_func=lambda k: "Auto create or match by family" if k == "__AUTO__" else _placeholder_label(k, placeholder_map),
            key="register_upload_placeholder",
        )
        files = st.file_uploader(
            "Choose one or more files",
            accept_multiple_files=True,
            key="register_uploader",
        )
        staged_key = f"register_staged_uploads_{project_id}"
        if st.button("Preview upload", type="primary", key="register_upload_preview_btn"):
            if not files:
                st.warning("Select at least one file before uploading.")
                return
            staged_uploads = []
            try:
                for uploaded in files:
                    staged = register_service.analyze_upload(
                        project_id,
                        uploaded.name,
                        uploaded.getvalue(),
                    )
                    if target_series != "__AUTO__":
                        staged = staged.model_copy(update={"matched_series_id": target_series})
                    if target_placeholder != "__AUTO__":
                        staged = staged.model_copy(
                            update={"matched_placeholder_id": target_placeholder}
                        )
                    staged_uploads.append(staged)
            except AppError as exc:
                st.error(exc.message)
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected error: {exc}")
                return
            st.session_state[staged_key] = staged_uploads
            st.success(
                f"Preview ready for {len(staged_uploads)} document(s). "
                "Review detected fields before committing."
            )

        staged_uploads: list[StagedUpload] = st.session_state.get(staged_key, [])
        if not staged_uploads:
            return

        st.markdown("#### Preview & confirm upload")
        edited_uploads: list[StagedUpload] = []
        status_options = [status.value for status in DocStatus]
        for idx, staged in enumerate(staged_uploads):
            with st.container(border=True):
                st.markdown(f"**{escape(staged.filename)}**")
                col_a, col_b, col_c = st.columns(3)
                title = col_a.text_input(
                    "Title",
                    value=staged.detected_title or "",
                    key=f"reg_stage_title_{idx}",
                )
                revision = col_b.text_input(
                    "Revision",
                    value=staged.detected_revision or "",
                    key=f"reg_stage_rev_{idx}",
                )
                status = col_c.selectbox(
                    "Status",
                    status_options,
                    index=(
                        status_options.index(staged.detected_status)
                        if staged.detected_status in status_options
                        else status_options.index(DocStatus.DRAFT.value)
                    ),
                    key=f"reg_stage_status_{idx}",
                )

                col_d, col_e, col_f = st.columns(3)
                discipline = col_d.text_input(
                    "Discipline",
                    value=staged.detected_discipline or "",
                    key=f"reg_stage_disc_{idx}",
                )
                level = col_e.text_input(
                    "Level",
                    value=staged.detected_level or "",
                    key=f"reg_stage_level_{idx}",
                )
                series_pick = col_f.selectbox(
                    "Series",
                    ["__NONE__", *[s.series_id for s in series]],
                    index=(
                        [s.series_id for s in series].index(staged.matched_series_id) + 1
                        if staged.matched_series_id in {s.series_id for s in series}
                        else 0
                    ),
                    format_func=lambda k: "None" if k == "__NONE__" else _series_label(k, series_map),
                    key=f"reg_stage_series_{idx}",
                )

                compatible = [
                    p for p in placeholders if series_pick == "__NONE__" or p.series_id == series_pick
                ]
                placeholder_ids = [p.placeholder_id for p in compatible]
                placeholder_pick = st.selectbox(
                    "Placeholder",
                    ["__NONE__", *placeholder_ids],
                    index=(
                        placeholder_ids.index(staged.matched_placeholder_id) + 1
                        if staged.matched_placeholder_id in placeholder_ids
                        else 0
                    ),
                    format_func=lambda k: "None" if k == "__NONE__" else _placeholder_label(k, placeholder_map),
                    key=f"reg_stage_placeholder_{idx}",
                )
                if staged.supersede_filename:
                    st.warning(
                        "This upload will supersede current document "
                        f"`{staged.supersede_filename}`."
                    )
                if staged.equipment_facts:
                    st.caption(
                        f"Detected {len(staged.equipment_facts)} equipment fact(s) for later review."
                    )
                    st.dataframe(
                        staged.equipment_facts,
                        use_container_width=True,
                        hide_index=True,
                    )
                edited_uploads.append(
                    staged.model_copy(
                        update={
                            "detected_title": title or None,
                            "detected_revision": revision or None,
                            "detected_status": status,
                            "detected_discipline": discipline or None,
                            "detected_level": level or None,
                            "matched_series_id": None if series_pick == "__NONE__" else series_pick,
                            "matched_placeholder_id": (
                                None if placeholder_pick == "__NONE__" else placeholder_pick
                            ),
                        }
                    )
                )

        col_confirm, col_cancel = st.columns([1, 1])
        if col_cancel.button("Cancel preview", key="register_upload_preview_cancel"):
            st.session_state.pop(staged_key, None)
            st.rerun()
        if col_confirm.button(
            "Confirm upload",
            type="primary",
            key="register_upload_confirm_btn",
        ):
            try:
                document_ids = [
                    register_service.commit_staged_upload(
                        project_id,
                        staged,
                        actor=config.settings.default_actor,
                    )
                    for staged in edited_uploads
                ]
            except AppError as exc:
                st.error(exc.message)
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected error: {exc}")
                return
            st.session_state.pop(staged_key, None)
            _mark_register_dirty(project_id, library=True)
            st.success(
                f"Registered {len(document_ids)} document(s): "
                + ", ".join(f"`{doc_id}`" for doc_id in document_ids)
            )
            st.rerun()


def _render_library_manager(
    project_id: str,
    series: list[DocumentSeriesRead],
    placeholders: list[DocumentPlaceholderRead],
) -> None:
    series_map = {s.series_id: s for s in series}
    placeholder_counts: dict[str, int] = {}
    filled_count = 0
    for placeholder in placeholders:
        placeholder_counts[placeholder.series_id] = (
            placeholder_counts.get(placeholder.series_id, 0) + 1
        )
        if placeholder.current_document_id:
            filled_count += 1

    st.markdown(
        f"""
        <div class="ds-register-title-row">
            <h3>Document library</h3>
            <span class="ds-motion-note">{len(series)} series · {len(placeholders)} placeholders · {filled_count} live docs</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    rows = [
        {
            "Series": _series_label(s.series_id, series_map),
            "Code": s.code,
            "Preset": "Yes" if s.is_preset else "No",
            "Placeholders": placeholder_counts.get(s.series_id, 0),
        }
        for s in series
    ]
    col_tree, col_create = st.columns([1.25, 1])
    with col_tree:
        st.dataframe(rows, use_container_width=True, hide_index=True)
    with col_create:
        with st.expander("Create series / placeholder", expanded=False):
            parent_options = ["__ROOT__"] + [s.series_id for s in series]
            parent = st.selectbox(
                "Parent series",
                parent_options,
                format_func=lambda k: "Top level" if k == "__ROOT__" else _series_label(k, series_map),
                key="reg_new_series_parent",
            )
            new_series = st.text_input(
                "New series name", placeholder="e.g. Fan Coil Units", key="reg_new_series_name"
            )
            new_code = st.text_input(
                "Code", placeholder="Optional, e.g. FCU", key="reg_new_series_code"
            )
            if st.button("Create series", key="reg_new_series_btn"):
                try:
                    register_service.create_series(
                        project_id,
                        DocumentSeriesCreate(
                            name=new_series,
                            code=new_code or None,
                            parent_series_id=None if parent == "__ROOT__" else parent,
                        ),
                        actor=config.settings.default_actor,
                    )
                except AppError as exc:
                    st.error(exc.message)
                else:
                    st.success("Series created.")
                    _mark_register_dirty(project_id, library=True, documents=False)
                    st.rerun()

            target_series = st.selectbox(
                "Placeholder series",
                [s.series_id for s in series],
                format_func=lambda k: _series_label(k, series_map),
                key="reg_new_placeholder_series",
            )
            placeholder_title = st.text_input(
                "Placeholder title",
                placeholder="e.g. AHU schedule",
                key="reg_new_placeholder_title",
            )
            placeholder_family = st.text_input(
                "Family ID",
                placeholder="Optional, auto-matched during upload",
                key="reg_new_placeholder_family",
            )
            if st.button("Create placeholder", key="reg_new_placeholder_btn"):
                try:
                    register_service.create_placeholder(
                        project_id,
                        DocumentPlaceholderCreate(
                            series_id=target_series,
                            title=placeholder_title,
                            family_id=placeholder_family or None,
                        ),
                        actor=config.settings.default_actor,
                    )
                except AppError as exc:
                    st.error(exc.message)
                else:
                    st.success("Placeholder created.")
                    _mark_register_dirty(project_id, library=True, documents=False)
                    st.rerun()

        with st.expander("Trash series", expanded=False):
            if not series:
                st.caption("No series available.")
            else:
                trash_pick = st.selectbox(
                    "Series to trash",
                    [s.series_id for s in series],
                    format_func=lambda k: _series_label(k, series_map),
                    key="reg_trash_series_pick",
                )
                st.warning(
                    "This marks the series, child series, placeholders, and "
                    "documents as no longer live. Managed files are kept for audit."
                )
                intent_key = f"trash_series_intent_{trash_pick}"
                if st.session_state.get(intent_key):
                    if st.button(
                        "Confirm trash series",
                        type="primary",
                        key="reg_trash_series_confirm",
                    ):
                        try:
                            register_service.trash_series(
                                project_id,
                                trash_pick,
                                actor=config.settings.default_actor,
                            )
                        except AppError as exc:
                            st.error(exc.message)
                        else:
                            st.success("Series moved out of the live library.")
                            st.session_state[intent_key] = False
                            _mark_register_dirty(project_id, library=True)
                            st.rerun()
                elif st.button("Trash selected series", key="reg_trash_series_btn"):
                    st.session_state[intent_key] = True
                    st.rerun()

        with st.expander("Trash placeholder", expanded=False):
            if not placeholders:
                st.caption("No placeholders available.")
            else:
                placeholder_options = [p.placeholder_id for p in placeholders]
                placeholder_map = {p.placeholder_id: p for p in placeholders}
                trash_ph_pick = st.selectbox(
                    "Placeholder to trash",
                    placeholder_options,
                    format_func=lambda k: f"{placeholder_map[k].title} ({_series_label(placeholder_map[k].series_id, series_map)})",
                    key="reg_trash_placeholder_pick",
                )
                st.warning(
                    "This marks the placeholder as no longer live and clears the "
                    "current document link. Linked documents are kept as unfiled."
                )
                ph_intent_key = f"trash_ph_intent_{trash_ph_pick}"
                if st.session_state.get(ph_intent_key):
                    if st.button(
                        "Confirm trash placeholder",
                        type="primary",
                        key="reg_trash_ph_confirm",
                    ):
                        try:
                            register_service.trash_placeholder(
                                project_id,
                                trash_ph_pick,
                                actor=config.settings.default_actor,
                            )
                        except AppError as exc:
                            st.error(exc.message)
                        else:
                            st.success("Placeholder moved out of the live library.")
                            st.session_state[ph_intent_key] = False
                            _mark_register_dirty(project_id, library=True)
                            st.rerun()
                elif st.button("Trash selected placeholder", key="reg_trash_ph_btn"):
                    st.session_state[ph_intent_key] = True
                    st.rerun()


def _build_filters(
    series: list[DocumentSeriesRead],
    placeholders: list[DocumentPlaceholderRead],
) -> tuple[DocumentFilters, str]:
    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Filter register</h3>
            <span class="ds-motion-note">Selected row drives the inspector</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    series_map = {s.series_id: s for s in series}
    placeholder_map = {p.placeholder_id: p for p in placeholders}
    saved = get_page_filters("register")
    defaults = {
        "reg_status_filter": saved.get("status", "(any)"),
        "reg_discipline_filter": saved.get("discipline", ""),
        "reg_f_ai_priority": saved.get("ai_priority", "(any)"),
        "reg_series_filter": saved.get("series_id", "(any)"),
        "reg_search_box": saved.get("search", ""),
        "reg_f_placeholder": saved.get("placeholder_id", "(any)"),
        "reg_eq_tag_filter": saved.get("eq_tag", ""),
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
    col_status, col_disc, col_priority, col_series, col_search = st.columns(
        [1, 1, 1, 1.2, 2]
    )
    status_opts = ["(any)"] + [s.value for s in DocStatus]
    status_pick = col_status.selectbox("Status", status_opts, key="reg_status_filter")
    discipline = col_disc.text_input(
        "Discipline", placeholder="e.g. HVAC", key="reg_discipline_filter"
    )
    priority_pick = col_priority.selectbox(
        "AI priority", _PRIORITY_FILTERS, key="reg_f_ai_priority"
    )
    series_pick = col_series.selectbox(
        "Series",
        ["(any)"] + [s.series_id for s in series],
        format_func=lambda k: "(any)" if k == "(any)" else _series_label(k, series_map),
        key="reg_series_filter",
    )
    search = col_search.text_input(
        "Search title / filename", key="reg_search_box"
    )
    col_placeholder, col_eq_tag, col_clear = st.columns([2, 1, 1])
    placeholder_pick = col_placeholder.selectbox(
        "Placeholder",
        ["(any)"] + [p.placeholder_id for p in placeholders],
        format_func=lambda k: "(any)" if k == "(any)" else _placeholder_label(k, placeholder_map),
        key="reg_f_placeholder",
    )
    eq_tag_filter = col_eq_tag.text_input(
        "Filter by equipment tag",
        placeholder="e.g. AHU-L03",
        key="reg_eq_tag_filter",
    )
    with col_clear:
        st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        if st.button("✕ Clear filters", key="register_clear_filters", use_container_width=True):
            for k in ["reg_status_filter", "reg_discipline_filter", "reg_f_ai_priority", "reg_series_filter", "reg_search_box", "reg_f_placeholder", "reg_eq_tag_filter"]:
                st.session_state.pop(k, None)
            set_page_filters("register", {})
            st.rerun()
    ai_priority = None
    if priority_pick == "Unranked":
        ai_priority = "__UNRANKED__"
    elif priority_pick != "(any)":
        ai_priority = priority_pick
    set_page_filters(
        "register",
        {
            "status": status_pick,
            "discipline": discipline,
            "ai_priority": priority_pick,
            "series_id": series_pick,
            "placeholder_id": placeholder_pick,
            "search": search,
            "eq_tag": eq_tag_filter,
        },
    )
    doc_filters = DocumentFilters(
        status=DocStatus(status_pick) if status_pick != "(any)" else None,
        discipline=discipline or None,
        series_id=None if series_pick == "(any)" else series_pick,
        placeholder_id=None if placeholder_pick == "(any)" else placeholder_pick,
        search=search or None,
        ai_priority=ai_priority,
        limit=200,
    )
    return doc_filters, eq_tag_filter


def _render_grouped_register(
    docs: list,
    series_map: Mapping[str, DocumentSeriesRead],
    placeholder_map: Mapping[str, DocumentPlaceholderRead],
    selected_id: str,
    eq_count_map: Mapping[str, int] | None = None,
) -> str:
    """Return an HTML string for the grouped register view (Series → Slot → Doc rows)."""
    from collections import defaultdict

    _STATUS_CSS = {
        DocStatus.DRAFT: ("ds-reg-status--draft", "DRAFT"),
        DocStatus.FOR_REVIEW: ("ds-reg-status--for-review", "FOR REVIEW"),
        DocStatus.ISSUED: ("ds-reg-status--issued", "ISSUED"),
        DocStatus.FOR_CONSTRUCTION: ("ds-reg-status--for-construction", "IFC"),
        DocStatus.SUPERSEDED: ("ds-reg-status--superseded", "SUPERSEDED"),
        DocStatus.VOID: ("ds-reg-status--void", "VOID"),
    }
    _SLOT_FADE = {
        DocStatus.SUPERSEDED: "ds-reg-slot--superseded",
        DocStatus.VOID: "ds-reg-slot--void",
    }
    _PRIORITY_DOT = {
        "Critical": "#ef4444",
        "High": "#f97316",
        "Medium": "#f59e0b",
        "Low": "#22c55e",
    }
    _SERIES_ICONS = {
        "Architectural": "🏛",
        "Structural": "🔩",
        "Mechanical": "⚙️",
        "Electrical": "⚡",
        "Civil": "🗺",
        "Fire": "🔥",
        "Hydraulic": "💧",
        "Hydraulics": "💧",
        "Commissioning": "✅",
    }

    def _slot_html(doc) -> str:
        rev = _display_revision(doc.current_rev) or "—"
        status_css, status_label = _STATUS_CSS.get(doc.status, ("", doc.status.value))
        fade_cls = _SLOT_FADE.get(doc.status, "")
        sel_cls = "ds-reg-slot--selected" if doc.document_id == selected_id else ""
        ph_label = escape(_placeholder_label(doc.placeholder_id, placeholder_map))
        fam = escape(doc.family_id or doc.title or doc.filename)
        fname = escape(doc.filename)
        disc = escape(doc.discipline or "")
        lvl = escape(doc.level or "")
        priority = doc.ai_priority or ""
        dot_color = _PRIORITY_DOT.get(priority, "#4b5563")
        eq_count = (eq_count_map or {}).get(doc.document_id, 0)
        age = escape(_age_label(getattr(doc, "uploaded_at", None)))

        tags_html = ""
        if disc:
            tags_html += f'<span class="ds-reg-tag">{disc}</span>'
        if lvl:
            tags_html += f'<span class="ds-reg-tag">{lvl}</span>'
        if eq_count:
            tags_html += f'<span class="ds-reg-tag">{eq_count} equip.</span>'
        if age:
            tags_html += f'<span class="ds-reg-tag ds-reg-tag--age">{age}</span>'
        if tags_html:
            tags_html = f'<div class="ds-reg-slot-tags">{tags_html}</div>'

        return f"""
<div class="ds-reg-slot {fade_cls} {sel_cls}" data-doc-id="{escape(doc.document_id)}">
  <div class="ds-reg-slot-main">
    <div class="ds-reg-slot-placeholder">{ph_label}</div>
    <div class="ds-reg-slot-family" title="{fam}">{fam}</div>
    <div class="ds-reg-slot-filename">{fname}</div>
    {tags_html}
  </div>
  <div class="ds-reg-slot-meta">
    <span class="ds-reg-priority-dot" title="{escape(priority or 'Unranked')}"
          style="background:{dot_color}"></span>
    <span class="ds-reg-rev">{escape(rev)}</span>
    <span class="ds-reg-status {status_css}">{status_label}</span>
  </div>
</div>"""

    # Group: parent_series_label → child_series_label → [docs]
    # child_series_label == "__TOP__" means doc belongs directly to the parent series
    top_groups: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    unfiled: list = []

    for doc in docs:
        label = _series_label(doc.series_id, series_map)
        if label == "Unfiled":
            unfiled.append(doc)
        elif " / " in label:
            parent, child = label.split(" / ", 1)
            top_groups[parent][child].append(doc)
        else:
            top_groups[label]["__TOP__"].append(doc)

    html_parts: list[str] = ['<div class="ds-reg-view">']

    def _series_block(series_name: str, sub_groups: dict[str, list]) -> None:
        icon = _SERIES_ICONS.get(series_name, "📁")
        count = sum(len(v) for v in sub_groups.values())
        html_parts.append(f"""
<div class="ds-reg-series">
  <div class="ds-reg-series-header">
    <span class="ds-reg-series-name">{icon}&nbsp;&nbsp;{escape(series_name)}</span>
    <span class="ds-reg-series-count">{count} doc{"s" if count != 1 else ""}</span>
  </div>""")

        # Direct-children (no sub-series) first
        for doc in sub_groups.get("__TOP__", []):
            html_parts.append(_slot_html(doc))

        # Sub-series groups
        for child_name, child_docs in sub_groups.items():
            if child_name == "__TOP__":
                continue
            html_parts.append(f"""
  <div class="ds-reg-subseries-header">
    <span class="ds-reg-subseries-name">{escape(child_name)}</span>
    <span class="ds-reg-series-count">{len(child_docs)}</span>
  </div>""")
            for doc in child_docs:
                html_parts.append(_slot_html(doc))

        html_parts.append("</div>")  # close ds-reg-series

    for series_name, sub_groups in top_groups.items():
        _series_block(series_name, sub_groups)

    if unfiled:
        _series_block("Unfiled", {"__TOP__": unfiled})

    html_parts.append("</div>")
    return "".join(html_parts)


def _render_register_table(
    project_id: str,
    filters: DocumentFilters,
    series: list[DocumentSeriesRead],
    placeholders: list[DocumentPlaceholderRead],
    eq_tag_filter: str = "",
) -> None:
    try:
        docs = _get_docs_cached(project_id, filters)
    except AppError as exc:
        st.error(exc.message)
        return

    series_map = {s.series_id: s for s in series}
    placeholder_map = {p.placeholder_id: p for p in placeholders}
    try:
        equipment_facts = register_service.search_equipment_documents(project_id)
    except AppError:
        equipment_facts = []
    eq_count_map = Counter(f.document_id for f in equipment_facts)

    if eq_tag_filter.strip():
        tag_prefix = eq_tag_filter.strip().upper()
        matching_doc_ids = {
            f.document_id
            for f in equipment_facts
            if str(getattr(f, "equipment_tag", "") or "").upper().startswith(tag_prefix)
        }
        docs = [d for d in docs if d.document_id in matching_doc_ids]
    docs_by_placeholder: dict[str, list] = {}
    for doc in docs:
        if doc.placeholder_id:
            docs_by_placeholder.setdefault(doc.placeholder_id, []).append(doc)
    prev_doc_map: dict[str, str] = {}
    for siblings in docs_by_placeholder.values():
        ordered = sorted(siblings, key=lambda item: item.created_at)
        for idx, doc in enumerate(ordered):
            if idx > 0:
                prev_doc_map[doc.document_id] = ordered[idx - 1].document_id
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

    label_for = {
        d.document_id: f"{d.filename} ({_display_revision(d.current_rev) or '—'})"
        for d in docs
    }
    picked = st.session_state.get("reg_selected_doc")
    if picked not in label_for:
        picked = docs[0].document_id
        st.session_state["reg_selected_doc"] = picked

    with right_col:
        picked = st.selectbox(
            "Inspect document",
            options=list(label_for.keys()),
            format_func=lambda k: label_for[k],
            key="reg_selected_doc",
        )
        chosen = next(d for d in docs if d.document_id == picked)
        _render_detail_panel(
            project_id,
            chosen,
            docs,
            series,
            placeholders,
            prev_doc_map.get(chosen.document_id),
            eq_count_map.get(chosen.document_id, 0),
        )

    with left_col:
        st.markdown(
            _render_grouped_register(
                docs,
                series_map,
                placeholder_map,
                picked,
                eq_count_map,
            ),
            unsafe_allow_html=True,
        )
        _render_file_viewer(chosen, f"det_{chosen.document_id}")
        _render_document_contributions(chosen.document_id, project_id)


def _render_document_contributions(document_id: str, project_id: str) -> None:
    """Show which features are informed by this document."""
    from src.services import register_service
    try:
        facts = register_service.list_equipment_facts_for_document(project_id, document_id)
    except Exception:
        facts = []
    contributions = []
    if facts:
        contributions.append(f"⚙️ Equipment Document Search ({len(facts)} facts)")
        contributions.append("🏷 Tag Reconciliation (as a source document)")
        contributions.append("💬 Project Knowledge Chat (file text indexed)")
    if not contributions:
        contributions = ["Not yet indexed — upload and review to contribute data."]
    with st.expander("📊 This document contributes to:", expanded=False):
        for c in contributions:
            st.write(f"  • {c}")


def _render_revision_chain(doc, project_id: str) -> None:
    """Show which documents this one supersedes or is superseded by."""
    from src.services import register_service
    family_id = getattr(doc, "family_id", None) or (doc.get("family_id") if isinstance(doc, dict) else None)
    if not family_id:
        return
    try:
        all_docs = register_service.list_documents(project_id)
    except Exception:
        return
    same_family = [d for d in all_docs if (getattr(d,"family_id",None) or d.get("family_id")) == family_id]
    if len(same_family) <= 1:
        return
    with st.expander("🔗 Revision chain", expanded=False):
        for d in sorted(same_family, key=lambda x: getattr(x,"current_rev",None) or x.get("current_rev","") or ""):
            fname = getattr(d,"filename",None) or d.get("filename","")
            rev = getattr(d,"current_rev",None) or d.get("current_rev","")
            status = getattr(d,"status",None) or d.get("status","")
            status_val = status.value if hasattr(status, "value") else str(status)
            marker = "← current" if status_val == "For Construction" else ("← superseded" if status_val == "Superseded" else "")
            st.write(f"  • {fname} ({rev}) {marker}")


def _render_detail_panel(
    project_id: str,
    doc,
    all_docs,
    series: list[DocumentSeriesRead],
    placeholders: list[DocumentPlaceholderRead],
    prev_doc_id: str | None = None,
    equipment_count: int = 0,
) -> None:
    detail_key = f"det_{doc.document_id}"
    series_map = {s.series_id: s for s in series}
    placeholder_map = {p.placeholder_id: p for p in placeholders}
    filename = escape(doc.filename)
    title = escape(doc.title or "Untitled document")
    rev = escape(_display_revision(doc.current_rev) or "—")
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
                <div class="ds-doc-meta">
                    <div class="ds-doc-meta-label">Series</div>
                    <div class="ds-doc-meta-value">{escape(_series_label(doc.series_id, series_map))}</div>
                </div>
                <div class="ds-doc-meta">
                    <div class="ds-doc-meta-label">Placeholder</div>
                    <div class="ds-doc-meta-value">{escape(_placeholder_label(doc.placeholder_id, placeholder_map))}</div>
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
    if equipment_count:
        status_badge(f"{equipment_count} equip.", "info")
    st.caption(f"Manual override: {'Yes' if doc.manual_override else 'No'}")
    _render_revision_chain(doc, project_id)
    if prev_doc_id:
        if st.button(
            "Compare to previous revision",
            key=f"cmp_prev_{doc.document_id}",
            use_container_width=True,
        ):
            navigate_with_prefill(
                "Revision Compare",
                "cmp_prefill",
                {"left_document_id": prev_doc_id, "right_document_id": doc.document_id},
            )

    with st.expander("Metadata / override", expanded=False):
        title = st.text_input("Title", value=doc.title or "", key=f"{detail_key}_title")
        family_id = st.text_input(
            "Family ID", value=doc.family_id or "", key=f"{detail_key}_family"
        )
        rev = st.text_input(
            "Revision",
            value=_display_revision(doc.current_rev),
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
        series_options = [""] + [s.series_id for s in series]
        series_index = (
            series_options.index(doc.series_id) if doc.series_id in series_options else 0
        )
        series_pick = st.selectbox(
            "Series",
            options=series_options,
            index=series_index,
            format_func=lambda k: "Unfiled" if not k else _series_label(k, series_map),
            key=f"{detail_key}_series",
        )
        compatible_placeholders = [
            p
            for p in placeholders
            if not series_pick or p.series_id == series_pick
        ]
        placeholder_options = [""] + [p.placeholder_id for p in compatible_placeholders]
        placeholder_index = (
            placeholder_options.index(doc.placeholder_id)
            if doc.placeholder_id in placeholder_options
            else 0
        )
        placeholder_pick = st.selectbox(
            "Placeholder",
            options=placeholder_options,
            index=placeholder_index,
            format_func=lambda k: "Auto slot" if not k else _placeholder_label(k, placeholder_map),
            key=f"{detail_key}_placeholder",
        )
        if st.button("💾 Save changes", type="primary", key=f"{detail_key}_save"):
            patch = DocumentPatch(
                title=title or None,
                family_id=family_id or None,
                revision=_storage_revision(rev),
                status=DocStatus(status_pick),
                level=level or None,
                discipline=discipline or None,
                series_id=series_pick or None,
                placeholder_id=placeholder_pick or None,
            )
            try:
                register_service.patch_document(
                    project_id,
                    doc.document_id,
                    patch,
                    actor=config.settings.default_actor,
                )
                st.success("Saved.")
                _mark_register_dirty(project_id, library=True)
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
            target_map = {
                d.document_id: f"{d.filename} ({_display_revision(d.current_rev) or '—'})"
                for d in siblings
            }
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
                        _mark_register_dirty(project_id, library=True)
                        st.rerun()
                    except AppError as exc:
                        st.error(exc.message)
            else:
                if st.button(
                    "Mark as superseded by this…", key=f"{detail_key}_sup_intent"
                ):
                    st.session_state[intent_key] = True
                    st.rerun()

    with st.expander("Trash document", expanded=False):
        st.warning(
            "This marks the document as Void, clears it from the live placeholder "
            "if it is current, and removes its equipment search facts. The file "
            "copy is kept on disk for traceability."
        )
        intent_key = f"trash_doc_intent_{doc.document_id}"
        if st.session_state.get(intent_key):
            if st.button(
                "Confirm trash document",
                type="primary",
                key=f"{detail_key}_trash_confirm",
            ):
                try:
                    register_service.trash_document(
                        project_id,
                        doc.document_id,
                        actor=config.settings.default_actor,
                    )
                except AppError as exc:
                    st.error(exc.message)
                else:
                    st.success("Document marked Void.")
                    st.session_state[intent_key] = False
                    _mark_register_dirty(project_id, library=True)
                    st.rerun()
        elif st.button("Trash this document", key=f"{detail_key}_trash_btn"):
            st.session_state[intent_key] = True
            st.rerun()

    if st.button("🔄 Re-index equipment facts", key=f"reindex_{doc.document_id}", help="Re-runs extraction and adds NEW facts. Existing reviewed/approved facts are not overwritten.", use_container_width=True):
        from src.services import register_service
        try:
            register_service.refresh_equipment_facts_for_document(
                project_id, doc.document_id, actor=config.settings.default_actor
            )
            st.success("Re-indexed. Review the new facts in the Equipment Facts section below.")
            st.rerun()
        except Exception as e:
            st.error(f"Re-index failed: {e}")

    _render_equipment_in_file(project_id, doc)
    _render_document_analysis_panel(project_id, doc)


def _render_file_viewer(doc, detail_key: str) -> None:
    path = Path(doc.stored_path)
    suffix = path.suffix.lower()
    st.markdown(
        """
        <div class="ds-register-title-row" style="margin-top:.8rem">
            <h3>File viewer</h3>
            <span class="ds-badge" style="background:#EAF1F7;color:#1E466D">
                Read-only
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if not path.exists() or not path.is_file():
        st.warning("The registered file is not available on disk.")
        return

    with st.container(border=True):
        name_col, size_col = st.columns([2, 1])
        name_col.caption(path.name)
        size_col.caption(f"{path.stat().st_size / 1024:.1f} KB")
        if suffix == ".pdf":
            _render_pdf_viewer(path)
        elif suffix in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}:
            st.image(str(path), use_container_width=True)
        elif suffix in {".csv", ".tsv"}:
            _render_delimited_viewer(path, suffix)
        elif suffix in {".xlsx", ".xls"}:
            _render_excel_viewer(path, detail_key)
        elif suffix in {".txt", ".md", ".log", ".json", ".xml", ".html", ".htm", ".docx"}:
            _render_text_viewer(path)
        else:
            st.info(
                "Preview is not available for this file type. The file is still "
                "registered and stored safely."
            )


@st.cache_data(show_spinner=False)
def _encode_pdf_cached(path_str: str, _mtime_ns: int, _size: int) -> str | None:
    """Read and base64-encode a PDF, cached by path identity (mtime + size as cache-busters)."""
    try:
        return base64.b64encode(Path(path_str).read_bytes()).decode("ascii")
    except OSError:
        return None


def _render_pdf_viewer(path: Path) -> None:
    try:
        st_info = path.stat()
        encoded = _encode_pdf_cached(str(path), st_info.st_mtime_ns, st_info.st_size)
    except OSError as exc:
        st.error(f"Could not read PDF: {exc}")
        return
    if encoded is None:
        st.error("Could not read PDF.")
        return
    st.markdown(
        f"""
        <iframe
            src="data:application/pdf;base64,{encoded}#toolbar=1&navpanes=0"
            style="width:100%;height:620px;border:1px solid #D8E0EA;border-radius:8px;background:#F8FAFC;"
            title="PDF preview"
        ></iframe>
        """,
        unsafe_allow_html=True,
    )


def _render_delimited_viewer(path: Path, suffix: str) -> None:
    try:
        separator = "\t" if suffix == ".tsv" else ","
        df = pd.read_csv(path, sep=separator, nrows=300)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not preview this table: {exc}")
        return
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.caption("Showing the first 300 rows.")


def _render_excel_viewer(path: Path, detail_key: str) -> None:
    try:
        sheets, default_sheet, _ = excel_tools.read_excel_preview(path, nrows=1)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not preview this spreadsheet: {exc}")
        return
    sheet = st.selectbox(
        "Sheet",
        sheets,
        index=sheets.index(default_sheet) if default_sheet in sheets else 0,
        key=f"{detail_key}_viewer_sheet",
    )
    try:
        _, _, df = excel_tools.read_excel_preview(path, sheet_name=sheet, nrows=300)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not read sheet {sheet!r}: {exc}")
        return
    if df.empty:
        st.info(
            "This sheet opened, but no visible rows were found in the preview."
        )
        return
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.caption("Showing the first 300 rows.")


def _render_text_viewer(path: Path) -> None:
    text = project_knowledge_service.extract_document_text(path)
    if not text:
        st.info("No readable text was found in this file.")
        return
    st.text_area(
        "Preview text",
        value=text[:20_000],
        height=360,
        disabled=True,
    )
    if len(text) > 20_000:
        st.caption("Preview is truncated to the first 20,000 characters.")


def _render_equipment_in_file(project_id: str, doc) -> None:
    st.markdown(
        """
        <div class="ds-register-title-row" style="margin-top:.8rem">
            <h3>Equipment in file</h3>
            <span class="ds-badge" style="background:#EAF1F7;color:#1E466D">
                Auto-indexed
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    try:
        facts = register_service.list_equipment_facts_for_document(
            project_id, doc.document_id
        )
    except AppError as exc:
        st.error(exc.message)
        return
    if not facts:
        st.caption(
            "No equipment facts indexed yet. Upload text-extractable PDFs, "
            "DOCX, CSV, TXT, or run the indexer again to populate this panel."
        )
        if st.button(
            "Re-index equipment facts",
            key=f"equipment_facts_refresh_empty_{doc.document_id}",
            use_container_width=True,
        ):
            try:
                register_service.refresh_equipment_facts_for_document(
                    project_id,
                    doc.document_id,
                    actor=config.settings.default_actor,
                )
            except AppError as exc:
                st.error(exc.message)
            else:
                st.success("Equipment facts refreshed.")
                _mark_register_dirty(project_id, library=False)
                st.rerun()
        return

    from src.ui._components import render_save_status_badge
    is_saved = st.session_state.get(f"facts_saved_{doc.document_id}", False)
    render_save_status_badge(is_saved, is_draft=not is_saved)

    rejected_key = f"rejected_tags_{doc.document_id}"
    if rejected_key not in st.session_state:
        st.session_state[rejected_key] = set()

    filtered_facts = [f for f in facts if f.equipment_tag not in st.session_state[rejected_key]]

    if not filtered_facts:
        st.caption("All facts have been rejected.")
        if st.button("Reset rejected facts", key=f"reset_rejected_{doc.document_id}", use_container_width=True):
            st.session_state[rejected_key].clear()
            st.rerun()
        return

    # ── AI Extraction augmentation ────────────────────────────────────────
    ai_pending_key = f"ai_pending_facts_{doc.document_id}"
    _ai_available = False
    try:
        from src.services import local_ai_service as _lai
        _ai_available = _lai.is_available()
    except Exception:
        pass

    if _ai_available:
        if st.button(
            "🤖 AI Extract",
            key=f"ai_extract_{doc.document_id}",
            help="Ask AI to extract additional equipment facts from this document.",
            use_container_width=True,
        ):
            import sqlalchemy as _sa
            from src.persistence.db import get_conn as _gc
            from src.persistence.schema import staged_uploads
            from src.services import ai_workflow_service as _aiwf
            with _gc() as _conn:
                staged_row = _conn.execute(
                    _sa.select(staged_uploads.c.extracted_text).where(
                        staged_uploads.c.document_id == doc.document_id
                    )
                ).fetchone()
            doc_text = (staged_row["extracted_text"] if staged_row else "") or ""
            if not doc_text.strip():
                st.warning("No extractable text available for AI extraction (image-only PDF?).")
            else:
                known_tags = list({f.equipment_tag for f in facts})
                with st.spinner("AI extracting equipment facts…"):
                    try:
                        result = _aiwf.equipment_fact_extract(
                            project_id,
                            {"document_text": doc_text[:40_000], "known_tags": known_tags},
                            actor=config.settings.default_actor,
                        )
                        ai_rows = _aiwf.parse_equipment_facts_extract(result.content)
                        st.session_state[ai_pending_key] = ai_rows
                        if ai_rows:
                            st.success(f"AI found {len(ai_rows)} fact(s). Review and save below.")
                        else:
                            st.info("AI found no additional facts in this document.")
                    except Exception as exc:
                        st.warning(f"AI extraction unavailable: {exc}")

    ai_pending: list[dict] = st.session_state.get(ai_pending_key, [])

    # Success redirect panel (R-1)
    if is_saved:
        st.success(f"✅ Saved equipment fact(s) for this document.")
        c1, c2 = st.columns(2)
        # Find first tag
        first_saved_tag = next((f.equipment_tag for f in filtered_facts if f.equipment_tag), "")
        if c1.button("View in Equipment Document Search", key=f"post_save_eq_search_{doc.document_id}", use_container_width=True):
            from src.ui._components import navigate_with_prefill
            navigate_with_prefill("Equipment Document Search", "eqdoc_prefill", {"equipment_tag": first_saved_tag})
        if c2.button("Open Equipment 360", key=f"post_save_360_{doc.document_id}", use_container_width=True):
            from src.ui._components import navigate_with_prefill
            navigate_with_prefill("Equipment Document Search", "eqdoc_prefill", {"open_360": first_saved_tag})

    # R-2: Save all / Reject low columns
    col_save_all, col_reject_low = st.columns(2)
    placeholder_save_all = col_save_all.empty()
    placeholder_reject_low = col_reject_low.empty()

    if ai_pending:
        editor_rows = _merge_ai_facts(filtered_facts, ai_pending)
    else:
        editor_rows = _equipment_editor_rows(doc, filtered_facts)
    equipment_count = len(editor_rows)
    conflict_count = len(
        [row for row in editor_rows if row.get("Attribute", row.get("attribute", "")) not in {"mentioned", ""}]
    )
    st.markdown(
        f"""
        <div class="ds-equip-summary" style="grid-template-columns: repeat(3, minmax(0, 1fr));">
            <div class="ds-equip-stat"><span>Equipment tags</span><strong>{equipment_count}</strong><em>found in file</em></div>
            <div class="ds-equip-stat"><span>Flow values</span><strong>{conflict_count}</strong><em>ready for search</em></div>
            <div class="ds-equip-stat"><span>QA mode</span><strong>Edit</strong><em>save reviewed rows</em></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    import pandas as _pd
    editor_df = _pd.DataFrame(editor_rows)

    if ai_pending:
        _col_config = {
            "keep": st.column_config.CheckboxColumn("✓", width="small"),
            "equipment_tag": st.column_config.TextColumn("Tag", width="small"),
            "attribute": st.column_config.TextColumn("Attribute"),
            "value": st.column_config.TextColumn("Value"),
            "unit": st.column_config.TextColumn("Unit", width="small"),
            "source": st.column_config.TextColumn("Source", width="small"),
            "confidence": st.column_config.TextColumn("Conf.", width="small"),
        }
    else:
        _col_config = {
            "Keep": st.column_config.CheckboxColumn("Keep", help="Untick to remove on save."),
            "Attribute": st.column_config.SelectboxColumn(
                "Attribute",
                options=["airflow", "water_flow", "mentioned"],
            ),
            "Evidence": st.column_config.TextColumn("Evidence", width="large"),
        }

    edited = st.data_editor(
        editor_df,
        use_container_width=True,
        hide_index=True,
        num_rows="dynamic",
        key=f"equipment_facts_editor_{doc.document_id}",
        column_config=_col_config,
    )

    # G-4: Unsaved changes state tracking
    if edited is not None:
        _edited_list = edited.to_dict("records") if isinstance(edited, _pd.DataFrame) else list(edited)
        if _edited_list != editor_rows:
            st.session_state["_has_unsaved_changes"] = True
            st.session_state.pop(f"facts_saved_{doc.document_id}", None)

    # R-2: Populate placeholder buttons
    with placeholder_save_all:
        if st.button("💾 Save all reviewed facts", key=f"save_all_facts_{doc.document_id}", use_container_width=True):
            _edited_rows = edited.to_dict("records") if isinstance(edited, _pd.DataFrame) else list(edited)
            if ai_pending:
                payload = [
                    {
                        "equipment_tag": row.get("equipment_tag"),
                        "equipment_type": None,
                        "attribute": row.get("attribute"),
                        "value": row.get("value"),
                        "unit": row.get("unit") or None,
                        "evidence": None,
                        "source": row.get("source") or "manual_review",
                        "confidence": (
                            {"high": 0.9, "medium": 0.7, "low": 0.5}.get(
                                str(row.get("confidence", "")), 1.0
                            )
                            if isinstance(row.get("confidence"), str)
                            else float(row.get("confidence") or 1.0)
                        ),
                    }
                    for row in _edited_rows
                    if row.get("keep") and str(row.get("equipment_tag") or "").strip()
                ]
            else:
                payload = [
                    {
                        "equipment_tag": row.get("Tag"),
                        "equipment_type": row.get("Type"),
                        "attribute": row.get("Attribute"),
                        "value": row.get("Value"),
                        "unit": row.get("Unit"),
                        "evidence": row.get("Evidence"),
                    }
                    for row in _edited_rows
                ]
            try:
                register_service.save_equipment_facts_for_document(
                    project_id,
                    doc.document_id,
                    payload,
                    actor=config.settings.default_actor,
                )
            except AppError as exc:
                st.error(exc.message)
            else:
                st.session_state.pop(ai_pending_key, None)
                st.session_state[f"facts_saved_{doc.document_id}"] = True
                st.session_state["_has_unsaved_changes"] = False
                _mark_register_dirty(project_id, library=False)
                st.rerun()

    with placeholder_reject_low:
        if st.button("🗑 Reject all low-confidence facts", key=f"reject_low_{doc.document_id}", use_container_width=True):
            low_conf_tags = {f.equipment_tag for f in facts if getattr(f, "confidence", 1.0) is not None and getattr(f, "confidence", 1.0) < 0.7}
            if low_conf_tags:
                st.session_state[rejected_key].update(low_conf_tags)
                st.info(f"Removed {len(low_conf_tags)} low-confidence tag(s) from the review queue.")
                st.rerun()
            else:
                st.info("No low-confidence facts to reject.")

    refresh_col, save_col = st.columns([1, 2])
    if refresh_col.button(
        "Re-index from file",
        key=f"equipment_facts_refresh_{doc.document_id}",
        use_container_width=True,
    ):
        try:
            register_service.refresh_equipment_facts_for_document(
                project_id,
                doc.document_id,
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
        else:
            st.success("Equipment facts refreshed from the file.")
            _mark_register_dirty(project_id, library=False)
            st.rerun()
    if save_col.button(
        "Save reviewed equipment facts",
        type="primary",
        key=f"equipment_facts_save_{doc.document_id}",
        use_container_width=True,
    ):
        _edited_rows = (
            edited.to_dict("records")
            if isinstance(edited, _pd.DataFrame)
            else list(edited)
        )
        if ai_pending:
            payload = [
                {
                    "equipment_tag": row.get("equipment_tag"),
                    "equipment_type": None,
                    "attribute": row.get("attribute"),
                    "value": row.get("value"),
                    "unit": row.get("unit") or None,
                    "evidence": None,
                    "source": row.get("source") or "manual_review",
                    "confidence": (
                        {"high": 0.9, "medium": 0.7, "low": 0.5}.get(
                            str(row.get("confidence", "")), 1.0
                        )
                        if isinstance(row.get("confidence"), str)
                        else float(row.get("confidence") or 1.0)
                    ),
                }
                for row in _edited_rows
                if row.get("keep") and str(row.get("equipment_tag") or "").strip()
            ]
        else:
            payload = [
                {
                    "equipment_tag": row.get("Tag"),
                    "equipment_type": row.get("Type"),
                    "attribute": row.get("Attribute"),
                    "value": row.get("Value"),
                    "unit": row.get("Unit"),
                    "evidence": row.get("Evidence"),
                }
                for row in _edited_rows
                if row.get("Keep", True)
            ]
        try:
            register_service.save_equipment_facts_for_document(
                project_id,
                doc.document_id,
                payload,
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
        else:
            st.session_state.pop(ai_pending_key, None)
            st.session_state[f"facts_saved_{doc.document_id}"] = True
            st.session_state["_has_unsaved_changes"] = False
            _mark_register_dirty(project_id, library=False)
            st.rerun()


def _equipment_editor_rows(doc, facts) -> list[dict[str, Any]]:
    grouped: dict[str, list[Any]] = {}
    for fact in facts:
        grouped.setdefault(fact.equipment_tag, []).append(fact)
    rows = []
    for tag, tag_facts in sorted(grouped.items()):
        flow_facts = [f for f in tag_facts if f.attribute != "mentioned"]
        selected = max(
            flow_facts or tag_facts,
            key=lambda fact: (fact.attribute != "mentioned", fact.confidence),
        )
        value = selected.value
        unit = selected.unit or ""
        attribute = selected.attribute
        if attribute == "mentioned" and selected.evidence:
            derived = _flow_from_evidence(selected.evidence)
            if derived:
                value, unit = derived
                attribute = _flow_attribute_for_document(doc)
        rows.append(
            {
                "Keep": True,
                "Tag": tag,
                "Type": selected.equipment_type or "",
                "Attribute": attribute,
                "Value": "" if value == "present" else value,
                "Unit": unit,
                "Evidence": selected.evidence or "",
            }
        )
    return rows


def _merge_ai_facts(existing_facts: list, ai_rows: list[dict]) -> list[dict]:
    """Merge AI-extracted rows with existing fact rows for the review editor.

    AI rows for (tag, attribute) pairs not already in existing_facts are appended.
    Returns list of plain dicts with keys: keep, equipment_tag, attribute, value,
    unit, source, confidence.
    """
    existing_keys: set[tuple[str, str]] = {
        (f.equipment_tag, f.attribute) for f in existing_facts
    }
    merged: list[dict] = []
    for f in existing_facts:
        merged.append({
            "keep": True,
            "equipment_tag": f.equipment_tag,
            "attribute": f.attribute,
            "value": f.value or "",
            "unit": f.unit or "",
            "source": getattr(f, "source", "regex"),
            "confidence": getattr(f, "confidence", 1.0),
        })
    for ai in ai_rows:
        key = (ai.get("tag", ""), ai.get("attribute", ""))
        if key in existing_keys:
            continue
        merged.append({
            "keep": ai.get("confidence") in ("high", "medium"),
            "equipment_tag": ai.get("tag", ""),
            "attribute": ai.get("attribute", ""),
            "value": ai.get("value", ""),
            "unit": ai.get("unit") or "",
            "source": "ai",
            "confidence": ai.get("confidence", "low"),
        })
    return merged


def _flow_from_evidence(evidence: str) -> tuple[str, str] | None:
    match = _FLOW_VALUE_RE.search(evidence)
    if not match:
        return None
    unit = match.group(2).upper().replace("LPS", "L/S")
    return (match.group(1).replace(",", ""), unit)


def _flow_attribute_for_document(doc) -> str:
    text = f"{doc.filename} {doc.title or ''}".lower()
    if any(term in text for term in ("chilled water", "chw", "heating water", "hhw", "water schematic")):
        return "water_flow"
    return "airflow"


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
        _mark_register_dirty(project_id, library=False)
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
    if st.session_state.get("_has_unsaved_changes"):
        st.warning("⚠️ You have unsaved changes. Save before navigating away or your changes will be lost.")
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return
    prefill = st.session_state.pop("register_prefill", {}) or {}
    if prefill.get("document_id"):
        st.session_state["reg_selected_doc"] = prefill["document_id"]
    try:
        series, placeholders = _get_library_cached(project_id)
    except AppError as exc:
        st.error(exc.message)
        return
    _render_library_manager(project_id, series, placeholders)
    with st.container(border=True):
        _render_upload(project_id, series, placeholders)
        filters, eq_tag_filter = _build_filters(series, placeholders)
    _render_register_table(project_id, filters, series, placeholders, eq_tag_filter)
