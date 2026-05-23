"""Service-layer tests for procurement_service (FR-8).

Covers:
  * FR-8.1   — input validation (empty/bad inputs)
  * FR-8.2   — order_by_date acceptance example
  * FR-8.3   — user-supplied cashflow events appear in series
  * FR-8.4   — per-day cumulative cash balance series
  * FR-8.5   — negative-window detection (shortfall + duration)
  * FR-8.6   — at least one mitigation prompt per flagged window
  * FR-8.7   — deposit/delivery outflow arithmetic
  * AT-7     — 5 items + 2 events triggers a flagged negative window
  * FR-9.1   — every plan run emits a `procurement_plan` audit event
  * VR-P-Proc3 — deposit_pct+delivery_pct≠100 produces an item warning
  * VR-P-Proc4 — order_by_date >365 days in past produces an item warning
  * FR-11.2  — empty items list does not crash (returns empty plan)
"""

from __future__ import annotations

from datetime import date

import pytest

from src.domain.errors import NotFoundError, ValidationError
from src.domain.models import (
    CashflowEvent,
    ProcurementItem,
    ProcurementPlanRequest,
    ProjectCreate,
)
from src.services import audit_service, procurement_service, project_service

# ---------- fixtures -------------------------------------------------------


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    proj = project_service.create_project(
        ProjectCreate(name="ProcTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return proj.project_id


def _item(
    name: str = "AHU-1",
    *,
    lead_days: int = 28,
    need_date: date = date(2026, 5, 12),
    deposit_pct: float = 30.0,
    delivery_pct: float = 70.0,
    buffer_days: int = 7,
    total_cost: float = 50_000.0,
) -> ProcurementItem:
    return ProcurementItem(
        item_name=name,
        lead_days=lead_days,
        need_date=need_date,
        deposit_pct=deposit_pct,
        delivery_pct=delivery_pct,
        buffer_days=buffer_days,
        total_cost=total_cost,
    )


# ---------- FR-8.1: input validation ---------------------------------------


def test_unknown_project_raises(tmp_env):
    req = ProcurementPlanRequest(items=[_item()], cashflow_events=[])
    with pytest.raises(NotFoundError):
        procurement_service.plan("proj_missing", req)


def test_empty_items_returns_empty_plan(project_id):
    """FR-11.2: avoid crashing on empty input."""
    req = ProcurementPlanRequest(items=[], cashflow_events=[])
    result = procurement_service.plan(project_id, req)
    assert result.items == []
    assert result.negative_windows == []
    # Cashflow series may still be empty
    assert result.cashflow_series == []


def test_blank_item_name_rejected(project_id):
    req = ProcurementPlanRequest(items=[_item(name="   ")], cashflow_events=[])
    with pytest.raises(ValidationError):
        procurement_service.plan(project_id, req)


def test_duplicate_item_name_rejected(project_id):
    req = ProcurementPlanRequest(
        items=[_item(name="AHU-1"), _item(name="ahu-1 ")],
        cashflow_events=[],
    )
    with pytest.raises(ValidationError):
        procurement_service.plan(project_id, req)


# ---------- FR-8.2: order_by_date ------------------------------------------


def test_order_by_date_matches_acceptance(project_id):
    """FR-8.2 acceptance: 2026-05-12 / lead 28 / buffer 7 -> 2026-04-03."""
    req = ProcurementPlanRequest(
        items=[
            _item(
                lead_days=28,
                need_date=date(2026, 5, 12),
                buffer_days=7,
            )
        ],
        cashflow_events=[],
    )
    result = procurement_service.plan(project_id, req)
    assert result.items[0].order_by_date == date(2026, 4, 3)


# ---------- FR-8.7: deposit/delivery arithmetic ----------------------------


def test_deposit_and_delivery_amounts_match_pcts(project_id):
    item = _item(
        deposit_pct=40.0,
        delivery_pct=60.0,
        total_cost=10_000.0,
    )
    req = ProcurementPlanRequest(items=[item], cashflow_events=[])
    result = procurement_service.plan(project_id, req)
    r = result.items[0]
    # Deposit on order_by_date for 40 % of 10_000 = 4_000 (negative outflow)
    assert r.deposit_outflow["amount"] == pytest.approx(-4_000.0, abs=0.01)
    # Delivery on need_date for 60 % of 10_000 = 6_000
    assert r.delivery_outflow["amount"] == pytest.approx(-6_000.0, abs=0.01)
    assert r.deposit_outflow["date"] == r.order_by_date.isoformat()
    assert r.delivery_outflow["date"] == item.need_date.isoformat()


# ---------- FR-8.3 + FR-8.4: cashflow series -------------------------------


def test_user_inflow_appears_in_balance_series(project_id):
    inflow = CashflowEvent(
        event_date=date(2026, 4, 1),
        amount=5_000.0,
        type="inflow",
        note="Progress claim",
    )
    req = ProcurementPlanRequest(
        items=[],
        cashflow_events=[inflow],
        window_start=date(2026, 3, 30),
        window_end=date(2026, 4, 5),
    )
    result = procurement_service.plan(project_id, req)
    # Series has one entry per day in the inclusive window (7 days)
    assert len(result.cashflow_series) == 7
    by_date = {row["date"]: row["balance"] for row in result.cashflow_series}
    assert by_date["2026-03-31"] == 0.0
    assert by_date["2026-04-01"] == 5_000.0
    assert by_date["2026-04-05"] == 5_000.0  # carries forward


def test_outflow_decreases_running_balance(project_id):
    events = [
        CashflowEvent(event_date=date(2026, 4, 1), amount=5_000, type="inflow"),
        CashflowEvent(event_date=date(2026, 4, 3), amount=2_000, type="outflow"),
    ]
    req = ProcurementPlanRequest(
        items=[],
        cashflow_events=events,
        window_start=date(2026, 4, 1),
        window_end=date(2026, 4, 4),
    )
    result = procurement_service.plan(project_id, req)
    by_date = {r["date"]: r["balance"] for r in result.cashflow_series}
    assert by_date["2026-04-01"] == 5_000.0
    assert by_date["2026-04-02"] == 5_000.0
    assert by_date["2026-04-03"] == 3_000.0
    assert by_date["2026-04-04"] == 3_000.0


# ---------- FR-8.5 + FR-8.6: negative windows + mitigation -----------------


def test_at7_five_items_two_events_negative_window(project_id):
    """AT-7: deposits land before the inflow → flagged window with mitigation."""
    items = [
        _item(
            name=f"AHU-{i}",
            lead_days=28,
            need_date=date(2026, 6, 1),
            deposit_pct=50.0,
            delivery_pct=50.0,
            buffer_days=5,
            total_cost=20_000.0,
        )
        for i in range(1, 6)
    ]
    events = [
        # Tiny starting balance
        CashflowEvent(event_date=date(2026, 4, 1), amount=10_000, type="inflow"),
        # Big inflow arrives only AFTER the deposits land
        CashflowEvent(event_date=date(2026, 5, 25), amount=80_000, type="inflow"),
    ]
    req = ProcurementPlanRequest(
        items=items, cashflow_events=events
    )
    result = procurement_service.plan(project_id, req)
    # Order-by dates produced for every item
    assert all(r.order_by_date is not None for r in result.items)
    # At least one negative window
    assert len(result.negative_windows) >= 1
    nw = result.negative_windows[0]
    assert nw.duration_days >= 1
    assert nw.max_shortfall < 0
    # Deposit outflows = 5 * 50% * 20_000 = 50_000; minus inflow 10_000 = -40_000
    # at deepest. Delivery on 2026-06-01 = 5 * 10_000 = 50_000 outflow.
    assert nw.max_shortfall <= -10_000
    # Each item with an outflow inside the window is flagged
    flagged = [r for r in result.items if r.risk_flag]
    assert len(flagged) >= 1
    # Mitigation prompt present on at least one flagged item
    assert any(r.mitigation_prompt for r in flagged)


def test_negative_window_duration_and_shortfall(project_id):
    """FR-8.5 example shape: one flagged window with shortfall + duration."""
    events = [
        CashflowEvent(event_date=date(2026, 4, 1), amount=5_000, type="inflow"),
        CashflowEvent(event_date=date(2026, 4, 5), amount=20_000, type="outflow"),
        CashflowEvent(event_date=date(2026, 4, 10), amount=20_000, type="inflow"),
    ]
    req = ProcurementPlanRequest(
        items=[],
        cashflow_events=events,
        window_start=date(2026, 4, 1),
        window_end=date(2026, 4, 12),
    )
    result = procurement_service.plan(project_id, req)
    assert len(result.negative_windows) == 1
    nw = result.negative_windows[0]
    # Negative on Apr 5..Apr 9 inclusive = 5 days
    assert nw.start == date(2026, 4, 5)
    assert nw.end == date(2026, 4, 9)
    assert nw.duration_days == 5
    # Max shortfall = 5_000 - 20_000 = -15_000
    assert nw.max_shortfall == pytest.approx(-15_000.0, abs=0.01)


def test_no_negative_window_when_balance_stays_positive(project_id):
    events = [
        CashflowEvent(event_date=date(2026, 4, 1), amount=100_000, type="inflow"),
        CashflowEvent(event_date=date(2026, 4, 5), amount=20_000, type="outflow"),
    ]
    req = ProcurementPlanRequest(
        items=[],
        cashflow_events=events,
        window_start=date(2026, 4, 1),
        window_end=date(2026, 4, 10),
    )
    result = procurement_service.plan(project_id, req)
    assert result.negative_windows == []
    assert all(not r.risk_flag for r in result.items)


# ---------- VR-P-Proc3: deposit + delivery should sum to 100 ---------------


def test_pct_sum_off_warns_in_risk_reason(project_id):
    item = _item(deposit_pct=40.0, delivery_pct=50.0)  # sums to 90, not 100
    req = ProcurementPlanRequest(items=[item], cashflow_events=[])
    result = procurement_service.plan(project_id, req)
    r = result.items[0]
    assert r.risk_reason is not None
    assert "100" in r.risk_reason or "sum" in r.risk_reason.lower()


def test_pct_sum_within_tolerance_does_not_warn(project_id):
    # 40.05 + 60.00 = 100.05 — within ±0.1 tolerance
    item = _item(deposit_pct=40.05, delivery_pct=60.00)
    req = ProcurementPlanRequest(items=[item], cashflow_events=[])
    result = procurement_service.plan(project_id, req)
    r = result.items[0]
    # If risk_reason is set it should not mention the sum (might still be set
    # for negative-window reasons in other tests, but here there are no events)
    assert r.risk_reason is None or "100" not in r.risk_reason


# ---------- VR-P-Proc4: order_by_date too far in past warns ----------------


def test_order_by_date_far_past_warns(project_id):
    # Today is 2026-04-29 per CLAUDE.md; pick a need_date in 2024 to force
    # order_by_date well over a year ago.
    item = _item(
        need_date=date(2024, 1, 15),
        lead_days=10,
        buffer_days=5,
    )
    req = ProcurementPlanRequest(items=[item], cashflow_events=[])
    result = procurement_service.plan(project_id, req)
    r = result.items[0]
    assert r.risk_reason is not None
    assert "past" in r.risk_reason.lower() or "365" in r.risk_reason


# ---------- FR-9.1: audit event --------------------------------------------


def test_audit_event_written(project_id):
    req = ProcurementPlanRequest(
        items=[_item()],
        cashflow_events=[
            CashflowEvent(event_date=date(2026, 4, 1), amount=1_000, type="inflow")
        ],
    )
    result = procurement_service.plan(project_id, req, actor="alice")
    events = audit_service.list_events(project_id=project_id, limit=10)
    matching = [e for e in events if e.event_type == "procurement_plan"]
    assert matching, "expected one procurement_plan audit event"
    ev = matching[0]
    assert ev.actor == "alice"
    assert ev.payload.get("plan_id") == result.plan_id
    assert ev.payload.get("item_count") == 1
    assert ev.payload.get("event_count") == 1


# ---------- determinism / re-runnability -----------------------------------


def test_plan_is_deterministic(project_id):
    req = ProcurementPlanRequest(
        items=[_item()],
        cashflow_events=[
            CashflowEvent(event_date=date(2026, 4, 1), amount=1_000, type="inflow")
        ],
        window_start=date(2026, 3, 1),
        window_end=date(2026, 6, 30),
    )
    r1 = procurement_service.plan(project_id, req)
    r2 = procurement_service.plan(project_id, req)
    # plan_id will differ (new each run); everything else should match
    assert r1.cashflow_series == r2.cashflow_series
    assert [w.model_dump() for w in r1.negative_windows] == [
        w.model_dump() for w in r2.negative_windows
    ]
    assert [i.order_by_date for i in r1.items] == [
        i.order_by_date for i in r2.items
    ]


# ---------- window auto-derivation -----------------------------------------


def test_window_auto_derives_from_event_dates(project_id):
    events = [
        CashflowEvent(event_date=date(2026, 4, 1), amount=5_000, type="inflow"),
        CashflowEvent(event_date=date(2026, 4, 5), amount=2_000, type="outflow"),
    ]
    req = ProcurementPlanRequest(items=[], cashflow_events=events)
    result = procurement_service.plan(project_id, req)
    assert result.cashflow_series[0]["date"] == "2026-04-01"
    assert result.cashflow_series[-1]["date"] == "2026-04-05"


def test_window_includes_synthetic_item_outflows(project_id):
    """Auto-window should span deposit/delivery dates from items too."""
    item = _item(
        need_date=date(2026, 5, 12),
        lead_days=28,
        buffer_days=7,
        deposit_pct=50.0,
        delivery_pct=50.0,
        total_cost=10_000.0,
    )  # order_by_date = 2026-04-03
    req = ProcurementPlanRequest(items=[item], cashflow_events=[])
    result = procurement_service.plan(project_id, req)
    # Series spans from order_by_date (Apr 3) through need_date (May 12)
    assert result.cashflow_series[0]["date"] == "2026-04-03"
    assert result.cashflow_series[-1]["date"] == "2026-05-12"
