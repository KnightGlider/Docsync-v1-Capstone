"""Australian-locale formatting helpers. Imported everywhere in the UI.

Storage and API use ISO-8601 UTC; only the UI layer converts to dd/mm/yyyy.
"""

from __future__ import annotations

from datetime import date, datetime


def fmt_date_au(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else "—"


def fmt_datetime_au(dt: datetime | None) -> str:
    return dt.strftime("%d/%m/%Y %H:%M") if dt else "—"


def fmt_money_au(amount: float | None) -> str:
    if amount is None:
        return "—"
    return f"${amount:,.2f}" if amount % 1 else f"${amount:,.0f}"
