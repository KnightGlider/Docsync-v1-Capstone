"""Revision Compare page. UI/UX §5.3.

Flow: Family dropdown → left + right version dropdowns → Compare button →
metadata-changes table + text-diff panel → Export HTML + CSV.

Keeps state in `session_state` under `cmp_*` keys. Authoritative data always
fetched through compare_service (never cached across reruns).

The ``AI: action register draft`` panel (Stage 1 of the Gemma feature
brief) sits below the change summary. It asks Gemma for a JSON list of
draft tasks, the user reviews them in a data_editor with checkboxes, and
the approved subset is saved through ``action_service.create_many`` —
never auto-saved by the AI.
"""

from __future__ import annotations

import re
from datetime import date
from html import escape
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from src import config
from src.domain.enums import TextDiffStatus
from src.domain.errors import AppError
from src.domain.models import ActionCreate, CompareRequest, DocumentFilters
from src.infrastructure.fmt import fmt_datetime_au
from src.services import (
    action_service,
    ai_workflow_service,
    canonical_equipment_service,
    compare_service,
    local_ai_service,
    register_service,
)
from src.ui import _ai
from src.ui._components import navigate_with_prefill, status_badge

_TASK_TRADE_OPTIONS = (
    "Mechanical",
    "Electrical",
    "Hydraulic",
    "Fire",
    "Controls/BMS",
    "Commissioning",
    "Procurement",
    "Other",
)
_TASK_PRIORITY_OPTIONS = ("Critical", "High", "Medium", "Low")
_TASK_STATUS_OPTIONS = ("Open", "In Progress", "Done", "Cancelled")


def _document_status(project_id: str, document_id: str | None) -> str:
    if not document_id:
        return ""
    try:
        for doc in register_service.list_documents(project_id, DocumentFilters(limit=1000)):
            if doc.document_id == document_id:
                return doc.status.value
    except AppError:
        return ""
    return ""


def _render_page_header() -> None:
    st.markdown(
        """
        <section class="ds-page-head">
            <div class="ds-page-head-body">
                <div class="ds-page-icon">
                    <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                        <rect x="2" y="4" width="8" height="16" rx="1.5"/>
                        <rect x="14" y="4" width="8" height="16" rx="1.5" opacity="0.55"/>
                        <path d="M10 9l2 3-2 3M14 9l-2 3 2 3" stroke-width="1.4"/>
                        <path d="M5 9h4M5 12h3M5 15h4" opacity="0.6"/>
                        <path d="M15 9h4M15 12h3M15 15h4" opacity="0.6"/>
                    </svg>
                </div>
                <div>
                    <div class="ds-page-kicker">Revision intelligence</div>
                    <h1>Revision Compare</h1>
                    <div class="ds-page-copy">
                        Compare two document versions, review metadata and text
                        changes, export the evidence pack, and draft downstream
                        actions without letting AI write project records directly.
                    </div>
                </div>
            </div>
            <aside class="ds-page-meta">
                <div class="ds-doc-meta-label">Workflow</div>
                <div class="ds-doc-meta-value">Pick versions → Compare → Draft actions</div>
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


def _version_label(v) -> str:
    rev = v.revision or "—"
    return f"{rev} — uploaded {fmt_datetime_au(v.upload_date)}"


def _render_picker(project_id: str) -> None:
    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Compare controls</h3>
            <span class="ds-motion-note">Primary compare action stays human-triggered</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    families = compare_service.list_families(project_id)
    if not families:
        st.caption(
            "No families available. Register documents with recognisable "
            "family IDs first."
        )
        return

    prefill = st.session_state.pop("cmp_prefill", {}) or {}
    left_prefill = prefill.get("left_document_id")
    right_prefill = prefill.get("right_document_id")
    if left_prefill and right_prefill:
        for candidate in families:
            candidate_ids = [
                v.version_id
                for v in compare_service.list_versions_for_family(project_id, candidate)
            ]
            if left_prefill in candidate_ids and right_prefill in candidate_ids:
                st.session_state["cmp_family"] = candidate
                st.session_state["cmp_left"] = left_prefill
                st.session_state["cmp_right"] = right_prefill
                break

    family = st.selectbox("Family", options=families, key="cmp_family")
    versions = compare_service.list_versions_for_family(project_id, family)
    if len(versions) < 2:
        st.caption("This family has fewer than two versions — nothing to compare.")
        return

    labels = {v.version_id: _version_label(v) for v in versions}
    ids = list(labels.keys())
    col_l, col_r = st.columns(2)
    if st.session_state.get("cmp_left") not in ids:
        st.session_state["cmp_left"] = ids[0]
    if st.session_state.get("cmp_right") not in ids:
        st.session_state["cmp_right"] = ids[-1]
    left = col_l.selectbox(
        "Left", options=ids, format_func=lambda k: labels[k], key="cmp_left"
    )
    right = col_r.selectbox(
        "Right",
        options=ids,
        format_func=lambda k: labels[k],
        key="cmp_right",
    )

    left_vs = next((v for v in versions if v.version_id == left), None)
    right_vs = next((v for v in versions if v.version_id == right), None)
    if left_vs and right_vs:
        left_doc_name = "Left Document"
        right_doc_name = "Right Document"
        try:
            docs_list = register_service.list_documents(project_id)
            for d in docs_list:
                if d.document_id == left_vs.document_id:
                    left_doc_name = d.filename
                if d.document_id == right_vs.document_id:
                    right_doc_name = d.filename
        except Exception:
            pass

        c1, c2 = st.columns(2)
        if c1.button(f"📄 Open {left_doc_name}", key="compare_open_left"):
            from src.ui._components import navigate_with_prefill
            navigate_with_prefill("Document Register", "register_prefill", {"document_id": left_vs.document_id})
        if c2.button(f"📄 Open {right_doc_name}", key="compare_open_right"):
            from src.ui._components import navigate_with_prefill
            navigate_with_prefill("Document Register", "register_prefill", {"document_id": right_vs.document_id})

    include_text = st.checkbox("Include text diff", value=True, key="cmp_incl_text")

    run_col, hint_col = st.columns([1, 3])
    run = run_col.button(
        "Compare",
        type="primary",
        key="cmp_run",
        use_container_width=True,
    )
    hint_col.caption(
        "Text diff is optional; metadata changes are always included in the run."
    )
    if run:
        if left == right:
            st.error("Left and right versions must differ.")
            return
        try:
            with st.spinner("Extracting and comparing documents…"):
                result = compare_service.compare_versions(
                    project_id,
                    CompareRequest(
                        left_version_id=left,
                        right_version_id=right,
                        include_text_diff=include_text,
                    ),
                    actor=config.settings.default_actor,
                )
        except AppError as exc:
            st.error(exc.message)
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Unexpected error: {exc}")
            return
        st.session_state[f"cmp_last_result_{project_id}"] = result.model_dump()
        st.session_state["cmp_last_left_label"] = labels[left]
        st.session_state["cmp_last_right_label"] = labels[right]
        left_vs = next((v for v in versions if v.version_id == left), None)
        right_vs = next((v for v in versions if v.version_id == right), None)
        st.session_state["cmp_last_left_doc_id"] = left_vs.document_id if left_vs else None
        st.session_state["cmp_last_right_doc_id"] = right_vs.document_id if right_vs else None


def _render_result(project_id: str) -> None:
    raw = st.session_state.get(f"cmp_last_result_{project_id}")
    if not raw:
        return

    compare_id = raw["compare_id"]
    summary = raw["summary"]

    text_diff_status = summary.get("text_diff_status","")
    if text_diff_status in ("SKIPPED","NO_TEXT"):
        st.warning(
            "⚠️ **Comparison based on extracted text only.** "
            "Scanned PDFs, image-based drawings, or encrypted files may not have readable text. "
            "Some changes may not be detected. Verify critical changes manually."
        )

    st.markdown(
        """
        <div class="ds-section-title">
            <h3>Result workbench</h3>
            <span class="ds-motion-note">Diff rows use semantic colour states</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    left_label = st.session_state.get("cmp_last_left_label", "")
    right_label_val = st.session_state.get("cmp_last_right_label", "")
    st.caption(
        f"Compare id: `{compare_id}` &middot; "
        f"Left: {left_label} &middot; "
        f"Right: {right_label_val}",
        unsafe_allow_html=True,
    )
    # Status badges for left and right documents
    left_doc_id = st.session_state.get("cmp_last_left_doc_id")
    right_doc_id_val = st.session_state.get("cmp_last_right_doc_id")
    _lbl_col, _rbl_col = st.columns(2)
    for _col, _doc_id, _side in (
        (_lbl_col, left_doc_id, "Left"),
        (_rbl_col, right_doc_id_val, "Right"),
    ):
        _doc_status = _document_status(project_id, _doc_id)
        if _doc_status in ("Superseded",):
            with _col:
                status_badge(f"{_side}: Superseded", "warning")
        elif _doc_status in ("Void",):
            with _col:
                status_badge(f"{_side}: Void", "critical")

    artifact = _read_compare_artifact(compare_id)
    preview = (artifact or {}).get("text_diff_preview")
    _render_compare_summary(summary)

    left_col, right_col = st.columns([1, 1])
    with left_col:
        _render_metadata_changes(summary)
        ai_context = _compare_ai_context(compare_id, summary, preview, artifact)
        _render_compare_review_panel(project_id, compare_id, ai_context)
        _render_action_register_panel(project_id, compare_id, summary, preview)
    with right_col:
        _render_text_diff(summary, preview)
        _render_schedule_impact_panel(project_id, compare_id, summary, preview)

    with st.expander("✅ Compare review checklist", expanded=False):
        checklist_keys = [
            ("cmp_chk_equipment", "Reviewed all equipment changes"),
            ("cmp_chk_scope", "Reviewed scope/note changes"),
            ("cmp_chk_actions", "Created actions for required changes"),
            ("cmp_chk_exported", "Exported compare report"),
        ]
        for key, label in checklist_keys:
            done = st.checkbox(label, key=key)
        all_done = all(st.session_state.get(k, False) for k, _ in checklist_keys)
        if all_done:
            st.success("All review steps complete!")

    if st.button("Export HTML + CSV", type="primary", key="cmp_export"):
        try:
            exported = compare_service.export_compare(
                project_id, compare_id, actor=config.settings.default_actor
            )
        except AppError as exc:
            st.error(exc.message)
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Unexpected error: {exc}")
            return
        st.success(f"Exported to `{Path(exported.report_path).parent.as_posix()}`")
        _offer_downloads(exported.report_path, exported.csv_path)


def _render_compare_summary(summary: dict) -> None:
    changes = summary.get("metadata_changes", [])
    status = summary.get("text_diff_status") or "unknown"
    likely = summary.get("likely_changed_sections")
    status_label = status.replace("_", " ").title()
    st.markdown(
        f"""
        <div class="ds-compare-summary">
            <div class="ds-compare-stat">
                <div class="ds-compare-stat-label">Metadata changes</div>
                <div class="ds-compare-stat-value">{len(changes)}</div>
            </div>
            <div class="ds-compare-stat">
                <div class="ds-compare-stat-label">Text diff</div>
                <div class="ds-compare-stat-value">{escape(status_label)}</div>
            </div>
            <div class="ds-compare-stat">
                <div class="ds-compare-stat-label">Likely sections</div>
                <div class="ds-compare-stat-value">{likely if likely is not None else "—"}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_metadata_changes(summary: dict) -> None:
    with st.container(border=True):
        st.markdown(
            """
            <div class="ds-compare-card-title">
                <h3>Metadata changes</h3>
                <span class="ds-badge" style="background:#EAF1F7;color:#1E466D">
                    Governed
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        changes = summary.get("metadata_changes", [])
        if changes:
            st.dataframe(
                [
                    {
                        "Field": c["field"],
                        "Before": c.get("before") or "—",
                        "After": c.get("after") or "—",
                    }
                    for c in changes
                ],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.caption("No metadata changes detected.")


def _render_text_diff(summary: dict, preview: str | None) -> None:
    with st.container(border=True):
        st.markdown(
            """
            <div class="ds-compare-card-title">
                <h3>Text diff preview</h3>
                <span class="ds-badge" style="background:#FFF1D2;color:#90610C">
                    Preview
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        status = summary.get("text_diff_status")
        reason = summary.get("text_diff_reason")
        if status == TextDiffStatus.COMPLETED.value:
            likely = summary.get("likely_changed_sections")
            st.success(
                f"Completed — likely changed sections: {likely if likely is not None else '—'}"
            )
            if preview:
                _render_diff_lines(preview)
                st.code(preview, language="diff")
            else:
                st.caption("(No textual differences in the preview window.)")
        elif status == TextDiffStatus.SKIPPED.value:
            st.warning(f"Skipped — {reason or 'no reason provided'}")
        else:
            st.error(f"Failed — {reason or 'no reason provided'}")


def _render_diff_lines(preview: str) -> None:
    lines = preview.splitlines()[:8]
    if not lines:
        return
    rendered = []
    for idx, line in enumerate(lines, start=1):
        kind = "neutral"
        if line.startswith("+"):
            kind = "add"
        elif line.startswith("-"):
            kind = "del"
        rendered.append(
            f"<div class='ds-diff-line {kind}'><span>{idx}</span><span>{escape(line[:120])}</span></div>"
        )
    st.markdown(
        "<div class='ds-diff-lines'>" + "".join(rendered) + "</div>",
        unsafe_allow_html=True,
    )


def _render_compare_review_panel(
    project_id: str,
    compare_id: str,
    context: dict[str, Any],
) -> None:
    """Render the compare AI result as structured review UI, not raw text."""
    state_key = f"ai_compare_{compare_id}"
    rows = _normalise_equipment_rows(
        context.get("equipment_airflow_comparison") or []
    )

    with st.container(border=True):
        st.markdown(
            "<span class='ds-badge' style='background:#EAF1F7;color:#1E466D'>"
            "Local AI · draft only</span>",
            unsafe_allow_html=True,
        )
        st.markdown("**AI: change summary**")
        st.caption(
            "Structured revision review for quick scanning. The equipment "
            "table is rendered from extracted compare evidence; Gemma adds "
            "draft impact notes for human review."
        )

        right_label = st.session_state.get("cmp_last_right_label", "")
        right_doc_id = st.session_state.get("cmp_last_right_doc_id")
        _render_equipment_review(
            project_id, compare_id, rows,
            right_label=right_label,
            right_doc_id=right_doc_id,
        )

        ready = _ai.render_ai_status(compact=True)
        if not ready:
            return

        has_draft = bool(st.session_state.get(state_key))
        col_generate, col_clear = st.columns([2, 1])
        run = col_generate.button(
            "Regenerate impact notes" if has_draft else "Generate impact notes",
            key=f"{state_key}_generate",
            use_container_width=True,
        )
        clear = col_clear.button(
            "Clear",
            key=f"{state_key}_clear",
            disabled=not has_draft,
            use_container_width=True,
        )
        if clear:
            _clear_compare_ai_state(state_key)
            st.rerun()

        if run:
            try:
                with st.spinner(f"Asking {config.settings.local_ai_model}..."):
                    result = ai_workflow_service.compare_change_summary(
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

            st.session_state[state_key] = result.content
            st.session_state[f"{state_key}_audit_id"] = result.audit_id
            st.session_state[f"{state_key}_model"] = result.model
            st.toast(
                "Impact notes generated. Review before using them. Only an "
                "`ai_assist` audit row was written."
            )

        draft = st.session_state.get(state_key)
        if not draft:
            st.caption(
                "Press Generate impact notes for downstream effects, site "
                "checks, and document cross-checks. Nothing is saved by AI."
            )
            st.markdown("<div class='ds-ai-shimmer'></div>", unsafe_allow_html=True)
            return

        _render_compare_note_sections(str(draft))
        meta = []
        if st.session_state.get(f"{state_key}_model"):
            meta.append(f"model `{st.session_state[f'{state_key}_model']}`")
        if st.session_state.get(f"{state_key}_audit_id"):
            meta.append(f"audit `{st.session_state[f'{state_key}_audit_id']}`")
        if meta:
            st.caption("AI draft only — no records or files saved: " + " · ".join(meta))

        with st.expander("Raw editable AI draft", expanded=False):
            edited = st.text_area(
                "Raw draft text",
                value=str(draft),
                height=220,
                key=f"{state_key}_editor",
            )
            st.session_state[state_key] = edited


def _render_equipment_review(
    project_id: str,
    compare_id: str,
    rows: list[dict[str, str]],
    right_label: str = "",
    right_doc_id: str | None = None,
) -> None:
    if not rows:
        st.info(
            "No equipment/airflow rows were extracted from the compare text. "
            "If this is a scanned or image-only schematic, review it manually.",
        )
        return

    counts = _equipment_status_counts(rows)
    st.markdown(
        f"""
        <div class="ds-ai-review-stats">
            <div class="ds-ai-review-stat"><strong>{counts["match"]}</strong><span>Match</span></div>
            <div class="ds-ai-review-stat"><strong>{counts["changed"]}</strong><span>Changed</span></div>
            <div class="ds-ai-review-stat"><strong>{counts["needs-review"]}</strong><span>Needs review</span></div>
            <div class="ds-ai-review-stat"><strong>{counts["missing"]}</strong><span>Missing</span></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    ignored_changes = st.session_state.get(f"compare_ignored_changes_{project_id}", {})

    rendered_rows = []
    for row in rows:
        tag = row["equipment_tag"]
        is_ignored = f"{tag}_airflow" in ignored_changes
        status_class = "ignored" if is_ignored else row["status_class"]
        status_label = "Ignored" if is_ignored else row["status_label"]
        style_attr = " style='text-decoration: line-through; opacity: 0.6;'" if is_ignored else ""
        rendered_rows.append(
            "<tr class='{status_class}'{style_attr}>"
            "<td><strong>{tag}</strong></td>"
            "<td>{left}</td>"
            "<td>{right}</td>"
            "<td><span class='ds-ai-status-pill {status_class}'>{status}</span></td>"
            "<td>{comment}</td>"
            "</tr>".format(
                status_class=status_class,
                style_attr=style_attr,
                tag=escape(row["equipment_tag"]),
                left=escape(row["left_airflow"]),
                right=escape(row["right_airflow"]),
                status=escape(status_label),
                comment=escape(row["comment"]),
            )
        )
    st.markdown(
        """
        <div class="ds-ai-compare-table-wrap">
            <table class="ds-ai-compare-table" id="ds-ai-compare-table">
                <thead>
                    <tr>
                        <th>Equipment</th>
                        <th>Left revision</th>
                        <th>Right revision</th>
                        <th>Status</th>
                        <th>Reviewer note</th>
                    </tr>
                </thead>
                <tbody>
                    {rows}
                </tbody>
            </table>
        </div>
        """.format(rows="".join(rendered_rows)),
        unsafe_allow_html=True,
    )

    _render_equipment_save_state(
        project_id=project_id,
        compare_id=compare_id,
        rows=rows,
        right_doc_id=right_doc_id,
        right_label=right_label,
    )

    # Render Ignore/Restore buttons for rows showing a change
    change_rows = [r for r in rows if r.get("status_class") in {"changed", "needs-review"}]
    if change_rows:
        st.markdown("**Ignore/Restore Changes:**")
        ignore_cols = st.columns(min(len(change_rows), 4))
        for idx, row in enumerate(change_rows):
            tag = row.get("equipment_tag")
            if not tag:
                continue
            is_ignored = f"{tag}_airflow" in st.session_state.get(f"compare_ignored_changes_{project_id}", {})
            with ignore_cols[idx % len(ignore_cols)]:
                if is_ignored:
                    if st.button(
                        f"Restore {tag}",
                        key=f"compare_restore_{tag}_airflow",
                        use_container_width=True,
                    ):
                        ignored = st.session_state.get(f"compare_ignored_changes_{project_id}", {})
                        ignored.pop(f"{tag}_airflow", None)
                        st.session_state[f"compare_ignored_changes_{project_id}"] = ignored
                        st.rerun()
                else:
                    from datetime import datetime
                    if st.button(
                        f"🚫 Ignore {tag}",
                        key=f"compare_ignore_{tag}_airflow",
                        help="Mark this change as reviewed and intentional",
                        use_container_width=True,
                    ):
                        ignored = st.session_state.get(f"compare_ignored_changes_{project_id}", {})
                        ignored[f"{tag}_airflow"] = {"note": "", "at": datetime.now().isoformat()}
                        st.session_state[f"compare_ignored_changes_{project_id}"] = ignored
                        st.rerun()
    jump_cols = st.columns(min(len(rows), 4))
    for idx, row in enumerate(rows):
        tag = row.get("equipment_tag")
        if not tag:
            continue
        if jump_cols[idx % len(jump_cols)].button(
            f"{tag} -> Equipment",
            key=f"cmp_eq_jump_{compare_id}_{idx}_{tag}",
            use_container_width=True,
        ):
            navigate_with_prefill(
                "Equipment Document Search",
                "eqdoc_prefill",
                {"equipment_tag": tag},
            )

    # ── Action shortcuts for Changed / Needs review rows ────────────────────
    action_rows = [
        r for r in rows
        if r.get("status_class") in {"changed", "needs-review"}
    ]
    if action_rows:
        st.markdown("**Review handoff buttons**")
        action_cols = st.columns(min(len(action_rows), 4))
        for idx, row in enumerate(action_rows):
            tag = row.get("equipment_tag", "")
            left_val = row.get("left_airflow", "")
            right_val = row.get("right_airflow", "")
            status_label = row.get("status_label", "")
            if action_cols[idx % len(action_cols)].button(
                f"Create Action",
                key=f"cmp_eq_action_{compare_id}_{idx}_{tag}",
                help=f"Create an action item from this equipment change ({status_label})",
                use_container_width=True,
            ):
                navigate_with_prefill(
                    "Action Register",
                    "actions_prefill",
                    {
                        "title": f"Verify change: {tag}",
                        "description": (
                            f"Compare detected a change in airflow for {tag}. "
                            f"Left: {left_val} → Right: {right_val}. Review required."
                        ),
                        "source_compare_id": compare_id,
                    },
                )
            if action_cols[idx % len(action_cols)].button(
                "Create RFI",
                key=f"cmp_eq_rfi_{compare_id}_{idx}_{tag}",
                help=f"Ask the design team to confirm this equipment value ({status_label})",
                use_container_width=True,
            ):
                navigate_with_prefill(
                    "RFIs",
                    "rfi_create_prefill",
                    {
                        "title": f"Confirm airflow change: {tag}",
                        "query_text": (
                            f"Revision Compare {compare_id} found different airflow values for {tag}. "
                            f"Left: {left_val}. Right: {right_val}. Please confirm the correct project value."
                        ),
                        "related_equipment_tag": tag,
                    },
                )

    # ── Save extracted airflow to Equipment Document Search ──────────────────
    if right_doc_id and rows:
        saveable = [r for r in rows if r["right_airflow"] not in {"TBD", ""}]
        if saveable:
            save_key = f"cmp_save_eqdoc_{compare_id}"
            if st.button(
                "💾  Save extracted airflow to Equipment Document Search",
                key=save_key,
                help=(
                    "Writes the right-revision airflow values into Equipment Document "
                    "Search so they appear when you click an equipment tag button. "
                    "Existing facts for this document are merged (not wiped)."
                ),
            ):
                _merge_compare_facts_to_document(
                    project_id,
                    right_doc_id,
                    saveable,
                    compare_id=compare_id,
                    actor=st.session_state.get("actor", "local_user"),
                )
                st.success(
                    f"Saved airflow for {len(saveable)} equipment tag(s) to "
                    "Equipment Document Search."
                )
                st.rerun()

    # ── Save as canonical ────────────────────────────────────────────────────
    # Offer "Save as canonical" for Changed / needs-review rows
    save_candidates = [
        r for r in rows
        if r["status_class"] in {"changed", "needs-review"}
        and r["right_airflow"] not in {"TBD", ""}
    ]
    if save_candidates and project_id:
        with st.expander("💾  Save right-revision value(s) as canonical"):
            st.caption(
                "Sets the right-revision airflow as the approved project value "
                "for the selected equipment. This resolves any open conflict for "
                "that tag in Equipment Document Search."
            )
            with st.form(key=f"cmp_save_canonical_{compare_id}"):
                selected_tags = st.multiselect(
                    "Equipment to approve",
                    [r["equipment_tag"] for r in save_candidates],
                    default=[r["equipment_tag"] for r in save_candidates if r["status_class"] == "changed"],
                    key=f"cmp_canonical_pick_{compare_id}",
                )
                note_prefix = f"Compare {compare_id}"
                if right_label:
                    note_prefix += f": {right_label}"
                canon_note = st.text_input(
                    "Engineer note",
                    value=note_prefix,
                    key=f"cmp_canonical_note_{compare_id}",
                )
                if st.form_submit_button("✓ Save as canonical"):
                    if not selected_tags:
                        st.warning("Select at least one equipment tag.")
                    else:
                        saved = 0
                        for r in save_candidates:
                            if r["equipment_tag"] not in selected_tags:
                                continue
                            raw = r["right_airflow"].strip()
                            parts = raw.split()
                            val = parts[0] if parts else raw
                            unit = parts[1].upper() if len(parts) > 1 else None
                            canonical_equipment_service.set_canonical_value(
                                project_id,
                                equipment_tag=r["equipment_tag"],
                                attribute="airflow",
                                value=val,
                                unit=unit,
                                source_note=canon_note or None,
                                actor=st.session_state.get("actor", "local_user"),
                            )
                            saved += 1
                        st.success(f"Canonical value saved for {saved} equipment tag(s).")
                        st.rerun()

    _render_uncertain_equipment_checklist(compare_id, rows, project_id=project_id, right_doc_id=right_doc_id)


def _render_uncertain_equipment_checklist(
    compare_id: str,
    rows: list[dict[str, str]],
    project_id: str = "",
    right_doc_id: str | None = None,
) -> None:
    uncertain = [
        row
        for row in rows
        if row.get("status_class") in {"needs-review", "missing"}
    ]
    st.markdown("**Manual double-check checklist**")
    if not uncertain:
        st.success("No uncertain equipment rows detected in this compare result.")
        return

    st.caption(
        "Use this to verify the rows the extraction could not confidently "
        "match. Enter the true values from the drawings before relying on the "
        "compare outcome."
    )
    checklist = pd.DataFrame(
        [
            {
                "Checked?": False,
                "Equipment": row["equipment_tag"],
                "Extracted left": row["left_airflow"],
                "Extracted right": row["right_airflow"],
                "True left value": (
                    "" if row["left_airflow"] == "TBD" else row["left_airflow"]
                ),
                "True right value": (
                    "" if row["right_airflow"] == "TBD" else row["right_airflow"]
                ),
                "Final status": "Needs more review",
                "Reviewer note": row["comment"],
            }
            for row in uncertain
        ]
    )
    edited = st.data_editor(
        checklist,
        use_container_width=True,
        hide_index=True,
        num_rows="fixed",
        key=f"cmp_uncertain_equipment_checklist_{compare_id}",
        column_config={
            "Checked?": st.column_config.CheckboxColumn(
                help="Tick after you have manually checked the drawing values.",
                width="small",
            ),
            "Equipment": st.column_config.TextColumn(disabled=True),
            "Extracted left": st.column_config.TextColumn(disabled=True),
            "Extracted right": st.column_config.TextColumn(disabled=True),
            "True left value": st.column_config.TextColumn(
                help="Enter the confirmed value from the left revision."
            ),
            "True right value": st.column_config.TextColumn(
                help="Enter the confirmed value from the right revision."
            ),
            "Final status": st.column_config.SelectboxColumn(
                options=[
                    "Matches",
                    "Changed",
                    "Missing / N/A",
                    "Needs more review",
                ],
                required=True,
            ),
            "Reviewer note": st.column_config.TextColumn(width="large"),
        },
    )
    checked_count = int(edited["Checked?"].sum()) if not edited.empty else 0
    st.caption(f"{checked_count} of {len(uncertain)} uncertain row(s) checked.")

    if right_doc_id and project_id and not edited.empty:
        if st.button(
            "💾  Save confirmed values to Equipment Document Search",
            key=f"cmp_save_confirmed_{compare_id}",
            disabled=checked_count == 0,
            help=(
                "Saves the 'True right value' for all ticked rows into Equipment "
                "Document Search. Only ticked rows with a non-empty true value are saved."
            ),
        ):
            confirmed_rows = []
            for _, row in edited[edited["Checked?"] == True].iterrows():  # noqa: E712
                tag = str(row.get("Equipment", "")).strip().upper()
                true_right = str(row.get("True right value", "")).strip()
                if not tag or not true_right:
                    continue
                parts = true_right.split()
                val = parts[0] if parts else true_right
                unit = parts[1].upper() if len(parts) > 1 else None
                confirmed_rows.append(
                    {
                        "equipment_tag": tag,
                        "attribute": "airflow",
                        "value": val,
                        "unit": unit,
                        "evidence": f"Manual double-check from Compare {compare_id}",
                    }
                )
            if confirmed_rows:
                _merge_compare_facts_to_document(
                    project_id,
                    right_doc_id,
                    confirmed_rows,
                    compare_id=compare_id,
                    actor=st.session_state.get("actor", "local_user"),
                )
                st.success(
                    f"Saved confirmed values for {len(confirmed_rows)} equipment "
                    "tag(s) to Equipment Document Search."
                )
                st.rerun()
            else:
                st.warning("No ticked rows had a non-empty 'True right value' to save.")


def _render_equipment_save_state(
    *,
    project_id: str,
    compare_id: str,
    rows: list[dict[str, str]],
    right_doc_id: str | None,
    right_label: str,
) -> None:
    tracked_rows = [
        row
        for row in rows
        if row.get("status_class") in {"changed", "needs-review", "missing"}
        and row.get("right_airflow") not in {"", "TBD"}
    ]
    if not tracked_rows:
        return

    existing_keys: set[tuple[str, str]] = set()
    if right_doc_id:
        try:
            existing_keys = {
                (fact.equipment_tag, fact.attribute)
                for fact in register_service.list_equipment_facts_for_document(
                    project_id, right_doc_id
                )
            }
        except AppError:
            existing_keys = set()

    st.markdown("**Equipment Search save state**")
    st.caption(
        "Compare rows are review evidence until you save them. Saving writes "
        "to Equipment Document Search; setting canonical records the approved "
        "project value. AI impact notes remain draft-only."
    )
    st.markdown(
        "Use the dedicated controls below this summary to save extracted airflow "
        "to Equipment Document Search, set canonical values, create RFIs, or "
        "create Actions."
    )
    for idx, row in enumerate(tracked_rows):
        tag = row["equipment_tag"]
        saved = (tag, "airflow") in existing_keys
        state = (
            "Saved to Equipment Document Search"
            if saved
            else "Not saved to Equipment Document Search yet"
        )
        with st.container(border=True):
            st.markdown(f"**{tag}** · {state}")
            st.caption(
                f"Right revision value: {row['right_airflow']} · Status: {row['status_label']}"
            )
            if st.button(
                "Open Search",
                key=f"cmp_open_search_state_{compare_id}_{idx}_{tag}",
                use_container_width=True,
            ):
                navigate_with_prefill(
                    "Equipment Document Search",
                    "eqdoc_prefill",
                    {"equipment_tag": tag},
                )


def _merge_compare_facts_to_document(
    project_id: str,
    right_doc_id: str,
    rows: list[dict[str, str]],
    compare_id: str,
    actor: str,
) -> None:
    """Merge compare-extracted airflow rows into Equipment Document Search facts.

    Loads existing facts for *right_doc_id*, overlays the new rows keyed on
    (equipment_tag, attribute), then calls ``save_equipment_facts_for_document``
    with the merged list.  This avoids wiping manually reviewed facts that were
    indexed from the original document upload.
    """
    existing = register_service.list_equipment_facts_for_document(project_id, right_doc_id)
    # Build a dict keyed on (tag, attribute) from existing facts
    merged: dict[tuple[str, str], dict] = {
        (f.equipment_tag, f.attribute): {
            "equipment_tag": f.equipment_tag,
            "attribute": f.attribute,
            "value": f.value,
            "unit": f.unit,
            "evidence": f.evidence,
        }
        for f in existing
    }
    for row in rows:
        tag = str(row.get("equipment_tag") or "").strip().upper()
        if not tag:
            continue
        raw_val = str(row.get("right_airflow") or row.get("value") or "").strip()
        if not raw_val or raw_val == "TBD":
            continue
        parts = raw_val.split()
        val = parts[0]
        unit = parts[1].upper() if len(parts) > 1 else None
        evidence = (
            row.get("evidence")
            or f"Extracted from Compare {compare_id}"
        )
        merged[(tag, "airflow")] = {
            "equipment_tag": tag,
            "attribute": "airflow",
            "value": val,
            "unit": unit,
            "evidence": evidence,
        }
    register_service.save_equipment_facts_for_document(
        project_id,
        right_doc_id,
        list(merged.values()),
        actor=actor,
    )


def _normalise_equipment_rows(raw_rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for raw in raw_rows:
        if not isinstance(raw, dict):
            continue
        status_class, status_label = _normalise_compare_status(raw.get("status"))
        rows.append(
            {
                "equipment_tag": str(raw.get("equipment_tag") or "TBD"),
                "left_airflow": str(raw.get("left_airflow") or "TBD"),
                "right_airflow": str(raw.get("right_airflow") or "TBD"),
                "status_class": status_class,
                "status_label": status_label,
                "comment": str(raw.get("comment") or ""),
            }
        )
    return rows


def _normalise_compare_status(raw: Any) -> tuple[str, str]:
    value = str(raw or "").strip().lower().replace("_", "-").replace(" ", "-")
    if value in {"match", "matches", "matched"}:
        return "match", "Match"
    if value in {"changed", "change", "different", "mismatch"}:
        return "changed", "Changed"
    if value in {"missing", "missing-in-left", "missing-in-right", "added", "removed"}:
        return "missing", "Missing"
    return "needs-review", "Needs review"


def _equipment_status_counts(rows: list[dict[str, str]]) -> dict[str, int]:
    counts = {"match": 0, "changed": 0, "needs-review": 0, "missing": 0}
    for row in rows:
        counts[row["status_class"]] = counts.get(row["status_class"], 0) + 1
    return counts


def _render_compare_note_sections(content: str) -> None:
    sections = _extract_compare_note_sections(content)
    wanted = [
        "What changed",
        "What this could affect",
        "Site considerations",
        "Documents to cross-check",
    ]
    cards = []
    for title in wanted:
        body = sections.get(title, "").strip()
        if not body:
            continue
        cards.append(
            f"<div class='ds-ai-note-card'><h4>{escape(title)}</h4>"
            f"<div>{_markdownish_to_html(body)}</div></div>"
        )
    if not cards:
        cleaned = _strip_markdown_tables(content).strip()
        if cleaned:
            cards.append(
                "<div class='ds-ai-note-card'><h4>AI notes</h4>"
                f"<div>{_markdownish_to_html(cleaned)}</div></div>"
            )
    if cards:
        st.markdown(
            "<div class='ds-ai-note-grid'>" + "".join(cards) + "</div>",
            unsafe_allow_html=True,
        )


def _extract_compare_note_sections(content: str) -> dict[str, str]:
    headings = {
        "equipment airflow comparison": "Equipment airflow comparison",
        "what changed": "What changed",
        "what this could affect": "What this could affect",
        "site considerations": "Site considerations",
        "documents to cross-check": "Documents to cross-check",
        "documents and tags to re-check": "Documents to cross-check",
    }
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in content.splitlines():
        stripped = line.strip()
        heading = _normalise_ai_heading(stripped)
        if heading in headings:
            current = headings[heading]
            sections.setdefault(current, [])
            remainder = _heading_remainder(stripped)
            if remainder:
                sections[current].append(remainder)
            continue
        if current:
            sections.setdefault(current, []).append(line)
    return {
        key: _strip_markdown_tables("\n".join(value)).strip()
        for key, value in sections.items()
        if key != "Equipment airflow comparison"
    }


def _normalise_ai_heading(line: str) -> str:
    cleaned = line.lstrip("-# ").strip()
    match = re.match(r"\*\*(.+?)\*\*", cleaned)
    if match:
        cleaned = match.group(1)
    else:
        cleaned = cleaned.split("—", 1)[0].split(":", 1)[0]
    return cleaned.strip().lower()


def _heading_remainder(line: str) -> str:
    if "—" in line:
        return line.split("—", 1)[1].strip()
    return ""


def _strip_markdown_tables(content: str) -> str:
    kept = []
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("|"):
            continue
        if re.fullmatch(r"[-:| ]{3,}", stripped):
            continue
        kept.append(line)
    return "\n".join(kept)


def _markdownish_to_html(content: str) -> str:
    items = []
    paragraphs = []
    for raw in content.splitlines():
        line = raw.strip()
        if not line:
            continue
        line = re.sub(r"^\s*[-*]\s+", "", line)
        line = line.replace("**", "")
        if raw.strip().startswith(("-", "*")):
            items.append(f"<li>{escape(line)}</li>")
        else:
            paragraphs.append(f"<p>{escape(line)}</p>")
    if items:
        return "<ul>" + "".join(items) + "</ul>" + "".join(paragraphs)
    return "".join(paragraphs)


def _clear_compare_ai_state(key: str) -> None:
    for suffix in ("", "_editor", "_audit_id", "_model"):
        st.session_state.pop(f"{key}{suffix}", None)


def _render_action_register_panel(
    project_id: str,
    compare_id: str,
    summary: dict,
    preview: str | None,
) -> None:
    """AI: action register draft — batch flow.

    User clicks Generate, Gemma returns JSON, we render an editable
    table with a "Save?" checkbox per row, then ``Save selected to
    Action Register`` calls ``action_service.create_many`` with the
    approved subset. AI never writes the rows itself.
    """
    state_key = f"ai_actions_{compare_id}"
    meta_key = f"{state_key}_meta"

    with st.container(border=True):
        st.markdown("**AI: action register draft**")
        st.caption(
            "Drafts a small batch of action items the team can save into "
            "the Action Register. You review the table below and approve "
            "the items you want — the AI never saves them itself."
        )
        status = local_ai_service.check_status()
        if not status.available:
            st.warning(status.message)
            with st.expander("Local AI setup commands", expanded=False):
                _ai.setup_commands()
            return

        st.caption(f"Local AI ready: `{status.model}`")
        col_gen, col_clear = st.columns([2, 1])
        has_draft = bool(st.session_state.get(state_key))
        run = col_gen.button(
            "Regenerate draft" if has_draft else "Draft tasks from this change",
            key=f"{state_key}_generate",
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
            st.session_state.pop(f"{state_key}_editor", None)
            st.rerun()

        if run:
            try:
                with st.spinner(f"Asking {config.settings.local_ai_model}..."):
                    result = ai_workflow_service.tasks_from_change(
                        project_id,
                        {
                            "compare_id": compare_id,
                            "left": st.session_state.get(
                                "cmp_last_left_label", ""
                            ),
                            "right": st.session_state.get(
                                "cmp_last_right_label", ""
                            ),
                            "summary": summary,
                            "text_diff_preview": (
                                preview[:4000] if preview else None
                            ),
                        },
                        actor=config.settings.default_actor,
                    )
            except AppError as exc:
                st.error(exc.message)
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected local AI error: {exc}")
                return

            tasks = ai_workflow_service.parse_tasks_from_change(result.content)
            if not tasks:
                st.warning(
                    "Gemma did not return a valid task list. Try Regenerate "
                    "or paste tasks manually on the Action Register page."
                )
                return
            st.session_state[state_key] = tasks
            st.session_state[meta_key] = {
                "model": result.model,
                "audit_id": result.audit_id,
            }
            st.toast(
                f"{len(tasks)} draft tasks generated. Review, then save the "
                "ones you want."
            )

        tasks = st.session_state.get(state_key)
        if not tasks:
            st.caption(
                "Press the button above to ask the local model. The reply "
                "appears as an editable table — nothing is saved until you "
                "approve it."
            )
            return

        meta = st.session_state.get(meta_key) or {}
        if meta:
            st.caption(
                "Draft-only AI assist recorded (no records or files saved): "
                f"model `{meta.get('model', '—')}` · audit "
                f"`{meta.get('audit_id', '—')}`"
            )

        df = pd.DataFrame(
            [
                {
                    "Save?": True,
                    "Title": t["title"],
                    "Description": t.get("description") or "",
                    "Trade": t.get("trade") or "Other",
                    "Priority": t.get("priority") or "Medium",
                    "Due date": (
                        t["due_date"].isoformat()
                        if isinstance(t.get("due_date"), date)
                        else ""
                    ),
                    "Assignee": t.get("assignee") or "",
                }
                for t in tasks
            ]
        )
        edited = st.data_editor(
            df,
            num_rows="fixed",
            use_container_width=True,
            hide_index=True,
            key=f"{state_key}_editor",
            column_config={
                "Save?": st.column_config.CheckboxColumn(
                    help="Untick rows you don't want saved.",
                    width="small",
                ),
                "Title": st.column_config.TextColumn(
                    required=True, max_chars=200
                ),
                "Description": st.column_config.TextColumn(width="large"),
                "Trade": st.column_config.SelectboxColumn(
                    options=list(_TASK_TRADE_OPTIONS),
                    required=True,
                ),
                "Priority": st.column_config.SelectboxColumn(
                    options=list(_TASK_PRIORITY_OPTIONS),
                    required=True,
                ),
                "Due date": st.column_config.TextColumn(
                    help="Format: YYYY-MM-DD. Leave blank for no due date.",
                ),
                "Assignee": st.column_config.TextColumn(),
            },
        )

        if st.button(
            "✅ Save selected to Action Register",
            key=f"{state_key}_save",
            type="primary",
        ):
            approved_rows: list[ActionCreate] = []
            for _, row in edited.iterrows():
                if not bool(row["Save?"]):
                    continue
                try:
                    item = ActionCreate(
                        title=str(row["Title"]).strip(),
                        description=(
                            str(row["Description"]).strip() or None
                        ),
                        trade=str(row["Trade"]).strip(),
                        priority=str(row["Priority"]).strip(),
                        status="Open",
                        assignee=(
                            str(row["Assignee"]).strip() or None
                        ),
                        due_date=_parse_iso_date(str(row["Due date"]).strip()),
                        notes=None,
                        source_compare_id=compare_id,
                    )
                except Exception as exc:  # noqa: BLE001 — pydantic ValidationError or value coercion
                    st.error(f"Invalid row '{row.get('Title', '')}': {exc}")
                    return
                approved_rows.append(item)

            if not approved_rows:
                st.info("No rows ticked — nothing to save.", icon="ℹ️")
                return

            try:
                ids = action_service.create_many(
                    project_id,
                    approved_rows,
                    actor=config.settings.default_actor,
                )
            except AppError as exc:
                st.error(exc.message)
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected error: {exc}")
                return

            st.success(
                f"✅ Saved {len(ids)} action(s) to the Action Register. "
                f"Open the **Action Register** page to review."
            )
            # Clear so the user can regenerate against the next compare.
            st.session_state.pop(state_key, None)
            st.session_state.pop(meta_key, None)
            st.session_state.pop(f"{state_key}_editor", None)


def _render_schedule_impact_panel(
    project_id: str,
    compare_id: str,
    summary: dict,
    preview: str | None,
) -> None:
    """AI: schedule impact predictor — advisory JSON only."""
    state_key = f"ai_schedule_impact_{compare_id}"
    meta_key = f"{state_key}_meta"

    with st.container(border=True):
        st.markdown("**AI: schedule impact predictor**")
        st.caption(
            "Classifies likely programme impact from this compare result. "
            "It is advisory only; no dates, actions, or records are saved by AI."
        )
        status = local_ai_service.check_status()
        if not status.available:
            st.warning(status.message)
            with st.expander("Local AI setup commands", expanded=False):
                _ai.setup_commands()
            return

        st.caption(f"Local AI ready: `{status.model}`")
        col_gen, col_clear = st.columns([2, 1])
        has_draft = bool(st.session_state.get(state_key))
        run = col_gen.button(
            "Regenerate impact" if has_draft else "Predict schedule impact",
            key=f"{state_key}_generate",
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
            try:
                with st.spinner(f"Asking {config.settings.local_ai_model}..."):
                    result = ai_workflow_service.schedule_impact_predictor(
                        project_id,
                        {
                            "compare_id": compare_id,
                            "left": st.session_state.get(
                                "cmp_last_left_label", ""
                            ),
                            "right": st.session_state.get(
                                "cmp_last_right_label", ""
                            ),
                            "summary": summary,
                            "text_diff_preview": (
                                preview[:4000] if preview else None
                            ),
                        },
                        actor=config.settings.default_actor,
                    )
            except AppError as exc:
                st.error(exc.message)
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected local AI error: {exc}")
                return

            parsed = ai_workflow_service.parse_schedule_impact_predictor(
                result.content
            )
            if not parsed:
                st.warning(
                    "Gemma did not return a valid schedule impact JSON object. "
                    "Try Regenerate."
                )
                return
            st.session_state[state_key] = parsed
            st.session_state[meta_key] = {
                "model": result.model,
                "audit_id": result.audit_id,
            }
            st.toast("Schedule impact draft generated. Review before using it.")

        parsed = st.session_state.get(state_key)
        if not parsed:
            st.caption(
                "Press the button above to classify programme impact from "
                "the current compare result."
            )
            return

        meta = st.session_state.get(meta_key) or {}
        if meta:
            st.caption(
                "Draft-only AI assist recorded (no records or files saved): "
                f"model `{meta.get('model', '—')}` · audit "
                f"`{meta.get('audit_id', '—')}`"
            )

        st.metric("Draft impact", parsed.get("impact", "Requires Review"))
        if parsed.get("reason"):
            st.write(parsed["reason"])
        col_a, col_b = st.columns(2)
        with col_a:
            _render_list("Drivers", parsed.get("drivers") or [])
            _render_list("Affected trades", parsed.get("affected_trades") or [])
        with col_b:
            _render_list("Programme risks", parsed.get("programme_risks") or [])
            _render_list(
                "Recommended actions", parsed.get("recommended_actions") or []
            )
        st.json(parsed, expanded=False)


def _render_list(label: str, values: list[str]) -> None:
    if not values:
        return
    st.markdown(f"**{label}**")
    for value in values:
        st.markdown(f"- {value}")


def _parse_iso_date(raw: str) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _compare_ai_context(
    compare_id: str,
    summary: dict,
    preview: str | None,
    artifact: dict | None,
) -> dict:
    """Build the richer compare context used by local AI panels."""
    artifact = artifact or {}
    return {
        "compare_id": compare_id,
        "left": st.session_state.get("cmp_last_left_label", ""),
        "right": st.session_state.get("cmp_last_right_label", ""),
        "left_revision": artifact.get("left"),
        "right_revision": artifact.get("right"),
        "summary": summary,
        "text_diff_preview": preview[:4000] if preview else None,
        "left_text_excerpt": artifact.get("left_text_excerpt"),
        "right_text_excerpt": artifact.get("right_text_excerpt"),
        "equipment_airflow_comparison": artifact.get(
            "equipment_airflow_comparison", []
        ),
    }


def _read_compare_artifact(compare_id: str) -> dict | None:
    """Read summary.json fields not carried in CompareResult."""
    from src.infrastructure.exporters import read_summary_json
    from src.infrastructure.file_store import output_dir

    summary_path = output_dir("compare", compare_id) / "summary.json"
    if not summary_path.exists():
        return None
    try:
        summary = read_summary_json(summary_path)
    except Exception:  # noqa: BLE001
        return None
    return summary


def _offer_downloads(report_path: str, csv_path: str) -> None:
    html_bytes = Path(report_path).read_bytes()
    csv_bytes = Path(csv_path).read_bytes()
    col_a, col_b = st.columns(2)
    col_a.download_button(
        "⬇ Download HTML",
        data=html_bytes,
        file_name=Path(report_path).name,
        mime="text/html",
        key="cmp_dl_html",
    )
    col_b.download_button(
        "⬇ Download CSV",
        data=csv_bytes,
        file_name=Path(csv_path).name,
        mime="text/csv",
        key="cmp_dl_csv",
    )


def render() -> None:
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return
    with st.container(border=True):
        _render_picker(project_id)
    _render_result(project_id)
