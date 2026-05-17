"""Procurement planner — FR-8.

Signature per API Contract §7:
    plan(project_id, req: ProcurementPlanRequest, actor) -> ProcurementPlanResult

Sequence (Architecture §8 + SRS §5):
  1. Validate project + each item (Pydantic does most; service checks the
     non-empty-name rule because Pydantic only enforces type, not whitespace).
  2. For every item:
       - order_by_date  = need_date − lead_days (calendar) − buffer_days (BD)
       - deposit_outflow_amount  = total_cost × deposit_pct  / 100  (FR-8.7)
       - delivery_outflow_amount = total_cost × delivery_pct / 100
  3. Combine events: user-supplied cashflow_events + synthetic deposit/delivery
     outflows for each item. Inflows are positive amounts; outflows negative.
  4. Determine the analysis window: explicit (window_start / window_end) or
     auto-derived from min/max event date.
  5. Build a per-day cumulative balance series across the window (FR-8.4).
  6. Detect every consecutive run of days where balance < 0 — record
     start, end, duration, and the most negative balance hit (FR-8.5).
  7. For each item, set ``risk_flag`` if either of its outflow dates falls
     inside any negative window; attach a plain-English mitigation prompt
     (FR-8.6).
  8. Surface validation warnings on items:
       - VR-P-Proc3: deposit_pct + delivery_pct should equal 100 (±0.1).
       - VR-P-Proc4: order_by_date more than 365 days in the past.
  9. Audit one ``procurement_plan`` event with the input/output summary.

Persistence note (flagged for reviewer)
---------------------------------------
This MVP keeps ``plan()`` purely computational — it does NOT write to
``procurement_items`` or ``cashflow_events`` tables. The schema declares
those tables for a future P2 CRUD surface (add/edit/remove items + events
via dedicated endpoints not yet specified in API §5). The full input and
output of every plan run is preserved in the audit row's payload, which
satisfies FR-9.1 + NFR-9 (auditability) without the duplicate-row problem
that would arise from inserting on every re-run.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from src.domain.enums import EventType
from src.domain.errors import NotFoundError, ValidationError
from src.domain.ids import new_id
from src.domain.models import (
    CashflowEvent,
    NegativeWindow,
    ProcurementItem,
    ProcurementItemResult,
    ProcurementPlanRequest,
    ProcurementPlanResult,
)
from src.infrastructure.business_calendar import order_by_date as compute_order_by
from src.infrastructure.logging_utils import get_logger, new_correlation_id
from src.persistence.db import get_conn
from src.persistence.repositories import projects_get
from src.services import audit_service

log = get_logger(__name__)

_PCT_SUM_TOLERANCE = 0.1
_ORDER_BY_PAST_LIMIT_DAYS = 365


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _today_utc() -> date:
    return datetime.now(UTC).date()


def _validate_items(items: list[ProcurementItem]) -> None:
    """Catch validation rules Pydantic doesn't (whitespace-only names, duplicates)."""
    seen_names: set[str] = set()
    for i, item in enumerate(items):
        if not item.item_name or not item.item_name.strip():
            raise ValidationError(
                f"Item #{i + 1}: item_name must not be blank.",
                {"field": "item_name", "index": i},
            )
        name_lower = item.item_name.strip().lower()
        if name_lower in seen_names:
            raise ValidationError(
                f"Item #{i + 1}: Duplicate item name {item.item_name.strip()!r}.",
                {"field": "item_name", "index": i},
            )
        seen_names.add(name_lower)


def _signed_amount(event: CashflowEvent) -> float:
    """User-supplied amounts are positive magnitudes; sign by type."""
    sign = 1.0 if event.type == "inflow" else -1.0
    return sign * float(event.amount)


def _build_synthetic_events(item: ProcurementItem) -> tuple[dict, dict]:
    """Return (deposit_outflow, delivery_outflow) dicts for one item.

    Both are stored as negative ``amount`` floats so they slot directly into
    the cashflow series alongside user events.
    """
    obd = compute_order_by(item.need_date, item.lead_days, item.buffer_days)
    deposit_amt = -float(item.total_cost) * (item.deposit_pct / 100.0)
    delivery_amt = -float(item.total_cost) * (item.delivery_pct / 100.0)
    deposit = {
        "date": obd.isoformat(),
        "amount": round(deposit_amt, 2),
        "item": item.item_name,
        "kind": "deposit",
    }
    delivery = {
        "date": item.need_date.isoformat(),
        "amount": round(delivery_amt, 2),
        "item": item.item_name,
        "kind": "delivery",
    }
    return deposit, delivery


def _resolve_window(
    req: ProcurementPlanRequest, all_event_dates: list[date]
) -> tuple[date, date] | None:
    """Resolve (start, end) for the cashflow series.

    Explicit window beats auto-derive. If neither is available (no items, no
    events), return None so callers can short-circuit.
    """
    if req.window_start is not None and req.window_end is not None:
        return req.window_start, req.window_end
    if not all_event_dates:
        return None
    return min(all_event_dates), max(all_event_dates)


def _build_balance_series(
    window_start: date,
    window_end: date,
    daily_deltas: dict[date, float],
) -> list[dict]:
    """Cumulative balance per day across the inclusive window."""
    series: list[dict] = []
    balance = 0.0
    cur = window_start
    while cur <= window_end:
        balance += daily_deltas.get(cur, 0.0)
        series.append({"date": cur.isoformat(), "balance": round(balance, 2)})
        cur += timedelta(days=1)
    return series


def _detect_negative_windows(series: list[dict]) -> list[NegativeWindow]:
    """Return one NegativeWindow per consecutive run where balance < 0."""
    windows: list[NegativeWindow] = []
    run_start: date | None = None
    run_min: float = 0.0
    run_end: date | None = None

    for row in series:
        bal = row["balance"]
        d = date.fromisoformat(row["date"])
        if bal < 0:
            if run_start is None:
                run_start = d
                run_min = bal
            else:
                run_min = min(run_min, bal)
            run_end = d
        else:
            if run_start is not None and run_end is not None:
                windows.append(
                    NegativeWindow(
                        start=run_start,
                        end=run_end,
                        duration_days=(run_end - run_start).days + 1,
                        max_shortfall=round(run_min, 2),
                    )
                )
                run_start = None
                run_end = None
                run_min = 0.0
    # close trailing run
    if run_start is not None and run_end is not None:
        windows.append(
            NegativeWindow(
                start=run_start,
                end=run_end,
                duration_days=(run_end - run_start).days + 1,
                max_shortfall=round(run_min, 2),
            )
        )
    return windows


def _outflow_in_any_window(
    outflow_date: date, windows: list[NegativeWindow]
) -> NegativeWindow | None:
    for w in windows:
        if w.start <= outflow_date <= w.end:
            return w
    return None


def _mitigation_prompt(
    kind: str, outflow_date: date, hit: NegativeWindow
) -> str:
    """Plain-English suggestion. FR-8.6 example: 'Consider deferring deposit by N days.'"""
    days_to_recovery = (hit.end - outflow_date).days + 1
    suggestion_days = max(7, days_to_recovery)
    if kind == "deposit":
        return (
            f"Consider deferring the deposit by {suggestion_days} days, "
            f"or bringing forward an inflow of "
            f"${abs(hit.max_shortfall):,.0f} before {outflow_date.isoformat()}."
        )
    return (
        f"Delivery payment lands inside a cash-negative window "
        f"({hit.start.isoformat()} → {hit.end.isoformat()}). "
        f"Confirm progress claim or financing of "
        f"${abs(hit.max_shortfall):,.0f} is in place by then."
    )


def _validate_warnings(item: ProcurementItem, obd: date, today: date) -> str | None:
    """Surface VR-P-Proc3 and VR-P-Proc4 warnings as a single string, or None."""
    warnings: list[str] = []
    pct_sum = item.deposit_pct + item.delivery_pct
    if abs(pct_sum - 100.0) > _PCT_SUM_TOLERANCE:
        warnings.append(
            f"deposit_pct + delivery_pct = {pct_sum:.2f}, expected 100 ±0.1."
        )
    if (today - obd).days > _ORDER_BY_PAST_LIMIT_DAYS:
        warnings.append(
            f"order_by_date {obd.isoformat()} is more than 365 days in the past."
        )
    return " ".join(warnings) if warnings else None


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------


def plan(
    project_id: str,
    req: ProcurementPlanRequest,
    actor: str = "local_user",
) -> ProcurementPlanResult:
    """Compute a procurement plan + cashflow analysis. See module docstring."""
    correlation_id = new_correlation_id()
    plan_id = new_id("proc")
    today = _today_utc()

    _validate_items(req.items)

    with get_conn() as conn:
        if projects_get(conn, project_id) is None:
            raise NotFoundError(
                f"Project {project_id!r} not found.", {"field": "project_id"}
            )

        # Build per-item synthetic events and seed the daily-delta map.
        daily_deltas: dict[date, float] = {}
        all_event_dates: list[date] = []
        item_synthetic: dict[str, tuple[dict, dict]] = {}

        for item in req.items:
            deposit, delivery = _build_synthetic_events(item)
            item_synthetic[item.item_name] = (deposit, delivery)
            for ev in (deposit, delivery):
                d = date.fromisoformat(ev["date"])
                daily_deltas[d] = daily_deltas.get(d, 0.0) + ev["amount"]
                all_event_dates.append(d)

        # Fold in user-supplied events.
        for ev in req.cashflow_events:
            amt = _signed_amount(ev)
            daily_deltas[ev.event_date] = (
                daily_deltas.get(ev.event_date, 0.0) + amt
            )
            all_event_dates.append(ev.event_date)

        window = _resolve_window(req, all_event_dates)
        if window is None:
            cashflow_series: list[dict] = []
            negative_windows: list[NegativeWindow] = []
        else:
            cashflow_series = _build_balance_series(
                window[0], window[1], daily_deltas
            )
            negative_windows = _detect_negative_windows(cashflow_series)

        # Per-item result with risk + warnings.
        item_results: list[ProcurementItemResult] = []
        for item in req.items:
            deposit, delivery = item_synthetic[item.item_name]
            obd = date.fromisoformat(deposit["date"])
            deposit_hit = _outflow_in_any_window(obd, negative_windows)
            delivery_hit = _outflow_in_any_window(item.need_date, negative_windows)

            risk_flag = bool(deposit_hit or delivery_hit)
            risk_reason: str | None = None
            mitigation: str | None = None

            if deposit_hit is not None:
                risk_reason = (
                    f"Deposit on {obd.isoformat()} lands inside a "
                    f"cash-negative window "
                    f"({deposit_hit.start.isoformat()} → "
                    f"{deposit_hit.end.isoformat()})."
                )
                mitigation = _mitigation_prompt("deposit", obd, deposit_hit)
            elif delivery_hit is not None:
                risk_reason = (
                    f"Delivery on {item.need_date.isoformat()} lands "
                    f"inside a cash-negative window "
                    f"({delivery_hit.start.isoformat()} → "
                    f"{delivery_hit.end.isoformat()})."
                )
                mitigation = _mitigation_prompt(
                    "delivery", item.need_date, delivery_hit
                )

            warning = _validate_warnings(item, obd, today)
            if warning:
                risk_reason = (
                    f"{risk_reason} {warning}" if risk_reason else warning
                )

            item_results.append(
                ProcurementItemResult(
                    item_name=item.item_name,
                    order_by_date=obd,
                    deposit_outflow={
                        "date": deposit["date"],
                        "amount": deposit["amount"],
                    },
                    delivery_outflow={
                        "date": delivery["date"],
                        "amount": delivery["amount"],
                    },
                    risk_flag=risk_flag,
                    risk_reason=risk_reason,
                    mitigation_prompt=mitigation,
                )
            )

        result = ProcurementPlanResult(
            plan_id=plan_id,
            items=item_results,
            cashflow_series=cashflow_series,
            negative_windows=negative_windows,
        )
        result_payload = result.model_dump(mode="json")
        audit_payload: dict[str, Any] = {
            **result_payload,
            "plan_id": plan_id,
            "item_count": len(req.items),
            "event_count": len(req.cashflow_events),
            "negative_window_count": len(negative_windows),
            "flagged_item_count": sum(1 for r in item_results if r.risk_flag),
            "window": (
                {
                    "start": window[0].isoformat(),
                    "end": window[1].isoformat(),
                }
                if window
                else None
            ),
        }
        audit_service.record(
            event_type=EventType.PROCUREMENT_PLAN.value,
            project_id=project_id,
            actor=actor,
            payload=audit_payload,
            correlation_id=correlation_id,
            conn=conn,
        )

    log.info(
        "procurement_plan",
        extra={
            "correlation_id": correlation_id,
            "project_id": project_id,
            "plan_id": plan_id,
            "item_count": len(req.items),
            "event_count": len(req.cashflow_events),
            "negative_window_count": len(negative_windows),
        },
    )
    return result
