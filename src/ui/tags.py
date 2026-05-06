"""Tag Reconciliation page. UI/UX §5.4.

Four-step flow:
  1. Import — upload three CSVs (drawing/schedule/schematic) + threshold.
  2. Review suggestions (DRY-RUN, no files yet) — approve checkboxes.
  3. Approve & export — writes reconciled CSV + HTML; snapshots prior outputs.
  4. Rollback (FR-9.3) — restore the most recent snapshot if one exists.

State lives under `st.session_state['tag_*']` keys; the DB is authoritative.
The page never calls anything but `tag_service` and `audit_service.rollback`
for business actions.
"""

from __future__ import annotations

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
from src.services import ai_workflow_service, audit_service, tag_service
from src.ui import _ai


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _persist_upload(uploaded_file, project_id: str, source_label: str) -> Path | None:
    """Stash an uploaded CSV under data/projects/{project_id}/imports/."""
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
    st.markdown("### Step 1 — Import")
    col_a, col_b, col_c = st.columns(3)
    a = col_a.file_uploader(
        "Drawing tags (Source A)", type=["csv"], key="tag_src_a"
    )
    b = col_b.file_uploader(
        "Schedule tags (Source B)", type=["csv"], key="tag_src_b"
    )
    c = col_c.file_uploader(
        "Schematic tags (Source C)", type=["csv"], key="tag_src_c"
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
    if st.button(
        "Run analysis (dry-run)",
        type="primary",
        disabled=not ready,
        key="tag_run_dryrun",
    ):
        path_a = _persist_upload(a, project_id, "drawing")
        path_b = _persist_upload(b, project_id, "schedule")
        path_c = _persist_upload(c, project_id, "schematic")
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
            st.error(f"{exc.code}: {exc.message}")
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

    st.markdown("### Step 2 — Review suggestions  (no files have been written yet)")
    summary = raw["summary"]
    st.caption(
        f"A={summary['source_a_count']}  "
        f"B={summary['source_b_count']}  "
        f"C={summary['source_c_count']}  "
        f"Missing={summary['missing_count']}  "
        f"Duplicates={summary['duplicate_count']}  "
        f"Suggestions={summary['suggested_mapping_count']}"
    )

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
    st.markdown("### Step 3 — Approve & export")
    if not approved_ids:
        st.caption("Tick at least one suggestion to enable export.")
        return

    if st.button(
        "⚠️ Approve selected and export",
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
            st.error(f"{exc.code}: {exc.message}")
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

    st.markdown("### Step 4 — Rollback")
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
                st.error(f"{exc.code}: {exc.message}")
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
    if st.button("↩ Roll back to last snapshot", key="tag_rollback_intent"):
        st.session_state[confirm_key] = True
        st.rerun()


def render() -> None:
    st.header("Tag Reconciliation")
    project_id = _require_project()
    if not project_id:
        return
    _step_one_import(project_id)
    st.divider()
    _step_two_review(project_id)
    st.divider()
    _step_three_approve(project_id)
    st.divider()
    _step_four_rollback(project_id)
