"""Alles, was zu festen Zeiten von selbst passiert."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from . import (ab, agent, alarm, geschenke, planner, errors, brain, coach, improve, smart, kitchen, lights, market, reminders, routines, screentime,
               voice)
from .integrations import news
from .integrations.icloud_calendar import format_event
from .integrations.untis import format_day, school_span
from .db import topic_for
from .services import Services

from .integrations.icloud_calendar import CalendarAuthError, CalendarOfflineError

log = logging.getLogger(__name__)
WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def has_gw(svc: Services, lessons: list[dict] | None) -> bool:
    if not lessons:
        return False
    wanted = svc.settings.gw_subjects
    return any(not x["cancelled"] and (x["subject"].lower() in wanted or x["subject_long"].lower() in wanted)
               for x in lessons)


async def morning_brief(svc: Services, now: datetime | None = None) -> str:
    now = now or svc.now()
    lines = [f"☀️ *Guten Morgen!* Heute ist {WEEKDAYS[now.weekday()]}, der {now:%d.%m.%Y}."]

    # Termine der nächsten 3 Tage (heute + 2)
    start = datetime.combine(now.date(), time(0), svc.settings.tz)
    try:
        events = await svc.calendar.list_events(start, start + timedelta(days=3))
        lines.append("\n📅 *Termine (nächste 3 Tage):*")
        lines += [f"• {format_event(e)}" for e in events] or ["• keine"]
    except Exception as e:  # noqa: BLE001
        lines.append(f"\n📅 Kalender nicht erreichbar: {e}")

    lessons = await svc.lessons(now.date(), use_cache=False)
    if lessons is not None:
        lines.append("\n🏫 *Stundenplan heute:*")
        lines.append(format_day(lessons))

    try:
        plan = await routines.plan_bus(svc, now.date())
        if plan:
            lines.append(routines.bus_text(plan))
    except Exception:  # noqa: BLE001
        log.exception("Busplanung fehlgeschlagen")

    w = await routines.weather_line(svc, now.date(), "Wetter heute")
    if w:
        lines.append("\n" + w)

    if kitchen.is_kitchen_day(svc, now):
        lines.append(f"\n🍽️ Heute hast du *Küchendienst*. Ich frage um {kitchen.cfg(svc).kitchen_first_ask} Uhr nach.")

    if market.is_trading_day(now.astimezone(market.NY).date()):
        lines.append("📈 NYSE öffnet heute um 15:30 Uhr.")

    todos = svc.store.open_todos()
    today_iso = now.date().isoformat()
    due = [t for t in todos if t.get("remind_date") and t["remind_date"] <= today_iso]
    if due:
        lines.append("\n✅ *Heute zu erledigen:*")
        lines += [f"• {t['text']}" + (f" ({t['due_time']})" if t.get("due_time") else "") for t in due]
    rest = len(todos) - len(due)
    if rest > 0:
        lines.append(f"📋 Dazu {rest} weitere{'s' if rest == 1 else ''} To-do{'s' if rest != 1 else ''} ohne Termin.")

    cds = await routines.countdown_lines(svc, now.date())
    if cds:
        lines.append("\n" + "\n".join(cds))
    learned = svc.store.get("learned_last")
    if learned and learned.get("date") == (now.date() - timedelta(days=1)).isoformat():
        lines.append("\n🧠 Gestern über dich dazugelernt: " + "; ".join(learned["facts"])
                     + "\n(Falls was falsch ist, sag einfach „vergiss …“)")
    return "\n".join(lines)


async def gw_news(svc: Services, now: datetime | None = None) -> str | None:
    now = now or svc.now()
    items = await news.headlines()
    if not items:
        return None
    material = "\n".join(f"- [{i['topic']}] {i['title']}: {i['summary']}" for i in items)
    instruction = ("Heute habe ich GW (Geschichte/Geografie/Wirtschaft) in der Schule. Erzähle mir aus diesen "
                   "Schlagzeilen die 5 wichtigsten aktuellen Geschehnisse in Deutschland und der Welt – je 1–2 "
                   "Sätze, verständlich für einen Schüler, mit kurzem Hintergrund. Beginne mit '🌍 *GW heute – "
                   "das ist gerade wichtig:*'.")
    return await svc.llm.summarize(instruction, material, now) if svc.llm else material


async def job_morning(svc: Services, at_alarm: bool = False) -> None:
    """Morgenbrief: zur Weckzeit, wenn für heute ein Wecker gestellt ist, sonst um MORNING_BRIEF_TIME."""
    now = svc.now()
    key = f"morning_sent:{now.date().isoformat()}"
    if svc.store.get(key):
        return
    if not at_alarm and await alarm.alarm_for(svc, now.date()):
        return  # kommt dann zur Weckzeit (morning_at_alarm)
    svc.store.set(key, True)
    text = await morning_brief(svc, now)
    await svc.wa.send(text)
    if voice.settings(svc).get("morning"):
        await voice.send_spoken(svc, text)
    lessons = await svc.lessons(now.date())
    if has_gw(svc, lessons):
        text = await gw_news(svc, now)
        if text:
            await svc.wa.send(text)


async def job_lights_off(svc: Services) -> None:
    if svc.govee.configured:
        try:
            await svc.govee.control(None, power=False)
        except Exception as e:  # noqa: BLE001
            log.exception("Licht aus fehlgeschlagen")
            await svc.wa.send(f"⚠️ Konnte das Licht um {svc.settings.lights_off_time} nicht ausschalten: {e}")


async def job_market_open(svc: Services) -> None:
    now_ny = datetime.now(market.NY)
    if market.is_trading_day(now_ny.date()):
        await svc.wa.send(market.open_message(now_ny, svc.settings.tz, svc.settings.market_reminder_minutes_before))


async def job_event_reminders(svc: Services, now: datetime | None = None) -> None:
    """Erinnert ca. EVENT_REMINDER_MINUTES vor jedem Termin mit Uhrzeit (einmal pro Termin)."""
    if not svc.calendar.configured or svc.settings.event_reminder_minutes <= 0:
        return
    now = now or svc.now()
    horizon = now + timedelta(minutes=svc.settings.event_reminder_minutes)
    try:
        events = await svc.calendar.list_events(now, horizon)
    except (CalendarAuthError, CalendarOfflineError) as e:  # Zugangsdaten/Netz, kein Programmfehler – nächster Versuch in 5 Minuten
        log.warning("Termin-Erinnerungen übersprungen: %s", e)
        return
    sent = set(svc.store.get("reminded_events", []))
    for ev in events:
        if ev["all_day"] or ev["start"] < now:
            continue
        key = f"{ev['uid']}@{ev['start'].isoformat()}"
        if key in sent:
            continue
        mins = int((ev["start"] - now).total_seconds() // 60)
        loc = f" – {ev['location']}" if ev.get("location") else ""
        await svc.wa.send(f"⏰ In {mins} Minuten: *{ev['summary']}* ({ev['start']:%H:%M} Uhr){loc}")
        sent.add(key)
    svc.store.set("reminded_events", sorted(sent)[-300:])


async def job_refresh_untis(svc: Services) -> None:
    """Holt den Stundenplan neu und meldet Ausfälle/Vertretungen/Raumänderungen."""
    await routines.job_untis_changes(svc)


FOCUS_KEY = "focus_prefs"  # {"on", "school", "sleep", "sleep_from", "sleep_to"} – je Konto im eigenen Tresor


def focus_prefs(svc: Services) -> dict:
    """Einstellungen für „Nicht stören“. Admin: Schule wie bisher an; neue Konten: erst aus, bis man es anschaltet."""
    st = svc.store.get(FOCUS_KEY) or {}
    return {"on": bool(st.get("on", not svc.guest)), "school": bool(st.get("school", True)),
            "sleep": bool(st.get("sleep", False)), "sleep_from": st.get("sleep_from") or "22:30",
            "sleep_to": st.get("sleep_to") or "06:30"}


def _hm(v: str) -> time:
    h, m = (int(x) for x in v.split(":"))
    return time(h, m)


def in_sleep(p: dict, now: datetime) -> bool:
    a, b, t = _hm(p["sleep_from"]), _hm(p["sleep_to"]), now.time()
    return (a <= t < b) if a < b else (t >= a or t < b)


async def focus_state(svc: Services, now: datetime | None = None) -> dict:
    """Soll gerade 'Nicht stören' an sein? (Schulzeit laut Untis ± Puffer, Schlafenszeit, Fokus-Timer)"""
    now = now or svc.now()
    p = focus_prefs(svc)
    if not p["on"]:
        return {"dnd": False, "reason": "Nicht stören ist in YPA ausgeschaltet", "school_today": None}
    if lights.pomodoro_focus_active(svc, now):
        return {"dnd": True, "reason": "Fokus-Timer läuft", "school_today": None}
    if p["sleep"] and in_sleep(p, now):
        return {"dnd": True, "reason": "Schlafenszeit", "school_today": None}
    if not p["school"]:
        return {"dnd": False, "reason": "Schule ist ausgeschaltet", "school_today": None}
    lessons = await svc.lessons(now.date())
    if lessons is None:
        return {"dnd": False, "reason": "Untis nicht eingerichtet", "school_today": None}
    span = school_span(lessons)
    if not span:
        return {"dnd": False, "reason": "heute keine Schule", "school_today": False}
    buf = timedelta(minutes=svc.settings.focus_buffer_min)
    start, end = span[0] - buf, span[1]
    return {"dnd": start <= now < end, "school_today": True,
            "school_start": f"{span[0]:%H:%M}", "school_end": f"{span[1]:%H:%M}",
            "reason": "Schulzeit" if start <= now < end else "außerhalb der Schulzeit"}


async def focus_switch_times(svc: Services, days: int = 14) -> dict:
    """Alle Uhrzeiten, zu denen der Kurzbefehl laufen sollte (Schulbeginn - Puffer, Schulende, Schlafenszeit)."""
    p = focus_prefs(svc)
    today = svc.now().date()
    buf = timedelta(minutes=svc.settings.focus_buffer_min)
    starts, ends = set(), set()
    err = ""
    if p["school"]:
        for i in range(days):
            lessons = await svc.lessons(today + timedelta(days=i), use_cache=False)
            if lessons is None:
                err = "Untis nicht eingerichtet oder nicht erreichbar"
                break
            span = school_span(lessons)
            if span:
                starts.add(f"{span[0] - buf:%H:%M}")
                ends.add(f"{span[1]:%H:%M}")
    if p["sleep"]:
        starts.add(p["sleep_from"])
        ends.add(p["sleep_to"])
    if err and not starts:
        return {"error": err}
    return {"an_um": sorted(starts), "aus_um": sorted(ends)}


BACKUP_KEEP = 2  # Sicherungen der letzten 2 Tage (spart Speicher; ältere holt die Wochen-Sicherung)


async def job_backup(svc: Services) -> None:
    """Jede Nacht eine Sicherung der Datenbank (die letzten 2 Tage bleiben liegen)."""
    import glob
    import os
    if getattr(svc.store, "path", ":memory:") == ":memory:":
        return
    d = os.path.join(svc.settings.data_dir, "backups")
    os.makedirs(d, exist_ok=True)
    dest = os.path.join(d, f"assistant-{svc.now():%Y-%m-%d}.db")
    await asyncio.to_thread(svc.store.backup, dest)
    for old in sorted(glob.glob(os.path.join(d, "assistant-*.db")))[:-BACKUP_KEEP]:
        os.remove(old)
    log.info("Datenbank gesichert: %s", dest)
    tenants = getattr(svc, "tenants", None)
    if tenants is not None:
        n = await asyncio.to_thread(backup_guests, tenants, d, f"{svc.now():%Y-%m-%d}")
        log.info("%s Nutzerkonten gesichert", n)


BACKUP_CMD = ("mkdir -p ~/ypa-backup && ssh -o StrictHostKeyChecking=accept-new -i ssh.key ubuntu@{host} \"cd ~/market-intel/assistant && sudo tar czf - "
              "data/backups\" > ~/ypa-backup/sicherung-$(date +%F).tar.gz && ls -lh ~/ypa-backup")


def backup_reminder_text(svc: Services) -> str:
    from urllib.parse import urlsplit
    host = urlsplit(svc.settings.base_url or "").hostname or "DEINE-SERVER-ADRESSE"  # Domain zeigt auf den Server
    return ("💾 *Wochen-Sicherung*\n"
            "Zeit für deine Sicherungskopie (dauert 1 Minute):\n"
            "1. Oracle Cloud Shell öffnen\n"
            "2. Diesen Befehl einfügen (antippen zum Kopieren):\n"
            f"`{BACKUP_CMD.format(host=host)}`\n"
            "3. Ganz unten steht dann die neue Datei mit Datum.\n\n"
            "_Sind mehr als 4 Dateien in der Liste, kannst du die ältesten löschen. "
            "Die Datei enthält die Chats deiner Nutzer – an niemanden weitergeben._")


async def job_backup_reminder(svc: Services) -> None:
    """Sonntagabend: den Admin an die wöchentliche Kopie der Sicherungen außerhalb des Servers erinnern."""
    if svc.store.get("backup_reminder_off"):
        return
    await svc.wa.send(backup_reminder_text(svc))


def backup_guests(tenants, backup_dir: str, day: str) -> int:
    """Jedes Nutzerkonto einzeln sichern (nacheinander, damit der Server nachts nicht ausgelastet ist).
    Liest die Datei direkt – das Konto muss dafür nicht geöffnet werden."""
    import glob
    import os
    import shutil
    import sqlite3
    base = os.path.join(backup_dir, "users")
    keep = set()
    n = 0
    for folder in tenants.guest_folders():
        if folder in getattr(tenants, "deleted", ()):
            continue
        keep.add(folder)
        src = os.path.join(tenants.path(folder), "assistant.sqlite3")
        if not os.path.exists(src):
            continue
        d = os.path.join(base, folder)
        os.makedirs(d, exist_ok=True)
        try:
            con, tgt = sqlite3.connect(src, timeout=30), sqlite3.connect(os.path.join(d, f"assistant-{day}.db"))
            try:
                con.backup(tgt)
                tgt.execute("PRAGMA journal_mode=DELETE")  # Sicherung = eine einzige Datei
            finally:
                tgt.close()
                con.close()
            if folder in getattr(tenants, "deleted", ()) or not os.path.isdir(tenants.path(folder)):  # währenddessen gelöscht
                shutil.rmtree(d, ignore_errors=True)
                continue
            n += 1
        except Exception:  # noqa: BLE001 – ein kaputtes Konto darf die anderen nicht aufhalten
            log.exception("Sicherung von %s fehlgeschlagen", folder)
            continue
        for old in sorted(glob.glob(os.path.join(d, "assistant-*.db")))[:-BACKUP_KEEP]:
            for f in (old, old + "-wal", old + "-shm"):
                if os.path.exists(f):
                    os.remove(f)
    # Sicherungen gelöschter Konten nicht aufheben (Datenschutz)
    if os.path.isdir(base):
        for name in os.listdir(base):
            if name not in keep:
                shutil.rmtree(os.path.join(base, name), ignore_errors=True)
    return n


async def job_billing(svc: Services) -> None:
    """Fällige Premium-Monatsbeiträge vom hinterlegten Zahlungsmittel abbuchen."""
    fn = getattr(svc, "run_billing", None)
    if fn is not None:
        r = await fn()
        if r:
            log.info("Abbuchungen: %s", r)


async def job_cleanup_inactive(svc: Services) -> None:
    """Konten, die 12 Monate nicht genutzt wurden: 30 Tage vorher warnen, dann löschen (Datenschutz)."""
    fn = getattr(svc, "cleanup_inactive", None)
    if fn is not None:
        n = await fn()
        if n:
            log.info("%s inaktive Konten gelöscht", n)


JOB_TOPICS = {  # Job -> Themen-Chat für seine Nachrichten
    "morning": "tagesupdate", "evening": "tagesupdate", "weekly": "planung", "lights_off": "licht",
    "market": "boerse", "price_alerts": "boerse", "market_report": "boerse", "wishlist": "beobachtet",
    "event_reminders": "termine", "untis": "termine", "followups": "termine", "watches": "beobachtet",
    "cards": "lernen", "week_review": "lernen", "billing": "konto", "bus": "unterwegs", "leave": "unterwegs",
    "self_review": "system", "condense": "system", "error_report": "system", "backup": "system", "backup_reminder": "system",
    "inactive": "system", "learn": "system", "health": "system",
}


def in_topic(fn, key: str):
    """Job so verpacken, dass alles, was er schickt, im Themen-Chat landet (Standard: Mitteilungen)."""
    async def job(*a, **kw):
        with topic_for(key):
            return await fn(*a, **kw)
    job.__name__ = getattr(fn, "__name__", "job")
    return job


def setup_scheduler(svc: Services) -> AsyncIOScheduler:
    s = svc.settings
    tz = s.tz
    sch = AsyncIOScheduler(timezone=tz)
    _add = sch.add_job

    def add_job(fn, trigger, id, **kw):  # noqa: A002 - wie bei APScheduler
        if id != "minute":  # der Minuten-Takt ordnet selbst je Aufgabe zu
            fn = in_topic(fn, JOB_TOPICS.get(id, "mitteilungen"))
        return _add(fn, trigger, id=id, **kw)
    sch.add_job = add_job
    mb, lo = s.t(s.morning_brief_time), s.t(s.lights_off_time)
    common = {"args": [svc], "misfire_grace_time": 300, "coalesce": True, "max_instances": 1}

    sch.add_job(job_morning, CronTrigger(hour=mb.hour, minute=mb.minute, timezone=tz), id="morning", **common)
    sch.add_job(job_lights_off, CronTrigger(hour=lo.hour, minute=lo.minute, timezone=tz), id="lights_off", **common)

    open_ny = datetime.combine(datetime.now(market.NY).date(), market.OPEN) - timedelta(
        minutes=s.market_reminder_minutes_before)
    sch.add_job(job_market_open, CronTrigger(day_of_week="mon-fri", hour=open_ny.hour, minute=open_ny.minute,
                                             timezone=market.NY), id="market", **common)

    sch.add_job(minute_tick, CronTrigger(minute="*", timezone=tz), id="minute", **common)
    sch.add_job(job_event_reminders, CronTrigger(minute="*/5", timezone=tz), id="event_reminders", **common)
    sch.add_job(job_refresh_untis, CronTrigger(hour="5-21", minute="10,40", timezone=tz), id="untis", **common)

    def at(value: str):
        t_ = s.t(value)
        return {"hour": t_.hour, "minute": t_.minute, "timezone": tz}

    sch.add_job(send_job(routines.evening_brief), CronTrigger(**at(s.evening_brief_time)), id="evening", **common)
    sch.add_job(send_job(routines.weekly_preview), CronTrigger(day_of_week="sun", **at(s.weekly_preview_time)),
                id="weekly", **common)
    sch.add_job(improve.job_review, CronTrigger(day_of_week="sun", hour=19, minute=0, timezone=tz),
                id="self_review", **common)
    sch.add_job(agent.job_watches, CronTrigger(minute="*/15", timezone=tz), id="watches", **common)
    sch.add_job(agent.job_condense, CronTrigger(hour=3, minute=20, timezone=tz), id="condense", **common)
    sch.add_job(coach.job_cards_due, CronTrigger(hour=16, minute=30, timezone=tz), id="cards", **common)
    sch.add_job(send_job(coach.week_review), CronTrigger(day_of_week="sun", hour=17, minute=30, timezone=tz),
                id="week_review", **common)
    sch.add_job(smart.job_event_followups, CronTrigger(hour=18, minute=30, timezone=tz), id="followups", **common)
    sch.add_job(errors.job_report, CronTrigger(minute="*/5", timezone=tz), id="error_report", **common)
    sch.add_job(job_backup, CronTrigger(hour=3, minute=40, timezone=tz), id="backup", **common)
    sch.add_job(job_backup_reminder, CronTrigger(day_of_week="sun", hour=18, minute=7, timezone=tz),
                id="backup_reminder", **common)
    sch.add_job(job_billing, CronTrigger(hour=6, minute=15, timezone=tz), id="billing", **common)
    sch.add_job(job_cleanup_inactive, CronTrigger(hour=4, minute=20, timezone=tz), id="inactive", **common)
    sch.add_job(brain.job_learn, CronTrigger(hour=23, minute=40, timezone=tz), id="learn", **common)
    sch.add_job(routines.job_health, CronTrigger(**at(s.health_check_time)), id="health", **common)
    sch.add_job(routines.job_birthdays, CronTrigger(hour=9, minute=0, timezone=tz), id="birthdays", **common)
    sch.add_job(routines.job_bus_watch, CronTrigger(hour="5-9", minute="*/5", timezone=tz), id="bus", **common)
    sch.add_job(routines.job_leave_reminders, CronTrigger(minute="*/15", timezone=tz), id="leave", **common)
    sch.add_job(routines.job_training_followup, CronTrigger(minute="*/10", timezone=tz), id="training", **common)
    sch.add_job(routines.job_price_alerts, CronTrigger(day_of_week="mon-fri", hour="8-22", minute="*/10",
                                                       timezone=tz), id="price_alerts", **common)
    sch.add_job(routines.job_market_report, CronTrigger(day_of_week="mon-fri", hour=16, minute=10,
                                                        timezone=market.NY), id="market_report", **common)
    sch.add_job(routines.job_wishlist_prices, CronTrigger(hour=11, minute=20, timezone=tz), id="wishlist", **common)
    return sch


def send_job(builder):
    """Macht aus einer Text-Funktion (svc -> str) einen Job, der den Text schickt."""
    async def job(svc: Services) -> None:
        text = await builder(svc)
        if text:
            await svc.wa.send(text)
    job.__name__ = f"send_{builder.__name__}"
    return job


async def morning_at_alarm(svc: Services, now: datetime) -> None:
    a = await alarm.alarm_for(svc, now.date())
    if not a:
        return
    h, m = a["time"].split(":")
    wake = now.replace(hour=int(h), minute=int(m), second=0, microsecond=0)
    if wake <= now < wake + timedelta(hours=2):
        await job_morning(svc, at_alarm=True)


class _TestPush:
    """Testkonto: Nachricht in seinen Chat, Banner auf die eigenen Geräte – hat es keine, auf die des Besitzers
    (der Besitzer schaut das Testkonto ja auf seinem Handy an)."""

    def __init__(self, wa, gsvc, root):
        self._inner, self._gsvc, self._root = getattr(wa, "_inner", wa), gsvc, root

    def __getattr__(self, name):
        return getattr(self._inner, name)

    async def _push(self, text: str) -> None:
        from .webapp import push_all
        try:
            if not await push_all(self._gsvc, text):
                await push_all(self._root, text, "Testkonto")
        except Exception:  # noqa: BLE001
            log.exception("Push für Testkonto fehlgeschlagen")

    async def send(self, text: str, *a, **kw) -> bool:
        ok = await self._inner.send(text, *a, **kw)
        await self._push(text)
        return ok

    async def send_buttons(self, text: str, buttons: list[str]) -> bool:
        ok = await self._inner.send_buttons(text, buttons)
        await self._push(text)
        return ok


async def minute_tick(svc: Services) -> None:
    now = svc.now()
    for name, fn, key in (("Küchendienst", kitchen.tick, "mitteilungen"), ("Erinnerungen", reminders.tick, "todos"),
                          ("Licht", lights.tick, "licht"), ("Morgenbrief zur Weckzeit", morning_at_alarm, "tagesupdate"),
                          ("Rückfragen", smart.followup_tick, "mitteilungen"),
                          ("KI-Routinen", agent.routines_tick, "mitteilungen"),
                          ("Bildschirmzeit", screentime.tick, "bildschirm"),
                          ("Fristen & Abos", planner.tick, "fristen"), ("A nach B", ab.tick, "unterwegs"),
                          ("Schulwecker-Kontrolle", alarm.late_check, "mitteilungen"),
                          ("Schulwecker-Frage", alarm.prep_tick, "mitteilungen"),
                          ("Schulweg", lambda s_, n_: ab.watch_tick(s_, n_, morning=False), "unterwegs"),
                          ("Geschenke", geschenke.tick, "mitteilungen")):
        try:
            with topic_for(key):
                await fn(svc, now)
        except Exception:  # noqa: BLE001
            log.exception("%s-Takt fehlgeschlagen", name)
    # Weitere App-Konten: ihre Erinnerungen laufen in ihrem eigenen Tresor
    tenants = getattr(svc, "tenants", None)
    if tenants is not None:
        from .tenants import enabled
        from .errors import CURRENT_USER
        tests = {r["folder"] for r in svc.store.query("SELECT folder FROM app_users WHERE test IS NOT NULL")}
        for uid, folder in tenants.guest_accounts():
            if folder in tests:  # Admin-Testkonten: nichts von selbst – aber selbst angelegte Erinnerungen kommen an
                try:
                    gsvc, _ = tenants.open(folder, tick=True)
                    real_wa, gsvc.wa = gsvc.wa, _TestPush(gsvc.wa, gsvc, svc)
                    try:
                        with topic_for("todos"):
                            await reminders.reminders_tick(gsvc, now)
                    finally:
                        gsvc.wa = real_wa
                except Exception:  # noqa: BLE001
                    log.exception("Erinnerungen eines Testkontos fehlgeschlagen")
                continue
            token = CURRENT_USER.set(uid)  # Fehler dieses Kontos tauchen beim Admin unter seinem Namen auf
            quiet = tenants.quiet.get(folder)
            if quiet and now < quiet:  # in diesem Konto ist gerade nichts fällig -> gar nicht erst öffnen
                CURRENT_USER.reset(token)
                continue
            try:
                gsvc, _ = tenants.open(folder, tick=True)
                with topic_for("todos"):
                    await reminders.tick(gsvc, now)
                from .webapp import birthday_tick
                with topic_for("mitteilungen"):
                    await birthday_tick(svc, gsvc, uid, now)
                from . import premium, pro
                with topic_for("mitteilungen"):
                    await pro.tick(svc, gsvc, now)
                await premium.tick(svc, gsvc, now)  # Abendcheck & Wochenrückblick (Premium)
                with topic_for("unterwegs"):
                    await ab.tick(gsvc, now)  # A nach B: unterwegs begleiten
                    if premium.feature(svc, gsvc, "schulweg"):
                        await ab.watch_tick(gsvc, now)  # Schulweg-Wächter (Premium, Schüler-Pro)
                if premium.has(svc, gsvc):
                    with topic_for("mitteilungen"):
                        await geschenke.tick(gsvc, now)  # 14 Tage vor einem Geburtstag: Geschenk-Ideen
                if "wecker" in enabled(gsvc):
                    with topic_for("mitteilungen"):
                        await alarm.late_check(gsvc, now)  # kurz vor dem Schulwecker: fällt die 1. Stunde aus?
                        await alarm.prep_tick(gsvc, now)  # einmal im Chat fragen: wie lange zum Fertigmachen?
                if "screen" in enabled(gsvc):
                    with topic_for("bildschirm"):
                        await screentime.tick(gsvc, now)
                tenants.quiet[folder] = guest_next_due(svc, gsvc, uid, now)
            except Exception:  # noqa: BLE001
                log.exception("Erinnerungen eines App-Kontos fehlgeschlagen")
            finally:
                CURRENT_USER.reset(token)


QUIET_MAX = timedelta(minutes=10)  # spätestens so oft wird jedes Konto trotzdem geprüft (Sicherheitsnetz)


def guest_next_due(root: Services, svc: Services, uid: int, now: datetime) -> datetime:
    """Wann in diesem Nutzerkonto frühestens wieder etwas fällig ist (Erinnerung, To-do-Nachfrage, Gewohnheit,
    Routine, Beobachtung, Morgenbrief, Geburtstag). Bis dahin wird das Konto im Minutentakt übersprungen.
    Jede Aktion des Nutzers in der App weckt das Konto sofort wieder auf (Tenants.open)."""
    soon = now + timedelta(minutes=1)
    try:
        when = [now + QUIET_MAX]

        def add(t: datetime | None) -> None:
            if t is not None:
                when.append(max(t, soon))

        def parse(v) -> datetime | None:
            try:
                t = datetime.fromisoformat(str(v))
                return t if t.tzinfo else t.replace(tzinfo=now.tzinfo)
            except (TypeError, ValueError):
                return None

        for r in svc.store.query("SELECT due_at FROM reminders WHERE active = 1"):
            add(parse(r["due_at"]))
        s = svc.settings
        start, end = s.t(s.todo_nag_start), s.t(s.todo_nag_end)
        if now.time() < start:
            window = datetime.combine(now.date(), start, now.tzinfo)
        elif now.time() >= end:
            window = datetime.combine(now.date() + timedelta(days=1), start, now.tzinfo)
        else:
            window = now
        for t in svc.store.open_todos():
            n = parse(t.get("next_nag")) if t.get("next_nag") else None
            if n is not None:
                add(max(n, window))
        reminded = set(svc.store.get(f"habit_reminded:{now.date().isoformat()}", []))
        for h in reminders.habits_overview(svc, now.date()):
            if h["remind_time"] and not h["done_today"] and h["id"] not in reminded:
                hh, mm = h["remind_time"].split(":")[:2]
                add(now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0))
        add(alarm.late_due(svc, now))  # letzte Kontrolle vor dem Schulwecker
        if svc.store.get(ab.TRIP):
            return soon  # Begleitung läuft -> jede Minute prüfen
        if any(e.get("open_since") for e in (svc.store.get(screentime.STATE) or {}).values()):
            return soon  # eine App läuft gerade -> jede Minute zählen
        from .tenants import pro_extras
        extras = pro_extras(root, svc)
        if "routinen" in extras:
            agent.ensure(svc)
            for r in svc.store.query("SELECT next_run FROM ai_routines WHERE active = 1"):
                add(parse(r["next_run"]))
        if "beobachten" in extras:
            last = parse(svc.store.get("watches_last"))
            add(last + timedelta(minutes=15) if last else soon)
        if "morgenbrief" in extras and not svc.store.get(f"morning_sent:{now.date().isoformat()}") and now.hour < 12:
            add(max(now.replace(hour=4, minute=0, second=0, microsecond=0), soon))
        from . import premium
        for t in premium.next_due(root, svc, now):
            add(t)
        from .webapp import BDAY_KEY, is_birthday
        if svc.store.get(BDAY_KEY) != now.year and is_birthday(root, uid, now.date()) is not None:
            add(now.replace(hour=8, minute=0, second=0, microsecond=0))
        return min(when)
    except Exception:  # noqa: BLE001 – im Zweifel lieber jede Minute prüfen
        log.exception("Nächster Termin eines Kontos nicht bestimmbar")
        return soon
