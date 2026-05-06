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

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import config
from src.domain.errors import AppError
from src.domain.models import (
    CashflowEvent,
    ProcurementItem,
    ProcurementPlanRequest,
)
from src.infrastructure.fmt import fmt_date_au, fmt_money_au
from src.services import ai_workflow_service, procurement_service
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


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _items_editor() -> list[ProcurementItem]:
    st.markdown("### Step 1 — Procurement items")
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
        try:
            out.append(
                ProcurementItem(
                    item_name=str(row["item_name"]).strip(),
                    lead_days=int(row.get("lead_days") or 0),
                    need_date=row["need_date"]
                    if isinstance(row.get("need_date"), date)
                    else pd.to_datetime(row["need_date"]).date(),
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
    st.markdown("### Step 2 — Cashflow events (inflows/outflows)")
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
    st.markdown("### Step 3 — Analysis window (optional)")
    st.caption(
        "Leave blank to auto-derive from the earliest and latest event date "
        "(includes synthetic deposit/delivery dates from items)."
    )
    col_a, col_b = st.columns(2)
    use_window = col_a.checkbox(
        "Constrain analysis window", value=False, key="proc_use_window"
    )
    if not use_window:
        return None, None
    today = date.today()
    start = col_a.date_input(
        "Window start", value=today - timedelta(days=30), key="proc_w_start"
    )
    end = col_b.date_input(
        "Window end", value=today + timedelta(days=120), key="proc_w_end"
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
                "Risk": "⚠️ Flagged" if r.risk_flag else "✅ OK",
                "Notes": r.risk_reason or "",
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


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
            line=dict(color="#1C3C62", width=2),
            name="Balance",
        )
    )
    fig.add_hline(y=0, line_dash="dot", line_color="#C0392B")
    fig.update_layout(
        height=300,
        margin=dict(l=10, r=10, t=10, b=10),
        xaxis_title=None,
        yaxis_title="Cumulative balance (AUD)",
        hovermode="x unified",
    )
    st.plotly_chart(fig, use_container_width=True)


def _render_negative_windows(windows) -> None:
    if not windows:
        st.success("✅ No cash-negative windows detected.")
        return
    st.warning(
        f"⚠️ {len(windows)} cash-negative window(s) detected:"
    )
    for w in windows:
        st.markdown(
            f"- **{fmt_date_au(w.start)} → {fmt_date_au(w.end)}** · "
            f"{w.duration_days} day(s) · "
            f"max shortfall **{fmt_money_au(w.max_shortfall)}**"
        )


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
    st.header("Procurement Planner")
    project_id = _require_project()
    if not project_id:
        return

    items = _items_editor()
    st.divider()
    events = _events_editor()
    st.divider()
    window_start, window_end = _window_picker()
    st.divider()

    if not items and not events:
        st.info(
            "Add at least one procurement item or cashflow event to run a plan.",
            icon="📦",
        )
        return

    if st.button("Run plan", type="primary", key="proc_run"):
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
            st.error(f"{exc.code}: {exc.message}")
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Unexpected error: {exc}")
            return

        st.session_state[f"proc_last_result_{project_id}"] = result

    result = st.session_state.get(f"proc_last_result_{project_id}")
    if result is None:
        return

    st.markdown("### Results")
    if result.items:
        _render_items_table(result.items)
    _render_negative_windows(result.negative_windows)
    if result.cashflow_series:
        _render_chart(result.cashflow_series)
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
    st.caption(_FOOTER)
    st.caption(f"Plan id: `{result.plan_id}`")
