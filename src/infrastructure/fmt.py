"""Australian-locale formatting helpers. Imported everywhere in the UI.

Storage and API use ISO-8601 UTC; only the UI layer converts to dd/mm/yyyy.
"""

from __future__ import annotations

from datetime import date, datetime


def fmt_date_au(d: date | str | None) -> str:
    if d is None:
        return "—"
    if isinstance(d, str):
        try:
            d = date.fromisoformat(d[:10])
        except (ValueError, TypeError):
            return d
    return d.strftime("%d/%m/%Y")


def fmt_datetime_au(dt: datetime | str | None) -> str:
    if dt is None:
        return "—"
    if isinstance(dt, str):
        try:
            # tolerate trailing Z and fractional seconds
            iso = dt.replace("Z", "+00:00")
            dt = datetime.fromisoformat(iso)
        except (ValueError, TypeError):
            return dt
    return dt.strftime("%d/%m/%Y %H:%M")


def is_overdue(
    due: date | str | None,
    status: str | None,
    closed_statuses: tuple[str, ...] = ("Done", "Closed", "Cancelled"),
    today: date | None = None,
) -> bool:
    """Single source of truth for overdue checks across Actions and Timeline.

    Returns True when `due` is in the past AND the item is not in a closed
    status. Accepts both `date` and ISO-string inputs.
    """
    if due is None:
        return False
    if isinstance(due, str):
        try:
            due = date.fromisoformat(due[:10])
        except (ValueError, TypeError):
            return False
    if status in closed_statuses:
        return False
    return due < (today or date.today())


def fmt_money_au(amount: float | None) -> str:
    if amount is None:
        return "—"
    # Round to 2dp first to neutralise float imprecision before the modulo
    # check (e.g. 99.9999999998 rounds to 100.0, showing as "$100" not "$100.00").
    amount = round(amount, 2)
    return f"${amount:,.2f}" if amount % 1 else f"${amount:,.0f}"
