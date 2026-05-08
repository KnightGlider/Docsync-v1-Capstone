"""Tender Quote Review page — Stage 3 Gemma feature brief.

The first pass is intentionally text-first: the user pastes expected scope
and a supplier quote, Gemma returns advisory JSON, and nothing is saved.
"""

from __future__ import annotations

from html import escape
from typing import Any

import streamlit as st

from src import config
from src.domain.errors import AppError
from src.services import ai_workflow_service
from src.ui import _ai


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _render_page_header() -> None:
    st.markdown(
        """
        <div class="ds-page-head">
          <div>
            <div class="ds-page-kicker">Tender Quote Review</div>
            <h1>Commercial scope comparison cockpit</h1>
            <div class="ds-page-copy">
              Compare expected HVAC scope against supplier quote text, surface
              gaps and clarifications, and keep AI output advisory until reviewed.
            </div>
          </div>
          <div class="ds-page-meta">
            <strong>No auto-approval</strong><br/>
            The review is draft-only and never certifies, approves, saves, or
            sends commercial correspondence.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_panel_title(title: str, detail: str) -> None:
    st.markdown(
        f"""
        <div class="ds-tender-title-row">
          <div>
            <h3>{escape(title)}</h3>
            <span>{escape(detail)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _word_count(value: str) -> int:
    return len(value.split())


def _render_input_summary(expected_scope: str, supplier_quote: str) -> None:
    expected_items = max(expected_scope.count("\n") + (1 if expected_scope.strip() else 0), 0)
    quote_items = max(supplier_quote.count("\n") + (1 if supplier_quote.strip() else 0), 0)
    stats = [
        ("Expected words", str(_word_count(expected_scope)), "scope basis", False),
        ("Quote words", str(_word_count(supplier_quote)), "supplier text", False),
        ("Scope lines", str(expected_items), "review anchors", False),
        ("Quote lines", str(quote_items), "supplier anchors", False),
    ]
    html = ["<div class='ds-tender-summary'>"]
    for label, value, detail, is_risk in stats:
        tone = " risk" if is_risk else ""
        html.append(
            f"<div class='ds-tender-stat{tone}'>"
            f"<span>{escape(label)}</span>"
            f"<strong>{escape(value)}</strong>"
            f"<em>{escape(detail)}</em>"
            "</div>"
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def _context(expected_scope: str, supplier_quote: str) -> dict[str, Any]:
    return {
        "expected_scope": expected_scope[:12000],
        "supplier_quote": supplier_quote[:12000],
        "review_constraints": {
            "draft_only": True,
            "no_compliance_certification": True,
            "user_must_confirm_before_use": True,
        },
    }


def _render_result(parsed: dict[str, Any]) -> None:
    risk = parsed.get("overall_risk") or "Requires Review"
    included = parsed.get("included_items") or []
    excluded = parsed.get("excluded_items") or []
    gaps = parsed.get("gaps") or []
    questions = parsed.get("clarification_questions") or []
    risk_class = "high" if str(risk).lower() in {"high", "critical"} else "medium"
    st.markdown(
        f"""
        <div class="ds-tender-risk {risk_class}">
          <div>
            <span>Draft risk</span>
            <strong>{escape(str(risk))}</strong>
          </div>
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

    tab_included, tab_excluded, tab_gaps, tab_questions = st.tabs(
        ["Included", "Excluded", "Gaps", "Clarifications"]
    )
    with tab_included:
        if included:
            st.dataframe(included, use_container_width=True, hide_index=True)
        else:
            st.caption("No included items identified yet.")
    with tab_excluded:
        if excluded:
            st.dataframe(excluded, use_container_width=True, hide_index=True)
        else:
            st.caption("No exclusions identified yet.")
    with tab_gaps:
        if gaps:
            st.dataframe(gaps, use_container_width=True, hide_index=True)
        else:
            st.caption("No gaps identified yet.")
    with tab_questions:
        if questions:
            for question in questions:
                st.markdown(f"- {question}")
        else:
            st.caption("No clarification questions identified yet.")
    st.json(parsed, expanded=False)


def render() -> None:
    st.header("Tender Quote Review")
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return

    input_col, ai_col = st.columns([1.35, 1])
    with input_col:
        with st.container(border=True):
            _render_panel_title(
                "Review inputs",
                "Paste source text once, then use the AI rail for an advisory draft.",
            )
            scope_tab, quote_tab = st.tabs(["Expected scope", "Supplier quote"])
            with scope_tab:
                expected_scope = st.text_area(
                    "Expected scope / checklist",
                    key="tender_expected_scope",
                    height=260,
                    placeholder=(
                        "Example: supply and install AHUs, FCUs, BMS points, "
                        "commissioning, external duct insulation..."
                    ),
                )
            with quote_tab:
                supplier_quote = st.text_area(
                    "Supplier quote / tender response",
                    key="tender_supplier_quote",
                    height=300,
                    placeholder="Paste quote inclusions, exclusions, clarifications, and notes.",
                )
            _render_input_summary(expected_scope, supplier_quote)

    state_key = "ai_tender_quote_compliance"
    meta_key = f"{state_key}_meta"
    with ai_col:
        with st.container(border=True):
            _render_panel_title(
                "AI review rail",
                "Draft inclusions, exclusions, gaps, and clarification questions.",
            )
            st.markdown("**AI: tender quote compliance**")
            st.caption(
                "Compares expected scope against quote text and drafts inclusions, "
                "exclusions, gaps, and clarification questions. Advisory only."
            )
            ready = _ai.render_ai_status(compact=True)
            if not ready:
                return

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
                    with st.spinner(f"Asking {config.settings.local_ai_model}..."):
                        result = ai_workflow_service.tender_quote_compliance(
                            project_id,
                            _context(expected_scope, supplier_quote),
                            actor=config.settings.default_actor,
                        )
                except AppError as exc:
                    st.error(exc.message)
                    return
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Unexpected local AI error: {exc}")
                    return
                parsed = ai_workflow_service.parse_tender_quote_compliance(
                    result.content
                )
                st.session_state[state_key] = parsed
                st.session_state[meta_key] = {
                    "model": result.model,
                    "audit_id": result.audit_id,
                }
                st.toast(
                    "Tender review draft generated. Review before using it in "
                    "commercial correspondence."
                )

            parsed = st.session_state.get(state_key)
            if not parsed:
                st.caption(
                    "Add both text blocks, then generate a draft review. The "
                    "output remains copyable/advisory only."
                )
                return

            meta = st.session_state.get(meta_key) or {}
            if meta:
                st.caption(
                    "Draft-only AI assist recorded (no records or files saved): "
                    f"model `{meta.get('model', '—')}` · audit "
                    f"`{meta.get('audit_id', '—')}`"
                )
            _render_result(parsed)
