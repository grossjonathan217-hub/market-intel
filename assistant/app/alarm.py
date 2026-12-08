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


# --- Schnelle Wecker-Befehle ohne KI (funktionieren auch, wenn Google überlastet ist) ----------------------
import re as _re

_DAY = r"(?:heute|morgen|übermorgen|uebermorgen|(?:am\s+)?(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag))"
_SET = _re.compile(
    r"^(?:bitte\s+)?(?:weck(?:e)?\s+mich|stell(?:e)?\s+(?:mir\s+)?(?:bitte\s+)?(?:einen|den|nen|ein)?\s*wecker"
    r"|wecker)\s*(?:für\s+|fuer\s+)?(?P<d1>" + _DAY + r")?\s*(?:früh\s+|frueh\s+)?(?:um|auf|für|fuer)\s+"
    r"(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?:uhr)?\s*(?:für\s+|fuer\s+)?(?P<d2>" + _DAY + r")?\s*(?:früh|frueh)?"
    r"(?:\s+bitte)?$")
_OFF = _re.compile(r"^(?:(?P<d1>" + _DAY + r")\s+(?:keinen?|kein)\s+wecker|(?:keinen?|kein)\s+wecker\s+(?:für\s+)?"
                   r"(?P<d2>" + _DAY + r")|wecker\s+(?:für\s+)?(?P<d3>" + _DAY + r")\s+(?:aus|ausschalten|löschen)"
                   r"|(?:bitte\s+)?(?:lösch(?:e)?|loesch(?:e)?|entfern(?:e)?|deaktivier(?:e)?)\s+(?:den|meinen|mein)?\s*wecker"
                   r"(?:\s+(?:für\s+)?(?P<d4>" + _DAY + r"))?(?:\s+bitte)?"
                   r"|wecker\s+(?:aus|ausschalten|löschen)(?:\s+(?:für\s+)?(?P<d5>" + _DAY + r"))?)$")


def _day_of(word: str | None, now: datetime, hhmm: time | None = None) -> date:
    today = now.date()
    w = (word or "").replace("am ", "").strip()
    if w == "heute":
        return today
    if w == "morgen":
        return today + timedelta(days=1)
    if w in ("übermorgen", "uebermorgen"):
        return today + timedelta(days=2)
    days = [x.lower() for x in WD]
    if w in days:
        ahead = (days.index(w) - today.weekday()) % 7
        if ahead == 0 and (hhmm is None or hhmm <= now.time()):
            ahead = 7
        return today + timedelta(days=ahead)
    # ohne Tag: heute, wenn die Uhrzeit noch kommt, sonst morgen
    return today if hhmm and hhmm > now.time() else today + timedelta(days=1)


def quick_answer(svc: Services, text: str, now: datetime | None = None) -> str | None:
    """„Weck mich morgen um 7“, „Stell mir einen Wecker um 8:00“, „Morgen kein Wecker“ – sofort, ohne KI."""
    now = now or svc.now()
    t = _re.sub(r"\s+", " ", (text or "").lower().strip().rstrip(".!?")).strip()
    link = f"\n\n📲 Sofort aufs iPhone übertragen: {svc.settings.base_url}/wecker" if svc.settings.base_url else ""
    m = _SET.match(t)
    if m:
        h, mi = int(m["h"]), int(m["m"] or 0)
        if h > 23 or mi > 59:
            return None
        at = time(h, mi)
        day = _day_of(m["d1"] or m["d2"], now, at)
        if datetime.combine(day, at, now.tzinfo) <= now:
            return f"⏰ {h:02d}:{mi:02d} ist heute schon vorbei – sag z. B. „Weck mich morgen um {h:02d}:{mi:02d}“."
        set_alarm(svc, day, f"{h:02d}:{mi:02d}", "von dir gestellt")
        return (f"⏰ Wecker gestellt: *{WD[day.weekday()]}, {day:%d.%m.} um {h:02d}:{mi:02d}*.\n"
                f"Der Kurzbefehl „Wecker-Sync“ stellt ihn abends (21:05 oder beim Laden) aufs iPhone." + link)
    m = _OFF.match(t)
    if m:
        word = m["d1"] or m["d2"] or m["d3"] or m["d4"] or m["d5"]
        if word:
            day = _day_of(word, now)
        else:  # „Lösch den Wecker“ ohne Tag: der nächste gestellte Wecker, sonst morgen
            today = now.date().isoformat()
            nxt = sorted(d for d, v in _all(svc).items() if v.get("time") and d >= today
                         and (d > today or v["time"] > f"{now:%H:%M}"))
            day = date.fromisoformat(nxt[0]) if nxt else now.date() + timedelta(days=1)
        alarm_off(svc, day)
        return (f"🔕 Kein Wecker am *{WD[day.weekday()]}, {day:%d.%m.}* – auch kein Schulwecker. "
                f"Der Kurzbefehl löscht ihn auf dem iPhone beim nächsten Sync." + link)
    return None
