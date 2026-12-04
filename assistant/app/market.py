"""New Yorker Börse (NYSE): Handelstage und Öffnungszeit."""
from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import holidays

NY = ZoneInfo("America/New_York")
OPEN = time(9, 30)
CLOSE = time(16, 0)


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in holidays.financial_holidays("NYSE", years=d.year)


def holiday_name(d: date) -> str | None:
    return holidays.financial_holidays("NYSE", years=d.year).get(d)


def open_message(now_ny: datetime, local_tz: ZoneInfo, minutes_before: int = 0) -> str:
    open_local = datetime.combine(now_ny.date(), OPEN, NY).astimezone(local_tz)
    if minutes_before:
        return f"🔔 In {minutes_before} Minuten öffnet die New Yorker Börse ({open_local:%H:%M} Uhr deutscher Zeit)."
    return f"🔔 Die New Yorker Börse öffnet jetzt ({open_local:%H:%M} Uhr deutscher Zeit)."


def status(now: datetime) -> str:
    n = now.astimezone(NY)
    if not is_trading_day(n.date()):
        name = holiday_name(n.date())
        return f"Heute ist an der NYSE kein Handel{f' ({name})' if name else ' (Wochenende)'}."
    o, c = datetime.combine(n.date(), OPEN, NY), datetime.combine(n.date(), CLOSE, NY)
    tz = now.tzinfo
    if n < o:
        return f"Die NYSE öffnet heute um {o.astimezone(tz):%H:%M} Uhr (deutsche Zeit)."
    if n < c:
        return f"Die NYSE ist gerade geöffnet (bis {c.astimezone(tz):%H:%M} Uhr deutsche Zeit)."
    return "Die NYSE hat für heute geschlossen."
