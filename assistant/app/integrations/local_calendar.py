"""Eigener Kalender in der App (für Nutzerkonten) – ohne Verbindung zu Apple/Google.

Termine liegen nur im verschlüsselten Tresor des Kontos. Serien: wöchentlich, alle 2 Wochen, monatlich
(gleicher Tag im Monat oder z. B. „jeden 1. Montag“), jährlich. Dazu `cal_import`: Termine aus Screenshots
sammeln und Wiederholungen erkennen (siehe detect_series).
"""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

KEY = "local_calendar"
NAME = "Mein Kalender"
MAX_EVENTS = 3000
FREQS = ("weekly", "biweekly", "monthly", "monthly_nth", "yearly")


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


def _nth(d: date) -> int:
    return (d.day - 1) // 7 + 1  # 1 = erster … 5 = fünfter Wochentag im Monat


def _add_months(d: date, n: int) -> tuple[int, int]:
    m = d.month - 1 + n
    return d.year + m // 12, m % 12 + 1


def occurrences(ev: dict, a: date, b: date) -> list[date]:
    """Alle Tage dieses Termins zwischen a und b (einschließlich)."""
    first, rep = _d(ev["start"]), ev.get("repeat")
    until = _d(ev["until"]) if ev.get("until") else None
    ex = set(ev.get("exdates") or [])
    end = min(b, until) if until else b
    out: list[date] = []
    if not rep:
        return [first] if a <= first <= b else []
    if rep in ("weekly", "biweekly"):
        step = 7 if rep == "weekly" else 14
        k = max(0, (a - first).days // step)
        d = first + timedelta(days=k * step)
        while d <= end:
            if d >= a:
                out.append(d)
            d += timedelta(days=step)
    elif rep in ("monthly", "monthly_nth"):
        n = max(0, (a.year - first.year) * 12 + a.month - first.month - 1)
        while True:
            y, m = _add_months(first, n)
            if date(y, m, 1) > end:
                break
            if rep == "monthly":
                try:
                    d = date(y, m, first.day)
                except ValueError:
                    d = None  # z. B. 31. im Februar: diesen Monat auslassen
            else:
                d0 = date(y, m, 1)
                d = d0 + timedelta(days=(first.weekday() - d0.weekday()) % 7 + 7 * (_nth(first) - 1))
                if d.month != m:
                    d = None
            if d and first <= d <= end and d >= a:
                out.append(d)
            n += 1
    elif rep == "yearly":
        for y in range(max(first.year, a.year), end.year + 1):
            try:
                d = first.replace(year=y)
            except ValueError:
                continue
            if a <= d <= end:
                out.append(d)
    return [d for d in out if d.isoformat() not in ex]


class LocalCalendar:
    """Gleiche Schnittstelle wie ICloudCalendar, speichert aber im Tresor (svc.store)."""
    local = True

    def __init__(self, store, tz: ZoneInfo):
        self.store, self.tz = store, tz

    @property
    def configured(self) -> bool:
        return True

    def _all(self) -> list[dict]:
        return list(self.store.get(KEY) or [])

    def _save(self, evs: list[dict]) -> None:
        self.store.set(KEY, evs[-MAX_EVENTS:])

    def _expand(self, ev: dict, start: datetime, end: datetime) -> list[dict]:
        out = []
        s0 = datetime.fromisoformat(ev["start"]) if "T" in ev["start"] else None
        e0 = datetime.fromisoformat(ev["end"]) if ev.get("end") and "T" in ev["end"] else None
        dur = (e0 - s0) if s0 and e0 else timedelta(hours=1)
        for d in occurrences(ev, (start - timedelta(days=1)).date(), end.date()):
            if s0:
                st = datetime.combine(d, s0.timetz().replace(tzinfo=None), self.tz)
                en = st + dur
            else:
                st = datetime(d.year, d.month, d.day, tzinfo=self.tz)
                en = st + timedelta(days=1)
            if (en > start or st >= start) and st < end:
                out.append({"uid": ev["uid"], "summary": ev["summary"], "start": st, "end": en, "all_day": not s0,
                            "location": ev.get("location") or None, "calendar": NAME,
                            "recurring": bool(ev.get("repeat")), "repeat": ev.get("repeat")})
        return out

    async def list_events(self, start: datetime, end: datetime) -> list[dict]:
        out = []
        for ev in self._all():
            out += self._expand(ev, start, end)
        out.sort(key=lambda e: e["start"])
        return out

    def make(self, summary: str, start, end=None, location=None, description=None, uid=None,
             repeat: str | None = None, until: date | None = None, exdates: list[str] | None = None) -> dict:
        ev = {"uid": uid or f"{uuid.uuid4()}@app", "summary": str(summary)[:160], "start": start.isoformat(),
              "end": end.isoformat() if isinstance(end, datetime) else None,
              "location": (location or "")[:120], "description": (description or "")[:400]}
        if repeat in FREQS:
            ev["repeat"] = repeat
            if until:
                ev["until"] = until.isoformat()
            if exdates:
                ev["exdates"] = sorted(set(exdates))[:60]
        return ev

    async def add_event(self, summary: str, start, end=None, location: str | None = None,
                        description: str | None = None, calendar: str | None = None, uid: str | None = None,
                        repeat: str | None = None, until: date | None = None) -> str:
        evs = self._all()
        evs.append(self.make(summary, start, end, location, description, uid, repeat, until))
        self._save(evs)
        return NAME

    def add_many(self, items: list[dict]) -> int:
        evs = self._all()
        evs += items
        self._save(evs)
        return len(items)

    async def delete_event(self, uid: str) -> str:
        evs = self._all()
        rest = [e for e in evs if e["uid"] != uid]
        if len(rest) == len(evs):
            raise RuntimeError("Diesen Termin habe ich im Kalender nicht gefunden (schon gelöscht?)")
        self._save(rest)
        return NAME

    async def update_event(self, uid: str, changes: dict, calendar: str | None = None) -> str:
        evs = self._all()
        for ev in evs:
            if ev["uid"] != uid:
                continue
            if changes.get("summary"):
                ev["summary"] = str(changes["summary"])[:160]
            start, end = changes.get("start"), changes.get("end")
            if start is not None:
                old_s = datetime.fromisoformat(ev["start"]) if "T" in ev["start"] else None
                old_e = datetime.fromisoformat(ev["end"]) if ev.get("end") else None
                ev["start"] = start.isoformat()
                if end is None and isinstance(start, datetime):
                    end = start + ((old_e - old_s) if old_s and old_e else timedelta(hours=1))
                ev["end"] = end.isoformat() if isinstance(end, datetime) else None
            elif isinstance(end, datetime):
                ev["end"] = end.isoformat()
            for k in ("location", "description"):
                if k in changes and isinstance(changes[k], (str, type(None))):
                    ev[k] = (changes[k] or "")[:400]
            self._save(evs)
            return NAME
        raise RuntimeError("Diesen Termin habe ich im Kalender nicht gefunden (schon gelöscht?)")

    async def calendar_colors(self) -> dict[str, str]:
        return {}

    async def calendar_names(self) -> list[str]:
        return [NAME]


# ---- Screenshots übertragen: Termine sammeln, Wiederholungen erkennen ---------------------------------------
IMPORT_KEY = "cal_import"


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", " ", (t or "").lower()).strip()


def detect_series(items: list[dict], months: list[str]) -> list[dict]:
    """items: [{title, date, time?, end_time?, location?}] aus allen Screenshots.
    Gibt Einträge zurück: Einzeltermine oder Serien (repeat, exdates) – gleiche Titel+Uhrzeit werden verglichen.
    Wöchentlich: mind. 3× im Wochenabstand. Monatlich: in 2+ Monaten am gleichen Tag oder gleichen n-ten Wochentag."""
    groups: dict[tuple, list[dict]] = {}
    for it in items:
        groups.setdefault((_norm(it["title"]), it.get("time") or ""), []).append(it)
    out = []
    for (_, tm), its in groups.items():
        days = sorted({_d(i["date"]) for i in its})
        base = dict(sorted(its, key=lambda i: i["date"])[0])
        span_months = {d.strftime("%Y-%m") for d in days}
        diffs = [(b - a).days for a, b in zip(days, days[1:])]
        rep = None
        if len(days) >= 3 and all(x % 7 == 0 for x in diffs):
            step = 14 if min(diffs) == 14 and all(x % 14 == 0 for x in diffs) else 7
            rep = "weekly" if step == 7 else "biweekly"
            expect, d = [], days[0]
            while d <= days[-1]:
                expect.append(d)
                d += timedelta(days=step)
            missing = [x.isoformat() for x in expect if x not in days]
            if len(missing) > len(expect) // 3:  # zu viele Lücken: doch keine Serie
                rep = None
            else:
                base["exdates"] = missing
        elif len(span_months) >= 2 and len(days) == len(span_months):
            if len({d.day for d in days}) == 1:
                rep = "monthly"
            elif len({(d.weekday(), _nth(d)) for d in days}) == 1:
                rep = "monthly_nth"
            elif len({(d.month, d.day) for d in days}) == 1:
                rep = "yearly"
        if rep:
            base.update({"date": days[0].isoformat(), "repeat": rep, "count": len(days)})
            out.append(base)
        else:
            out += [dict(i) for i in its]
    out.sort(key=lambda i: (i["date"], i.get("time") or ""))
    return out


REPEAT_DE = {"weekly": "jede Woche", "biweekly": "alle 2 Wochen", "monthly": "jeden Monat am gleichen Tag",
             "monthly_nth": "jeden Monat am gleichen Wochentag", "yearly": "jedes Jahr"}


def to_start(it: dict, tz: ZoneInfo):
    d = _d(it["date"])
    if it.get("time"):
        st = datetime.combine(d, time.fromisoformat(it["time"]), tz)
        en = datetime.combine(d, time.fromisoformat(it["end_time"]), tz) if it.get("end_time") else None
        if en and en <= st:
            en = None
        return st, en
    return d, None
