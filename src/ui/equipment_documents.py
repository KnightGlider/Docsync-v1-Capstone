"""Equipment Document Search page.

Shows where equipment tags appear across registered documents and highlights
non-corroborating values such as different airflow figures across drawings,
schedules, and schematics.

Canonical layer (2026-05): engineers can approve one value per tag+attribute
as the project truth.  Open conflicts are surfaced with Resolve / Dismiss
actions; the canonical value is shown alongside document evidence.
"""

from __future__ import annotations

from collections import defaultdict
from html import escape

import streamlit as st

from src.domain.errors import AppError
from src.services import canonical_equipment_service, register_service

_EQUIPMENT_TYPE_OPTIONS = [
    "(any)",
    "AHU",
    "FCU",
    "VAV",
    "Fan",
    "Pump",
    "Damper",
    "Humidifier",
    "Controls/BMS",
]


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _render_page_header() -> None:
    st.markdown(
        """
        <section class="ds-page-head">
            <div class="ds-page-head-body">
                <div class="ds-page-icon">
                    <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                        <circle cx="11" cy="11" r="5"/>
                        <path d="M20 20l-3.5-3.5"/>
                        <path d="M8 9h6M8 11.5h4" opacity="0.55"/>
                        <rect x="2" y="4" width="8" height="10" rx="1" opacity="0.30"/>
                    </svg>
                </div>
                <div>
                    <div class="ds-page-kicker">Equipment evidence</div>
                    <h1>Equipment Document Search</h1>
                    <div class="ds-page-copy">
                        Search one tag across drawings, schedules, schematics, and
                        scope documents. The page groups every indexed fact by
                        document and flags values that do not corroborate.
                        Set a <strong>canonical value</strong> to record the
                        approved project truth for any tag+attribute pair.
                    </div>
                </div>
            </div>
            <aside class="ds-page-meta">
                <div class="ds-doc-meta-label">Source</div>
                <div class="ds-doc-meta-value">Auto-indexed register uploads</div>
            </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_summary(facts, raw_conflicts, open_conflict_count: int) -> None:
    equipment_count = len({f.equipment_tag for f in facts})
    document_count = len({f.document_id for f in facts})
    fact_count = len(facts)
    flag_class = " risk" if raw_conflicts else ""
    open_class = " risk" if open_conflict_count else ""
    html = f"""
    <div class="ds-equip-summary" style="grid-template-columns: repeat(5, minmax(0, 1fr));">
        <div class="ds-equip-stat"><span>Equipment tags</span><strong>{equipment_count}</strong><em>matched</em></div>
        <div class="ds-equip-stat"><span>Documents</span><strong>{document_count}</strong><em>with evidence</em></div>
        <div class="ds-equip-stat"><span>Facts</span><strong>{fact_count}</strong><em>indexed values</em></div>
        <div class="ds-equip-stat{flag_class}"><span>Flags</span><strong>{len(raw_conflicts)}</strong><em>do not corroborate</em></div>
        <div class="ds-equip-stat{open_class}"><span>Open conflicts</span><strong>{open_conflict_count}</strong><em>need resolution</em></div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)


def _render_canonical_panel(project_id: str, canonical_values) -> None:
    """Show already-approved canonical values as a compact table."""
    if not canonical_values:
        return
    st.markdown("#### ✅ Canonical (approved) values")
    rows = [
        {
            "Tag": cv.equipment_tag,
            "Attribute": cv.attribute,
            "Value": f"{cv.value} {cv.unit or ''}".strip(),
            "Set by": cv.set_by,
            "Source doc": cv.source_filename or "—",
            "Note": cv.source_note or "",
        }
        for cv in canonical_values
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)


def _render_open_conflicts_panel(
    project_id: str,
    open_conflicts,
    facts,
) -> None:
    """Collapsible panel listing every open conflict with Resolve / Dismiss actions."""
    if not open_conflicts:
        return

    with st.expander(
        f"⚠️  {len(open_conflicts)} open conflict{'s' if len(open_conflicts) != 1 else ''} — click to review",
        expanded=True,
    ):
        # Build a lookup: (tag, attribute) → list of fact values from this search
        value_lookup: dict[tuple[str, str], list[tuple[str, str, str]]] = defaultdict(list)
        for f in facts:
            if f.attribute != "mentioned":
                val_str = f"{f.value} {f.unit or ''}".strip()
                doc_label = f.filename or f.document_id
                value_lookup[(f.equipment_tag, f.attribute)].append(
                    (val_str, doc_label, f.fact_id)
                )

        for conflict in open_conflicts:
            tag = conflict.equipment_tag
            attr = conflict.attribute
            options = value_lookup.get((tag, attr), [])

            st.markdown(f"**{escape(tag)}** · `{escape(attr)}`")
            col_resolve, col_dismiss = st.columns([3, 1])

            with col_resolve:
                with st.form(key=f"resolve_{conflict.conflict_id}"):
                    if options:
                        option_labels = [f"{v} ({doc})" for v, doc, _ in options]
                        chosen_idx = st.selectbox(
                            "Adopt value from document",
                            range(len(option_labels)),
                            format_func=lambda i: option_labels[i],
                            key=f"resolve_pick_{conflict.conflict_id}",
                        )
                        chosen_value, _, chosen_fact_id = options[chosen_idx]
                        canon_value = chosen_value.split()[0] if chosen_value.split() else chosen_value
                        canon_unit = chosen_value.split()[1] if len(chosen_value.split()) > 1 else None
                    else:
                        canon_value = st.text_input("Value", key=f"resolve_val_{conflict.conflict_id}")
                        canon_unit = st.text_input("Unit (optional)", key=f"resolve_unit_{conflict.conflict_id}")
                        chosen_fact_id = None
                    note = st.text_input(
                        "Engineer note (optional)",
                        key=f"resolve_note_{conflict.conflict_id}",
                    )
                    if st.form_submit_button("✓ Set as canonical"):
                        if canon_value:
                            canonical_equipment_service.set_canonical_value(
                                project_id,
                                equipment_tag=tag,
                                attribute=attr,
                                value=canon_value,
                                unit=canon_unit or None,
                                source_fact_id=chosen_fact_id if options else None,
                                source_note=note or None,
                                actor=st.session_state.get("actor", "local_user"),
                            )
                            st.success(f"Canonical value set: {canon_value}")
                            st.rerun()

            with col_dismiss:
                with st.form(key=f"dismiss_{conflict.conflict_id}"):
                    dismiss_note = st.text_input(
                        "Dismiss reason",
                        key=f"dismiss_note_{conflict.conflict_id}",
                    )
                    if st.form_submit_button("Dismiss"):
                        canonical_equipment_service.dismiss_conflict(
                            conflict.conflict_id,
                            note=dismiss_note or "Dismissed without note",
                            actor=st.session_state.get("actor", "local_user"),
                        )
                        st.rerun()

            st.divider()


def _render_raw_conflicts(raw_conflicts: list[dict]) -> None:
    """Show deterministic cross-document conflicts (raw detection, not persisted)."""
    if not raw_conflicts:
        return
    st.markdown("### Corroboration flags")
    rows = [
        {
            "Tag": c["equipment_tag"],
            "Attribute": c["attribute"],
            "Values": " / ".join(c["values"]),
            "Unit": c["unit"],
            "Severity": c["severity"],
            "Documents": ", ".join(c["documents"]),
        }
        for c in raw_conflicts
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)
    st.caption(
        "These values do not corroborate across documents. "
        "Use 'Review conflicts' above to set a canonical (approved) value."
    )


def _render_set_canonical_form(project_id: str, facts) -> None:
    """Stand-alone form to set a canonical value for any tag+attribute from search results."""
    if not facts:
        return
    # Build options from current search facts
    attr_options: dict[tuple[str, str], list[tuple[str, str, str]]] = defaultdict(list)
    for f in facts:
        if f.attribute != "mentioned":
            val_str = f"{f.value} {f.unit or ''}".strip()
            attr_options[(f.equipment_tag, f.attribute)].append(
                (val_str, f.filename or "Unknown", f.fact_id)
            )

    with st.expander("➕  Set canonical value for any tag + attribute"):
        pair_labels = [f"{tag} · {attr}" for (tag, attr) in attr_options]
        if not pair_labels:
            st.info("No non-mentioned facts in current search.")
            return
        with st.form(key="set_canonical_manual"):
            pair_idx = st.selectbox(
                "Tag · Attribute",
                range(len(pair_labels)),
                format_func=lambda i: pair_labels[i],
            )
            tag, attr = list(attr_options.keys())[pair_idx]
            value_options = attr_options[(tag, attr)]
            val_idx = st.selectbox(
                "Value (from document)",
                range(len(value_options)),
                format_func=lambda i: f"{value_options[i][0]}  ({value_options[i][1]})",
            )
            chosen_val, _, chosen_fid = value_options[val_idx]
            canon_value = chosen_val.split()[0] if chosen_val.split() else chosen_val
            canon_unit = chosen_val.split()[1] if len(chosen_val.split()) > 1 else None
            note = st.text_input("Engineer note (optional)")
            if st.form_submit_button("Save canonical value"):
                canonical_equipment_service.set_canonical_value(
                    project_id,
                    equipment_tag=tag,
                    attribute=attr,
                    value=canon_value,
                    unit=canon_unit or None,
                    source_fact_id=chosen_fid,
                    source_note=note or None,
                    actor=st.session_state.get("actor", "local_user"),
                )
                st.success(f"Canonical value saved: {tag} · {attr} = {canon_value}")
                st.rerun()


def _render_document_groups(facts, canonical_lookup: dict) -> None:
    if not facts:
        st.info(
            "No indexed equipment evidence matches this search. Upload or re-upload "
            "text-extractable documents in the Document Register to populate it."
        )
        return
    grouped = defaultdict(list)
    for fact in facts:
        grouped[(fact.equipment_tag, fact.document_id)].append(fact)

    for (tag, _document_id), rows in grouped.items():
        first = rows[0]
        with st.container(border=True):
            st.markdown(
                f"""
                <div class="ds-register-title-row">
                    <div>
                        <h3>{escape(tag)}</h3>
                        <span>{escape(first.filename or 'Unknown file')} · {escape(first.series_name or 'Unfiled')} · Rev {escape(first.revision or '—')}</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            table_rows = []
            for f in rows:
                val_str = f"{f.value} {f.unit or ''}".strip()
                canon = canonical_lookup.get((f.equipment_tag, f.attribute))
                if canon:
                    canon_str = f"{canon.value} {canon.unit or ''}".strip()
                    canon_match = "✅" if canon.value.strip().upper() == f.value.strip().upper() else "⚠️"
                    canon_col = f"{canon_match} {canon_str}"
                else:
                    canon_col = "—"
                table_rows.append(
                    {
                        "Attribute": f.attribute,
                        "Value": val_str,
                        "Canonical": canon_col,
                        "Evidence": f.evidence or "",
                        "Confidence": f"{f.confidence:.0%}",
                    }
                )
            st.dataframe(table_rows, use_container_width=True, hide_index=True)


def render() -> None:
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return

    col_tag, col_type = st.columns([2, 1])
    query = col_tag.text_input(
        "Equipment tag",
        placeholder="e.g. AHU-01 or FCU-L03-01",
        key="equip_doc_tag_query",
    )
    equipment_type = col_type.selectbox(
        "Equipment type",
        _EQUIPMENT_TYPE_OPTIONS,
        key="equip_doc_type_filter",
    )
    try:
        facts = register_service.search_equipment_documents(
            project_id,
            equipment_tag=query or None,
            equipment_type=None if equipment_type == "(any)" else equipment_type,
        )
    except AppError as exc:
        st.error(exc.message)
        return

    raw_conflicts = register_service.equipment_document_conflicts(facts)
    open_conflicts = canonical_equipment_service.get_open_conflicts(project_id)

    # Filter open conflicts to current search scope when a tag query is active
    if query:
        tag_upper = query.strip().upper()
        open_conflicts = [c for c in open_conflicts if c.equipment_tag == tag_upper]

    # Build canonical lookup for the current search scope
    all_canonical = canonical_equipment_service.get_canonical_values(project_id)
    canonical_lookup = {(cv.equipment_tag, cv.attribute): cv for cv in all_canonical}

    # Filter canonical to display only those relevant to current search
    if query:
        tag_upper = query.strip().upper()
        display_canonical = [cv for cv in all_canonical if cv.equipment_tag == tag_upper]
    else:
        display_canonical = all_canonical

    _render_summary(facts, raw_conflicts, len(open_conflicts))
    _render_canonical_panel(project_id, display_canonical)
    _render_open_conflicts_panel(project_id, open_conflicts, facts)
    _render_raw_conflicts(raw_conflicts)
    _render_set_canonical_form(project_id, facts)
    _render_document_groups(facts, canonical_lookup)
