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

    # Header
    st.markdown(f"### `{tag}`")
    if data.get("canonical_values"):
        st.success(
            f"✓ Canonical record exists ({len(data['canonical_values'])} "
            "attribute(s) verified)"
        )
    if data.get("open_conflicts"):
        st.error(f"⚠ {len(data['open_conflicts'])} open conflict(s)")

    # Main tabs
    tab_vals, tab_docs, tab_rfi_def, tab_act_cmp = st.tabs(
        ["Values", "Documents", "RFIs & Defects", "Actions & Compare"]
    )

    # Tab 1: Values (canonical + conflicts)
    with tab_vals:
        if data.get("canonical_values"):
            st.subheader("Canonical Values")
            for row in data["canonical_values"]:
                status_badge(
                    f"{row.get('attribute', '?')}: {row.get('value', '?')}",
                    kind="success",
                )
        else:
            st.info("No canonical values set yet.")

        if data.get("open_conflicts"):
            st.subheader("Open Conflicts")
            for conflict in data["open_conflicts"]:
                st.warning(
                    f"{conflict.get('attribute', '?')}: "
                    f"{conflict.get('values', [])} "
                )
        else:
            st.caption("No conflicts.")

        if data.get("raw_facts"):
            st.subheader("All Extracted Facts")
            for fact in data["raw_facts"]:
                st.caption(
                    f"{fact.get('attribute', '?')}: {fact.get('value', '?')} "
                    f"(from {fact.get('source_filename', '?')})"
                )

    # Tab 2: Documents
    with tab_docs:
        if data.get("documents"):
            st.subheader("Linked Documents")
            for doc in data["documents"]:
                st.write(f"📄 {doc.get('filename', '?')} ({doc.get('revision', '—')})")
        else:
            st.info("No documents reference this tag.")

    # Tab 3: RFIs & Defects
    with tab_rfi_def:
        col_a, col_b = st.columns(2)

        with col_a:
            if data.get("rfis"):
                st.subheader("RFIs")
                for rfi in data["rfis"]:
                    st.write(f"🔵 {rfi.get('title', '?')} ({rfi.get('status', '?')})")
            else:
                st.info("No RFIs reference this tag.")

        with col_b:
            if data.get("defects"):
                st.subheader("Defects")
                for defect in data["defects"]:
                    severity = defect.get("severity", "?")
                    kind_map = {
                        "LOW": "muted",
                        "MEDIUM": "warning",
                        "HIGH": "warning",
                        "CRITICAL": "critical",
                    }
                    status_badge(
                        f"{defect.get('description', '?')[:40]}... ({severity})",
                        kind=kind_map.get(severity, "info"),
                    )
            else:
                st.info("No defects reference this tag.")

    # Tab 4: Actions & Compare
    with tab_act_cmp:
        col_c, col_d = st.columns(2)

        with col_c:
            if data.get("actions"):
                st.subheader("Actions")
                for action in data["actions"]:
                    st.write(f"⚡ {action.get('title', '?')} ({action.get('status', '?')})")
            else:
                st.info("No actions reference this tag.")

        with col_d:
            if data.get("compare_mentions"):
                st.subheader("Compare Mentions")
                for mention in data["compare_mentions"]:
                    st.caption(f"Compare run: {mention.get('compare_id', '?')}")
            else:
                st.info("No compare runs mention this tag.")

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
