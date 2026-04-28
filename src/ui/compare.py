"""Revision Compare page. UI/UX §5.3.

Flow: Family dropdown → left + right version dropdowns → Compare button →
metadata-changes table + text-diff panel → Export HTML + CSV.

Keeps state in `session_state` under `cmp_*` keys. Authoritative data always
fetched through compare_service (never cached across reruns).
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from src import config
from src.domain.enums import TextDiffStatus
from src.domain.errors import AppError
from src.domain.models import CompareRequest
from src.infrastructure.fmt import fmt_datetime_au
from src.services import compare_service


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
    families = compare_service.list_families(project_id)
    if not families:
        st.caption(
            "No families available. Register documents with recognisable "
            "family IDs first."
        )
        return

    family = st.selectbox("Family", options=families, key="cmp_family")
    versions = compare_service.list_versions_for_family(project_id, family)
    if len(versions) < 2:
        st.caption("This family has fewer than two versions — nothing to compare.")
        return

    labels = {v.version_id: _version_label(v) for v in versions}
    ids = list(labels.keys())
    col_l, col_r = st.columns(2)
    left = col_l.selectbox(
        "Left", options=ids, index=0, format_func=lambda k: labels[k], key="cmp_left"
    )
    right = col_r.selectbox(
        "Right",
        options=ids,
        index=len(ids) - 1,
        format_func=lambda k: labels[k],
        key="cmp_right",
    )
    include_text = st.checkbox("Include text diff", value=True, key="cmp_incl_text")

    if st.button("Compare", type="primary", key="cmp_run"):
        if left == right:
            st.error("Left and right versions must differ.")
            return
        try:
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
            st.error(f"{exc.code}: {exc.message}")
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Unexpected error: {exc}")
            return
        st.session_state["cmp_last_result"] = result.model_dump()
        st.session_state["cmp_last_left_label"] = labels[left]
        st.session_state["cmp_last_right_label"] = labels[right]


def _render_result(project_id: str) -> None:
    raw = st.session_state.get("cmp_last_result")
    if not raw:
        return

    compare_id = raw["compare_id"]
    summary = raw["summary"]
    st.divider()
    st.subheader("Result")
    st.caption(
        f"Compare id: `{compare_id}` &middot; "
        f"Left: {st.session_state.get('cmp_last_left_label', '')} &middot; "
        f"Right: {st.session_state.get('cmp_last_right_label', '')}",
        unsafe_allow_html=True,
    )

    with st.container(border=True):
        st.markdown("**Metadata changes**")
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

    with st.container(border=True):
        st.markdown("**Text diff**")
        status = summary.get("text_diff_status")
        reason = summary.get("text_diff_reason")
        if status == TextDiffStatus.COMPLETED.value:
            likely = summary.get("likely_changed_sections")
            st.success(
                f"✅ Completed — likely changed sections: {likely if likely is not None else '—'}"
            )
            # Preview is persisted in summary.json, not in CompareResult — re-read.
            preview = _read_preview(compare_id)
            if preview:
                st.code(preview, language="diff")
            else:
                st.caption("(No textual differences in the preview window.)")
        elif status == TextDiffStatus.SKIPPED.value:
            st.warning(f"⚠️ Skipped — {reason or 'no reason provided'}")
        else:
            st.error(f"❌ Failed — {reason or 'no reason provided'}")

    if st.button("Export HTML + CSV", type="primary", key="cmp_export"):
        try:
            exported = compare_service.export_compare(
                project_id, compare_id, actor=config.settings.default_actor
            )
        except AppError as exc:
            st.error(f"{exc.code}: {exc.message}")
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Unexpected error: {exc}")
            return
        st.success(f"Exported to `{Path(exported.report_path).parent.as_posix()}`")
        _offer_downloads(exported.report_path, exported.csv_path)


def _read_preview(compare_id: str) -> str | None:
    """Read the preview text from summary.json (not carried in CompareResult)."""
    from src.infrastructure.exporters import read_summary_json
    from src.infrastructure.file_store import output_dir

    summary_path = output_dir("compare", compare_id) / "summary.json"
    if not summary_path.exists():
        return None
    try:
        summary = read_summary_json(summary_path)
    except Exception:  # noqa: BLE001
        return None
    return summary.get("text_diff_preview")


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
    st.header("Revision Compare")
    project_id = _require_project()
    if not project_id:
        return
    _render_picker(project_id)
    _render_result(project_id)
