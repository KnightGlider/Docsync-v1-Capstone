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

from html import escape
from pathlib import Path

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
from src.services import ai_workflow_service, audit_service, tag_service
from src.ui import _ai


def _render_page_header() -> None:
    st.markdown(
        """
        <section class="ds-page-head">
            <div>
                <div class="ds-page-kicker">Asset data governance</div>
                <h1>Tag Reconciliation</h1>
                <div class="ds-page-copy">
                    Reconcile drawing, schedule, and schematic equipment tags
                    through a review-first workflow. Dry-runs never write files;
                    approval and rollback stay explicit.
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
    threshold = st.slider(
        "Similarity threshold",
        min_value=0.50,
        max_value=1.00,
        value=0.88,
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
        st.session_state["tag_approved_ids"] = {
            s.mapping_id: True for s in result.suggestions
        }
        st.success(
            f"Dry-run complete — {result.summary['suggested_mapping_count']} "
            f"suggestion(s); no files have been written yet."
        )


def _step_two_review(project_id: str) -> None:
    raw = st.session_state.get(f"tag_last_result_{project_id}")
    if not raw:
        return

    st.markdown(
        """
        <div class="ds-register-title-row">
            <h3>Suggestions to review</h3>
            <span class="ds-badge" style="background:#FFF1D2;color:#90610C">
                No files written
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    summary = raw["summary"]
    st.caption(
        f"A={summary['source_a_count']}  "
        f"B={summary['source_b_count']}  "
        f"C={summary['source_c_count']}  "
        f"Missing={summary['missing_count']}  "
        f"Duplicates={summary['duplicate_count']}  "
        f"Suggestions={summary['suggested_mapping_count']}"
    )
    _render_summary_stats(summary)

    suggestions = raw["suggestions"]
    if not suggestions:
        st.info("No mappings suggested — all sources reconcile cleanly.")
        return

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
        rows.append(
            {
                "Approve": approved_state.get(s["mapping_id"], False),
                "From": s["from"],
                "To": s["to"],
                "Rule": s["rule_applied"],
                "Conf": f"{float(s['confidence']):.2f}",
                "A": "✓" if sources.get("a") else "—",
                "B": "✓" if sources.get("b") else "—",
                "C": "✓" if sources.get("c") else "—",
                "_id": s["mapping_id"],
            }
        )

    edited = st.data_editor(
        rows,
        use_container_width=True,
        hide_index=True,
        disabled=["From", "To", "Rule", "Conf", "A", "B", "C", "_id"],
        column_config={"_id": None},
        key="tag_review_editor",
    )
    for row in edited:
        approved_state[row["_id"]] = bool(row["Approve"])

    return summary, suggestions, approved_state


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
    approved_ids = [mid for mid, on in approved_state.items() if on]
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
    if not approved_ids:
        st.caption("Tick at least one suggestion to enable export.")
        return

    if st.button(
        "Approve selected and export",
        type="primary",
        key="tag_approve_export",
    ):
        try:
            res = tag_service.approve(
                project_id,
                raw["run_id"],
                TagApproveRequest(
                    approved_mapping_ids=approved_ids,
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
            f"Approved {len(approved_ids)} mapping(s). "
            f"Output folder: `{Path(res.outputs['reconciled_csv']).parent.as_posix()}`"
        )
        _offer_downloads(res.outputs["reconciled_csv"], res.outputs["report"])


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
    has_snapshot = snap_root.exists() and any(
        p.is_dir() for p in snap_root.iterdir()
    )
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
    return snap_root.exists() and any(p.is_dir() for p in snap_root.iterdir())


def render() -> None:
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return
    _try_hydrate_from_db(project_id)  # F-012: surface seeded/prior run on fresh load
    raw = st.session_state.get(f"tag_last_result_{project_id}")
    approved_state = st.session_state.get("tag_approved_ids", {})
    approved_count = sum(1 for on in approved_state.values() if on)
    _render_stepper(raw, approved_count, _has_snapshot(project_id))

    with st.container(border=True):
        _step_one_import(project_id)

    raw = st.session_state.get(f"tag_last_result_{project_id}")
    if not raw:
        return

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
