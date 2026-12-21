"""Pro-/Premium-Extras für Nutzerkonten: Morgenbrief, KI-Routinen und Webseiten-Beobachtung im eigenen Tresor.

Welche Extras ein Konto hat, steht in tenants.pro_extras (Premium: alle, Pro: drei passende zum Modul).
"""
from __future__ import annotations

import logging
from datetime import datetime, time, timedelta

from . import agent, alarm
from .db import topic_for
from .services import Services

log = logging.getLogger(__name__)

WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
BRIEF_TIME = time(6, 30)       # ohne Wecker kommt der Morgenbrief um 6:30
WATCH_EVERY = timedelta(minutes=15)
BRIEF_KEY = "brief_prefs"
BRIEF_DAYS = {"alle": range(7), "werktags": range(5), "wochenende": (5, 6)}
BRIEF_PARTS = ("termine", "mails", "wetter", "todos")
BRIEF_DEFAULT = {"on": True, "alarm": True, "time": "06:30", "days": "alle", "parts": {k: True for k in BRIEF_PARTS}}


def brief_prefs(svc: Services) -> dict:
    """Einstellungen für den Morgenbrief (Seite „Morgenbrief“ in der Einrichtung)."""
    p = {**BRIEF_DEFAULT, **(svc.store.get(BRIEF_KEY) or {})}
    p["parts"] = {**BRIEF_DEFAULT["parts"], **(p.get("parts") or {})}
    return p


def set_brief_prefs(svc: Services, data: dict) -> dict:
    p = brief_prefs(svc)
    for k in ("on", "alarm"):
        if k in data:
            p[k] = bool(data[k])
    if "time" in data:
        try:
            p["time"] = datetime.strptime(str(data["time"]).strip()[:5], "%H:%M").strftime("%H:%M")
        except ValueError:
            raise ValueError("Bitte eine Uhrzeit wie 06:30 angeben.") from None
    if data.get("days") in BRIEF_DAYS:
        p["days"] = data["days"]
    for k, v in (data.get("parts") or {}).items():
        if k in BRIEF_PARTS:
            p["parts"][k] = bool(v)
    svc.store.set(BRIEF_KEY, p)
    return p


BRIEF_TODAY = "brief_today"   # zuletzt gesendeter Morgenbrief (für „Heute steht an“)


def brief_info(svc: Services, now: datetime) -> dict:
    """Morgenbrief für „Heute steht an“: heutiger Text, sonst wann der nächste kommt."""
    p = brief_prefs(svc)
    last = svc.store.get(BRIEF_TODAY) or {}
    text = last.get("text") if last.get("date") == now.date().isoformat() else None
    nxt, day = None, None
    if p["on"]:
        h, m = (int(x) for x in p["time"].split(":"))
        for add in range(8):
            d = now + timedelta(days=add)
            if d.weekday() in BRIEF_DAYS[p["days"]] and (add or (now.hour, now.minute) < (h, m)):
                nxt, day = p["time"], ("heute" if add == 0 else "morgen" if add == 1 else WEEKDAYS[d.weekday()])
                break
    return {"on": p["on"], "alarm": p["alarm"], "text": text, "next": nxt, "day": day}


async def guest_brief(svc: Services, now: datetime | None = None) -> str:
    """Morgenbrief nur aus den eigenen, freigeschalteten Diensten (nichts vom Server-Besitzer)."""
    now = now or svc.now()
    part = brief_prefs(svc)["parts"]
    lines = [f"☀️ *Guten Morgen!* Heute ist {WEEKDAYS[now.weekday()]}, der {now:%d.%m.%Y}."]
    if part["termine"] and svc.calendar.configured:
        try:
            start = datetime.combine(now.date(), time(0), svc.settings.tz)
            evs = await svc.calendar.list_events(start, start + timedelta(days=1))
            lines.append("\n📅 *Termine heute:*")
            lines += [f"• {'ganztägig' if e.get('all_day') else e['start'].strftime('%H:%M')} {e.get('summary', '')}"
                      for e in evs] or ["• keine"]
        except Exception:  # noqa: BLE001
            lines.append("\n📅 Kalender gerade nicht erreichbar.")
    if part["termine"] and svc.untis.configured:
        try:
            from .integrations.untis import format_day
            lessons = await svc.lessons(now.date(), use_cache=False)
            if lessons is not None:
                lines.append("\n🏫 *Stundenplan heute:*\n" + (format_day(lessons) if lessons else "Keine Schule 🎉"))
        except Exception:  # noqa: BLE001
            lines.append("\n🏫 Stundenplan gerade nicht erreichbar.")
    try:
        from . import routines
        w = part["wetter"] and await routines.weather_line(svc, now.date(), "Wetter heute")
        if w:
            lines.append("\n" + w)
    except Exception:  # noqa: BLE001
        pass
    mails = (svc.store.get("mail_important") or {}).get("list") or []
    done = set(svc.store.get("mail_done") or [])
    mails = [m for m in mails if m["uid"] not in done]
    if mails and part["mails"]:
        lines.append("\n✉️ *Wichtige E-Mails:*")
        lines += [f"• {m['from']}: {m['subject']}" for m in mails[:5]]
    todos = svc.store.open_todos()
    today = now.date().isoformat()
    due = [t for t in todos if t.get("remind_date") and t["remind_date"] <= today]
    if not part["todos"]:
        pass
    elif due:
        lines.append("\n✅ *Heute zu erledigen:*")
        lines += [f"• {t['text']}" + (f" ({t['due_time']})" if t.get("due_time") else "") for t in due[:12]]
    elif not todos:
        lines.append("\n✅ Keine offenen To-dos – genieß den Tag!")
    return "\n".join(lines)


async def _brief_due(svc: Services, now: datetime) -> bool:
    key = f"morning_sent:{now.date().isoformat()}"
    if svc.store.get(key):
        return False
    p = brief_prefs(svc)
    if not p["on"] or now.weekday() not in BRIEF_DAYS[p["days"]]:
        return False
    a = None
    try:
        a = await alarm.alarm_for(svc, now.date()) if p["alarm"] else None
    except Exception:  # noqa: BLE001
        a = None
    if a:
        h, m = a["time"].split(":")
        at = now.replace(hour=int(h), minute=int(m), second=0, microsecond=0)
    else:
        h, m = (int(x) for x in p["time"].split(":"))
        at = now.replace(hour=h, minute=m, second=0, microsecond=0)
    import zlib
    at += timedelta(minutes=zlib.crc32(svc.settings.data_dir.encode()) % 6)  # Konten verteilt über 0–5 Min.
    return at <= now < at + timedelta(hours=2)


async def tick(root: Services, svc: Services, now: datetime) -> None:
    """Jede Minute für jedes Nutzerkonto: nur die Extras, die es gebucht hat."""
    from .tenants import pro_extras
    extras = pro_extras(root, svc)
    if not extras:
        return
    if "routinen" in extras:
        await agent.routines_tick(svc, now)
    if "beobachten" in extras:
        last = svc.store.get("watches_last")
        if not last or now - datetime.fromisoformat(last) >= WATCH_EVERY:
            svc.store.set("watches_last", now.isoformat())
            with topic_for("beobachtet"):
                await agent.job_watches(svc)
    if "morgenbrief" in extras and await _brief_due(svc, now):
        svc.store.set(f"morning_sent:{now.date().isoformat()}", True)
        text = await guest_brief(svc, now)
        svc.store.set(BRIEF_TODAY, {"date": now.date().isoformat(), "text": text})
        with topic_for("tagesupdate"):
            await svc.wa.send(text)
