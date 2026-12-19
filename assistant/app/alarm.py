"""Wecker: Der Bot plant die Weckzeit, ein iPhone-Kurzbefehl („Wecker-Sync“) holt sie ab und stellt
den Wecker in der Uhr-App (Apple lässt keinen Server direkt an den Wecker).

Pro Tag gilt: von dir gestellter Wecker > „Wecker aus“ > automatischer Schulwecker (für alle Konten an).

Schulwecker: rückwärts geplant (1. Stunde laut Untis -> Schulweg -> Fertigmachzeit). Ab 20:00 am Vorabend steht die
Zeit fest (der Kurzbefehl holt sie dann ab). Jede spätere Abfrage (z. B. die Automation kurz vor dem Wecker) schaut
frisch in Untis: fällt die 1. Stunde aus (Schule beginnt später oder gar nicht), wird neu geplant – sonst bleibt alles.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
import re as _re

from .services import Services

KEY = "alarms"
PREF_KEY = "alarm_prefs"
FROZEN = "alarm_frozen"      # {Tag: {time, first, reason}} – ab 20:00 am Vorabend festgelegter Schulwecker
MIG = "_alarm_v2"            # einmalig: Schulwecker für alle Konten an
FREEZE_AT = time(20, 0)
LABEL = "Assistent"
WD = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def prefs(svc: Services) -> dict:
    stored = svc.store.get(PREF_KEY) or {}
    if not svc.store.get(MIG):  # Schulwecker ist jetzt überall automatisch an (einmal umstellen)
        stored = {**stored, "school_auto": True}
        svc.store.set(PREF_KEY, stored)
        svc.store.set(MIG, True)
    return {"prep_min": 60, "prep_asked": False, "school_auto": True, "school_time": None, "school_ref": None,
            "school_shift": True, **stored}


def ask_prep(svc: Services) -> bool:
    """Einmalig fragen, wie lange man zum Fertigmachen braucht (nur wenn es einen Stundenplan gibt)."""
    p = prefs(svc)
    return bool(p["school_auto"] and not p.get("prep_asked") and svc.untis.configured)


PREP_Q = "alarm_prep_q"  # Frage im Chat schon gestellt


async def prep_tick(svc: Services, now: datetime | None = None) -> None:
    """Der Assistent fragt EINMAL im Chat, wie lange man zum Fertigmachen braucht (tagsüber, nicht nachts)."""
    now = now or svc.now()
    if not 8 <= now.hour < 21 or svc.store.get(PREP_Q) or not ask_prep(svc):
        return
    svc.store.set(PREP_Q, now.isoformat(timespec="minutes"))
    await svc.wa.send_buttons("⏰ Kurze Frage für deinen Schulwecker: Wie lange brauchst du morgens vom Aufstehen bis zum "
                              "Losgehen? Ich stelle den Wecker dann jeden Abend um 20:00 passend zur 1. Stunde und "
                              "deinem Schulweg. (Ändern geht jederzeit, z. B. „Ich brauche 40 Minuten zum Fertigmachen“.)",
                              ["20 Minuten", "30 Minuten", "45 Minuten"])


_PREP = _re.compile(r"^(?:ich brauche |ca\.? |etwa |ungefähr )?(?P<n>\d{1,3}|eine|einer|anderthalb|eineinhalb|halbe)\s*"
                    r"(?P<u>min(?:uten?)?|m|std\.?|stunden?|h)?(?: (?:zum fertigmachen|morgens))?$")


def prep_answer(svc: Services, text: str) -> str | None:
    """Antwort auf die Fertigmach-Frage („30 Minuten“, „1 Stunde“) – nur solange die Frage offen ist."""
    if not svc.store.get(PREP_Q) or prefs(svc).get("prep_asked"):
        return None
    t = _re.sub(r"\s+", " ", (text or "").lower().strip().rstrip(".!?")).strip()
    if t in ("halbe stunde", "eine halbe stunde"):
        mins = 30
    else:
        m = _PREP.match(t)
        if not m or (not m["n"].isdigit() and not m["u"]):
            return None
        n = {"eine": 1, "einer": 1, "anderthalb": 1.5, "eineinhalb": 1.5, "halbe": 0.5}.get(m["n"]) or int(m["n"])
        hours = bool(m["u"]) and m["u"][0] in "sh"
        mins = round(n * 60) if hours or (not m["u"] and n <= 3) else round(n)
    if not 5 <= mins <= 240:
        return None
    set_prep(svc, mins)
    return (f"👍 Gemerkt: {mins} Minuten zum Fertigmachen. Ab jetzt plane ich deinen Schulwecker jeden Abend um 20:00 "
            "damit – 1. Stunde, Schulweg und Fertigmachen zurückgerechnet.")


def set_prep(svc: Services, minutes: int) -> dict:
    p = {**(svc.store.get(PREF_KEY) or {}), "prep_min": max(5, min(240, int(minutes))), "prep_asked": True}
    svc.store.set(PREF_KEY, p)
    svc.store.set(FROZEN, {})  # neue Fertigmachzeit -> nächsten Wecker neu planen
    return prefs(svc)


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


async def school_alarm(svc: Services, day: date, fresh: bool = False) -> dict | None:
    """Automatischer Schulwecker: Abfahrt des Schulbusses (oder 1. Stunde − 30 Min) minus Fertigmachzeit."""
    from . import routines
    from .integrations.untis import school_span
    p = prefs(svc)
    lessons = await svc.lessons(day, use_cache=not fresh)
    span = school_span(lessons) if lessons else None
    if not span:
        return None
    if p.get("school_time"):  # feste Schul-Weckzeit (z. B. 05:30 zur 1. Stunde)
        h, m = map(int, p["school_time"].split(":"))
        wake = datetime.combine(day, time(h, m), svc.settings.tz)
        if p.get("school_ref") and p.get("school_shift", True):  # später Schulbeginn -> entsprechend später wecken
            rh, rm = map(int, p["school_ref"].split(":"))
            ref = datetime.combine(day, time(rh, rm), svc.settings.tz)
            later = datetime.combine(day, span[0].time(), svc.settings.tz) - ref
            if later > timedelta(0):
                wake += later
        return {"time": f"{wake:%H:%M}", "reason": f"Schule ab {span[0]:%H:%M}", "source": "schule",
                "first": f"{span[0]:%H:%M}"}
    leave = None
    try:
        plan = await routines.plan_bus(svc, day)
        if plan:
            leave = datetime.fromisoformat(plan["dep"])
    except Exception:  # noqa: BLE001
        leave = None
    leave = leave or span[0] - timedelta(minutes=30)
    wake = leave - timedelta(minutes=p["prep_min"])
    return {"time": f"{wake:%H:%M}", "reason": f"Schule ab {span[0]:%H:%M}", "source": "schule",
            "first": f"{span[0]:%H:%M}"}


async def school_planned(svc: Services, day: date, fresh: bool = False) -> dict | None:
    """Schulwecker mit „Festhalten“ ab 20:00 am Vorabend. fresh=True (Abruf durch den Kurzbefehl): frisch in Untis
    nachsehen – nur wenn die 1. Stunde ausfällt (Schule später/gar nicht), wird neu geplant."""
    now = svc.now()
    frozen_all = {d: v for d, v in (svc.store.get(FROZEN) or {}).items() if d >= (now.date() - timedelta(days=1)).isoformat()}
    k = day.isoformat()
    fz = frozen_all.get(k)
    if fz is None:
        a = await school_alarm(svc, day)
        if now >= datetime.combine(day - timedelta(days=1), FREEZE_AT, svc.settings.tz):
            frozen_all[k] = {"time": a["time"], "first": a["first"], "reason": a["reason"]} if a else {"none": True}
            svc.store.set(FROZEN, frozen_all)
        return a
    if fz.get("none"):
        return None
    if fresh:
        try:
            new = await school_alarm(svc, day, fresh=True)
        except Exception:  # noqa: BLE001 – Untis nicht erreichbar: alter Plan bleibt
            new = fz
        if new is None or (new.get("first") or "") > fz["first"]:  # 1. Stunde fällt aus -> neu planen
            if new:  # der neue Wecker klingelt frühestens 5 Min. nach der Kontrolle (Zeit fürs Umstellen)
                h, m = map(int, new["time"].split(":"))
                w = datetime.combine(day, time(h, m), svc.settings.tz)
                if w < now + timedelta(minutes=5):
                    w = (now + timedelta(minutes=6)).replace(second=0, microsecond=0)
                    new = {**new, "time": f"{w:%H:%M}"}
            frozen_all[k] = ({"time": new["time"], "first": new["first"], "reason": new["reason"], "moved": fz["time"]}
                             if new else {"none": True, "moved": fz["time"]})
            svc.store.set(FROZEN, frozen_all)
            try:
                await svc.wa.send(f"⏰ Die 1. Stunde fällt aus – dein Wecker ist jetzt um *{new['time']}* "
                                  f"({new['reason']})." if new else "⏰ Heute fällt die Schule aus – der Wecker ist aus.")
            except Exception:  # noqa: BLE001
                pass
            return {**new, "source": "schule"} if new else None
    return {**fz, "source": "schule"}


def late_due(svc: Services, now: datetime) -> datetime | None:
    """Wann die letzte Kontrolle (5 Min. vor dem festgelegten Schulwecker) fällig ist – für den Minutentakt."""
    fz = (svc.store.get(FROZEN) or {}).get(now.date().isoformat())
    if not fz or fz.get("none") or fz.get("late"):
        return None
    h, m = map(int, fz["time"].split(":"))
    due = datetime.combine(now.date(), time(h, m), svc.settings.tz) - timedelta(minutes=5)
    return due if now < due + timedelta(minutes=5) else None


async def late_check(svc: Services, now: datetime) -> None:
    """Kurz vor dem Wecker noch einmal in Untis schauen. Den iPhone-Wecker kann der Server nicht mehr ändern –
    fällt die 1. Stunde jetzt doch aus, kommt nur eine Mitteilung."""
    due = late_due(svc, now)
    if due is None or not due <= now < due + timedelta(minutes=5):
        return
    k = now.date().isoformat()
    all_ = svc.store.get(FROZEN) or {}
    fz = {**all_[k], "late": True}
    all_[k] = fz
    svc.store.set(FROZEN, all_)
    entry = _all(svc).get(k)
    if entry or not prefs(svc)["school_auto"]:
        return  # eigener Wecker oder Schulwecker aus
    try:
        new = await school_alarm(svc, now.date(), fresh=True)
    except Exception:  # noqa: BLE001
        return
    if new is None:
        await svc.wa.send("ℹ️ Heute fällt die Schule aus – du kannst nach dem Wecker weiterschlafen.")
    elif (new.get("first") or "") > fz["first"]:
        await svc.wa.send(f"ℹ️ Die 1. Stunde fällt doch aus – Schule erst ab {new['first']}. Dein Wecker klingelt "
                          f"trotzdem gleich, danach kannst du bis {new['time']} liegen bleiben.")


async def alarm_for(svc: Services, day: date, fresh: bool = False) -> dict | None:
    entry = _all(svc).get(day.isoformat())
    if entry and entry.get("off"):
        return None
    if entry and entry.get("time"):
        return {**entry, "source": "gestellt"}
    if prefs(svc)["school_auto"]:
        return await school_planned(svc, day, fresh)
    return None


async def next_alarm(svc: Services, now: datetime | None = None, fresh: bool = False) -> tuple[datetime, dict] | None:
    """Der nächste Wecker in den kommenden 24 Stunden (fresh=True: Abruf durch den iPhone-Kurzbefehl)."""
    now = now or svc.now()
    for i in range(2):
        d = now.date() + timedelta(days=i)
        a = await alarm_for(svc, d, fresh)
        if not a:
            continue
        h, m = a["time"].split(":")
        at = datetime.combine(d, time(int(h), int(m)), svc.settings.tz)
        if now < at <= now + timedelta(hours=24):
            return at, a
    return None


def sync_hint(svc: Services) -> dict:
    out = {"aufs_iphone": "Der Wecker kommt automatisch aufs iPhone, sobald du dein Handy ans Laden hängst (und abends um 20:00)."}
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
                f"🔌 Er kommt automatisch aufs iPhone, sobald du dein Handy ans Laden hängst (und abends um 20:00)." + link)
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


async def first_period(svc: Services, days: int = 21) -> str | None:
    """Beginn der 1. Stunde (frühester Schulbeginn der nächsten Wochen) als HH:MM."""
    from .integrations.untis import school_span
    today = svc.now().date()
    starts = []
    for i in range(days):
        try:
            lessons = await svc.lessons(today + timedelta(days=i))
        except Exception:  # noqa: BLE001
            lessons = None
        span = school_span(lessons) if lessons else None
        if span:
            starts.append(f"{span[0]:%H:%M}")
    return min(starts) if starts else None


async def set_school_time(svc: Services, hhmm: str | None, shift: bool = True) -> dict:
    p = prefs(svc)
    if hhmm is None:
        p.update(school_time=None)
    else:
        p.update(school_auto=True, school_time=hhmm, school_shift=shift, school_ref=await first_period(svc))
    svc.store.set(PREF_KEY, p)
    return p


_SCHOOL = _re.compile(r"^(?:bitte\s+)?(?:stell(?:e)?\s+)?(?:den\s+|meinen\s+)?schulwecker\s+(?P<always>immer\s+)?"
                      r"(?:auf\s+|um\s+|für\s+)?(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?:uhr)?(?:\s+stellen)?$")
_SCHOOL_ONOFF = _re.compile(r"^(?:den\s+|meinen\s+)?schulwecker\s+(?P<p>an|aus|ein|ausschalten|einschalten)$")


async def school_quick(svc: Services, text: str) -> str | None:
    """„Schulwecker 5:30“, „Schulwecker immer 5:30“, „Schulwecker aus“ – ohne KI."""
    t = _re.sub(r"\s+", " ", (text or "").lower().strip().rstrip(".!?")).strip()
    if m := _SCHOOL_ONOFF.match(t):
        p = prefs(svc)
        p["school_auto"] = m["p"] in ("an", "ein", "einschalten")
        svc.store.set(PREF_KEY, p)
        return "🏫 Schulwecker " + ("an ✅" if p["school_auto"] else "aus 🔕") + " – gilt nur für Schultage aus Untis."
    m = _SCHOOL.match(t)
    if not m:
        return None
    h, mi = int(m["h"]), int(m["m"] or 0)
    if h > 23 or mi > 59:
        return None
    p = await set_school_time(svc, f"{h:02d}:{mi:02d}", shift=not m["always"])
    lines = [f"🏫 Schulwecker: an Schultagen um *{h:02d}:{mi:02d}*"]
    if p["school_ref"] and p["school_shift"]:
        lines[0] += f" (wenn du zur 1. Stunde um {p['school_ref']} hast)."
        lines.append("Fängt die Schule später an, weckt er dich entsprechend später. Lieber immer gleich? "
                     f"Schreib „Schulwecker immer {h:02d}:{mi:02d}“.")
    else:
        lines[0] += "."
    lines.append("Ferien, freie Tage und Ausfall der ersten Stunden erkennt er aus Untis. "
                 "Einzelne Tage änderst du mit „Morgen kein Wecker“ oder „Weck mich morgen um …“.")
    nxt = await alarm_for(svc, svc.now().date() + timedelta(days=1))
    lines.append(f"⏰ Morgen: *{nxt['time']}*" if nxt else "⏰ Morgen: kein Wecker (keine Schule)")
    return "\n".join(lines)
