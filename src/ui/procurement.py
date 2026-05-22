"""Procurement Planner page — UI/UX §5.6.

Workflow:
  1. Items grid — st.data_editor for procurement items (add/edit/remove rows).
  2. Events grid — same shape for user-supplied inflows/outflows.
  3. Optional analysis-window picker (defaults to auto-derive from event dates).
  4. Run plan → calls `procurement_service.plan(...)`.
  5. Results panel:
       - Per-item risk table (order-by date, risk badge, mitigation prompt).
       - Cashflow chart (per-day balance) via plotly.
       - Negative-window banner with shortfall + duration.

State lives transiently in `st.session_state['proc_*']`. Nothing is persisted
beyond the audit row recorded by the service. Cashflow figures render with
the AUD footer required by HVAC Domain Enhancements §11.
"""

from __future__ import annotations

from datetime import date, timedelta
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import config
from src.domain.errors import AppError
from src.domain.models import (
    CashflowEvent,
    ProcurementItem,
    ProcurementPlanRequest,
    ProcurementPlanResult,
)
from src.infrastructure.fmt import fmt_date_au, fmt_money_au
from src.services import ai_workflow_service, audit_service, procurement_service
from src.ui import _ai

_DEFAULT_ITEM = {
    "item_name": "AHU-L03-01",
    "lead_days": 28,
    "need_date": date.today() + timedelta(days=60),
    "deposit_pct": 30.0,
    "delivery_pct": 70.0,
    "buffer_days": 7,
    "total_cost": 50_000.0,
}

_DEFAULT_EVENT = {
    "event_date": date.today(),
    "amount": 0.0,
    "type": "inflow",
    "note": "",
}

_FOOTER = (
    "AUD all figures · business days exclude weekends "
    "(NSW public-holiday calendar planned for P2)."
)


def _result_from_audit_payload(payload: dict | None) -> ProcurementPlanResult | None:
    if not payload:
        return None
    if not {"items", "cashflow_series", "negative_windows"} <= payload.keys():
        return None
    return ProcurementPlanResult.model_validate(payload)


def _try_load_last_plan(project_id: str) -> None:
    """Hydrate the result board from the most recent full procurement audit row."""
    key = f"proc_last_result_{project_id}"
    if st.session_state.get(key):
        return
    events = audit_service.list_events(
        project_id=project_id,
        event_types=["procurement_plan"],
        limit=1,
    )
    if not events:
        return
    result = _result_from_audit_payload(events[0].payload)
    if result is not None:
        st.session_state[key] = result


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
                    <rect x="3" y="5" width="18" height="16" rx="2"/>
                    <path d="M3 9h18"/>
                    <path d="M8 5V3M16 5V3"/>
                    <circle cx="12" cy="15" r="2.5"/>
                    <path d="M12 12.5V11M12 19v-1.5M9.5 15H8M16 15h-1.5" stroke-width="1.3"/>
                </svg>
            </div>
            <div style="flex: 1; min-width: 0;">
              <div class="ds-page-kicker">Procurement Planner</div>
              <h1>Cashflow-aware procurement board</h1>
              <div class="ds-page-copy">
                Model lead times, supplier deposits, delivery claims, and cash events
                in one review surface before committing to a procurement sequence.
              </div>
            </div>
          </div>
          <aside class="ds-page-meta">
            <strong>Draft-only AI rail</strong><br/>
            Planner results are computed locally; mitigations are generated only
            after human review.
          </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_stepper(active_index: int) -> None:
    steps = ["Procurement items", "Cashflow events", "Analysis window", "Mitigation"]
    html = ["<div class='ds-stepper ds-proc-stepper'>"]
    for index, label in enumerate(steps, start=1):
        state = "active" if index == active_index else "done" if index < active_index else ""
        html.append(
            f"<div class='ds-step {state}'>"
            f"<span class='ds-step-index'>{index}</span>"
            f"<span class='ds-step-label'>{escape(label)}</span>"
            "</div>"
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def _render_workbench_title(title: str, detail: str) -> None:
    st.markdown(
        f"""
        <div class="ds-proc-title-row">
          <div>
            <h3>{escape(title)}</h3>
            <span>{escape(detail)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _items_editor() -> list[ProcurementItem]:
    _render_workbench_title(
        "Procurement items",
        "Lead time, need date, split payments, and buffer controls.",
    )
    items_df: pd.DataFrame = st.session_state.get("proc_items_df")
    if items_df is None:
        items_df = pd.DataFrame([_DEFAULT_ITEM])
    edited = st.data_editor(
        items_df,
        num_rows="dynamic",
        use_container_width=True,
        column_config={
            "item_name": st.column_config.TextColumn("Item", required=True),
            "lead_days": st.column_config.NumberColumn(
                "Lead (cal days)", min_value=0, max_value=365, step=1
            ),
            "need_date": st.column_config.DateColumn("Need date", format="DD/MM/YYYY"),
            "deposit_pct": st.column_config.NumberColumn(
                "Deposit %", min_value=0.0, max_value=100.0, step=1.0
            ),
            "delivery_pct": st.column_config.NumberColumn(
                "Delivery %", min_value=0.0, max_value=100.0, step=1.0
            ),
            "buffer_days": st.column_config.NumberColumn(
                "Buffer (BD)", min_value=0, max_value=90, step=1
            ),
            "total_cost": st.column_config.NumberColumn(
                "Total cost ($)", min_value=0.0, step=1000.0, format="$%.2f"
            ),
        },
        key="proc_items_editor",
    )
    st.session_state["proc_items_df"] = edited

    out: list[ProcurementItem] = []
    for _, row in edited.iterrows():
        if not row.get("item_name") or pd.isna(row.get("item_name")):
            continue
        need_date_raw = row.get("need_date")
        if need_date_raw is None or (
            not isinstance(need_date_raw, date) and pd.isna(need_date_raw)
        ):
            st.warning(
                f"Row '{row.get('item_name')}': need_date is required — row skipped."
            )
            continue
        try:
            out.append(
                ProcurementItem(
                    item_name=str(row["item_name"]).strip(),
                    lead_days=int(row.get("lead_days") or 0),
                    need_date=need_date_raw
                    if isinstance(need_date_raw, date)
                    else pd.to_datetime(need_date_raw).date(),
                    deposit_pct=float(row.get("deposit_pct") or 0),
                    delivery_pct=float(row.get("delivery_pct") or 0),
                    buffer_days=int(row.get("buffer_days") or 0),
                    total_cost=float(row.get("total_cost") or 0),
                )
            )
        except Exception as exc:  # noqa: BLE001
            st.warning(f"Skipping invalid row '{row.get('item_name')}': {exc}")
    return out


def _events_editor() -> list[CashflowEvent]:
    _render_workbench_title(
        "Cashflow events",
        "Progress claims, committed costs, and other inflow/outflow assumptions.",
    )
    df: pd.DataFrame = st.session_state.get("proc_events_df")
    if df is None:
        df = pd.DataFrame([_DEFAULT_EVENT])
    edited = st.data_editor(
        df,
        num_rows="dynamic",
        use_container_width=True,
        column_config={
            "event_date": st.column_config.DateColumn(
                "Date", format="DD/MM/YYYY", required=True
            ),
            "amount": st.column_config.NumberColumn(
                "Amount ($)", min_value=0.0, step=500.0, format="$%.2f"
            ),
            "type": st.column_config.SelectboxColumn(
                "Type", options=["inflow", "outflow"], required=True
            ),
            "note": st.column_config.TextColumn("Note"),
        },
        key="proc_events_editor",
    )
    st.session_state["proc_events_df"] = edited

    out: list[CashflowEvent] = []
    for _, row in edited.iterrows():
        if pd.isna(row.get("event_date")) or pd.isna(row.get("amount")):
            continue
        try:
            out.append(
                CashflowEvent(
                    event_date=row["event_date"]
                    if isinstance(row.get("event_date"), date)
                    else pd.to_datetime(row["event_date"]).date(),
                    amount=float(row.get("amount") or 0),
                    type=row.get("type") or "inflow",
                    note=str(row.get("note") or "") or None,
                )
            )
        except Exception as exc:  # noqa: BLE001
            st.warning(f"Skipping invalid event row: {exc}")
    return out


def _window_picker() -> tuple[date | None, date | None]:
    _render_workbench_title(
        "Analysis window",
        "Leave unconstrained to auto-derive from item and event dates.",
    )
    col_a, col_b = st.columns(2)
    use_window = col_a.checkbox(
        "Constrain analysis window", value=False, key="proc_use_window"
    )
    if not use_window:
        return None, None
    today = date.today()
    start = col_a.date_input(
        "Window start",
        value=today - timedelta(days=30),
        format="DD/MM/YYYY",
        key="proc_w_start",
    )
    end = col_b.date_input(
        "Window end",
        value=today + timedelta(days=120),
        format="DD/MM/YYYY",
        key="proc_w_end",
    )
    if start > end:
        st.error("Window start must be on or before window end.")
        return None, None
    return start, end


def _render_items_table(result_items) -> None:
    rows = []
    for r in result_items:
        rows.append(
            {
                "Item": r.item_name,
                "Order by": fmt_date_au(r.order_by_date),
                "Deposit": fmt_money_au(r.deposit_outflow["amount"]),
                "Delivery": fmt_money_au(r.delivery_outflow["amount"]),
                "Status": "At Risk" if r.risk_flag else "On Track",
                "Notes": r.risk_reason or "",
            }
        )
    st.dataframe(
        pd.DataFrame(rows),
        use_container_width=True,
        hide_index=True,
        column_config={
            "Order by": st.column_config.TextColumn(
                "Order by",
                help="Based on: Need date - Lead time (calendar) - Buffer (business)."
            ),
            "Notes": st.column_config.TextColumn(
                "Notes",
                help="Risk explanation and mitigation context. Hover or expand below for full text.",
                width="large",
            ),
        },
    )
    # Streamlit truncates long cells in the table view; surface full risk notes
    # for at-risk items so the mitigation context is never lost (test report N-02).
    at_risk = [r for r in result_items if r.risk_flag and r.risk_reason]
    if at_risk:
        with st.expander(f"Full risk notes ({len(at_risk)} at-risk item(s))"):
            for r in at_risk:
                st.markdown(f"**{r.item_name}**")
                st.write(r.risk_reason)
                if getattr(r, "mitigation_prompt", None):
                    st.caption(f"Mitigation: {r.mitigation_prompt}")

    # Build a lookup for lead_days, buffer_days, need_date from the input table
    items_df = st.session_state.get("proc_items_df")
    items_lookup = {}
    if items_df is not None:
        for _, row in items_df.iterrows():
            name = str(row.get("item_name", "")).strip()
            if name:
                items_lookup[name] = {
                    "lead_days": row.get("lead_days", 0),
                    "buffer_days": row.get("buffer_days", 0),
                    "need_date": row.get("need_date"),
                }

    with st.expander("ℹ️ How order-by dates are calculated"):
        for item in result_items:
            lookup = items_lookup.get(item.item_name, {})
            lead_val = lookup.get("lead_days", "?")
            buffer_val = lookup.get("buffer_days", "?")
            need_val = lookup.get("need_date")
            
            if not need_val:
                delivery_date_str = item.delivery_outflow.get("date")
                if delivery_date_str:
                    try:
                        need_val = date.fromisoformat(delivery_date_str)
                    except ValueError:
                        pass
            
            need_str = fmt_date_au(need_val) if need_val else "N/A"
            order_by_str = fmt_date_au(item.order_by_date) if getattr(item, "order_by_date", None) else "N/A"
            st.write(f"**{item.item_name}** — Order by: **{order_by_str}**")
            st.caption(
                f"Based on: Need date {need_str} - Lead time {lead_val}d - Buffer {buffer_val}d. "
                f"Lead = calendar days; Buffer = business days."
            )



def _render_chart(series: list[dict]) -> None:
    if not series:
        return
    df = pd.DataFrame(series)
    df["date"] = pd.to_datetime(df["date"])
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df["date"],
            y=df["balance"],
            mode="lines",
            line=dict(color="#2C74A7", width=3),
            fill="tozeroy",
            fillcolor="rgba(44,116,167,.10)",
            name="Balance",
        )
    )
    fig.add_hline(y=0, line_dash="dot", line_color="#C74735")
    fig.update_layout(
        height=260,
        margin=dict(l=10, r=10, t=18, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(255,255,255,.82)",
        font=dict(color="#12324A", size=12),
        xaxis_title=None,
        yaxis_title="Cumulative balance (AUD)",
        hovermode="x unified",
        showlegend=False,
    )
    fig.update_xaxes(gridcolor="rgba(217,224,231,.70)")
    fig.update_yaxes(gridcolor="rgba(217,224,231,.70)", zeroline=False)
    st.plotly_chart(fig, use_container_width=True)


def _render_negative_windows(windows, project_id: str) -> None:
    if not windows:
        st.success("No cash-negative windows detected.")
        return
    st.warning(f"{len(windows)} cash-negative window(s) detected:")
    for i, w in enumerate(windows):
        start_val = getattr(w, "start", None) or w.get("start")
        end_val = getattr(w, "end", None) or w.get("end")
        duration = getattr(w, "duration_days", None) or w.get("duration_days")
        shortfall = getattr(w, "max_shortfall", None) or w.get("max_shortfall")
        
        st.markdown(
            f"- **{fmt_date_au(start_val)} → {fmt_date_au(end_val)}** · "
            f"{duration} day(s) · "
            f"max shortfall **{fmt_money_au(shortfall)}**"
        )
        if st.button(f"➕ Create action for this window", key=f"proc_action_{i}"):
            from src.services import action_service
            from src.domain.models import ActionCreate
            from src import config
            action_service.create(
                project_id,
                ActionCreate(
                    title=f"Procurement risk: cash shortfall window",
                    description=(
                        f"Negative cash window detected from {fmt_date_au(start_val)} "
                        f"to {fmt_date_au(end_val)}. Max shortfall: {fmt_money_au(shortfall)}."
                    ),
                    priority="High",
                ),
                actor=config.settings.default_actor,
            )
            st.success("Action created.")


def _min_balance(series: list[dict]) -> float:
    balances = [float(point.get("balance") or 0) for point in series]
    return min(balances) if balances else 0.0


def _render_result_summary(result) -> None:
    flagged = sum(1 for item in result.items if item.risk_flag)
    negative_days = sum(window.duration_days for window in result.negative_windows)
    min_balance = _min_balance(result.cashflow_series)
    stats = [
        ("Items", str(len(result.items)), "planned", False),
        ("At risk", str(flagged), "order windows", flagged > 0),
        ("Min balance", fmt_money_au(min_balance), "lowest point", min_balance < 0),
        ("Negative days", str(negative_days), "cash window", negative_days > 0),
    ]
    html = ["<div class='ds-proc-summary'>"]
    for label, value, detail, is_risk in stats:
        tone = " risk" if is_risk else ""
        html.append(
            f"<div class='ds-proc-stat{tone}'>"
            f"<span>{escape(label)}</span>"
            f"<strong>{escape(value)}</strong>"
            f"<em>{escape(detail)}</em>"
            "</div>"
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)

    with st.expander("📋 Copy lookahead for site meeting / email", expanded=False):
        lines = ["**Procurement Lookahead**", ""]
        for item in result.items[:20]:
            name = getattr(item, "item_name", "") or getattr(item, "description", "")
            order_by = fmt_date_au(item.order_by_date) if getattr(item, "order_by_date", None) else ""
            need = fmt_date_au(item.need_date) if getattr(item, "need_date", None) else ""
            lines.append(f"• {name} — Order by: {order_by} — Need: {need}")
        st.code("\n".join(lines), language=None)


def _result_context(result) -> dict:
    return (
        result.model_dump(mode="json")
        if hasattr(result, "model_dump")
        else {
            "items": result.items,
            "cashflow_series": result.cashflow_series,
            "negative_windows": result.negative_windows,
        }
    )


def render() -> None:
    _render_page_header()
    project_id = _require_project()
    if not project_id:
        return
    _try_load_last_plan(project_id)
    show_results = st.session_state.get("proc_show_results", False)
    last_result = st.session_state.get(f"proc_last_result_{project_id}")

    _render_stepper(1)

    if last_result and not show_results:
        st.info(
            "A procurement plan was run this session. You can restore it without "
            "re-entering items."
        )
        if st.button("↩ Restore last plan", key="proc_restore_btn"):
            st.session_state["proc_show_results"] = True
            st.rerun()

    if not show_results:
        with st.container(border=True):
            st.markdown(
                """
                <div class="ds-proc-workbench-head">
                  <div>
                    <h3>Planner inputs</h3>
                    <span>Tabs keep the working surface dense without burying controls.</span>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            tab_items, tab_events, tab_window = st.tabs(
                ["Procurement items", "Cashflow events", "Analysis window"]
            )
            with tab_items:
                items = _items_editor()
            with tab_events:
                events = _events_editor()
            with tab_window:
                window_start, window_end = _window_picker()

        if not items and not events:
            st.info(
                "Add at least one procurement item or cashflow event to run a plan.",
                icon="📦",
            )
            return

        run_col, context_col = st.columns([1, 3])
        run_clicked = run_col.button(
            "Run plan",
            type="primary",
            key="proc_run",
            use_container_width=True,
        )
        context_col.caption(_FOOTER)

        if run_clicked:
            try:
                result = procurement_service.plan(
                    project_id,
                    ProcurementPlanRequest(
                        items=items,
                        cashflow_events=events,
                        window_start=window_start,
                        window_end=window_end,
                    ),
                    actor=config.settings.default_actor,
                )
            except AppError as exc:
                st.error(exc.message)
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected error: {exc}")
                return

            st.session_state[f"proc_last_result_{project_id}"] = result

    result = st.session_state.get(f"proc_last_result_{project_id}")
    if result is None:
        st.markdown(
            """
            <div class="ds-empty-command">
              <strong>Ready for first procurement run.</strong><br/>
              The result board will show order-by dates, cashflow trajectory,
              risk windows, and a draft-only mitigation rail after Run plan.
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    st.markdown("### Results")
    _render_result_summary(result)
    left, right = st.columns([1.55, 1])
    with left:
        with st.container(border=True):
            st.markdown(
                """
                <div class="ds-proc-result-title">
                  <h3>Procurement item risk</h3>
                  <span>Order-by dates and payment splits from the latest plan.</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if result.items:
                show_late_only = st.checkbox("Show only late items", key="proc_late_only")
                result_items = list(result.items)
                if show_late_only:
                    today = date.today()
                    result_items = [
                        i for i in result_items 
                        if getattr(i, "order_by_date", None) and (
                            i.order_by_date if isinstance(i.order_by_date, date) else pd.to_datetime(i.order_by_date).date()
                        ) < today
                    ]
                _render_items_table(result_items)
        with st.container(border=True):
            st.markdown(
                """
                <div class="ds-proc-result-title">
                  <h3>Cashflow window</h3>
                  <span>Chart reveal follows cumulative AUD balance.</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            _render_negative_windows(result.negative_windows, project_id)
            if result.cashflow_series:
                _render_chart(result.cashflow_series)
    with right:
        with st.container(border=True):
            st.markdown(
                """
                <div class="ds-proc-result-title">
                  <h3>AI mitigation rail</h3>
                  <span>Secondary advice, never an auto-save path.</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if result.negative_windows:
                _ai.render_ai_draft(
                    project_id=project_id,
                    task=ai_workflow_service.AiWorkflowTask.PROCUREMENT_MITIGATION,
                    context=_result_context(result),
                    key=f"ai_procurement_{result.plan_id}",
                    title="AI: cashflow mitigation plan",
                    output_label="Editable mitigation draft",
                    helper_text=(
                        "Drafts mitigations for the negative-cash windows above using "
                        "the canonical levers (later deposit, earlier progress claim, "
                        "extra buffer days). Saving still happens through Run plan."
                    ),
                )
            else:
                st.success("AI mitigation is not needed while the plan has no negative cash window.")
    st.caption(f"Plan id: `{result.plan_id}`")

    with st.expander("📋 Copy plan as formatted text"):
        from datetime import date as _d
        lines = [f"## Procurement Plan — {_d.today().strftime('%d/%m/%Y')}"]
        for item in result.items:
            order_by = fmt_date_au(item.order_by_date) if item.order_by_date else "?"
            deposit_amt = item.deposit_outflow.get("amount", 0) if isinstance(item.deposit_outflow, dict) else 0
            delivery_amt = item.delivery_outflow.get("amount", 0) if isinstance(item.delivery_outflow, dict) else 0
            total = deposit_amt + delivery_amt
            risk = " [AT RISK]" if item.risk_flag else ""
            lines.append(
                f"• {item.item_name}: order by {order_by}, "
                f"deposit ${deposit_amt:,.0f}, delivery ${delivery_amt:,.0f}, "
                f"total ${total:,.0f}{risk}"
            )
        plan_text = "\n".join(lines)
        st.text_area(
            "Plan text (select all → copy)",
            value=plan_text,
            height=250,
            key="proc_copy_ta",
        )
        st.caption("Select all text above and copy (Ctrl+A, Ctrl+C)")
