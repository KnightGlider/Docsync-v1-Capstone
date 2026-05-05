"""Tender Quote Review page — Stage 3 Gemma feature brief.

The first pass is intentionally text-first: the user pastes expected scope
and a supplier quote, Gemma returns advisory JSON, and nothing is saved.
"""

from __future__ import annotations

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
    st.metric("Draft tender risk", risk)
    if parsed.get("summary"):
        st.write(parsed["summary"])

    included = parsed.get("included_items") or []
    excluded = parsed.get("excluded_items") or []
    gaps = parsed.get("gaps") or []
    questions = parsed.get("clarification_questions") or []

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
    project_id = _require_project()
    if not project_id:
        return

    st.caption(
        "Paste expected HVAC scope and supplier quote text. Gemma drafts a "
        "compliance-style review for human checking; it does not certify, "
        "approve, save, or send anything."
    )
    expected_scope = st.text_area(
        "Expected scope / checklist",
        key="tender_expected_scope",
        height=180,
        placeholder=(
            "Example: supply and install AHUs, FCUs, BMS points, commissioning, "
            "external duct insulation..."
        ),
    )
    supplier_quote = st.text_area(
        "Supplier quote / tender response",
        key="tender_supplier_quote",
        height=220,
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
                st.error(f"{exc.code}: {exc.message}")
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
