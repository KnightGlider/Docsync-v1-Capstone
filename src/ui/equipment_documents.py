"""Equipment Document Search page.

Shows where equipment tags appear across registered documents and highlights
non-corroborating values such as different airflow figures across drawings,
schedules, and schematics.

Canonical layer (2026-05): engineers can approve one value per tag+attribute
as the project truth.  Open conflicts are surfaced with Resolve / Dismiss
actions; the canonical value is shown alongside document evidence.
"""

from __future__ import annotations

import base64
from collections import Counter, defaultdict
from collections.abc import Mapping
from html import escape
from pathlib import Path

import streamlit as st

from src.domain.errors import AppError
from src.persistence.db import get_conn
from src.persistence.repositories import documents_get
from src.services import canonical_equipment_service, register_service
from src.ui._components import navigate_with_prefill
from src.ui._drawers import show_tag_360
from src.ui._pickers import equipment_tag_picker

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


def _tag_key(tag: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in tag)


# ---------------------------------------------------------------------------
# Inline drawing viewer
# ---------------------------------------------------------------------------

def _get_stored_path(doc_id: str) -> str | None:
    """Fetch a document's stored_path from the DB by document_id."""
    try:
        with get_conn() as conn:
            row = documents_get(conn, doc_id)
        return row["stored_path"] if row else None
    except Exception:  # noqa: BLE001
        return None


@st.cache_data(show_spinner=False)
def _encode_pdf_cached(path_str: str, _mtime_ns: int, _size: int) -> str | None:
    """Read and base64-encode a PDF for inline embedding (cached by mtime + size)."""
    try:
        return base64.b64encode(Path(path_str).read_bytes()).decode("ascii")
    except OSError:
        return None


def _render_inline_viewer(stored_path: str, key: str) -> None:
    """Render a document inline — PDF iframe, image, or 'preview unavailable' notice."""
    path = Path(stored_path)
    suffix = path.suffix.lower()

    if not path.exists() or not path.is_file():
        st.warning("File is not available on disk.", icon="⚠️")
        return

    with st.container(border=True):
        name_col, size_col = st.columns([3, 1])
        name_col.caption(f"📄 {path.name}")
        size_col.caption(f"{path.stat().st_size / 1024:.1f} KB")

        if suffix == ".pdf":
            try:
                st_info = path.stat()
                encoded = _encode_pdf_cached(
                    str(path), st_info.st_mtime_ns, st_info.st_size
                )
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
                    style="width:100%;height:680px;border:1px solid #D8E0EA;
                           border-radius:8px;background:#F8FAFC;"
                    title="PDF preview"
                ></iframe>
                """,
                unsafe_allow_html=True,
            )
        elif suffix in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}:
            st.image(str(path), use_container_width=True)
        else:
            st.info(
                f"Inline preview is not available for **{suffix}** files. "
                "Open the Document Register to download or view it there.",
                icon="ℹ️",
            )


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
    """Show already-approved canonical values as a compact list with metadata."""
    if not canonical_values:
        return
    st.markdown("#### ✅ Canonical (approved) values")
    from src.ui._components import render_last_changed
    for cv in canonical_values:
        with st.container(border=True):
            col1, col2, col3 = st.columns([1, 1, 2])
            col1.markdown(f"**{cv.equipment_tag}** · `{cv.attribute}`")
            col2.markdown(f"**{cv.value} {cv.unit or ''}**")
            with col3:
                if cv.source_note:
                    st.caption(f"Note: {cv.source_note}")
                render_last_changed(str(cv.set_at), cv.set_by)


def _format_fact_value(fact) -> str:
    return f"{fact.value} {fact.unit or ''}".strip()


def _render_conflict_explanation(project_id: str, tag: str, attr: str) -> None:
    conflict_facts = register_service.search_equipment_documents(
        project_id, equipment_tag=tag
    )
    relevant_facts = [f for f in conflict_facts if f.attribute == attr]
    if not relevant_facts:
        st.caption("No source rows are available for this conflict in the current search.")
        return

    values = sorted({_format_fact_value(f) for f in relevant_facts})
    st.markdown("**Why these values disagree**")
    st.write(
        f"**{tag}** has {len(values)} different **{attr}** value"
        f"{'s' if len(values) != 1 else ''} across "
        f"{len({f.document_id for f in relevant_facts})} document"
        f"{'s' if len({f.document_id for f in relevant_facts}) != 1 else ''}. "
        "The app has not chosen a truth value yet; set a canonical value after "
        "checking the source documents."
    )
    st.dataframe(
        [
            {
                "Document": f.filename or f.document_id,
                "Revision": f.revision or "-",
                "Value": _format_fact_value(f),
                "Evidence": f.evidence or "",
            }
            for f in relevant_facts
        ],
        use_container_width=True,
        hide_index=True,
    )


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

        # Batch form: show once per tag that has 2+ conflicts
        seen_batch_tags: set[str] = set()
        for conflict in open_conflicts:
            _btag = conflict.equipment_tag
            if _btag in seen_batch_tags:
                continue
            tag_conflicts_list = [c for c in open_conflicts if c.equipment_tag == _btag]
            seen_batch_tags.add(_btag)
            if len(tag_conflicts_list) >= 2:
                with st.expander(
                    f"Set canonical values for ALL {_btag} conflicts at once",
                    expanded=False,
                ):
                    st.caption("Enter values for all conflicting attributes, then click 'Set all'.")
                    batch_values: dict[str, str] = {}
                    for _c in tag_conflicts_list:
                        _attr = _c.attribute
                        batch_values[_attr] = st.text_input(
                            f"Canonical value for {_attr}",
                            key=f"batch_canon_{_btag}_{_attr}",
                            placeholder="e.g. 2700 L/s",
                        )
                    if st.button(
                        "Set all canonical values",
                        key=f"batch_resolve_{_btag}",
                        type="primary",
                    ):
                        _count = 0
                        for _attr, _val in batch_values.items():
                            if _val.strip():
                                canonical_equipment_service.set_canonical_value(
                                    project_id,
                                    equipment_tag=_btag,
                                    attribute=_attr,
                                    value=_val.strip(),
                                    unit=None,
                                    actor=st.session_state.get("actor", "local_user"),
                                )
                                _count += 1
                        if _count:
                            st.success(f"Set {_count} canonical value(s) for {_btag}.")
                            st.session_state["canonical_saved"] = True
                            st.rerun()
                        else:
                            st.warning("Enter at least one value above.")

        for conflict in open_conflicts:
            tag = conflict.equipment_tag
            attr = conflict.attribute
            options = value_lookup.get((tag, attr), [])

            st.markdown(f"**{escape(tag)}** · `{escape(attr)}`")
            
            # EQ-1: Explain conflicts via source document/value panel.
            with st.expander(f"Why these values disagree: {tag} {attr}", expanded=True):
                _render_conflict_explanation(project_id, tag, attr)

            col_resolve, col_dismiss = st.columns([3, 1])

            with col_resolve:
                with st.form(key=f"resolve_{conflict.conflict_id}"):
                    if options:
                        option_labels = [f"{v} ({doc})" for v, doc, _ in options]
                        chosen_idx = st.selectbox(
                            "Adopt value from document",
                            range(len(option_labels)),
                            format_func=lambda i, labels=option_labels: labels[i],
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
                            st.session_state["canonical_saved"] = True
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

            # EQ-3: Accept latest revision value button
            all_facts = register_service.search_equipment_documents(project_id, equipment_tag=tag)
            relevant_facts = [f for f in all_facts if f.attribute == attr]
            if relevant_facts:
                latest = sorted(relevant_facts, key=lambda f: f.revision or "", reverse=True)[0]
                if st.button(
                    f"⚡ Accept latest: {latest.value} {latest.unit or ''} (from {latest.filename})",
                    key=f"accept_latest_{conflict.conflict_id}"
                ):
                    from src import config
                    canonical_equipment_service.set_canonical_value(
                        project_id, tag, attr,
                        latest.value, unit=latest.unit,
                        source_fact_id=latest.fact_id,
                        actor=config.settings.default_actor,
                     )
                    st.success("Canonical value set to latest revision.")
                    st.session_state["canonical_saved"] = True
                    st.rerun()

            numeric_options = [
                (float(value.split()[0].replace(",", "")), fact_id)
                for value, _, fact_id in options
                if value.split()
                and value.split()[0].replace(",", "").replace(".", "", 1).replace("-", "", 1).isdigit()
            ]
            if numeric_options:
                preset_a, preset_b = st.columns(2)
                if preset_a.button(
                    "Set max",
                    key=f"preset_max_{conflict.conflict_id}",
                    use_container_width=True,
                ):
                    max_val, source_fact_id = max(numeric_options, key=lambda item: item[0])
                    canonical_equipment_service.set_canonical_value(
                        project_id,
                        equipment_tag=tag,
                        attribute=attr,
                        value=str(max_val),
                        source_fact_id=source_fact_id,
                        source_note="Preset: maximum observed value",
                        actor=st.session_state.get("actor", "local_user"),
                    )
                    st.session_state["canonical_saved"] = True
                    st.rerun()
                if preset_b.button(
                    "Set mean",
                    key=f"preset_mean_{conflict.conflict_id}",
                    use_container_width=True,
                ):
                    mean_val = round(
                        sum(value for value, _ in numeric_options)
                        / len(numeric_options),
                        2,
                    )
                    canonical_equipment_service.set_canonical_value(
                        project_id,
                        equipment_tag=tag,
                        attribute=attr,
                        value=str(mean_val),
                        source_note="Preset: mean observed value",
                        actor=st.session_state.get("actor", "local_user"),
                    )
                    st.session_state["canonical_saved"] = True
                    st.rerun()

            st.divider()
            # EQ-5: RFI from conflict button
            if st.button(f"📋 Create RFI for this conflict", key=f"rfi_from_conflict_{conflict.conflict_id}"):
                from src.ui._components import navigate_with_prefill
                navigate_with_prefill("RFIs", "rfi_create_prefill", {
                    "title": f"Confirm {conflict.attribute} value for {conflict.equipment_tag}",
                    "query_text": (
                        f"Conflicting values found for {conflict.equipment_tag} "
                        f"{conflict.attribute} across documents. "
                        f"Please confirm the correct design value."
                    ),
                    "related_equipment_tag": conflict.equipment_tag,
                })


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
    st.markdown("**Why these values disagree**")
    st.dataframe(
        [
            {
                "Equipment": c["equipment_tag"],
                "Attribute": c["attribute"],
                "Disagreeing values": " / ".join(c["values"]),
                "Documents": ", ".join(c["documents"]),
            }
            for c in raw_conflicts
        ],
        use_container_width=True,
        hide_index=True,
    )


def _render_canonical_receipt() -> None:
    saved = st.session_state.pop("canonical_saved", False)
    if not saved:
        return
    st.success(
        "Canonical value saved. Equipment Document Search will now show this "
        "approved value beside matching document evidence."
    )
    c1, c2 = st.columns(2)
    if c1.button("Review evidence rows", key="canonical_receipt_review", use_container_width=True):
        st.rerun()
    if c2.button("Open Document Register", key="canonical_receipt_register", use_container_width=True):
        navigate_with_prefill("Document Register", "register_prefill", {})


def _render_no_data_guidance(query: str = "") -> None:
    target = f" for `{query}`" if query else ""
    st.info(
        "No indexed equipment evidence matches this search. Upload or re-upload "
        "text-extractable documents in the Document Register to populate it."
    )
    with st.expander(f"Why this can happen{target}", expanded=True):
        st.markdown("**Why this can happen**")
        st.markdown(
            "- The project has no registered files with extractable equipment text yet.\n"
            "- The file may be scanned/image-only, so there is no text for the indexer to read.\n"
            "- The tag or equipment type filter may be narrower than the indexed evidence.\n"
            "- Save reviewed facts in the Document Register after upload; draft AI output alone is not saved."
        )
    if st.button("Open Document Register", key="eqdoc_empty_open_register"):
        navigate_with_prefill("Document Register", "register_prefill", {})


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
                st.session_state["canonical_saved"] = True
                st.rerun()


def _extract_level(tag: str) -> str:
    """Extract the floor/zone segment from an equipment tag, e.g. FCU-BM-01 → BM."""
    parts = tag.split("-")
    return parts[1] if len(parts) >= 3 else "Other"


def _render_evidence_cards(facts: list, project_id: str) -> None:
    """Render side-by-side evidence cards for a tag's facts."""
    if not facts:
        return
    st.markdown("**Evidence cards**")
    cols = st.columns(min(len(facts), 3))
    for i, fact in enumerate(facts[:6]):
        with cols[i % 3]:
            with st.container(border=True):
                st.markdown(f"**{fact.attribute}**: {fact.value} {fact.unit or ''}")
                st.caption(f"📄 {fact.filename or 'Unknown'}")
                st.caption(f"Rev: {fact.revision or '—'}")
                if fact.source_note:
                    st.caption(f"Note: {fact.source_note[:60]}")
                if st.button("📄 Open doc", key=f"open_doc_{fact.fact_id}", help=f"Open {fact.filename} in Document Register", use_container_width=True):
                    from src.ui._components import navigate_with_prefill
                    navigate_with_prefill("Document Register", "register_prefill", {"document_id": fact.document_id})


def _render_document_groups(
    project_id: str,
    facts,
    canonical_lookup: dict,
    level_filter: str = "(all levels)",
    attribute_filter: set[str] | None = None,
    sort_by: str = "Tag",
    conflict_count_map: Mapping[str, int] | None = None,
    layout: str = "Table",
    query: str = "",
) -> None:
    if not facts:
        _render_no_data_guidance(query)
        return

    # Group: tag → document_id → [facts]
    by_tag: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for fact in facts:
        if attribute_filter and fact.attribute not in attribute_filter:
            continue
        by_tag[fact.equipment_tag][fact.document_id].append(fact)

    # Apply level filter
    if level_filter and level_filter != "(all levels)":
        by_tag = {t: d for t, d in by_tag.items() if _extract_level(t) == level_filter}

    if not by_tag:
        st.info("No equipment matches the selected level filter.")
        with st.expander("Why this can happen", expanded=True):
            st.write(
                "The evidence exists, but none of the indexed tags are assigned "
                "to the selected level or zone. Clear the level filter to see all "
                "saved evidence."
            )
        return

    st.markdown('<div class="ds-equip-results">', unsafe_allow_html=True)

    conflict_count_map = conflict_count_map or {}
    tags = sorted(by_tag.keys())
    if sort_by == "Conflict count":
        tags = sorted(tags, key=lambda tag: conflict_count_map.get(tag, 0), reverse=True)

    for tag in tags:
        doc_map = by_tag[tag]
        doc_count = len(doc_map)
        all_attrs = {
            f.attribute
            for docs in doc_map.values()
            for f in docs
            if f.attribute != "mentioned"
        }

        chip_html = (
            f'<span class="ds-equip-chip">{doc_count} doc{"s" if doc_count != 1 else ""}</span>'
            f'<span class="ds-equip-chip">{len(all_attrs)} attr{"s" if len(all_attrs) != 1 else ""}</span>'
        )

        if layout == "Cards":
            st.markdown(
                f"""
                <div class="ds-equip-tag-card" style="margin-bottom: 0.5rem; padding: 1rem; border-radius: 8px; border: 1px solid #D8E0EA;">
                  <div class="ds-equip-tag-header">
                    <div class="ds-equip-tag-name">{escape(tag)}</div>
                    <div class="ds-equip-tag-chips">{chip_html}</div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            all_facts_for_tag = []
            for rows in doc_map.values():
                all_facts_for_tag.extend(rows)
            _render_evidence_cards(all_facts_for_tag, project_id)
        else:
            card_parts = [
                '<div class="ds-equip-tag-card">',
                '  <div class="ds-equip-tag-header">',
                f'    <div class="ds-equip-tag-name">{escape(tag)}</div>',
                f'    <div class="ds-equip-tag-chips">{chip_html}</div>',
                '  </div>',
            ]

            for _doc_id, rows in sorted(doc_map.items(), key=lambda x: x[1][0].filename or ""):
                first = rows[0]
                fname = escape(first.filename or "Unknown file")
                series = escape(first.series_name or "Unfiled")
                rev = escape(first.revision or "—")

                # Source freshness badge based on document status
                _doc_status = first.document_status or ""
                if _doc_status == "Superseded":
                    _freshness_badge = (
                        '<span style="background:#FEF3C7;color:#92400E;border:1px solid #F59E0B;'
                        'border-radius:4px;padding:1px 6px;font-size:0.7rem;margin-left:6px">Superseded</span>'
                    )
                elif _doc_status == "Void":
                    _freshness_badge = (
                        '<span style="background:#FEE2E2;color:#991B1B;border:1px solid #EF4444;'
                        'border-radius:4px;padding:1px 6px;font-size:0.7rem;margin-left:6px">Void</span>'
                    )
                elif _doc_status in ("For Construction", "Issued"):
                    _freshness_badge = (
                        '<span style="background:#D1FAE5;color:#065F46;border:1px solid #10B981;'
                        'border-radius:4px;padding:1px 6px;font-size:0.7rem;margin-left:6px">Current</span>'
                    )
                else:
                    _freshness_badge = ""

                doc_icon = (
                    '<svg class="ds-equip-doc-icon" viewBox="0 0 16 16" fill="none">'
                    '<rect x="2" y="1" width="10" height="14" rx="1.5" stroke="currentColor" stroke-width="1.5"/>'
                    '<path d="M5 5h6M5 8h6M5 11h3" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/>'
                    "</svg>"
                )

                rows_html = ""
                for f in rows:
                    val_str = escape(f"{f.value} {f.unit or ''}".strip())
                    canon = canonical_lookup.get((f.equipment_tag, f.attribute))
                    if canon:
                        canon_str = escape(f"{canon.value} {canon.unit or ''}".strip())
                        if canon.value.strip().upper() == f.value.strip().upper():
                            canon_cell = f'<span class="ds-equip-canon ds-equip-canon--match">✓ {canon_str}</span>'
                        else:
                            canon_cell = f'<span class="ds-equip-canon ds-equip-canon--diff">⚠ {canon_str}</span>'
                    else:
                        canon_cell = '<span class="ds-equip-canon ds-equip-canon--none">—</span>'

                    evid = escape(f.evidence or "")
                    conf_pct = f"{f.confidence:.0%}"
                    conf_cls = (
                        "high" if f.confidence >= 0.85
                        else ("med" if f.confidence >= 0.70 else "low")
                    )
                    mentioned_cls = " mentioned" if f.attribute == "mentioned" else ""

                    rows_html += (
                        f'<tr class="ds-equip-fact-row{mentioned_cls}">'
                        f'  <td class="ds-equip-fact-attr">{escape(f.attribute)}</td>'
                        f'  <td class="ds-equip-fact-value">{val_str}</td>'
                        f'  <td>{canon_cell}</td>'
                        f'  <td class="ds-equip-fact-evidence" title="{evid}">{evid}</td>'
                        f'  <td class="ds-equip-fact-conf ds-equip-conf--{conf_cls}">{conf_pct}</td>'
                        f'</tr>'
                    )

                card_parts += [
                    '  <div class="ds-equip-doc-row">',
                    '    <div class="ds-equip-doc-header">',
                    f'      {doc_icon}',
                    f'      <span class="ds-equip-doc-name" title="{fname}">{fname}</span>',
                    f'      <span class="ds-equip-doc-series">{series}</span>',
                    f'      <span class="ds-equip-doc-rev">Rev {rev}</span>{_freshness_badge}',
                    '    </div>',
                    '    <table class="ds-equip-fact-table">',
                    '      <colgroup>',
                    '        <col style="width:13%"><col style="width:12%">',
                    '        <col style="width:15%"><col style="width:53%"><col style="width:7%">',
                    '      </colgroup>',
                    '      <thead><tr>',
                    '        <th>Attribute</th><th>Value</th>',
                    '        <th>Canonical</th><th>Evidence</th><th>Conf.</th>',
                    '      </tr></thead>',
                    f'      <tbody>{rows_html}</tbody>',
                    '    </table>',
                    '  </div>',
                ]

            card_parts.append("</div>")
            st.markdown("\n".join(card_parts), unsafe_allow_html=True)

            # Open doc buttons
            doc_cols = st.columns(min(len(doc_map), 4))
            for idx, (_doc_id, rows) in enumerate(sorted(doc_map.items(), key=lambda x: x[1][0].filename or "")):
                first = rows[0]
                fname = first.filename or "Unknown file"
                with doc_cols[idx % 4]:
                    if st.button(f"📄 Open {fname}", key=f"open_doc_{_tag_key(tag)}_{first.document_id}", help=f"Open {fname} in Document Register", use_container_width=True):
                        from src.ui._components import navigate_with_prefill
                        navigate_with_prefill("Document Register", "register_prefill", {"document_id": first.document_id})

        # Build a {doc_id: display_label} map for all documents that mention this tag.
        doc_labels: dict[str, str] = {}
        for doc_id, facts_list in doc_map.items():
            fname = facts_list[0].filename or doc_id
            rev = facts_list[0].revision or ""
            doc_labels[doc_id] = f"{fname} (Rev {rev})" if rev else fname

        # Session state key tracking which doc is currently previewed for this tag.
        preview_state_key = f"eqdoc_preview_{_tag_key(tag)}"
        open_doc_id: str | None = st.session_state.get(preview_state_key)

        action_a, action_b, action_c = st.columns([1, 2, 2])

        if action_a.button(
            "🔍",
            key=f"eqdoc_drawer_{_tag_key(tag)}",
            help=f"Show everything about {tag}",
            use_container_width=True,
        ):
            show_tag_360(project_id, tag)

        # Inline drawing viewer — single doc: one toggle button.
        # Multiple docs: selectbox to choose + toggle button.
        with action_b:
            if len(doc_labels) == 1:
                sole_doc_id = next(iter(doc_labels))
                is_open = open_doc_id == sole_doc_id
                btn_label = (
                    f"▲ Close drawing"
                    if is_open
                    else f"📄 View {doc_labels[sole_doc_id]}"
                )
                if st.button(
                    btn_label,
                    key=f"src_view_{_tag_key(tag)}_{sole_doc_id}",
                    use_container_width=True,
                ):
                    st.session_state[preview_state_key] = (
                        None if is_open else sole_doc_id
                    )
                    st.rerun()
            else:
                chosen_doc_id = st.selectbox(
                    "Choose drawing",
                    options=list(doc_labels.keys()),
                    format_func=lambda k: doc_labels[k],
                    key=f"src_doc_pick_{_tag_key(tag)}",
                    label_visibility="collapsed",
                )
                is_open = open_doc_id == chosen_doc_id
                btn_label = "▲ Close drawing" if is_open else "📄 View drawing"
                if st.button(
                    btn_label,
                    key=f"src_view_open_{_tag_key(tag)}",
                    use_container_width=True,
                ):
                    st.session_state[preview_state_key] = (
                        None if is_open else chosen_doc_id
                    )
                    st.rerun()

        if action_c.button(
            "+ RFI about this tag",
            key=f"eqdoc_tag_rfi_{_tag_key(tag)}",
            use_container_width=True,
        ):
            navigate_with_prefill(
                "RFIs",
                "rfi_create_prefill",
                {
                    "title": f"Equipment evidence query: {tag}",
                    "related_equipment_tag": tag,
                },
            )

        # Inline viewer — rendered below the action row when toggled on.
        if open_doc_id and open_doc_id in doc_labels:
            stored_path = _get_stored_path(open_doc_id)
            if stored_path:
                _render_inline_viewer(stored_path, key=f"eqdoc_viewer_{_tag_key(tag)}")
            else:
                st.warning(
                    "Could not locate the file for this document.", icon="⚠️"
                )

    st.markdown("</div>", unsafe_allow_html=True)


def render() -> None:
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return

    col_tag, col_type, col_level = st.columns([2, 1, 1])
    with col_tag:
        prefill = st.session_state.pop("eqdoc_prefill", None) or {}
        open_360_tag = prefill.get("open_360")
        query = equipment_tag_picker(
            project_id,
            key="eqdoc_tag_filter",
            label="Equipment tag",
            value=prefill.get("equipment_tag", ""),
            allow_freetype=True,
        )
        if open_360_tag and not query:
            query = open_360_tag
            st.info(
                f"Equipment 360 was requested for `{open_360_tag}`. "
                "No drawer opens until saved evidence exists for that tag."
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

    # Derive available levels from current facts so the filter stays in sync
    available_levels = sorted(
        {_extract_level(f.equipment_tag) for f in facts if len(f.equipment_tag.split("-")) >= 3}
    )
    level_filter = col_level.selectbox(
        "Level / Zone",
        ["(all levels)"] + available_levels,
        key="equip_doc_level_filter",
    )
    all_attributes = sorted({f.attribute for f in facts})
    filter_cols = st.columns([2, 1, 1])
    attribute_pick = filter_cols[0].multiselect(
        "Filter by attribute",
        options=all_attributes,
        default=all_attributes,
        key="equip_doc_attribute_filter",
    )
    sort_by = filter_cols[1].radio(
        "Sort by",
        ["Tag", "Conflict count"],
        horizontal=True,
        key="equip_doc_sort_by",
    )
    layout = filter_cols[2].radio(
        "Layout",
        ["Table", "Cards"],
        horizontal=True,
        key="equip_doc_layout",
    )

    raw_conflicts = register_service.equipment_document_conflicts(facts)
    open_conflicts = canonical_equipment_service.get_open_conflicts(project_id)

    # Filter open conflicts to current search scope when a tag query is active
    if query:
        tag_upper = query.strip().upper()
        open_conflicts = [c for c in open_conflicts if c.equipment_tag == tag_upper]
    conflict_count_map = Counter(c.equipment_tag for c in open_conflicts)
    if attribute_pick:
        picked = set(attribute_pick)
        facts = [f for f in facts if f.attribute in picked]
        open_conflicts = [c for c in open_conflicts if c.attribute in picked]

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
    _render_canonical_receipt()
    
    _render_set_canonical_form(project_id, facts)
            
    _render_document_groups(
        project_id,
        facts,
        canonical_lookup,
        level_filter=level_filter,
        attribute_filter=set(attribute_pick),
        sort_by=sort_by,
        conflict_count_map=conflict_count_map,
        layout=layout,
        query=query or "",
    )
