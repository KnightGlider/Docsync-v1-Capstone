"""Tender Quote Review page — Stage 3 Gemma feature brief.

Scope tab: paste text OR upload a scope document → AI generates allowance checklist.
Supplier quotes tab: add as many suppliers as needed → AI compares and recommends.
All AI output is advisory and draft-only; nothing is saved automatically.
"""

from __future__ import annotations

import os
import tempfile
from html import escape
from pathlib import Path
from typing import Any

import streamlit as st

from src import config
from src.domain.errors import AppError
from src.services import ai_workflow_service, project_knowledge_service
from src.ui import _ai
from src.ui._components import navigate_with_prefill

_DOC_TEXT_CHAR_LIMIT = 10_000  # ~2.5k tokens — consistent with register.py
_ALLOWED_TRADES = [
    "Mechanical",
    "Electrical",
    "Hydraulic",
    "Fire",
    "Controls/BMS",
    "Commissioning",
    "Procurement",
    "Other",
]
_SCORE_COLOURS = {
    "Strong": "🟢",
    "Acceptable": "🟡",
    "Weak": "🟠",
    "Incomplete": "🔴",
}
_PRICE_COLOURS = {
    "Competitive": "🟢",
    "Mid-range": "🟡",
    "High": "🟠",
    "Unknown": "⚪",
}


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
                    <path d="M6 2h12l2 5H4Z"/>
                    <path d="M4 7l2 15h12l2-15"/>
                    <path d="M9 7v3a3 3 0 0 0 6 0V7"/>
                    <path d="M9 13h6M9 16h4" opacity="0.5"/>
                </svg>
            </div>
            <div style="flex: 1; min-width: 0;">
              <div class="ds-page-kicker">Tender Quote Review</div>
              <h1>Commercial scope comparison cockpit</h1>
              <div class="ds-page-copy">
                Upload or paste a scope of works to generate an allowance checklist,
                then add supplier quotes for AI-driven comparison and recommendation.
              </div>
            </div>
          </div>
          <aside class="ds-page-meta">
            <strong>No auto-approval</strong><br/>
            All AI output is draft-only and never certifies, approves, saves,
            or sends commercial correspondence.
          </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _extract_uploaded_text(uploaded_file) -> str:
    """Write a Streamlit UploadedFile to a temp path and extract its text."""
    if uploaded_file is None:
        return ""
    suffix = Path(uploaded_file.name).suffix.lower()
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(uploaded_file.read())
            tmp_path = tmp.name
        return project_knowledge_service.extract_document_text(tmp_path)
    except Exception:  # noqa: BLE001
        return ""
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except Exception:  # noqa: BLE001
                pass


def _truncate_for_ai(text: str) -> str:
    if len(text) > _DOC_TEXT_CHAR_LIMIT:
        return text[:_DOC_TEXT_CHAR_LIMIT] + "\n[...text truncated for AI processing...]"
    return text


# ──────────────────────────────────────────────────────────────────────────────
# Scope tab
# ──────────────────────────────────────────────────────────────────────────────

def _render_scope_tab(project_id: str) -> str:
    """Render the Expected Scope tab. Returns current scope text (manual or extracted)."""
    st.markdown("#### Expected scope / allowance checklist")
    st.caption(
        "Paste text below, OR upload a scope of works document (PDF, DOCX, TXT). "
        "The AI checklist panel on the right updates once you have scope text."
    )

    col_input, col_result = st.columns([1, 1], gap="medium")

    with col_input:
        # File uploader
        uploaded = st.file_uploader(
            "Upload scope of works document (optional)",
            type=["pdf", "docx", "txt", "md"],
            key="tender_scope_upload",
            help="PDF, DOCX, or TXT. Text is extracted locally — file is not saved.",
        )

        extract_key = "tender_scope_extracted_text"
        extract_name_key = "tender_scope_extracted_name"

        if uploaded is not None:
            # Only re-extract if the filename changed
            if st.session_state.get(extract_name_key) != uploaded.name:
                with st.spinner(f"Extracting text from {uploaded.name}…"):
                    extracted = _extract_uploaded_text(uploaded)
                st.session_state[extract_key] = extracted
                st.session_state[extract_name_key] = uploaded.name
                # Pre-populate the text area with extracted text
                st.session_state["tender_expected_scope"] = extracted[
                    :_DOC_TEXT_CHAR_LIMIT
                ]

            if st.session_state.get(extract_key):
                word_count = len((st.session_state[extract_key]).split())
                st.success(
                    f"Extracted {word_count:,} words from **{uploaded.name}**. "
                    "Text loaded into the editor below — edit if needed."
                )
            else:
                st.warning(
                    f"Could not extract text from **{uploaded.name}**. "
                    "Paste the scope text manually."
                )

        scope_text = st.text_area(
            "Scope text",
            key="tender_expected_scope",
            height=300,
            placeholder=(
                "Example: supply and install AHUs, FCUs, BMS points, "
                "commissioning, external duct insulation, test & balance..."
            ),
        )

    with col_result:
        if scope_text.strip():
            _render_checklist_panel(project_id, scope_text)
        else:
            st.info("Add scope text on the left to generate the AI allowance checklist.", icon="📋")

    return scope_text


def _render_checklist_panel(project_id: str, scope_text: str) -> None:
    """AI panel that converts scope text → structured allowance checklist."""
    with st.container(border=True):
        st.markdown(
            "<span class='ds-badge' style='background:#EAF1F7;color:#1E466D'>"
            "AI · draft only</span>",
            unsafe_allow_html=True,
        )
        st.markdown("**AI: scope allowance checklist**")
        st.caption(
            "Gemma reads the scope text above and returns a structured checklist "
            "of items a tenderer must allow for. Advisory only — review before use."
        )
        ready = _ai.render_ai_status(compact=True)
        if not ready:
            return

        state_key = "ai_scope_checklist"
        has_draft = bool(st.session_state.get(state_key))
        col_gen, col_clr = st.columns([2, 1])
        run = col_gen.button(
            "Regenerate checklist" if has_draft else "Generate allowance checklist",
            key=f"{state_key}_btn",
            use_container_width=True,
        )
        if col_clr.button(
            "Clear",
            key=f"{state_key}_clear",
            disabled=not has_draft,
            use_container_width=True,
        ):
            st.session_state.pop(state_key, None)
            st.session_state.pop(f"{state_key}_meta", None)
            st.rerun()

        if run:
            context = {
                "scope_document_text": _truncate_for_ai(scope_text),
                "review_constraints": {"draft_only": True},
            }
            try:
                with st.spinner(f"Asking {_ai._active_model_name()}…"):
                    result = ai_workflow_service.scope_checklist_extract(
                        project_id, context, actor=config.settings.default_actor
                    )
            except AppError as exc:
                st.error(exc.message)
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected AI error: {exc}")
                return
            parsed = ai_workflow_service.parse_scope_checklist_extract(result.content)
            st.session_state[state_key] = parsed
            st.session_state[f"{state_key}_meta"] = {
                "model": result.model,
                "audit_id": result.audit_id,
            }
            st.toast("Scope checklist draft generated. Review before use.")

        data = st.session_state.get(state_key)
        if not data:
            st.caption("Add scope text above, then press Generate.")
            return

        checklist = data.get("checklist") or []
        summary = data.get("summary") or ""
        meta = st.session_state.get(f"{state_key}_meta") or {}

        if summary:
            st.write(summary)

        # Stats
        by_priority = {}
        for row in checklist:
            p = row.get("priority", "Medium")
            by_priority[p] = by_priority.get(p, 0) + 1

        cols = st.columns(4)
        for i, prio in enumerate(("Critical", "High", "Medium", "Low")):
            cols[i].metric(prio, by_priority.get(prio, 0))

        st.warning(
            "⚠ **Review required** — this is a draft checklist. Verify each item "
            "against the actual scope document before using in commercial decisions.",
            icon="✏️",
        )

        if checklist:
            st.dataframe(
                checklist,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "item": st.column_config.TextColumn("Allowance item", width="large"),
                    "category": st.column_config.TextColumn("Category"),
                    "priority": st.column_config.TextColumn("Priority"),
                    "notes": st.column_config.TextColumn("Notes", width="large"),
                },
            )
        else:
            st.caption("No checklist items extracted.")

        if meta:
            st.caption(
                f"Draft only — no records saved: model `{meta.get('model', '—')}` "
                f"· audit `{meta.get('audit_id', '—')}`"
            )


# ──────────────────────────────────────────────────────────────────────────────
# Supplier quotes tab
# ──────────────────────────────────────────────────────────────────────────────

def _init_suppliers() -> None:
    if "tender_suppliers" not in st.session_state:
        st.session_state["tender_suppliers"] = []


def _add_supplier() -> None:
    idx = len(st.session_state["tender_suppliers"])
    st.session_state["tender_suppliers"].append({
        "label": f"Supplier {idx + 1}",
        "trade": "Mechanical",
        "quote_text": "",
        "uploaded_name": None,
    })


def _remove_supplier(idx: int) -> None:
    suppliers = st.session_state["tender_suppliers"]
    if 0 <= idx < len(suppliers):
        suppliers.pop(idx)
        # Clean up extracted text keys
        st.session_state.pop(f"tender_sup_extracted_{idx}", None)
        st.session_state.pop(f"tender_sup_extracted_name_{idx}", None)
    st.rerun()


def _render_supplier_card(idx: int) -> None:
    """Render one supplier entry (label, trade, upload or paste)."""
    suppliers = st.session_state["tender_suppliers"]
    supplier = suppliers[idx]

    with st.expander(
        f"🏢 {supplier['label']} — {supplier['trade']}",
        expanded=True,
    ):
        col_label, col_trade, col_del = st.columns([2, 2, 1])
        label = col_label.text_input(
            "Supplier / company name",
            value=supplier["label"],
            key=f"tender_sup_label_{idx}",
        )
        trade = col_trade.selectbox(
            "Trade",
            _ALLOWED_TRADES,
            index=_ALLOWED_TRADES.index(supplier["trade"])
            if supplier["trade"] in _ALLOWED_TRADES
            else 0,
            key=f"tender_sup_trade_{idx}",
        )
        if col_del.button("🗑 Remove", key=f"tender_sup_del_{idx}"):
            _remove_supplier(idx)
            return  # st.rerun() already called

        # Update state
        suppliers[idx]["label"] = label
        suppliers[idx]["trade"] = trade

        # File upload
        uploaded = st.file_uploader(
            "Upload quote document (PDF, DOCX, TXT)",
            type=["pdf", "docx", "txt", "md"],
            key=f"tender_sup_upload_{idx}",
            help="Text is extracted locally — file is not saved.",
        )

        extract_key = f"tender_sup_extracted_{idx}"
        extract_name_key = f"tender_sup_extracted_name_{idx}"

        if uploaded is not None:
            if st.session_state.get(extract_name_key) != uploaded.name:
                with st.spinner(f"Extracting text from {uploaded.name}…"):
                    extracted = _extract_uploaded_text(uploaded)
                st.session_state[extract_key] = extracted
                st.session_state[extract_name_key] = uploaded.name
                st.session_state[f"tender_sup_text_{idx}"] = extracted[
                    :_DOC_TEXT_CHAR_LIMIT
                ]
            if st.session_state.get(extract_key):
                word_count = len((st.session_state[extract_key]).split())
                st.success(
                    f"Extracted {word_count:,} words from **{uploaded.name}**. "
                    "Text loaded — edit below if needed."
                )
            else:
                st.warning(f"Could not extract text from **{uploaded.name}**. Paste manually.")

        quote_text = st.text_area(
            "Quote text (paste or edit extracted text)",
            key=f"tender_sup_text_{idx}",
            height=180,
            placeholder=(
                "Paste inclusions, exclusions, clarifications, and notes. "
                "Or upload a document above."
            ),
        )
        suppliers[idx]["quote_text"] = quote_text

        word_count = len(quote_text.split()) if quote_text.strip() else 0
        if word_count:
            st.caption(f"{word_count:,} words in this quote.")


def _render_suppliers_tab(project_id: str, scope_text: str) -> None:
    _init_suppliers()
    suppliers = st.session_state["tender_suppliers"]

    st.markdown("#### Supplier / subcontractor quotes")
    st.caption(
        "Add one entry per supplier or trade package. Upload their quote document "
        "or paste text. When all quotes are added, run AI comparison below."
    )

    col_add, col_info = st.columns([1, 3])
    col_add.button(
        "＋ Add supplier",
        key="tender_add_supplier",
        on_click=_add_supplier,
        use_container_width=True,
    )
    if not suppliers:
        col_info.caption("No suppliers added yet. Click Add supplier to start.")

    for i in range(len(suppliers)):
        _render_supplier_card(i)

    if not suppliers:
        return

    # ── Comparison AI panel ──────────────────────────────────────────────────
    filled = [s for s in suppliers if s.get("quote_text", "").strip()]
    st.markdown("---")
    _render_comparison_panel(project_id, scope_text, filled)


def _render_comparison_panel(
    project_id: str,
    scope_text: str,
    filled_suppliers: list[dict],
) -> None:
    with st.container(border=True):
        st.markdown(
            "<span class='ds-badge' style='background:#EAF1F7;color:#1E466D'>"
            "AI · draft only</span>",
            unsafe_allow_html=True,
        )
        st.markdown("**AI: supplier quote comparison**")
        st.caption(
            "Gemma compares all supplier quotes on allowances, exclusions, "
            "price signals, and risks, then recommends the best overall value. "
            "Advisory only — human review required before commercial decisions."
        )
        ready = _ai.render_ai_status(compact=True)
        if not ready:
            return

        state_key = "ai_supplier_comparison"
        has_draft = bool(st.session_state.get(state_key))

        col_gen, col_clr = st.columns([2, 1])
        can_run = bool(filled_suppliers)
        run = col_gen.button(
            "Regenerate comparison" if has_draft else "Compare all suppliers",
            key=f"{state_key}_btn",
            disabled=not can_run,
            use_container_width=True,
            help="Add at least one supplier quote above." if not can_run else "",
        )
        if col_clr.button(
            "Clear",
            key=f"{state_key}_clear",
            disabled=not has_draft,
            use_container_width=True,
        ):
            st.session_state.pop(state_key, None)
            st.session_state.pop(f"{state_key}_meta", None)
            st.rerun()

        if run and filled_suppliers:
            context = {
                "expected_scope": _truncate_for_ai(scope_text) if scope_text else "",
                "suppliers": [
                    {
                        "label": s["label"],
                        "trade": s["trade"],
                        "quote_text": _truncate_for_ai(s["quote_text"]),
                    }
                    for s in filled_suppliers
                ],
                "review_constraints": {
                    "draft_only": True,
                    "no_compliance_certification": True,
                    "user_must_confirm_before_use": True,
                },
            }
            try:
                with st.spinner(
                    f"Asking {_ai._active_model_name()} to compare "
                    f"{len(filled_suppliers)} supplier(s)…"
                ):
                    result = ai_workflow_service.supplier_quote_comparison(
                        project_id, context, actor=config.settings.default_actor
                    )
            except AppError as exc:
                st.error(exc.message)
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected AI error: {exc}")
                return
            parsed = ai_workflow_service.parse_supplier_quote_comparison(result.content)
            st.session_state[state_key] = parsed
            st.session_state[f"{state_key}_meta"] = {
                "model": result.model,
                "audit_id": result.audit_id,
            }
            st.toast("Supplier comparison draft generated. Review before commercial use.")

        data = st.session_state.get(state_key)
        if not data:
            if filled_suppliers:
                st.caption(f"{len(filled_suppliers)} supplier(s) ready. Press Compare.")
            else:
                st.caption("Add at least one supplier quote above.")
            return

        _render_comparison_result(data)
        meta = st.session_state.get(f"{state_key}_meta") or {}
        if meta:
            st.caption(
                f"Draft only — no records saved: model `{meta.get('model', '—')}` "
                f"· audit `{meta.get('audit_id', '—')}`"
            )


def _render_comparison_result(data: dict[str, Any]) -> None:
    recommendation = data.get("recommendation") or ""
    reason = data.get("recommendation_reason") or ""
    suppliers = data.get("suppliers") or []
    notes = data.get("comparison_notes") or []

    st.warning(
        "⚠ **Review required** — AI comparison draft only. Verify all "
        "allowances, exclusions, and price signals before commercial decisions.",
        icon="✏️",
    )

    # Recommendation banner
    if recommendation:
        st.markdown(
            f"<div style='padding:12px 16px;border-radius:6px;"
            f"background:#E8F5E9;border-left:4px solid #2E7D32;margin-bottom:12px'>"
            f"<strong>Recommendation:</strong> {escape(recommendation)}"
            + (f"<br/><span style='font-size:0.9em;color:#444'>{escape(reason)}</span>" if reason else "")
            + "</div>",
            unsafe_allow_html=True,
        )

    # Per-supplier summary cards
    if suppliers:
        num_cols = min(len(suppliers), 3)
        cols = st.columns(num_cols)
        for i, sup in enumerate(suppliers):
            col = cols[i % num_cols]
            score = sup.get("overall_score", "Incomplete")
            price = sup.get("price_signal", "Unknown")
            with col:
                st.markdown(
                    f"**{_SCORE_COLOURS.get(score, '⚪')} {escape(sup.get('label', 'Supplier'))}**  \n"
                    f"Trade: {escape(sup.get('trade', '—'))}  \n"
                    f"Score: **{escape(score)}** · Price: {_PRICE_COLOURS.get(price, '⚪')} {escape(price)}"
                )

    # Detailed tabs per supplier
    if suppliers:
        tab_labels = [s.get("label", f"Supplier {i+1}") for i, s in enumerate(suppliers)]
        if notes:
            tab_labels.append("Comparison Notes")
        tabs = st.tabs(tab_labels)
        for i, sup in enumerate(suppliers):
            with tabs[i]:
                score = sup.get("overall_score", "Incomplete")
                price = sup.get("price_signal", "Unknown")
                st.markdown(
                    f"{_SCORE_COLOURS.get(score, '⚪')} **Overall: {escape(score)}** "
                    f"· {_PRICE_COLOURS.get(price, '⚪')} Price signal: **{escape(price)}**"
                )
                if sup.get("notes"):
                    st.write(sup["notes"])

                col_inc, col_exc = st.columns(2)
                with col_inc:
                    st.markdown("**✅ Allowances**")
                    for item in sup.get("allowances") or []:
                        st.markdown(f"- {item}")
                    if not sup.get("allowances"):
                        st.caption("None identified.")
                with col_exc:
                    st.markdown("**❌ Exclusions**")
                    for item in sup.get("exclusions") or []:
                        st.markdown(f"- {item}")
                    if not sup.get("exclusions"):
                        st.caption("None identified.")

                risks = sup.get("risks") or []
                if risks:
                    st.markdown("**⚠️ Risks**")
                    for risk in risks:
                        st.markdown(f"- {risk}")

        if notes and len(tabs) > len(suppliers):
            with tabs[-1]:
                st.markdown("**Cross-supplier comparison notes:**")
                for note in notes:
                    st.markdown(f"- {note}")


# ──────────────────────────────────────────────────────────────────────────────
# Legacy single-quote tab (kept for backward compat; hidden via tab ordering)
# ──────────────────────────────────────────────────────────────────────────────

def _context_single(expected_scope: str, supplier_quote: str) -> dict[str, Any]:
    return {
        "expected_scope": expected_scope[:12000],
        "supplier_quote": supplier_quote[:12000],
        "review_constraints": {
            "draft_only": True,
            "no_compliance_certification": True,
            "user_must_confirm_before_use": True,
        },
    }


def _render_result_single(parsed: dict[str, Any]) -> None:
    risk = parsed.get("overall_risk") or "Requires Review"
    included = parsed.get("included_items") or []
    excluded = parsed.get("excluded_items") or []
    gaps = parsed.get("gaps") or []
    questions = parsed.get("clarification_questions") or []
    risk_class = "high" if str(risk).lower() in {"high", "critical"} else "medium"
    st.markdown(
        f"""
        <div class="ds-tender-risk {risk_class}">
          <div><span>Draft risk</span><strong>{escape(str(risk))}</strong></div>
          <em>Human review required before use.</em>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if parsed.get("summary"):
        st.write(parsed["summary"])

    st.markdown(
        f"""
        <div class="ds-tender-summary">
          <div class="ds-tender-stat"><span>Included</span><strong>{len(included)}</strong><em>items</em></div>
          <div class="ds-tender-stat"><span>Excluded</span><strong>{len(excluded)}</strong><em>items</em></div>
          <div class="ds-tender-stat risk"><span>Gaps</span><strong>{len(gaps)}</strong><em>review</em></div>
          <div class="ds-tender-stat"><span>Clarifications</span><strong>{len(questions)}</strong><em>questions</em></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_inc, tab_exc, tab_gaps, tab_q = st.tabs(["Included", "Excluded", f"Gaps ({len(gaps)})", "Clarifications"])
    with tab_inc:
        st.dataframe(included, use_container_width=True, hide_index=True) if included else st.caption("None identified.")
    with tab_exc:
        if excluded:
            for i, excl in enumerate(excluded):
                item_text = excl.get("item") or excl.get("description") or str(excl)
                evidence_text = excl.get("evidence") or ""
                confidence_val = excl.get("confidence")
                confidence_text = f"Confidence: {confidence_val}" if confidence_val is not None else ""
                with st.container(border=True):
                    col_text, col_btn = st.columns([4, 1])
                    with col_text:
                        st.markdown(f"**{item_text}**")
                        if evidence_text:
                            st.caption(f"Evidence: {evidence_text}")
                        if confidence_text:
                            st.caption(confidence_text)
                    with col_btn:
                        if st.button("➕ Create action", key=f"excl_action_{i}", use_container_width=True):
                            from src.ui._components import navigate_with_prefill
                            navigate_with_prefill("Action Register", "actions_prefill", {
                                "prefill_title": f"Tender exclusion: {item_text[:80]}",
                                "title": f"Tender exclusion: {item_text[:80]}",
                                "prefill_description": evidence_text or item_text,
                                "description": evidence_text or item_text,
                                "prefill_priority": "High",
                                "priority": "High",
                            })
        else:
            st.caption("None identified.")
    with tab_gaps:
        findings = gaps
        show_non_compliant_only = st.checkbox("Show non-compliant items only", key="tender_noncompliant")
        if show_non_compliant_only:
            findings = [f for f in findings if f.get("compliance_status") not in ("Compliant", "compliant", "Yes")]
        if findings:
            st.caption("Click **→ RFI** to open the RFIs page with this gap pre-filled as a new RFI subject.")
            for i, gap in enumerate(findings):
                item_text = gap.get("item") or gap.get("description") or str(gap)
                notes_text = gap.get("notes") or gap.get("note") or gap.get("expected") or ""
                priority = gap.get("priority") or "Medium"
                with st.container(border=True):
                    col_text, col_btn = st.columns([4, 1])
                    with col_text:
                        st.markdown(f"**{item_text}**")
                        if notes_text:
                            st.caption(notes_text)
                        st.caption(f"Priority: {priority}")
                    with col_btn:
                        if st.button("→ RFI", key=f"gap_rfi_{i}", use_container_width=True, help="Open RFIs with this gap pre-filled"):
                            navigate_with_prefill(
                                "RFIs",
                                "rfis_prefill",
                                {
                                    "prefill_subject": f"Tender gap: {item_text[:80]}",
                                    "subject": f"Tender gap: {item_text[:80]}",
                                    "prefill_description": notes_text,
                                    "description": notes_text,
                                },
                            )
        else:
            st.caption("None identified.")
    with tab_q:
        for q in questions:
            st.markdown(f"- {q}")
        if not questions:
            st.caption("None identified.")

    with st.expander("📊 Compliance matrix", expanded=False):
        import pandas as pd
        matrix_rows = []
        for finding in gaps[:30]:
            matrix_rows.append({
                "Item": finding.get("item", "")[:60],
                "Status": finding.get("compliance_status", "Unknown"),
                "Evidence": finding.get("evidence") or finding.get("expected") or "",
            })
        if matrix_rows:
            df = pd.DataFrame(matrix_rows)
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.caption("No gap findings available.")

    st.json(parsed, expanded=False)


# ──────────────────────────────────────────────────────────────────────────────
# Main render
# ──────────────────────────────────────────────────────────────────────────────

def render() -> None:
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return

    scope_tab, suppliers_tab, single_tab = st.tabs([
        "📋 Expected scope & checklist",
        "🏢 Supplier quotes & comparison",
        "🔍 Single quote review (classic)",
    ])

    with scope_tab:
        scope_text = _render_scope_tab(project_id)

    with suppliers_tab:
        # Use scope from session state so changes in scope tab flow through
        current_scope = st.session_state.get("tender_expected_scope", "")
        _render_suppliers_tab(project_id, current_scope)

    with single_tab:
        st.caption(
            "Classic single-quote review: paste expected scope and one supplier quote, "
            "generate a compliance gap analysis."
        )
        with st.container(border=True):
            single_scope_tab, single_quote_tab = st.tabs(["Expected scope", "Supplier quote"])
            with single_scope_tab:
                expected_scope = st.text_area(
                    "Expected scope / checklist",
                    key="tender_single_scope",
                    height=240,
                    placeholder="Supply and install AHUs, FCUs, BMS points, commissioning…",
                )
            with single_quote_tab:
                supplier_quote = st.text_area(
                    "Supplier quote / tender response",
                    key="tender_single_quote",
                    height=280,
                    placeholder="Paste quote inclusions, exclusions, clarifications, and notes.",
                )

        state_key = "ai_tender_quote_compliance"
        meta_key = f"{state_key}_meta"
        with st.container(border=True):
            st.markdown("**AI: tender quote compliance**")
            st.caption(
                "Compares expected scope against quote text and drafts inclusions, "
                "exclusions, gaps, and clarification questions. Advisory only."
            )
            ready = _ai.render_ai_status(compact=True)
            if ready:
                has_draft = bool(st.session_state.get(state_key))
                col_gen, col_clear = st.columns([2, 1])
                run = col_gen.button(
                    "Regenerate review" if has_draft else "Generate quote review",
                    key=f"{state_key}_generate",
                    disabled=not expected_scope.strip() or not supplier_quote.strip(),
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
                        with st.spinner(f"Asking {_ai._active_model_name()}…"):
                            result = ai_workflow_service.tender_quote_compliance(
                                project_id,
                                _context_single(expected_scope, supplier_quote),
                                actor=config.settings.default_actor,
                            )
                    except AppError as exc:
                        st.error(exc.message)
                    except Exception as exc:  # noqa: BLE001
                        st.error(f"Unexpected AI error: {exc}")
                    else:
                        parsed = ai_workflow_service.parse_tender_quote_compliance(
                            result.content
                        )
                        st.session_state[state_key] = parsed
                        st.session_state[meta_key] = {
                            "model": result.model,
                            "audit_id": result.audit_id,
                        }
                        st.toast("Tender review draft generated.")

                parsed = st.session_state.get(state_key)
                if parsed:
                    meta = st.session_state.get(meta_key) or {}
                    if meta:
                        st.caption(
                            f"Draft only: model `{meta.get('model', '—')}` "
                            f"· audit `{meta.get('audit_id', '—')}`"
                        )
                    _render_result_single(parsed)
                else:
                    st.caption("Add both text blocks, then generate a draft review.")
