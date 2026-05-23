"""Drawer dialogs — reusable modal panels for details and actions."""

from __future__ import annotations

import streamlit as st

from src import config
from src.services import equipment_notes_service, tag_360_service
from src.ui._components import navigate_with_prefill, status_badge


def _render_history_notes_tab(project_id: str, tag: str, data: dict) -> None:
    """Render the History & Notes tab inside Equipment 360°."""
    # ── Notes ────────────────────────────────────────────────────────────
    st.subheader("Notes")
    notes = equipment_notes_service.list_notes(project_id, tag)
    if notes:
        for note in notes:
            cols = st.columns([6, 1])
            cols[0].markdown(
                f"**{note['actor']}** — {note['created_at'][:10]}  \n{note['note_text']}"
            )
            if cols[1].button("🗑", key=f"del_note_{note['note_id']}", help="Delete note"):
                equipment_notes_service.delete_note(
                    project_id, note["note_id"], actor=config.settings.default_actor
                )
                st.rerun()
    else:
        st.caption("No notes yet.")

    with st.form(key=f"add_note_form_{tag}", clear_on_submit=True):
        new_note = st.text_area(
            "Add a note",
            height=80,
            label_visibility="collapsed",
            placeholder="Write a lifecycle note…",
        )
        if st.form_submit_button("Add note") and new_note.strip():
            equipment_notes_service.add_note(
                project_id, tag, new_note.strip(), actor=config.settings.default_actor
            )
            st.rerun()

    st.divider()

    # ── Unified Timeline ──────────────────────────────────────────────────
    st.subheader("Unified Timeline")
    timeline_events: list[dict] = []

    for note in notes:
        timeline_events.append({
            "date": note["created_at"][:10],
            "icon": "📝",
            "summary": f"Note ({note['actor']}): {note['note_text'][:60]}",
        })
    for rfi in (data.get("rfis") or []):
        timeline_events.append({
            "date": (rfi.get("raised_date") or rfi.get("created_at") or "")[:10],
            "icon": "🔵",
            "summary": f"RFI: {rfi.get('title', '?')} [{rfi.get('status', '?')}]",
        })
    for defect in (data.get("defects") or []):
        timeline_events.append({
            "date": (defect.get("raised_date") or defect.get("created_at") or "")[:10],
            "icon": "🔴",
            "summary": (
                f"Defect: {(defect.get('description') or '')[:50]} "
                f"[{defect.get('severity', '?')}]"
            ),
        })
    for action in (data.get("actions") or []):
        timeline_events.append({
            "date": (action.get("created_at") or "")[:10],
            "icon": "⚡",
            "summary": f"Action: {action.get('title', '?')} [{action.get('status', '?')}]",
        })
    for run in (data.get("compare_runs") or []):
        timeline_events.append({
            "date": (run.get("created_at") or "")[:10],
            "icon": "🔄",
            "summary": f"Compare run [{run.get('text_diff_status', '?')}]",
        })

    timeline_events.sort(key=lambda e: e["date"] or "")

    if timeline_events:
        for ev in timeline_events:
            st.markdown(
                f"`{ev['date'] or '—'}` &nbsp; {ev['icon']} &nbsp; {ev['summary']}",
                unsafe_allow_html=True,
            )
    else:
        st.caption("No events recorded for this tag yet.")

    st.divider()

    # ── AI Sign-off Summary ───────────────────────────────────────────────
    st.subheader("AI Sign-off Summary")
    ai_key = f"tag360_ai_summary_{tag}"
    _ai_avail = False
    try:
        from src.services import local_ai_service as _lai
        _ai_avail = _lai.is_available()
    except Exception:
        pass

    if _ai_avail:
        if st.button("Generate sign-off summary", key=f"gen_summary_{tag}"):
            from src.services import ai_workflow_service as _aiwf
            context = {
                "equipment_tag": tag,
                "canonical": data.get("canonical") or [],
                "conflicts": data.get("conflicts") or [],
                "document_facts": data.get("document_facts") or [],
                "rfis": data.get("rfis") or [],
                "defects": data.get("defects") or [],
                "actions": data.get("actions") or [],
                "compare_runs": data.get("compare_runs") or [],
                "notes": notes,
            }
            with st.spinner("Generating…"):
                try:
                    result = _aiwf.equipment_lifecycle_summary(
                        project_id, context, actor=config.settings.default_actor
                    )
                    summary = _aiwf.parse_lifecycle_summary(result.content)
                    st.session_state[ai_key] = summary
                except Exception as exc:
                    st.warning(f"AI unavailable: {exc}")

        if ai_key in st.session_state:
            st.caption("Draft — review before using")
            st.text_area(
                "Sign-off summary draft",
                value=st.session_state[ai_key],
                height=200,
                key=f"summary_edit_{tag}",
                label_visibility="collapsed",
            )
    else:
        st.info(
            "Local AI is not available. Start Ollama to generate sign-off summaries.",
            icon="🤖",
        )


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
    tab_vals, tab_docs, tab_rfi_def, tab_act_cmp, tab_hist = st.tabs(
        ["Values", "Documents", "RFIs & Defects", "Actions & Compare", "History & Notes"]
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

    # Tab 5: History & Notes
    with tab_hist:
        _render_history_notes_tab(project_id, tag, data)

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
