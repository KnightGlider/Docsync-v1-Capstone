"""Review Queue — aggregated attention items across the project."""

from __future__ import annotations

from datetime import date

import streamlit as st

from src.services import review_queue_service
from src.ui._components import empty_state, navigate_with_prefill, push_nav_origin, status_badge


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _item_id(item: dict) -> str:
    return str(item.get("item_id") or item.get("entity_id") or "")


def _item_excerpt(item: dict) -> str:
    description = (item.get("description") or "").strip()
    if description:
        return description[:200] + ("..." if len(description) > 200 else "")
    severity = (item.get("severity") or "").strip().title() or "Attention"
    category = (item.get("category") or "Item").strip()
    page = (item.get("jump_page") or "source page").strip()
    entity = _item_id(item)[:8]
    return f"{severity} {category} on {page} · ID {entity}"


def _dismissed_key(project_id: str) -> str:
    return f"_rq_dismissed_{project_id}"


def _snoozed_key(project_id: str) -> str:
    return f"_rq_snoozed_{project_id}"


def _dismiss_reasons_key(project_id: str) -> str:
    return f"_rq_dismiss_reasons_{project_id}"


def _filter_hidden_items(items: list[dict], project_id: str) -> list[dict]:
    dismissed = {
        str(item_id)
        for item_id in st.session_state.get(_dismissed_key(project_id), set())
    }
    snoozed = st.session_state.get(_snoozed_key(project_id), {})
    today = date.today()
    visible: list[dict] = []
    for item in items:
        item_id = _item_id(item)
        if not item_id:
            continue
        if item_id in dismissed:
            continue
        snooze_until = snoozed.get(item_id)
        if snooze_until:
            try:
                if date.fromisoformat(str(snooze_until)) > today:
                    continue
            except ValueError:
                pass
        visible.append(item)
    return visible


def render() -> None:
    """Render the Review Queue page."""
    project_id = _require_project()
    if not project_id:
        return

    # Page header — same HTML pattern as other pages
    st.markdown(
        """
        <section class="ds-page-head">
          <div class="ds-page-head-body">
            <div class="ds-page-icon">
                <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                    <path d="M9 11l3 3L22 4"/>
                    <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>
                </svg>
            </div>
            <div style="flex: 1; min-width: 0;">
              <div class="ds-page-kicker">Review Queue</div>
              <h1>Needs attention</h1>
              <div class="ds-page-copy">
                Open conflicts, overdue RFIs, critical defects, and past-due
                actions — all in one place. Click any row to jump straight to
                the source record.
              </div>
            </div>
          </div>
          <aside class="ds-page-meta">
            <strong>Read-only view</strong><br/>
            This page never writes records. All actions happen on the
            source page after navigation.
          </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )

    # Hydrate dismissed/snoozed state from the DB so it survives page refresh.
    # DB is the source of truth; session state adds items dismissed in this session.
    hidden = review_queue_service.get_hidden_entity_ids(project_id)
    dk = _dismissed_key(project_id)
    sk = _snoozed_key(project_id)
    dismissed = set(st.session_state.get(dk, set()))
    snoozed = dict(st.session_state.get(sk, {}))
    for entity_id, row in hidden.items():
        if row["action"] == "dismiss":
            dismissed.add(entity_id)
        elif row["action"] == "snooze" and row.get("snooze_until"):
            snoozed[entity_id] = row["snooze_until"]
    st.session_state[dk] = dismissed
    st.session_state[sk] = snoozed

    items = review_queue_service.get_attention_items(project_id)
    items = _filter_hidden_items(items, project_id)

    if not items:
        empty_state(
            "OK",
            "Nothing needs attention",
            "All RFIs, defects, actions, and equipment conflicts are clear.",
        )
        return

    triage_mode = st.checkbox(
        "Morning triage mode (bulk acknowledge)",
        key="rq_triage_mode",
    )

    st.markdown(f"**{len(items)} item(s) need attention**")

    # Group by category for readability
    rendered_ids: list[str] = []
    rendered_ids.extend(_render_group(project_id, "Conflict", items, triage_mode))
    rendered_ids.extend(_render_group(project_id, "RFI", items, triage_mode))
    rendered_ids.extend(_render_group(project_id, "Defect", items, triage_mode))
    rendered_ids.extend(_render_group(project_id, "Action", items, triage_mode))

    if triage_mode and rendered_ids:
        if st.button(
            "✅ Acknowledge selected",
            type="primary",
            key="rq_ack_selected",
        ):
            dk = _dismissed_key(project_id)
            dismissed = set(st.session_state.get(dk, set()))
            for item_id in rendered_ids:
                if st.session_state.get(f"rq_sel_{item_id}"):
                    dismissed.add(item_id)
                    review_queue_service.dismiss_item(project_id, item_id)
            st.session_state[dk] = dismissed
            st.rerun()


def _render_group(
    project_id: str,
    category: str,
    all_items: list[dict],
    triage_mode: bool,
) -> list[str]:
    """Render a grouped section for one category of attention items."""
    group = [i for i in all_items if i["category"] == category]
    if not group:
        return []

    st.subheader(f"{category}s ({len(group)})")
    rendered_ids: list[str] = []
    for item in group:
        item_id = _item_id(item)
        rendered_ids.append(item_id)
        with st.container(border=True):
            if triage_mode:
                col_sel, col_badge, col_title, col_action = st.columns(
                    [0.35, 1, 5, 3.6]
                )
                with col_sel:
                    st.checkbox("Select", key=f"rq_sel_{item_id}", label_visibility="collapsed")
            else:
                col_badge, col_title, col_action = st.columns([1, 5, 3.25])
            with col_badge:
                sev = item["severity"]
                kind = {
                    "critical": "critical",
                    "high": "warning",
                    "medium": "info",
                    "low": "muted",
                }.get(sev, "info")
                status_badge(sev.title(), kind)
            col_title.write(item["title"])
            if item.get("inclusion_rule"):
                col_title.caption(f"💡 {item['inclusion_rule']}")
            elif _item_excerpt(item):
                col_title.caption(_item_excerpt(item))
            with col_action:
                action_cols = st.columns(3)
                if action_cols[0].button(
                    f"Go to {category}",
                    key=f"rq_jump_{item_id}",
                    use_container_width=True,
                ):
                    _prefill_key = {
                        "RFI": "rfis_prefill",
                        "Defect": "defects_prefill",
                        "Action": "actions_prefill",
                        "Conflict": "eqdoc_prefill",
                    }.get(category, "rfis_prefill")
                    # Send entity_id so destination page can pre-select the exact record.
                    # status_filter="All" ensures the record is visible regardless of
                    # the page's current filter setting.
                    if category == "Conflict":
                        _prefill_data: dict = {"equipment_tag": item["entity_id"]}
                    else:
                        _prefill_data = {"entity_id": item["entity_id"]}
                        if category in ("RFI", "Defect"):
                            _prefill_data["status_filter"] = "All"
                    push_nav_origin("Review Queue", "Review Queue", None, None)
                    navigate_with_prefill(item["jump_page"], _prefill_key, _prefill_data)
                with action_cols[1]:
                    with st.popover("Dismiss"):
                        reason = st.text_input(
                            "Reason (optional)",
                            key=f"dismiss_reason_{item_id}",
                        )
                        if st.button(
                            "Confirm dismiss",
                            key=f"dismiss_confirm_{item_id}",
                            type="primary",
                            use_container_width=True,
                        ):
                            # Persist to DB so dismiss survives browser refresh
                            review_queue_service.dismiss_item(
                                project_id, item_id, reason=reason.strip() or None
                            )
                            # Update session state immediately so the item disappears
                            # on the very next render without waiting for DB hydration.
                            dk = _dismissed_key(project_id)
                            dismissed = set(st.session_state.get(dk, set()))
                            dismissed.add(item_id)
                            st.session_state[dk] = dismissed
                            rk = _dismiss_reasons_key(project_id)
                            reasons = dict(st.session_state.get(rk, {}))
                            reasons[item_id] = reason.strip()
                            st.session_state[rk] = reasons
                            st.rerun()
                with action_cols[2]:
                    with st.popover("Snooze"):
                        snooze_until = st.date_input(
                            "Snooze until",
                            key=f"snooze_{item_id}",
                        )
                        if st.button(
                            "Snooze",
                            key=f"snooze_confirm_{item_id}",
                            type="primary",
                            use_container_width=True,
                        ):
                            sk = _snoozed_key(project_id)
                            snoozed = dict(st.session_state.get(sk, {}))
                            snoozed[item_id] = snooze_until.isoformat()
                            st.session_state[sk] = snoozed
                            # Persist to DB so snooze survives browser refresh
                            review_queue_service.snooze_item(
                                project_id, item_id, snooze_until.isoformat()
                            )
                            st.rerun()
    return rendered_ids
