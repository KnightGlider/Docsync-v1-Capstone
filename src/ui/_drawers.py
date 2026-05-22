"""Drawer dialogs — reusable modal panels for details and actions."""

from __future__ import annotations

import streamlit as st

from src.services import tag_360_service
from src.ui._components import navigate_with_prefill, status_badge


@st.dialog("Equipment 360°", width="large")
def show_tag_360(project_id: str, tag: str) -> None:
    """
    Modal dialog showing all occurrences and facts for an equipment tag.

    Displays: canonical values, open conflicts, raw facts, documents,
    RFIs, defects, actions, and compare mentions. Includes action buttons
    to create RFIs/defects/actions or open the canonical hub.
    """
    data = tag_360_service.assemble(project_id, tag)

    # Service returns keys: canonical, conflicts, document_facts,
    # rfis, defects, actions, compare_runs
    canonical = data.get("canonical") or []
    conflicts = data.get("conflicts") or []
    doc_facts = data.get("document_facts") or []
    rfis = data.get("rfis") or []
    defects = data.get("defects") or []
    actions = data.get("actions") or []
    compare_runs = data.get("compare_runs") or []

    # Summary strip
    cols = st.columns(5)
    cols[0].metric("Canonical values", len(canonical))
    cols[1].metric("Open conflicts", len([c for c in conflicts if c.get("status") == "open"]))
    cols[2].metric("Open RFIs", len([r for r in rfis if r.get("status") != "Closed"]))
    cols[3].metric("Open defects", len([d for d in defects if d.get("status") != "Closed"]))
    cols[4].metric("Open actions", len([a for a in actions if a.get("status") not in ("Done", "Cancelled")]))

    # Header
    st.markdown(f"### `{tag}`")
    if canonical:
        st.success(
            f"✓ Canonical record exists ({len(canonical)} attribute(s) verified)"
        )
    if conflicts:
        st.error(f"⚠ {len(conflicts)} open conflict(s)")

    # Main tabs
    tab_vals, tab_docs, tab_rfi_def, tab_act_cmp = st.tabs(
        ["Values", "Documents", "RFIs & Defects", "Actions & Compare"]
    )

    # Tab 1: Values (canonical + conflicts + all facts)
    with tab_vals:
        if canonical:
            st.subheader("Canonical Values")
            for row in canonical:
                status_badge(
                    f"{row.get('attribute', '?')}: {row.get('value', '?')}",
                    kind="success",
                )
        else:
            st.info("No canonical values set yet.")

        if conflicts:
            st.subheader("Open Conflicts")
            for conflict in conflicts:
                st.warning(
                    f"Conflicting values for **{conflict.get('attribute', '?')}** — "
                    "open Equipment Document Search for details."
                )
        else:
            st.caption("No conflicts.")

        if doc_facts:
            st.subheader("All Extracted Facts")
            for fact in doc_facts:
                st.caption(
                    f"{fact.get('attribute', '?')}: {fact.get('value', '?')} "
                    f"{fact.get('unit') or ''} "
                    f"(from {fact.get('source_filename', '?')} "
                    f"{fact.get('source_revision') or ''})"
                )

    # Tab 2: Documents — derived from document_facts (unique source files)
    with tab_docs:
        seen_docs: set[tuple[str, str]] = set()
        unique_docs = []
        for f in doc_facts:
            key = (f.get("source_filename", ""), f.get("source_revision", ""))
            if key not in seen_docs:
                seen_docs.add(key)
                unique_docs.append(f)
        if unique_docs:
            st.subheader("Source Documents")
            for doc in unique_docs:
                st.write(
                    f"📄 {doc.get('source_filename', '?')} "
                    f"({doc.get('source_revision', '—')})"
                )
        else:
            st.info("No documents reference this tag.")

    # Tab 3: RFIs & Defects
    with tab_rfi_def:
        col_a, col_b = st.columns(2)

        with col_a:
            if rfis:
                st.subheader("RFIs")
                for rfi in rfis:
                    st.write(f"🔵 {rfi.get('title', '?')} ({rfi.get('status', '?')})")
            else:
                st.info("No RFIs reference this tag.")

        with col_b:
            if defects:
                st.subheader("Defects")
                for defect in defects:
                    severity = defect.get("severity", "?")
                    kind_map = {
                        "Low": "muted",
                        "Medium": "warning",
                        "High": "warning",
                        "Critical": "critical",
                    }
                    desc = (defect.get("description") or "")[:50]
                    status_badge(
                        f"{desc} ({severity})",
                        kind=kind_map.get(severity, "info"),
                    )
            else:
                st.info("No defects reference this tag.")

    # Tab 4: Actions & Compare
    with tab_act_cmp:
        col_c, col_d = st.columns(2)

        with col_c:
            if actions:
                st.subheader("Actions")
                for action in actions:
                    st.write(f"⚡ {action.get('title', '?')} ({action.get('status', '?')})")
            else:
                st.info("No actions reference this tag.")

        with col_d:
            if compare_runs:
                st.subheader("Compare Runs")
                for run in compare_runs:
                    st.caption(
                        f"Compare {run.get('compare_id', '?')} — "
                        f"{run.get('text_diff_status', '?')}"
                    )
            else:
                st.info("No compare runs for this project.")

    # Action bar: buttons to create/navigate
    st.divider()
    st.subheader("Quick Actions")
    col_1, col_2, col_3, col_4 = st.columns(4)

    with col_1:
        if st.button("Create RFI", use_container_width=True, key="tag360_rfi"):
            navigate_with_prefill(
                "RFIs",
                "rfi_create_prefill",
                {
                    "title": f"Equipment query: {tag}",
                    "related_equipment_tag": tag,
                },
            )

    with col_2:
        if st.button("Create Defect", use_container_width=True, key="tag360_defect"):
            navigate_with_prefill(
                "Defects",
                "defect_create_prefill",
                {
                    "title": f"Defect: {tag}",
                    "equipment_tag": tag,
                },
            )

    with col_3:
        if st.button(
            "Create Action", use_container_width=True, key="tag360_action"
        ):
            navigate_with_prefill(
                "Action Register",
                "action_create_prefill",
                {"title": f"Action: {tag}", "description": f"Follow up {tag}."},
            )

    with col_4:
        if st.button(
            "Canonical Hub", use_container_width=True, key="tag360_canonical"
        ):
            navigate_with_prefill(
                "Equipment Document Search",
                "eqdoc_prefill",
                {"equipment_tag": tag},
            )
