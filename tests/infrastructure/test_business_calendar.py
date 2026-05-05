"""Tests for the business-day calendar (FR-8.2 support module).

The MVP calendar is M–F only — NSW public holidays are deferred to P2 per
HVAC Domain Enhancements §11. The acceptance example in FR-8.2
(`need_date=2026-05-12, lead_days=28, buffer_days=7 → 2026-04-03`) confirms
this: 2026-04-03 is Good Friday, so the calendar must not exclude holidays
or that test fails.
"""

from __future__ import annotations

from datetime import date

import pytest

from src.infrastructure.business_calendar import (
    add_business_days,
    is_business_day,
    order_by_date,
    subtract_business_days,
)

# --- is_business_day -------------------------------------------------------


@pytest.mark.parametrize(
    "d,expected",
    [
        (date(2026, 4, 27), True),   # Mon
        (date(2026, 4, 28), True),   # Tue
        (date(2026, 4, 29), True),   # Wed
        (date(2026, 4, 30), True),   # Thu
        (date(2026, 5, 1), True),    # Fri
        (date(2026, 5, 2), False),   # Sat
        (date(2026, 5, 3), False),   # Sun
        (date(2026, 4, 3), True),    # Good Friday — included for MVP
    ],
)
def test_is_business_day(d, expected):
    assert is_business_day(d) is expected


# --- subtract_business_days ------------------------------------------------


def test_subtract_zero_returns_input():
    d = date(2026, 4, 14)
    assert subtract_business_days(d, 0) == d


def test_subtract_one_skips_weekend():
    # Mon -> Fri
    assert subtract_business_days(date(2026, 4, 13), 1) == date(2026, 4, 10)


def test_subtract_seven_business_days_from_tuesday():
    # FR-8.2 mid-step: Apr 14 (Tue) - 7 business days = Apr 3 (Fri)
    assert subtract_business_days(date(2026, 4, 14), 7) == date(2026, 4, 3)


def test_subtract_lands_on_business_day_even_if_start_is_weekend():
    # Sat -> previous business day after subtraction
    # Start Sat Apr 4 - 1 BD: snap start back to Fri Apr 3, then minus 1 = Apr 2 (Thu)
    assert subtract_business_days(date(2026, 4, 4), 1) == date(2026, 4, 2)


def test_subtract_negative_raises():
    with pytest.raises(ValueError):
        subtract_business_days(date(2026, 4, 14), -1)


# --- add_business_days -----------------------------------------------------


def test_add_zero_returns_input():
    d = date(2026, 4, 14)
    assert add_business_days(d, 0) == d


def test_add_one_skips_weekend():
    # Fri -> Mon
    assert add_business_days(date(2026, 5, 1), 1) == date(2026, 5, 4)


def test_add_seven_business_days():
    # Fri Apr 3 + 7 BD = Tue Apr 14
    assert add_business_days(date(2026, 4, 3), 7) == date(2026, 4, 14)


# --- order_by_date (FR-8.2 acceptance) -------------------------------------


def test_order_by_date_fr_8_2_acceptance():
    """FR-8.2: need_date 2026-05-12, lead 28, buffer 7 -> 2026-04-03."""
    assert order_by_date(date(2026, 5, 12), 28, 7) == date(2026, 4, 3)


def test_order_by_date_zero_lead_zero_buffer():
    # Same day if both zero, but ensure result is a business day
    # need_date is Tue → already business, so unchanged
    assert order_by_date(date(2026, 5, 12), 0, 0) == date(2026, 5, 12)


def test_order_by_date_zero_buffer():
    # Pure calendar lead, then snap to business if needed
    # 2026-05-12 (Tue) - 7 calendar days = 2026-05-05 (Tue) — already business
    assert order_by_date(date(2026, 5, 12), 7, 0) == date(2026, 5, 5)


def test_order_by_date_lead_lands_on_weekend_then_buffer_zero():
    # Pick a need_date so that need_date - lead lands on a Saturday
    # 2026-05-11 (Mon) - 2 calendar days = 2026-05-09 (Sat)
    # buffer 0 → snap backward to Fri 2026-05-08
    assert order_by_date(date(2026, 5, 11), 2, 0) == date(2026, 5, 8)


def test_order_by_date_negative_lead_raises():
    with pytest.raises(ValueError):
        order_by_date(date(2026, 5, 12), -1, 0)


def test_order_by_date_negative_buffer_raises():
    with pytest.raises(ValueError):
        order_by_date(date(2026, 5, 12), 28, -1)
