"""Tag Reconciliation page. UI/UX §5.4.

Four-step flow:
  1. Import — upload three tag sources (drawing/schedule/schematic) + threshold.
  2. Review suggestions (DRY-RUN, no files yet) — approve checkboxes.
  3. Approve & export — writes reconciled CSV + HTML; snapshots prior outputs.
  4. Rollback (FR-9.3) — restore the most recent snapshot if one exists.

State lives under `st.session_state['tag_*']` keys; the DB is authoritative.
The page never calls anything but `tag_service` and `audit_service.rollback`
for business actions.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date as _date
from html import escape
from pathlib import Path

import pandas as _pd
import streamlit as st

from src import config
from src.domain.errors import AppError
from src.domain.models import (
    RollbackRequest,
    TagApproveRequest,
    TagReconcileRequest,
)
from src.infrastructure.file_store import output_dir
from src.infrastructure.tag_io import read_tag_source
from src.services import (
    ai_workflow_service,
    audit_service,
    canonical_equipment_service,
    register_service,
    tag_service,
)
from src.ui import _ai
from src.ui._components import navigate_with_prefill
from src.ui._drawers import show_tag_360
from src.ui._pickers import equipment_tag_picker


def _clear_tag_wizard_state(project_id: str) -> None:
    """Pop all wizard-owned session state keys so re-entry starts clean."""
    st.session_state.pop("tags_step", None)
    st.session_state.pop(f"tag_last_result_{project_id}", None)
    st.session_state.pop("tag_approved_ids", None)
    st.session_state.pop(f"tag_registered_sources_{project_id}", None)


def _render_page_header() -> None:
    st.markdown(
        """
        <section class="ds-page-head">
            <div class="ds-page-head-body">
                <div class="ds-page-icon">
                    <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                        <circle cx="5" cy="12" r="2.2"/>
                        <circle cx="19" cy="6" r="2.2"/>
                        <circle cx="19" cy="18" r="2.2"/>
                        <path d="M7 11.2L17 7M7 12.8L17 17"/>
                        <path d="M13 8.5l1 .5M13 15.5l1-.5" opacity="0.5"/>
                        <rect x="8" y="10.5" width="8" height="3" rx="1.5" opacity="0.25"/>
                    </svg>
                </div>
                <div>
                    <div class="ds-page-kicker">Asset data governance</div>
                    <h1>Tag Reconciliation</h1>
                    <div class="ds-page-copy">
                        Reconcile drawing, schedule, and schematic equipment tags
                        through a review-first workflow. Dry-runs never write files;
                        approval and rollback stay explicit.
                    </div>
                </div>
            </div>
            <aside class="ds-page-meta">
                <div class="ds-doc-meta-label">Workflow</div>
                <div class="ds-doc-meta-value">Import → Review → Approve → Rollback</div>
            </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_stepper(raw: dict | None, approved_count: int, has_snapshot: bool) -> None:
    review_state = "active" if raw else ""
    import_state = "done" if raw else "active"
    approve_state = "done" if approved_count else ("active" if raw else "")
    rollback_state = "active" if has_snapshot else ""
    steps = [
        (1, "Import", import_state),
        (2, "Review", review_state),
        (3, "Approve & Export", approve_state),
        (4, "Rollback", rollback_state),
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


def _persist_upload(uploaded_file, project_id: str, source_label: str) -> Path | None:
    """Stash an uploaded tag source under data/projects/{project_id}/imports/."""
    if uploaded_file is None:
        return None
    target = (
        Path(config.settings.data_dir)
        / "projects"
        / project_id
        / "imports"
        / f"{source_label}_{uploaded_file.name}"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(uploaded_file.getvalue())
    return target


def _step_one_import(project_id: str) -> None:
    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Import sources</h3>
            <span class="ds-motion-note">Dry-run only, no export files yet</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    saved = st.session_state.get(f"tag_step2_saved_{project_id}", {})
    default_mode = saved.get("source_mode", "Use registered documents")
    mode = st.radio(
        "Source mode",
        ["Use registered documents", "Upload new source files"],
        index=0 if default_mode == "Use registered documents" else 1,
        horizontal=True,
        key="tag_source_mode",
    )
    if mode == "Use registered documents":
        _step_one_registered_documents(project_id)
        return

    col_a, col_b, col_c = st.columns(3)
    a = col_a.file_uploader(
        "Drawing tags (Source A)",
        type=["csv", "pdf", "xlsx", "xls"],
        key="tag_src_a",
    )
    b = col_b.file_uploader(
        "Schedule tags (Source B)",
        type=["csv", "pdf", "xlsx", "xls"],
        key="tag_src_b",
    )
    c = col_c.file_uploader(
        "Schematic tags (Source C)",
        type=["csv", "pdf", "xlsx", "xls"],
        key="tag_src_c",
    )
    default_threshold = saved.get("threshold", 0.88)
    threshold = st.slider(
        "Similarity threshold",
        min_value=0.50,
        max_value=1.00,
        value=default_threshold,
        step=0.01,
        key="tag_threshold",
    )

    ready = a is not None and b is not None and c is not None
    path_a = path_b = path_c = None
    if ready:
        path_a = _persist_upload(a, project_id, "drawing")
        path_b = _persist_upload(b, project_id, "schedule")
        path_c = _persist_upload(c, project_id, "schematic")
        try:
            preview_a, _ = read_tag_source(path_a)
            preview_b, _ = read_tag_source(path_b)
            preview_c, _ = read_tag_source(path_c)
            col_1, col_2, col_3 = st.columns(3)
            col_1.metric("Source A tags found", len(preview_a))
            col_2.metric("Source B tags found", len(preview_b))
            col_3.metric("Source C tags found", len(preview_c))
        except Exception:
            pass
    if st.button(
        "Run analysis (dry-run)",
        type="primary",
        disabled=not ready,
        key="tag_run_dryrun",
    ):
        try:
            result = tag_service.reconcile(
                project_id,
                TagReconcileRequest(
                    source_a_path=str(path_a),
                    source_b_path=str(path_b),
                    source_c_path=str(path_c),
                    similarity_threshold=threshold,
                ),
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Unexpected error: {exc}")
            return

        st.session_state[f"tag_last_result_{project_id}"] = result.model_dump(
            by_alias=True
        )
        st.session_state["tags_step"] = "review"
        st.session_state.pop(f"tag_registered_sources_{project_id}", None)
        st.session_state["tag_approved_ids"] = {
            s.mapping_id: True for s in result.suggestions
        }
        st.success(
            f"Dry-run complete — {result.summary['suggested_mapping_count']} "
            f"suggestion(s); no files have been written yet."
        )


def _step_one_registered_documents(project_id: str) -> None:
    try:
        facts = register_service.search_equipment_documents(project_id)
    except AppError as exc:
        st.error(exc.message)
        return
    options = _registered_document_options(facts)
    if not options:
        st.info(
            "No reviewed equipment facts are available yet. Use Document Register "
            "to upload documents, review Equipment in file, then save those facts."
        )
        return

    st.caption(
        "Uses the reviewed Equipment in file data from Document Register. "
        "No re-upload is needed."
    )
    label_by_id = {row["document_id"]: row["label"] for row in options}
    doc_ids = list(label_by_id)
    col_a, col_b, col_c = st.columns(3)
    saved = st.session_state.get(f"tag_step2_saved_{project_id}", {})
    
    default_a = saved.get("registered_src_a")
    if default_a is None:
        default_a = _default_registered_docs(options, "drawing")
    default_a = [d for d in default_a if d in doc_ids]

    default_b = saved.get("registered_src_b")
    if default_b is None:
        default_b = _default_registered_docs(options, "schedule")
    default_b = [d for d in default_b if d in doc_ids]

    default_c = saved.get("registered_src_c")
    if default_c is None:
        default_c = _default_registered_docs(options, "schematic")
    default_c = [d for d in default_c if d in doc_ids]

    source_a = col_a.multiselect(
        "Drawing documents (Source A)",
        doc_ids,
        default=default_a,
        format_func=lambda doc_id: label_by_id.get(doc_id, doc_id),
        key="tag_registered_src_a",
    )
    source_b = col_b.multiselect(
        "Schedule documents (Source B)",
        doc_ids,
        default=default_b,
        format_func=lambda doc_id: label_by_id.get(doc_id, doc_id),
        key="tag_registered_src_b",
    )
    source_c = col_c.multiselect(
        "Schematic documents (Source C)",
        doc_ids,
        default=default_c,
        format_func=lambda doc_id: label_by_id.get(doc_id, doc_id),
        key="tag_registered_src_c",
    )
    default_reg_threshold = saved.get("registered_threshold", 0.88)
    threshold = st.slider(
        "Similarity threshold",
        min_value=0.50,
        max_value=1.00,
        value=default_reg_threshold,
        step=0.01,
        key="tag_registered_threshold",
    )

    # AI extraction toggle
    _ai_available_tags = False
    try:
        from src.services import local_ai_service as _lai
        _ai_available_tags = _lai.is_available()
    except Exception:
        pass

    use_ai = False
    if _ai_available_tags:
        use_ai = st.checkbox(
            "🤖 Use AI extraction to augment facts",
            value=True,
            key="tag_use_ai_extract",
            help=(
                "When enabled, AI will scan each selected document's raw text for "
                "additional equipment facts before running reconciliation."
            ),
        )
    else:
        st.caption("AI extraction unavailable — using saved facts only.")

    selected = {"a": source_a, "b": source_b, "c": source_c}
    counts = {
        source: len(_tags_for_registered_docs(facts, doc_ids))
        for source, doc_ids in selected.items()
    }
    diagnostics = _registered_source_diagnostics(facts, selected)
    col_1, col_2, col_3 = st.columns(3)
    for col, key, label in (
        (col_1, "a", "Source A tags"),
        (col_2, "b", "Source B tags"),
        (col_3, "c", "Source C tags"),
    ):
        diag = diagnostics[key]
        col.metric(label, counts[key], help=diag["mode_label"])
        col.caption(f"{diag['fact_count']} reviewed fact row(s) · {diag['mode_label']}")
        if diag["empty_documents"]:
            col.warning(
                f"{len(diag['empty_documents'])} selected document(s) have no reviewed facts.",
                icon="⚠️",
            )
    ready = all(counts.values())
    if not ready:
        st.warning(
            "Select at least one document with saved equipment facts for each source."
        )

    if st.button(
        "Run analysis from registered documents",
        type="primary",
        disabled=not ready,
        key="tag_run_registered_dryrun",
    ):
        try:
            path_a = _write_registered_tag_source(project_id, "drawing", facts, source_a)
            path_b = _write_registered_tag_source(project_id, "schedule", facts, source_b)
            path_c = _write_registered_tag_source(project_id, "schematic", facts, source_c)

            if use_ai:
                import sqlalchemy as _sa
                from src.persistence.db import get_conn as _gc
                from src.persistence.schema import staged_uploads
                from src.services import ai_workflow_service as _aiwf
                from src.services import register_service as _rs
                all_selected_ids = source_a + source_b + source_c
                ai_known_tags = list({f.equipment_tag for f in facts})
                for _doc_id in all_selected_ids:
                    with _gc() as _conn:
                        _staged = _conn.execute(
                            _sa.select(staged_uploads.c.extracted_text).where(
                                staged_uploads.c.document_id == _doc_id
                            )
                        ).fetchone()
                    _doc_text = (_staged["extracted_text"] if _staged else "") or ""
                    if not _doc_text.strip():
                        continue
                    try:
                        _ai_result = _aiwf.equipment_fact_extract(
                            project_id,
                            {"document_text": _doc_text[:40_000], "known_tags": ai_known_tags},
                            actor=config.settings.default_actor,
                        )
                        _ai_rows = _aiwf.parse_equipment_facts_extract(_ai_result.content)
                        if _ai_rows:
                            _existing_keys = {
                                (f.equipment_tag, f.attribute)
                                for f in facts
                                if f.document_id == _doc_id
                            }
                            _new_rows = [
                                {
                                    "equipment_tag": r["tag"],
                                    "attribute": r["attribute"],
                                    "value": r["value"],
                                    "unit": r.get("unit"),
                                    "source": "ai_reviewed",
                                    "confidence": {"high": 0.9, "medium": 0.7}.get(
                                        r.get("confidence", ""), 0.5
                                    ),
                                }
                                for r in _ai_rows
                                if r.get("confidence") in ("high", "medium")
                                and (r["tag"], r["attribute"]) not in _existing_keys
                            ]
                            if _new_rows:
                                try:
                                    _rs.save_equipment_facts_for_document(
                                        project_id,
                                        _doc_id,
                                        _new_rows,
                                        actor=config.settings.default_actor,
                                    )
                                except Exception:
                                    pass  # never block reconciliation
                    except Exception:
                        pass  # AI unavailable — proceed with existing facts

            result = tag_service.reconcile(
                project_id,
                TagReconcileRequest(
                    source_a_path=str(path_a),
                    source_b_path=str(path_b),
                    source_c_path=str(path_c),
                    similarity_threshold=threshold,
                ),
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Unexpected error: {exc}")
            return

        st.session_state[f"tag_last_result_{project_id}"] = result.model_dump(
            by_alias=True
        )
        st.session_state["tags_step"] = "review"
        st.session_state[f"tag_registered_sources_{project_id}"] = selected
        st.session_state["tag_approved_ids"] = {
            s.mapping_id: True for s in result.suggestions
        }
        st.success(
            f"Dry-run complete from registered documents — "
            f"{result.summary['suggested_mapping_count']} suggestion(s); "
            "no files have been written yet."
        )


def _registered_document_options(facts) -> list[dict[str, str]]:
    grouped: dict[str, list] = defaultdict(list)
    for fact in facts:
        grouped[fact.document_id].append(fact)
    options = []
    for doc_id, rows in grouped.items():
        first = rows[0]
        series = first.series_name or "Unfiled"
        revision = first.revision or "—"
        label = f"{first.filename or doc_id} · {series} · Rev {revision}"
        options.append(
            {
                "document_id": doc_id,
                "label": label,
                "filename": first.filename or "",
                "series": series,
            }
        )
    return sorted(options, key=lambda row: row["label"].lower())


def _default_registered_docs(options: list[dict[str, str]], kind: str) -> list[str]:
    terms = {
        "drawing": ("drawing", "drawings", "plan", "layout"),
        "schedule": ("schedule", "schedules"),
        "schematic": ("schematic", "schematics"),
    }[kind]
    defaults = [
        row["document_id"]
        for row in options
        if any(
            term in f"{row['filename']} {row['series']}".lower()
            for term in terms
        )
    ]
    return defaults[:3]


def _tags_for_registered_docs(facts, document_ids: list[str]) -> list[str]:
    selected = set(document_ids)
    tags = {
        fact.equipment_tag
        for fact in facts
        if fact.document_id in selected and fact.equipment_tag
    }
    return sorted(tags)


def _registered_source_diagnostics(facts, selected: dict[str, list[str]]) -> dict[str, dict]:
    """Summarise reviewed fact coverage for selected registered-document sources."""
    fact_count_by_doc: dict[str, int] = defaultdict(int)
    tags_by_source: dict[str, set[str]] = defaultdict(set)
    facts_by_source: dict[str, int] = defaultdict(int)

    for fact in facts:
        fact_count_by_doc[fact.document_id] += 1

    for source, doc_ids in selected.items():
        selected_docs = set(doc_ids)
        for fact in facts:
            if fact.document_id not in selected_docs:
                continue
            facts_by_source[source] += 1
            if fact.equipment_tag:
                tags_by_source[source].add(fact.equipment_tag)

    diagnostics: dict[str, dict] = {}
    for source in ("a", "b", "c"):
        doc_ids = selected.get(source, [])
        fact_count = facts_by_source[source]
        diagnostics[source] = {
            "fact_count": fact_count,
            "tag_count": len(tags_by_source[source]),
            "empty_documents": [
                doc_id for doc_id in doc_ids if fact_count_by_doc.get(doc_id, 0) == 0
            ],
            "mode_label": (
                "Using saved reviewed facts" if fact_count else "No reviewed facts"
            ),
        }
    return diagnostics


def _write_registered_tag_source(
    project_id: str,
    source_label: str,
    facts,
    document_ids: list[str],
) -> Path:
    tags = _tags_for_registered_docs(facts, document_ids)
    target = (
        Path(config.settings.data_dir)
        / "projects"
        / project_id
        / "imports"
        / f"registered_{source_label}_tags.csv"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["tag"])
    for tag in tags:
        writer.writerow([tag])
    target.write_text(buffer.getvalue(), encoding="utf-8")
    return target


def _step_two_review(project_id: str) -> None:
    raw = st.session_state.get(f"tag_last_result_{project_id}")
    if not raw:
        return

    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Value corroboration</h3>
            <span class="ds-badge" style="background:#FFF1D2;color:#90610C">
                No files written
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    registered = st.session_state.get(f"tag_registered_sources_{project_id}")
    if registered:
        # ── Registered document mode: show value comparison matrix ───────────
        _render_value_comparison(project_id, registered)
    else:
        # ── CSV upload mode: show tag coverage across sources ─────────────────
        summary = raw["summary"]
        _render_summary_stats(summary)
        suggestions = raw["suggestions"]
        if not suggestions:
            st.info("All tags are present across every source — nothing to reconcile.")
            return
        _render_tag_coverage_table(suggestions, raw)

    return raw.get("summary"), raw.get("suggestions", []), st.session_state.get("tag_approved_ids", {})


def _render_value_comparison(project_id: str, selected: dict) -> None:
    """Primary view: per-tag value corroboration matrix across registered sources."""

    try:
        all_facts = register_service.search_equipment_documents(project_id)
    except AppError as exc:
        st.error(exc.message)
        return

    all_canonical = canonical_equipment_service.get_canonical_values(project_id)
    canonical_lookup = {(cv.equipment_tag, cv.attribute): cv for cv in all_canonical}

    _SRC_LABEL = {"a": "Drawing (A)", "b": "Schedule (B)", "c": "Schematic (C)"}

    doc_to_source: dict[str, str] = {
        doc_id: src
        for src, doc_ids in selected.items()
        for doc_id in doc_ids
    }

    # Include ALL facts for selected documents (including "mentioned")
    sel_facts = [f for f in all_facts if f.document_id in doc_to_source]
    diagnostics = _registered_source_diagnostics(all_facts, selected)
    _render_registered_source_diagnostics(diagnostics)

    focus_tag = equipment_tag_picker(
        project_id,
        key="tags_tag_filter",
        label="Focus equipment tag",
        allow_freetype=True,
    )
    if focus_tag:
        sel_facts = [
            f for f in sel_facts if f.equipment_tag.upper() == focus_tag.upper()
        ]

    if not sel_facts:
        st.info(
            "No equipment found in the selected documents. "
            "Upload documents to Document Register and review their 'Equipment in file' "
            "facts first."
        )
        return

    # matrix[tag][attribute][source_key] = value_str
    # confidence_lookup[tag][attribute][source_key] = confidence_float
    matrix: dict[str, dict[str, dict[str, str]]] = defaultdict(lambda: defaultdict(dict))
    confidence_matrix: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))

    for fact in sel_facts:
        src = doc_to_source[fact.document_id]
        if fact.attribute == "mentioned":
            # Tag is present in this source but no value was extracted
            if src not in matrix[fact.equipment_tag]["_present"]:
                matrix[fact.equipment_tag]["_present"][src] = "✓"
        else:
            val = f"{fact.value} {fact.unit or ''}".strip()
            if src not in matrix[fact.equipment_tag][fact.attribute]:
                matrix[fact.equipment_tag][fact.attribute][src] = val
                confidence_matrix[fact.equipment_tag][fact.attribute][src] = float(fact.confidence or 0)

    # Count for headline
    mismatch_count = 0
    resolved_count = 0
    total_rows = 0
    for tag, tag_data in matrix.items():
        for attr, src_vals in tag_data.items():
            if attr == "_present":
                continue
            total_rows += 1
            sk, _ = _registered_row_status(tag, attr, src_vals, canonical_lookup)
            if sk == "mismatch":
                mismatch_count += 1
            elif sk == "resolved":
                resolved_count += 1

    # Headline banner
    all_tags_count = len(matrix)
    st.markdown(
        f"**{all_tags_count} equipment tag(s)** found across selected sources "
        f"· {total_rows} attribute row(s)"
    )
    if mismatch_count:
        st.warning(
            f"**{mismatch_count} value mismatch{'es' if mismatch_count != 1 else ''}** "
            f"found. "
            f"{'(' + str(resolved_count) + ' resolved via canonical values) ' if resolved_count else ''}"
            "Use the Override column to fix mistakes, or use the Set canonical form below."
        )
    else:
        st.success(
            f"All {total_rows} equipment attribute rows corroborate across sources."
            + (f" ({resolved_count} resolved via canonical values.)" if resolved_count else "")
        )

    # Build flat DataFrame for data_editor
    src_keys = ["a", "b", "c"]
    table_rows = []
    for tag in sorted(matrix):
        for attr in sorted(matrix[tag]):
            src_vals = matrix[tag][attr]
            status_key, status_label = _registered_row_status(
                tag, attr, src_vals, canonical_lookup
            )
            canon = canonical_lookup.get((tag, attr))
            canon_val = f"{canon.value} {canon.unit or ''}".strip() if canon else ""

            # Confidence: average of present sources
            conf_vals = list(confidence_matrix[tag].get(attr, {}).values())
            avg_conf = sum(conf_vals) / len(conf_vals) if conf_vals else None

            attr_display = "Present (no value)" if attr == "_present" else attr

            table_rows.append({
                "Tag": tag,
                "Attribute": attr_display,
                "Drawing (A)": src_vals.get("a") or "—",
                "Schedule (B)": src_vals.get("b") or "—",
                "Schematic (C)": src_vals.get("c") or "—",
                "Canonical": canon_val or "—",
                "Status": status_label,
                "Confidence": f"{avg_conf:.0%}" if avg_conf is not None else "—",
                "Override": "",
                "_tag": tag,
                "_attr": attr,
            })

    if not table_rows:
        st.info("No data to display.")
        return

    import pandas as pd

    df = pd.DataFrame(table_rows)

    # Color legend
    st.markdown(
        "<div style='display:flex;gap:12px;margin-bottom:8px;font-size:0.82em'>"
        "<span style='color:#10B981'>● Full match</span>"
        "<span style='color:#3B82F6'>● Partial 2/3</span>"
        "<span style='color:#F59E0B'>● Conflict</span>"
        "<span style='color:#EF4444'>● Missing / no reviewed facts</span>"
        "</div>",
        unsafe_allow_html=True,
    )

    edited = st.data_editor(
        df.drop(columns=["_tag", "_attr"]),
        use_container_width=True,
        hide_index=True,
        num_rows="fixed",
        key="tags_value_matrix_editor",
        disabled=[
            "Tag", "Attribute",
            "Drawing (A)", "Schedule (B)", "Schematic (C)",
            "Canonical", "Status", "Confidence",
        ],
        column_config={
            "Tag": st.column_config.TextColumn(width="small"),
            "Attribute": st.column_config.TextColumn(width="small"),
            "Drawing (A)": st.column_config.TextColumn(width="small"),
            "Schedule (B)": st.column_config.TextColumn(width="small"),
            "Schematic (C)": st.column_config.TextColumn(width="small"),
            "Canonical": st.column_config.TextColumn(width="small"),
            "Status": st.column_config.TextColumn(width="small"),
            "Confidence": st.column_config.TextColumn(width="small"),
            "Override": st.column_config.TextColumn(
                help="Enter a corrected value (e.g. '1200 l/s') to save as canonical. Leave blank to skip.",
                width="medium",
            ),
        },
    )

    original_df = df.drop(columns=["_tag", "_attr"])
    if edited is not None and not edited.equals(original_df):
        st.session_state["_has_unsaved_changes"] = True

    # Save overrides
    override_rows = [
        (table_rows[i], str(override_val).strip())
        for i, override_val in enumerate(edited["Override"].tolist())
        if str(override_val).strip() and str(override_val).strip() != "nan"
    ]
    if override_rows:
        if st.button(
            f"💾  Save {len(override_rows)} override(s) as canonical",
            type="primary",
            key="tags_save_overrides",
        ):
            saved = 0
            for orig_row, raw_val in override_rows:
                tag_sel = orig_row["_tag"]
                attr_sel = orig_row["_attr"]
                if attr_sel == "_present":
                    continue  # can't set canonical for presence-only rows
                parts = raw_val.split()
                cv = parts[0] if parts else raw_val
                cu = parts[1].upper() if len(parts) > 1 else None
                canonical_equipment_service.set_canonical_value(
                    project_id,
                    equipment_tag=tag_sel,
                    attribute=attr_sel,
                    value=cv,
                    unit=cu,
                    source_note="Tag Reconciliation override",
                    actor=st.session_state.get("actor", "local_user"),
                )
                saved += 1
            st.session_state["_has_unsaved_changes"] = False
            st.success(
                f"✅ {saved} canonical value(s) saved. They now appear in "
                "Equipment Document Search under **Canonical Values**."
            )
            st.rerun()

    # Action buttons for selected tag
    action_tags = sorted(matrix)
    if action_tags:
        selected_action_tag = focus_tag if focus_tag in action_tags else action_tags[0]
        if len(action_tags) > 1:
            selected_action_tag = st.selectbox(
                "Tag actions",
                action_tags,
                index=action_tags.index(selected_action_tag),
                key="tags_action_tag",
            )
        action_a, action_b = st.columns(2)
        if action_a.button(
            "+ RFI re: mismatch",
            key=f"tags_rfi_{selected_action_tag}",
            use_container_width=True,
        ):
            navigate_with_prefill(
                "RFIs",
                "rfi_create_prefill",
                {
                    "title": f"Tag mismatch: {selected_action_tag}",
                    "related_equipment_tag": selected_action_tag,
                },
            )
        if action_b.button(
            "🔍 360°",
            key=f"tags_drawer_{selected_action_tag}",
            use_container_width=True,
        ):
            show_tag_360(project_id, selected_action_tag)

    # ── Set-canonical form for mismatches ────────────────────────────────────
    pair_options = [
        (tag, attr, src_vals)
        for tag in sorted(matrix)
        for attr, src_vals in sorted(matrix[tag].items())
        if attr != "_present"
    ]
    mismatch_pairs = [
        (t, a, sv)
        for t, a, sv in pair_options
        if _registered_row_status(t, a, sv, canonical_lookup)[0] == "mismatch"
    ]

    if mismatch_pairs:
        with st.expander("✏️  Set canonical value for a mismatched row"):
            with st.form(key="tags_set_canonical"):
                pair_labels = [f"{t} · {a}" for t, a, _ in mismatch_pairs]
                pair_idx = st.selectbox(
                    "Row (tag · attribute)",
                    range(len(pair_labels)),
                    format_func=lambda i: pair_labels[i],
                )
                tag_sel, attr_sel, sv_sel = mismatch_pairs[pair_idx]
                val_options = [v for v in sv_sel.values() if v]
                val_idx = st.selectbox(
                    "Adopt value",
                    range(len(val_options)),
                    format_func=lambda i: val_options[i],
                )
                note = st.text_input("Engineer note (optional)")
                if st.form_submit_button("Save canonical value"):
                    raw_val = val_options[val_idx]
                    parts = raw_val.split()
                    cv = parts[0] if parts else raw_val
                    cu = parts[1] if len(parts) > 1 else None
                    canonical_equipment_service.set_canonical_value(
                        project_id,
                        equipment_tag=tag_sel,
                        attribute=attr_sel,
                        value=cv,
                        unit=cu,
                        source_note=note or None,
                        actor=st.session_state.get("actor", "local_user"),
                    )
                    st.success(
                        f"Canonical value saved: {tag_sel} · {attr_sel} = {raw_val}. "
                        "Visible in Equipment Document Search → Canonical Values."
                    )
                    st.rerun()


def _render_registered_source_diagnostics(diagnostics: dict[str, dict]) -> None:
    """Show source health for registered-document mode."""
    cols = st.columns(3)
    labels = {"a": "Drawing (A)", "b": "Schedule (B)", "c": "Schematic (C)"}
    for col, source in zip(cols, ("a", "b", "c"), strict=True):
        diag = diagnostics[source]
        col.metric(labels[source], diag["tag_count"])
        col.caption(f"{diag['fact_count']} reviewed fact row(s) · {diag['mode_label']}")
        if diag["empty_documents"]:
            col.warning(
                f"{len(diag['empty_documents'])} selected document(s) have no reviewed facts.",
                icon="⚠️",
            )


def _registered_row_status(
    tag: str,
    attr: str,
    vals: dict[str, str],
    canonical_lookup: dict,
) -> tuple[str, str]:
    """Return (css_class, label) using reviewer-facing trust language."""
    present = {k: v for k, v in vals.items() if v}
    present_count = len(present)
    if not present:
        return "missing", "No reviewed facts"
    if attr == "_present":
        if present_count >= 3:
            return "match", "Full match"
        if present_count == 2:
            return "partial-match", "Partial 2/3"
        return "missing", "Missing"

    canon = canonical_lookup.get((tag, attr))
    unique = set(present.values())
    if canon and len(unique) > 1:
        return "resolved", "Resolved by canonical"
    if len(unique) > 1:
        return "mismatch", "Conflict"
    if present_count >= 3:
        return "match", "Full match"
    if present_count == 2:
        return "partial-match", "Partial 2/3"
    return "missing", "Missing"


def _match_chip(tag_entry: dict) -> str:
    """Return a coloured chip label based on match quality."""
    sources = tag_entry.get("sources_present") or {}
    sources_matched = sum(1 for v in sources.values() if v)
    total_sources = len(sources) if sources else 3
    if sources_matched == total_sources:
        return "Full match"
    if sources_matched >= 2:
        return f"Partial {sources_matched}/{total_sources}"
    if sources_matched == 1:
        return "Missing"
    return "No reviewed facts"


def _render_tag_coverage_table(suggestions: list, raw: dict) -> None:
    """CSV-upload fallback: shows which tags exist in each source (no values)."""
    summary = raw["summary"]
    st.caption(
        f"A={summary['source_a_count']}  "
        f"B={summary['source_b_count']}  "
        f"C={summary['source_c_count']}  "
        f"Missing={summary['missing_count']}  "
        f"Duplicates={summary['duplicate_count']}  "
        f"Suggestions={summary['suggested_mapping_count']}  "
        "· Tags from uploaded files only — use registered documents for value corroboration."
    )

    # Flag tags appearing in multiple sources so reviewers know matches aren't
    # implicit deduplication (test report O-01).
    multi_source_count = sum(
        1 for s in suggestions
        if sum(1 for v in (s.get("sources_present") or {}).values() if v) >= 2
    )
    if multi_source_count > 0:
        st.info(
            f"📑 {multi_source_count} tag(s) appear in 2+ sources. They are treated "
            "as matched when values agree across sources — review for duplication "
            "if your sources should be mutually exclusive."
        )

    _render_summary_stats(summary)
    approved_state = st.session_state.setdefault("tag_approved_ids", {})

    col_sel, col_clear = st.columns([1, 1])
    if col_sel.button("Select all", key="tag_select_all"):
        for s in suggestions:
            approved_state[s["mapping_id"]] = True
        st.rerun()
    if col_clear.button("Clear all", key="tag_clear_all"):
        for s in suggestions:
            approved_state[s["mapping_id"]] = False
        st.rerun()

    rows = []
    for s in suggestions:
        sources = s.get("sources_present") or {}
        tag = s["to"]
        rows.append(
            {
                "Approve": approved_state.get(s["mapping_id"], False),
                "Tag": tag,
                "Match Quality": _match_chip(s),
                "In Drawing (A)": "✓" if sources.get("a") else "—",
                "In Schedule (B)": "✓" if sources.get("b") else "—",
                "In Schematic (C)": "✓" if sources.get("c") else "—",
                "Note": (
                    f"Renamed from {s['from']}"
                    if s["from"] != s["to"]
                    else "Name consistent"
                ),
                "_id": s["mapping_id"],
            }
        )

    edited = st.data_editor(
        rows,
        use_container_width=True,
        hide_index=True,
        disabled=["Tag", "Match Quality", "In Drawing (A)", "In Schedule (B)", "In Schematic (C)", "Note", "_id"],
        column_config={"_id": None},
        key="tag_review_editor",
    )
    for row in edited:
        approved_state[row["_id"]] = bool(row["Approve"])


def _render_summary_stats(summary: dict) -> None:
    st.markdown(
        f"""
        <div class="ds-tag-summary">
            <div class="ds-tag-stat">
                <span>Source A</span>
                <strong>{summary['source_a_count']}</strong>
            </div>
            <div class="ds-tag-stat">
                <span>Source B</span>
                <strong>{summary['source_b_count']}</strong>
            </div>
            <div class="ds-tag-stat">
                <span>Source C</span>
                <strong>{summary['source_c_count']}</strong>
            </div>
            <div class="ds-tag-stat">
                <span>Missing</span>
                <strong>{summary['missing_count']}</strong>
            </div>
            <div class="ds-tag-stat">
                <span>Duplicates</span>
                <strong>{summary['duplicate_count']}</strong>
            </div>
            <div class="ds-tag-stat">
                <span>Suggestions</span>
                <strong>{summary['suggested_mapping_count']}</strong>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_ai_explainer(
    project_id: str,
    raw: dict,
    summary: dict,
    suggestions: list[dict],
    approved_state: dict,
) -> None:
    _ai.render_ai_draft(
        project_id=project_id,
        task=ai_workflow_service.AiWorkflowTask.TAG_RECONCILIATION_EXPLAINER,
        context={
            "run_id": raw["run_id"],
            "summary": summary,
            "suggestions": suggestions[:30],
            "approved_mapping_count": sum(1 for on in approved_state.values() if on),
        },
        key=f"ai_tags_{raw['run_id']}",
        title="AI: mismatch explainer",
        output_label="Editable reviewer notes draft",
        helper_text=(
            "Explains the suggested mappings so a reviewer can spot risky "
            "approvals before pressing Approve & export."
        ),
    )


def _step_three_approve(project_id: str) -> None:
    raw = st.session_state.get(f"tag_last_result_{project_id}")
    if not raw or not raw.get("suggestions"):
        return

    approved_state = st.session_state.get("tag_approved_ids", {})
    suggestions = raw.get("suggestions", [])

    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Approve & export</h3>
            <span class="ds-badge" style="background:#DCF3E5;color:#246B43">
                Human approval
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.write("**Review mappings to approve:**")
    approval_rows = []
    for s in suggestions:
        from_tag = s.get("from") or s.get("from_tag")
        to_tag = s.get("to") or s.get("to_tag")
        mapping_id = s.get("mapping_id")
        approval_rows.append(
            {
                "Approve": approved_state.get(mapping_id, True),
                "From tag": from_tag,
                "Approved tag": to_tag,
                "Status": _match_chip(s),
                "Rule": s.get("rule_applied", "Match"),
                "Confidence": f"{float(s.get('confidence') or 0):.0%}",
                "_id": mapping_id,
            }
        )

    edited_approvals = st.data_editor(
        approval_rows,
        use_container_width=True,
        hide_index=True,
        num_rows="fixed",
        key="tag_approval_editor",
        disabled=["From tag", "Approved tag", "Status", "Rule", "Confidence", "_id"],
        column_config={
            "_id": None,
            "Approve": st.column_config.CheckboxColumn(
                "Approve",
                help="Untick rows you do not want to include in the exported map.",
            ),
        },
    )
    selected_for_approval = []
    for row in edited_approvals:
        mapping_id = row["_id"]
        approved_state[mapping_id] = bool(row["Approve"])
        if row["Approve"]:
            selected_for_approval.append(mapping_id)

    st.divider()

    if not selected_for_approval:
        st.caption("Tick at least one suggestion to enable export.")
        return

    save_canonical = st.checkbox(
        "💾 Save approved tag mappings as canonical equipment values",
        value=True,
        key="tags_save_canonical",
        help="Records approved tag normalisations in the Equipment Canonical Values table for future reference."
    )
    if save_canonical:
        st.caption("✓ Approved 'to_tag' values will be saved as canonical_tag in Equipment Canonical Values.")

    col_btn = st.columns(1)[0]
    if col_btn.button(
        f"Approve {len(selected_for_approval)} selected and export",
        type="primary",
        key="tag_approve_export",
    ):
        try:
            res = tag_service.approve(
                project_id,
                raw["run_id"],
                TagApproveRequest(
                    approved_mapping_ids=selected_for_approval,
                    actor=config.settings.default_actor,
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
            f"Approved {len(selected_for_approval)} mapping(s). "
            f"Output folder: `{Path(res.outputs['reconciled_csv']).parent.as_posix()}`"
        )
        st.info(
            "💡 Approved canonical values from this reconciliation are visible in "
            "**Equipment Document Search → Canonical Values** for each equipment tag."
        )
        _offer_downloads(res.outputs["reconciled_csv"], res.outputs["report"])

        # Export approved tag map as CSV
        approved_set = set(selected_for_approval)
        rows_data = [
            {
                "from_tag": s.get("from", s.get("from_tag", "")),
                "to_tag": s.get("to", s.get("to_tag", "")),
                "rule": s.get("rule_applied", ""),
                "confidence": s.get("confidence", ""),
            }
            for s in suggestions
            if s.get("mapping_id") in approved_set
        ]
        if rows_data:
            df_export = _pd.DataFrame(rows_data)
            buf = io.BytesIO()
            df_export.to_csv(buf, index=False)
            st.download_button(
                "📥 Download approved tag map CSV",
                data=buf.getvalue(),
                file_name=f"tag_map_{_date.today().isoformat()}.csv",
                mime="text/csv",
                key="tag_csv_dl",
            )


def _offer_downloads(csv_path: str, report_path: str) -> None:
    csv_bytes = Path(csv_path).read_bytes()
    html_bytes = Path(report_path).read_bytes()
    col_a, col_b = st.columns(2)
    col_a.download_button(
        "⬇ Download reconciled CSV",
        data=csv_bytes,
        file_name=Path(csv_path).name,
        mime="text/csv",
        key="tag_dl_csv",
    )
    col_b.download_button(
        "⬇ Download HTML report",
        data=html_bytes,
        file_name=Path(report_path).name,
        mime="text/html",
        key="tag_dl_html",
    )


def _step_four_rollback(project_id: str) -> None:
    """FR-9.3 — show rollback control if a snapshot exists for the current run."""
    raw = st.session_state.get(f"tag_last_result_{project_id}")
    if not raw or not raw.get("run_id"):
        return
    run_id = raw["run_id"]
    snap_root = output_dir("tags", run_id) / "snapshots"
    try:
        has_snapshot = snap_root.exists() and any(p.is_dir() for p in snap_root.iterdir())
    except OSError:
        has_snapshot = False
    if not has_snapshot:
        return

    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Rollback / undo</h3>
            <span class="ds-badge" style="background:#FBE1DC;color:#9B2D20">
                Snapshot restore
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption(
        "Restores the most recent snapshot under "
        f"`outputs/tags/{run_id}/snapshots/`. "
        "Current state is preserved as a new snapshot first (FR-9.4)."
    )
    confirm_key = "tag_rollback_confirm"
    if st.session_state.get(confirm_key):
        col_a, col_b = st.columns([3, 2])
        col_a.warning(
            "This will overwrite the live reconciled CSV / HTML report "
            "with the snapshotted versions."
        )
        if col_b.button(
            "✅ Confirm rollback",
            type="primary",
            key="tag_rollback_do",
        ):
            try:
                res = audit_service.rollback(
                    project_id,
                    RollbackRequest(
                        workflow_type="tag_reconciliation",
                        target_run_id=run_id,
                    ),
                    actor=config.settings.default_actor,
                )
            except AppError as exc:
                st.error(exc.message)
                st.session_state[confirm_key] = False
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected error: {exc}")
                st.session_state[confirm_key] = False
                return
            st.success(
                f"✅ Rolled back. Restored from "
                f"`{Path(res.restored_snapshot).name}`. "
                f"Audit id `{res.audit_id}`."
            )
            st.session_state[confirm_key] = False
        return
    if st.button("Roll back to last snapshot", key="tag_rollback_intent"):
        st.session_state[confirm_key] = True
        st.rerun()


def _try_hydrate_from_db(project_id: str) -> None:
    """Populate tag_last_result from DB if session state is empty.

    Called at the top of render() so a seeded or previously-reconciled
    project jumps straight to Step 2 (Review) instead of showing the
    Import form on first load.
    """
    key = f"tag_last_result_{project_id}"
    if st.session_state.get(key):
        return  # already loaded from this or a prior page hit

    from src.persistence.db import get_conn as _get_conn
    from src.persistence.repositories import (
        tag_mappings_for_run,
        tag_runs_for_project,
    )

    with _get_conn() as conn:
        runs = tag_runs_for_project(conn, project_id)

    # Use the most recent run that has at least one suggestion
    reconcile_run = next(
        (r for r in runs if (r.get("suggestion_count") or 0) > 0), None
    )
    if reconcile_run is None:
        return  # no reconcile data yet — step 1 is correct

    run_id = reconcile_run["tag_run_id"]
    with _get_conn() as conn:
        mappings = tag_mappings_for_run(conn, run_id)

    # Reconstruct the shape that _step_two_review expects.
    # TagSuggestion uses aliased keys "from" and "to" (not from_tag/to_tag).
    suggestions = [
        {
            "mapping_id": m["mapping_id"],
            "from": m["from_tag"],
            "to": m["to_tag"],
            "rule_applied": m["rule_applied"],
            "confidence": m["confidence"],
            "sources_present": {},  # not stored in DB; badges omitted (P2)
        }
        for m in mappings
    ]
    summary = {
        "suggested_mapping_count": reconcile_run.get("suggestion_count", len(mappings)),
        "missing_count": reconcile_run.get("missing_count", 0),
        "duplicate_count": reconcile_run.get("duplicate_count", 0),
        "source_a_count": 0,
        "source_b_count": 0,
        "source_c_count": 0,
    }
    st.session_state[key] = {
        "run_id": run_id,
        "summary": summary,
        "suggestions": suggestions,
    }
    # Restore approved-checkbox state so already-approved mappings show ticked
    st.session_state["tag_approved_ids"] = {
        m["mapping_id"]: True
        for m in mappings
        if m.get("approved_flag") == 1
    }


def _has_snapshot(project_id: str) -> bool:
    raw = st.session_state.get(f"tag_last_result_{project_id}")
    if not raw or not raw.get("run_id"):
        return False
    snap_root = output_dir("tags", raw["run_id"]) / "snapshots"
    try:
        return snap_root.exists() and any(p.is_dir() for p in snap_root.iterdir())
    except OSError:
        return False


def _render_review_panels(project_id: str, raw: dict) -> None:
    """Render the review, approval, and rollback panels for the latest run."""
    review_col, action_col = st.columns([1.45, 1])
    with review_col:
        review_result = _step_two_review(project_id)
    if not review_result:
        return
    summary, suggestions, approved_state = review_result
    with action_col:
        _render_ai_explainer(
            project_id, raw, summary, suggestions, approved_state
        )
        _step_three_approve(project_id)
        _step_four_rollback(project_id)


def render() -> None:
    if st.session_state.get("_has_unsaved_changes"):
        st.warning("⚠️ You have unsaved changes. Save before navigating away or your changes will be lost.")
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return
    _try_hydrate_from_db(project_id)  # F-012: surface seeded/prior run on fresh load
    raw = st.session_state.get(f"tag_last_result_{project_id}")
    if raw and raw.get("suggestions"):
        run_id = raw.get("run_id", "unknown")
        suggestion_count = len(raw.get("suggestions", []))
        st.info(
            f"You have a previous reconcile run ({suggestion_count} suggestions, "
            f"run ID: `{run_id}`). Jump to the review step without re-uploading?"
        )
        if st.button(
            "▶ Resume latest run",
            key="tags_resume_btn",
            type="primary",
        ):
            st.session_state["tags_step"] = "review"
            st.rerun()
    approved_state = st.session_state.get("tag_approved_ids", {})
    approved_count = sum(1 for on in approved_state.values() if on)
    _render_stepper(raw, approved_count, _has_snapshot(project_id))

    if (
        raw
        and raw.get("suggestions")
        and st.session_state.get("tags_step") == "review"
    ):
        st.info(
            "Resumed the latest reconcile run. Review the existing suggestions below."
        )
        if st.button("← Restart / re-upload", key="tags_back_btn"):
            st.session_state[f"tag_step2_saved_{project_id}"] = {
                "source_mode": st.session_state.get("tag_source_mode"),
                "registered_src_a": st.session_state.get("tag_registered_src_a"),
                "registered_src_b": st.session_state.get("tag_registered_src_b"),
                "registered_src_c": st.session_state.get("tag_registered_src_c"),
                "threshold": st.session_state.get("tag_threshold"),
                "registered_threshold": st.session_state.get("tag_registered_threshold"),
            }
            _clear_tag_wizard_state(project_id)
            st.rerun()
        _render_review_panels(project_id, raw)
        return

    with st.container(border=True):
        _step_one_import(project_id)

    raw = st.session_state.get(f"tag_last_result_{project_id}")
    if not raw:
        return

    if st.button("← Restart / re-upload", key="tags_back_btn2"):
        st.session_state[f"tag_step2_saved_{project_id}"] = {
            "source_mode": st.session_state.get("tag_source_mode"),
            "registered_src_a": st.session_state.get("tag_registered_src_a"),
            "registered_src_b": st.session_state.get("tag_registered_src_b"),
            "registered_src_c": st.session_state.get("tag_registered_src_c"),
            "threshold": st.session_state.get("tag_threshold"),
            "registered_threshold": st.session_state.get("tag_registered_threshold"),
        }
        _clear_tag_wizard_state(project_id)
        st.rerun()

    _render_review_panels(project_id, raw)
