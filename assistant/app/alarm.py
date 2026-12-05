"""Wecker: Der Bot plant die Weckzeit, ein iPhone-Kurzbefehl („Wecker-Sync“) holt sie ab und stellt
den Wecker in der Uhr-App (Apple lässt keinen Server direkt an den Wecker).

Pro Tag gilt: von dir gestellter Wecker > „Wecker aus“ > automatischer Schulwecker (falls eingeschaltet).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from .services import Services

KEY = "alarms"
PREF_KEY = "alarm_prefs"
LABEL = "Assistent"
WD = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def prefs(svc: Services) -> dict:
    return {"prep_min": 60, "school_auto": False, **(svc.store.get(PREF_KEY) or {})}


def _all(svc: Services) -> dict:
    data = svc.store.get(KEY) or {}
    cutoff = (svc.now().date() - timedelta(days=2)).isoformat()
    return {d: v for d, v in data.items() if d >= cutoff}


def set_alarm(svc: Services, day: date, hhmm: str, reason: str | None = None) -> dict:
    data = _all(svc)
    data[day.isoformat()] = {"time": hhmm, "reason": reason or ""}
    svc.store.set(KEY, data)
    return data[day.isoformat()]


def alarm_off(svc: Services, day: date) -> None:
    data = _all(svc)
    data[day.isoformat()] = {"off": True}
    svc.store.set(KEY, data)


async def school_alarm(svc: Services, day: date) -> dict | None:
    """Automatischer Schulwecker: Abfahrt des Schulbusses (oder 1. Stunde − 30 Min) minus Fertigmachzeit."""
    from . import routines
    from .integrations.untis import school_span
    p = prefs(svc)
    lessons = await svc.lessons(day)
    span = school_span(lessons) if lessons else None
    if not span:
        return None
    leave = None
    try:
        plan = await routines.plan_bus(svc, day)
        if plan:
            leave = datetime.fromisoformat(plan["dep"])
    except Exception:  # noqa: BLE001
        leave = None
    leave = leave or span[0] - timedelta(minutes=30)
    wake = leave - timedelta(minutes=p["prep_min"])
    return {"time": f"{wake:%H:%M}", "reason": f"Schule ab {span[0]:%H:%M}", "source": "schule"}


async def alarm_for(svc: Services, day: date) -> dict | None:
    entry = _all(svc).get(day.isoformat())
    if entry and entry.get("off"):
        return None
    if entry and entry.get("time"):
        return {**entry, "source": "gestellt"}
    if prefs(svc)["school_auto"]:
        return await school_alarm(svc, day)
    return None


async def next_alarm(svc: Services, now: datetime | None = None) -> tuple[datetime, dict] | None:
    """Der nächste Wecker in den kommenden 24 Stunden (für den iPhone-Kurzbefehl)."""
    now = now or svc.now()
    for i in range(2):
        d = now.date() + timedelta(days=i)
        a = await alarm_for(svc, d)
        if not a:
            continue
        h, m = a["time"].split(":")
        at = datetime.combine(d, time(int(h), int(m)), svc.settings.tz)
        if now < at <= now + timedelta(hours=24):
            return at, a
    return None


def sync_hint(svc: Services) -> dict:
    out = {"aufs_iphone": "Der Kurzbefehl 'Wecker-Sync' überträgt den Wecker (abends automatisch)."}
    if svc.settings.base_url:
        out["sofort_uebertragen_link"] = f"{svc.settings.base_url}/wecker"
    return out


async def plan_wakeup(svc: Services, destination: str, arrival: datetime, origin: str | None = None,
                      prep_min: int | None = None, travel_min: int | None = None, title: str | None = None) -> dict:
    """Rechnet rückwärts: Ankunft -> Abfahrt (Fahrplan) -> Weckzeit (Abfahrt − Fertigmachzeit)."""
    from . import routines
    prep = int(prep_min or prefs(svc)["prep_min"])
    res: dict = {}
    leave = None
    if travel_min:
        leave = arrival - timedelta(minutes=int(travel_min) + 5)
        res["travel"] = f"{int(travel_min)} Min (deine Angabe)"
    else:
        try:
            dep = await routines.plan_departure(svc, destination, arrival, origin, title)
        except Exception as e:  # noqa: BLE001
            dep = {"error": str(e)}
        if "error" in dep:
            return {"error": f"Ich konnte keine Verbindung nach '{destination}' finden ({dep['error']}). Frag mich, "
                             "wie lange ich ungefähr unterwegs bin (travel_minutes)."}
        leave = datetime.combine(arrival.date(), time.fromisoformat(dep["leave_at"]), svc.settings.tz)
        res["connection"] = dep["connection"]
        if dep.get("reminder"):
            res["los_geh_erinnerung"] = dep["reminder"]
    wake = leave - timedelta(minutes=prep)
    if wake <= svc.now():
        return {"error": f"Dafür hättest du schon um {wake:%H:%M} aufstehen müssen – das ist vorbei.", **res}
    set_alarm(svc, wake.date(), f"{wake:%H:%M}", title or f"{destination} um {arrival:%H:%M}")
    return {"ok": True, "wake_time": f"{wake:%H:%M}", "wake_day": f"{WD[wake.weekday()]}, {wake:%d.%m.}",
            "leave_at": f"{leave:%H:%M}", "arrival": f"{arrival:%H:%M}", "prep_minutes": prep, **res,
            **sync_hint(svc)}


async def overview(svc: Services, days: int = 7) -> list[dict]:
    today = svc.now().date()
    out = []
    for i in range(days):
        d = today + timedelta(days=i)
        a = await alarm_for(svc, d)
        entry = _all(svc).get(d.isoformat())
        out.append({"date": d.isoformat(), "day": f"{WD[d.weekday()]} {d:%d.%m.}",
                    "alarm": a["time"] if a else ("aus" if entry and entry.get("off") else None),
                    "reason": (a or {}).get("reason"), "source": (a or {}).get("source")})
    return out
