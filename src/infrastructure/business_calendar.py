"""Business-day arithmetic for FR-8.2 (procurement order-by date).

Scope (MVP)
-----------
Weekends only. Public holidays are P2 per HVAC Domain Enhancements §11
("planned holiday-calendar integration P2"). The FR-8.2 acceptance example
lands on Good Friday 2026-04-03, which confirms holidays are NOT excluded
in the MVP calendar — including them would break the test.

Public surface
--------------
- ``is_business_day(d)`` — Mon–Fri test.
- ``subtract_business_days(d, n)`` — step back ``n`` business days.
- ``add_business_days(d, n)`` — step forward ``n`` business days.
- ``order_by_date(need_date, lead_days, buffer_days)`` — FR-8.2 formula:
  ``need_date − lead_days (calendar) − buffer_days (business)``.

Why lead-calendar + buffer-business?
-----------------------------------
This is the only interpretation consistent with the FR-8.2 example:

    need_date  = 2026-05-12 (Tue)
    lead_days  = 28 calendar  → 2026-04-14 (Tue)
    buffer 7 BD back from Apr 14: Apr 13, 10, 9, 8, 7, 6, **3** ← order_by_date

Lead time is what the supplier quotes (calendar days from order placement to
shipping); the buffer is internal contingency expressed in working days.
"""

from __future__ import annotations

from datetime import date, timedelta

# Saturday=5, Sunday=6 in Python's weekday() (Mon=0).
_WEEKEND = {5, 6}


def is_business_day(d: date) -> bool:
    """True if ``d`` falls on Mon–Fri."""
    return d.weekday() not in _WEEKEND


def _previous_business_day(d: date) -> date:
    """Walk backwards until a Mon–Fri date is found (returns d if already)."""
    while not is_business_day(d):
        d -= timedelta(days=1)
    return d


def _next_business_day(d: date) -> date:
    """Walk forwards until a Mon–Fri date is found (returns d if already)."""
    while not is_business_day(d):
        d += timedelta(days=1)
    return d


def subtract_business_days(d: date, n: int) -> date:
    """Return the date that is ``n`` business days before ``d``.

    If ``d`` itself is a weekend, it is first snapped backward to the most
    recent Friday before the count starts. ``n`` must be ≥ 0.
    """
    if n < 0:
        raise ValueError(f"n must be >= 0; got {n}")
    cur = _previous_business_day(d)
    remaining = n
    while remaining > 0:
        cur -= timedelta(days=1)
        if is_business_day(cur):
            remaining -= 1
    return cur


def add_business_days(d: date, n: int) -> date:
    """Return the date that is ``n`` business days after ``d``.

    If ``d`` itself is a weekend, it is first snapped forward to the next
    Monday before the count starts. ``n`` must be ≥ 0.
    """
    if n < 0:
        raise ValueError(f"n must be >= 0; got {n}")
    cur = _next_business_day(d)
    remaining = n
    while remaining > 0:
        cur += timedelta(days=1)
        if is_business_day(cur):
            remaining -= 1
    return cur


def order_by_date(need_date: date, lead_days: int, buffer_days: int) -> date:
    """FR-8.2: ``need_date − lead_days (calendar) − buffer_days (business)``.

    Both ``lead_days`` and ``buffer_days`` must be ≥ 0. The result is always
    a business day (Mon–Fri).
    """
    if lead_days < 0:
        raise ValueError(f"lead_days must be >= 0; got {lead_days}")
    if buffer_days < 0:
        raise ValueError(f"buffer_days must be >= 0; got {buffer_days}")
    after_lead = need_date - timedelta(days=lead_days)
    return subtract_business_days(after_lead, buffer_days)
