"""Zusätzliche Routinen: Abendbrief, Wochenvorschau, Countdowns, Geburtstage, Bus-Alarm,
Los-geh-Erinnerungen, Untis-Änderungen, Training-Nachfrage, Kurs- und Preisalarme, Börsenbericht."""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta

from . import market
from .integrations import weather as wx
from .integrations.db_transport import format_journeys
from .integrations.icloud_calendar import format_event
from .integrations.stocks import INDICES, format_quote
from .integrations.untis import school_span
from .reminders import add_reminder, habits_overview
from .school import lesson_changes
from .services import Services, _from_json
from .status import check_all

log = logging.getLogger(__name__)
WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
WD = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def _day_start(svc: Services, d: date) -> datetime:
    return datetime.combine(d, time(0), svc.settings.tz)


def _is(ev: dict, *words: str) -> bool:
    hay = f"{ev.get('calendar') or ''} {ev.get('summary') or ''}".lower()
    return any(w in hay for w in words)


async def _events(svc: Services, start: date, days: int) -> list[dict] | None:
    if not svc.calendar.configured:
        return None
    try:
        return await svc.calendar.list_events(_day_start(svc, start), _day_start(svc, start + timedelta(days=days)))
    except Exception:  # noqa: BLE001
        log.exception("Kalender nicht abrufbar")
        return None


# --- Wetter ----------------------------------------------------------------
async def weather_line(svc: Services, day: date, label: str) -> str | None:
    if not svc.weather.configured:
        return None
    try:
        _, days = await svc.weather.forecast(days=3)
    except Exception:  # noqa: BLE001
        log.exception("Wetter nicht abrufbar")
        return None
    match = [d for d in days if d["date"] == day]
    return wx.format_day(match[0], label) if match else None


# --- Countdowns ----------------------------------------------------------------
async def countdown_lines(svc: Services, today: date) -> list[str]:
    items = []
    for c in svc.store.query("SELECT id, title, date FROM countdowns"):
        d = date.fromisoformat(c["date"])
        if d >= today:
            items.append((d, c["title"]))
        else:
            svc.store.execute("DELETE FROM countdowns WHERE id = ?", (c["id"],))
    events = await _events(svc, today, 150) or []
    ferien = [e for e in events if _is(e, "ferien") and e["start"].date() > today]
    if ferien and not any("ferien" in t.lower() for _, t in items):
        items.append((ferien[0]["start"].date(), ferien[0]["summary"]))
    out = []
    for d, title in sorted(items)[:4]:
        n = (d - today).days
        out.append("🎉 *Heute:* " + title if n == 0 else f"⏳ Noch {n} Tag{'e' if n != 1 else ''} bis {title}")
    return out


# --- Bus zur Schule --------------------------------------------------------------
def journey_info(j: dict) -> dict:
    legs = [x for x in j.get("legs", []) if not x.get("walking")] or j.get("legs", [])
    first, last = legs[0], legs[-1]
    return {"dep": first.get("plannedDeparture") or first.get("departure"),
            "arr": last.get("plannedArrival") or last.get("arrival"),
            "line": (first.get("line") or {}).get("name", ""),
            "delay": max(0, int(first.get("departureDelay") or 0)) // 60,
            "cancelled": any(x.get("cancelled") for x in legs)}


async def school_target(svc: Services, day: date) -> datetime | None:
    lessons = await svc.lessons(day)
    span = school_span(lessons) if lessons else None
    return span[0] - timedelta(minutes=svc.settings.bus_buffer_min) if span else None


async def plan_bus(svc: Services, day: date, refresh: bool = False) -> dict | None:
    """Wählt die späteste Verbindung, mit der du pünktlich zur ersten Stunde kommst."""
    s = svc.settings
    if not (s.home_stop and s.school_stop):
        return None
    key = f"bus:{day.isoformat()}"
    if not refresh and (cached := svc.store.get(key)):
        return cached
    target = await school_target(svc, day)
    if target is None:
        return None
    journeys = await svc.transit.journeys(s.home_stop, s.school_stop, target, arrive_by=True, results=4)
    infos = [journey_info(j) for j in journeys if j.get("legs")]
    ok = [i for i in infos if i["arr"] and datetime.fromisoformat(i["arr"]) <= target and not i["cancelled"]]
    if not ok:
        return None
    best = max(ok, key=lambda i: i["dep"])
    plan = {**best, "target": target.isoformat(), "alerted": ""}
    svc.store.set(key, plan)
    return plan


def bus_text(plan: dict) -> str:
    dep = datetime.fromisoformat(plan["dep"])
    arr = datetime.fromisoformat(plan["arr"])
    return f"🚌 Dein Bus: *{dep:%H:%M}* ({plan['line']}), an {arr:%H:%M}"


async def bus_check(svc: Services, now: datetime, plan: dict, alert_min: int) -> None:
    """Ist die geplante Schulverbindung pünktlich? Bei Ausfall/Verspätung: Nachricht mit Alternativen."""
    dep = datetime.fromisoformat(plan["dep"])
    target = datetime.fromisoformat(plan["target"])
    s = svc.settings
    journeys = await svc.transit.journeys(s.home_stop, s.school_stop, target, arrive_by=True, results=4)
    mine = next((j for j in journeys if journey_info(j)["dep"] == plan["dep"]
                 and journey_info(j)["line"] == plan["line"]), None)
    if mine is None:
        return
    info = journey_info(mine)
    state = "x" if info["cancelled"] else (f"d{info['delay']}" if info["delay"] >= alert_min else "")
    if state == (plan.get("state") or ""):
        return
    plan["state"] = state
    svc.store.set(f"bus:{now.date().isoformat()}", plan)
    if not state:
        return
    what = "fällt aus ❌" if info["cancelled"] else f"hat *{info['delay']} Min Verspätung* ⚠️"
    others = [j for j in journeys if j is not mine and not journey_info(j)["cancelled"]]
    alt = f"\n\n*Nimm stattdessen:*\n{format_journeys(others[:2])}" if others else ""
    await svc.wa.send(f"🚆 Schulweg: {plan['line']} um {dep:%H:%M} {what}{alt}")


async def back_check(svc: Services, end: datetime, alert_min: int) -> None:
    """Rückweg nach der letzten Stunde: fällt die nächste Verbindung aus oder ist sie verspätet?"""
    s = svc.settings
    journeys = await svc.transit.journeys(s.school_stop, s.home_stop, end + timedelta(minutes=5), results=3)
    infos = [(j, journey_info(j)) for j in journeys if j.get("legs")]
    if not infos:
        return
    j, info = infos[0]
    if not (info["cancelled"] or info["delay"] >= alert_min):
        return
    dep = datetime.fromisoformat(info["dep"])
    what = "fällt aus ❌" if info["cancelled"] else f"hat *{info['delay']} Min Verspätung* ⚠️"
    others = [x for x, i in infos[1:] if not i["cancelled"]]
    alt = f"\n\n*Nimm stattdessen:*\n{format_journeys(others[:2])}" if others else ""
    await svc.wa.send(f"🚆 Rückweg: {info['line']} um {dep:%H:%M} {what}{alt}")


async def job_bus_watch(svc: Services, now: datetime | None = None) -> None:
    """Prüft vor der Abfahrt, ob dein Schulbus pünktlich ist; bei Ausfall/Verspätung kommt eine Nachricht."""
    now = now or svc.now()
    from .ab import watch_prefs
    if not watch_prefs(svc)["on"] or now.weekday() not in watch_prefs(svc)["days"]:
        return  # in A nach B → Schulweg ausgeschaltet
    plan = await plan_bus(svc, now.date())
    if not plan:
        return
    dep = datetime.fromisoformat(plan["dep"])
    if not (dep - timedelta(minutes=watch_prefs(svc)["check"]) <= now <= dep):
        return
    target = datetime.fromisoformat(plan["target"])
    s = svc.settings
    journeys = await svc.transit.journeys(s.home_stop, s.school_stop, target, arrive_by=True, results=4)
    mine = next((j for j in journeys if journey_info(j)["dep"] == plan["dep"]
                 and journey_info(j)["line"] == plan["line"]), None)
    if mine is None:
        return
    info = journey_info(mine)
    if not (info["cancelled"] or info["delay"] >= s.bus_delay_alert_min):
        return
    state = f"{info['cancelled']}-{info['delay']}"
    if state == plan.get("alerted"):
        return
    plan["alerted"] = state
    svc.store.set(f"bus:{now.date().isoformat()}", plan)
    what = "fällt aus ❌" if info["cancelled"] else f"hat *{info['delay']} Min Verspätung* ⚠️"
    others = [j for j in journeys if j is not mine and not journey_info(j)["cancelled"]]
    alt = f"\n\n*Alternativen:*\n{format_journeys(others[:2])}" if others else ""
    await svc.wa.send(f"🚌 Dein Bus {plan['line']} um {dep:%H:%M} {what}{alt}")


# --- Los-geh-Erinnerungen für Termine mit Ort ----------------------------------------
async def plan_departure(svc: Services, destination: str, arrival: datetime, origin: str | None = None,
                         title: str | None = None, remind: bool = True) -> dict:
    origin = origin or svc.settings.home_stop
    if not origin:
        return {"error": "Bitte Start-Haltestelle nennen (oder HOME_STOP einrichten)."}
    journeys = await svc.transit.journeys(origin, destination, arrival - timedelta(minutes=5), arrive_by=True)
    infos = [(journey_info(j), j) for j in journeys if j.get("legs")]
    ok = [(i, j) for i, j in infos if not i["cancelled"] and i["arr"]
          and datetime.fromisoformat(i["arr"]) <= arrival]
    if not ok:
        return {"error": "Keine passende Verbindung gefunden."}
    info, j = max(ok, key=lambda x: x[0]["dep"])
    dep = datetime.fromisoformat(info["dep"])
    res = {"leave_at": f"{dep:%H:%M}", "date": dep.date().isoformat(), "connection": format_journeys([j])}
    notice = dep - timedelta(minutes=svc.settings.leave_notice_min)
    if remind and notice > svc.now():
        add_reminder(svc, f"🚶 In {svc.settings.leave_notice_min} Min los{f' zu {title}' if title else ''}: "
                          f"{info['line']} um {dep:%H:%M} ab {origin}", notice)
        res["reminder"] = f"{notice:%H:%M}"
    return res


async def job_leave_reminders(svc: Services, now: datetime | None = None) -> None:
    """Für heutige Termine mit Ort: einmal Verbindung suchen und eine Los-geh-Erinnerung anlegen."""
    now = now or svc.now()
    if not svc.settings.home_stop or not svc.calendar.configured:
        return
    try:
        events = await svc.calendar.list_events(now, now + timedelta(hours=4))
    except Exception:  # noqa: BLE001
        return
    done = set(svc.store.get("leave_planned", []))
    for ev in events:
        if ev["all_day"] or not ev.get("location") or ev["start"] <= now:
            continue
        key = f"{ev['uid']}@{ev['start'].isoformat()}"
        if key in done:
            continue
        done.add(key)
        try:
            await plan_departure(svc, ev["location"], ev["start"], title=ev["summary"])
        except Exception:  # noqa: BLE001 – Ort nicht als Haltestelle auffindbar o. Ä.
            log.info("Keine Verbindung für Termin mit Ort gefunden")
    svc.store.set("leave_planned", sorted(done)[-200:])


# --- Abendbrief & Wochenvorschau --------------------------------------------------
async def evening_brief(svc: Services, now: datetime | None = None) -> str:
    now = now or svc.now()
    tmr = now.date() + timedelta(days=1)
    lines = [f"🌙 *Abendcheck* – morgen ist {WEEKDAYS[tmr.weekday()]}, der {tmr:%d.%m.}"]
    events = await _events(svc, tmr, 1)
    if events is not None:
        lines.append("\n📅 *Termine morgen:*")
        lines += [f"• {format_event(e)}" for e in events] or ["• keine"]
    lessons = await svc.lessons(tmr, use_cache=False)
    if lessons:
        span = school_span(lessons)
        active = [x for x in lessons if not x["cancelled"]]
        if span:
            subjects = list(dict.fromkeys(x["subject_long"] or x["subject"] for x in active))
            lines.append(f"\n🏫 Schule {span[0]:%H:%M}–{span[1]:%H:%M}")
            lines.append("🎒 *Einpacken:* " + ", ".join(subjects))
            cancelled = [x for x in lessons if x["cancelled"]]
            if cancelled:
                lines.append("❌ Entfällt: " + ", ".join(f"{x['start']:%H:%M} {x['subject']}" for x in cancelled))
            try:
                plan = await plan_bus(svc, tmr, refresh=True)
                if plan:
                    lines.append(bus_text(plan))
            except Exception:  # noqa: BLE001
                log.exception("Busplanung fehlgeschlagen")
    hw = [t for t in svc.store.open_todos() if t.get("kind") == "hausaufgabe" and t.get("due")
          and t["due"] <= tmr.isoformat()]
    if hw:
        lines.append("\n📝 *Hausaufgaben bis morgen – noch offen:*")
        lines += [f"• {t['text']}" for t in hw]
    exams = [e for e in (events or []) if _is(e, "überprüfung", "arbeit", "test", "klausur", "prüfung")]
    if exams:
        lines.append("\n🍀 Morgen: " + ", ".join(e["summary"] for e in exams) + " – du schaffst das!")
    open_today = [t for t in svc.store.open_todos() if t.get("remind_date") and t["remind_date"] <= now.date().isoformat()
                  and t.get("kind") != "hausaufgabe"]
    if open_today:
        lines.append(f"\n⏰ Heute noch offen: {len(open_today)} To-do{'s' if len(open_today) != 1 else ''}")
    habits = [h for h in habits_overview(svc, now.date()) if not h["done_today"]]
    if habits:
        lines.append("✨ Gewohnheiten heute noch offen: " + ", ".join(
            f"{h['name']}" + (f" (🔥{h['streak']})" if h["streak"] else "") for h in habits))
    from .alarm import alarm_for
    al = await alarm_for(svc, tmr)
    lines.append(f"\n⏰ Wecker morgen: *{al['time']}*" + (f" ({al['reason']})" if al.get("reason") else "")
                 if al else "\n⏰ Für morgen ist kein Wecker gestellt.")
    w = await weather_line(svc, tmr, "Wetter morgen")
    if w:
        lines.append("\n" + w)
    from .smart import mood_question
    q = mood_question(svc)
    if q:
        lines.append("\n" + q)
    return "\n".join(lines)


async def weekly_preview(svc: Services, now: datetime | None = None) -> str:
    now = now or svc.now()
    start = now.date() + timedelta(days=1)
    lines = [f"🗓️ *Deine Woche* ({start:%d.%m.} – {start + timedelta(days=6):%d.%m.})"]
    events = await _events(svc, start, 7)
    if events is None:
        lines.append("Kalender nicht erreichbar.")
        events = []
    by_day: dict[date, list[dict]] = {}
    for e in events:
        by_day.setdefault(e["start"].date(), []).append(e)
    for i in range(7):
        d = start + timedelta(days=i)
        evs = by_day.get(d, [])
        if not evs:
            continue
        lines.append(f"\n*{WEEKDAYS[d.weekday()]} {d:%d.%m.}*")
        for e in evs:
            mark = "📝 " if _is(e, "überprüfung", "arbeit", "test", "klausur") else \
                "🎂 " if _is(e, "geburtstag") else "💪 " if _is(e, "training") else "• "
            when = "" if e["all_day"] else f"{e['start']:%H:%M} "
            lines.append(f"{mark}{when}{e['summary']}")
    if not by_day:
        lines.append("\nKeine Termine – entspannte Woche 😎")
    hw = [t for t in svc.store.open_todos() if t.get("kind") == "hausaufgabe"]
    if hw:
        lines.append("\n📝 *Offene Hausaufgaben:* " + "; ".join(
            f"{t['text']} (bis {date.fromisoformat(t['due']):%d.%m.})" for t in hw if t.get("due")))
    study = [t for t in svc.store.open_todos() if t.get("kind") == "lernen"
             and t.get("due") and t["due"] < (start + timedelta(days=7)).isoformat()]
    if study:
        lines.append(f"📚 Geplante Lerneinheiten: {len(study)}")
    cds = await countdown_lines(svc, now.date())
    if cds:
        lines.append("\n" + "\n".join(cds))
    return "\n".join(lines)


# --- Geburtstage ------------------------------------------------------------------
def birthday_name(summary: str) -> str:
    s = re.sub(r"(?i)geburtstag(\s+von)?|\bgeb\.?\b|🎂|'s|’s", " ", summary)
    return " ".join(s.replace("(", " ").replace(")", " ").split()) or summary


async def job_birthdays(svc: Services, now: datetime | None = None) -> None:
    now = now or svc.now()
    events = await _events(svc, now.date(), 4) or []
    sent = set(svc.store.get("birthday_sent", []))
    mems = "\n".join(f"- {m['text']}" for m in svc.store.memories())
    for e in events:
        if not _is(e, "geburtstag"):
            continue
        n = (e["start"].date() - now.date()).days
        if n not in (0, 3):
            continue
        key = f"{e['uid']}@{e['start'].date().isoformat()}@{n}"
        if key in sent:
            continue
        sent.add(key)
        name = birthday_name(e["summary"])
        if n == 3:
            head = f"🎂 In 3 Tagen ({WD[e['start'].weekday()]} {e['start']:%d.%m.}) hat *{name}* Geburtstag!"
            task = (f"{name} hat in 3 Tagen Geburtstag. Schlag mir 4 kurze, konkrete Geschenkideen vor (Schüler-"
                    "Budget, eine davon selbstgemacht). Nutze, was du über die Person weißt. Nur die Liste.")
        else:
            head = f"🎉 Heute hat *{name}* Geburtstag!"
            task = (f"Schreib mir einen kurzen, herzlichen, lockeren Glückwunschtext an {name} zum Geburtstag "
                    "(2–3 Sätze, passend zu dem, was du über die Person weißt), den ich direkt verschicken kann. "
                    "Nur den Text.")
        extra = ""
        if svc.llm is not None:
            try:
                extra = await svc.llm.summarize(task, "Was ich weiß:\n" + (mems or "(nichts)"), now)
            except Exception:  # noqa: BLE001
                log.exception("Geburtstagsideen fehlgeschlagen")
        label = "\n\n🎁 *Ideen:*\n" if n == 3 else "\n\n💬 *Vorschlag für deine Nachricht:*\n"
        await svc.wa.send(head + (label + extra if extra else ""))
    svc.store.set("birthday_sent", sorted(sent)[-200:])


# --- Untis-Änderungen ----------------------------------------------------------------
async def job_untis_changes(svc: Services, now: datetime | None = None) -> None:
    now = now or svc.now()
    msgs = []
    for i in range(2):
        d = now.date() + timedelta(days=i)
        old_raw = svc.store.get(f"untis:{d.isoformat()}")
        new = await svc.lessons(d, use_cache=False)
        if old_raw is None or new is None:
            continue  # erstes Mal: nichts zum Vergleichen
        changes = lesson_changes([_from_json(x) for x in old_raw], new, now)
        if changes:
            label = "heute" if i == 0 else "morgen"
            msgs.append(f"*{label.capitalize()}:*\n" + "\n".join(changes))
    if msgs:
        await svc.wa.send("🏫 *Stundenplan-Änderung!*\n" + "\n\n".join(msgs))


# --- Training ----------------------------------------------------------------------
async def job_training_followup(svc: Services, now: datetime | None = None) -> None:
    now = now or svc.now()
    if not svc.calendar.configured:
        return
    try:
        events = await svc.calendar.list_events(now - timedelta(hours=4), now)
    except Exception:  # noqa: BLE001
        return
    asked = set(svc.store.get("training_asked", []))
    for e in events:
        if e["all_day"] or not _is(e, "training"):
            continue
        if not (now - timedelta(minutes=120) <= e["end"] <= now - timedelta(minutes=20)):
            continue
        key = f"{e['uid']}@{e['start'].isoformat()}"
        if key in asked:
            continue
        asked.add(key)
        await svc.wa.send(f"💪 Wie war *{e['summary']}*? Erzähl kurz – z. B. „gut, 8/10, viel Ausdauer gemacht“. "
                          "Ich trag's in dein Trainings-Tagebuch ein.")
    svc.store.set("training_asked", sorted(asked)[-200:])


# --- Börse --------------------------------------------------------------------------
async def job_price_alerts(svc: Services, now: datetime | None = None) -> None:
    rows = svc.store.query("SELECT * FROM watchlist WHERE above IS NOT NULL OR below IS NOT NULL")
    for w in rows:
        try:
            q = await svc.stocks.quote(w["symbol"])
        except Exception:  # noqa: BLE001
            continue
        p = q["price"]
        if w["above"] is not None and p >= w["above"]:
            await svc.wa.send(f"📈 *Kursalarm:* {q['name']} ist über {w['above']:,.2f} gestiegen – jetzt "
                              f"{p:,.2f} {q['currency']}.")
            svc.store.execute("UPDATE watchlist SET above = NULL WHERE id = ?", (w["id"],))
        if w["below"] is not None and p <= w["below"]:
            await svc.wa.send(f"📉 *Kursalarm:* {q['name']} ist unter {w['below']:,.2f} gefallen – jetzt "
                              f"{p:,.2f} {q['currency']}.")
            svc.store.execute("UPDATE watchlist SET below = NULL WHERE id = ?", (w["id"],))


async def market_report(svc: Services, now: datetime | None = None) -> str:
    now = now or svc.now()
    lines = ["📊 *Börsen-Tagesbericht*"]
    idx = []
    for sym, name in INDICES.items():
        try:
            q = await svc.stocks.quote(sym)
            q["name"] = name
            idx.append(format_quote(q))
        except Exception:  # noqa: BLE001
            continue
    if idx:
        lines += ["\n*Indizes:*"] + idx
    watch = []
    for w in svc.store.query("SELECT symbol FROM watchlist ORDER BY symbol"):
        try:
            watch.append(await svc.stocks.quote(w["symbol"]))
        except Exception:  # noqa: BLE001
            continue
    if watch:
        watch.sort(key=lambda q: q.get("change_pct") or 0, reverse=True)
        lines += ["\n*Deine Watchlist:*"] + [format_quote(q) for q in watch]
        if len(watch) >= 2:
            lines.append(f"🏆 Bester: {watch[0]['name']} · 📉 Schwächster: {watch[-1]['name']}")
    if svc.llm is not None:
        try:
            res = await svc.llm.search("Was waren heute die wichtigsten Nachrichten und die größten Kursgewinner "
                                       "und -verlierer an der US-Börse? Antworte in 4 kurzen Stichpunkten.")
            lines += ["\n*Was heute los war:*", res["answer"]]
        except Exception:  # noqa: BLE001
            log.exception("Börsennachrichten fehlgeschlagen")
    return "\n".join(lines)


async def job_market_report(svc: Services) -> None:
    if svc.settings.market_report and market.is_trading_day(datetime.now(market.NY).date()):
        await svc.wa.send(await market_report(svc))


# --- Wunschliste: Preisalarm ------------------------------------------------------------
def parse_price(text: str) -> float | None:
    m = re.search(r"(\d{1,6}(?:[.,]\d{3})*(?:[.,]\d{1,2})?)", text.split("\n", 1)[0]) or \
        re.search(r"(\d{1,6}(?:[.,]\d{1,2})?)\s*(?:€|EUR|Euro)", text)
    if not m:
        return None
    raw = m.group(1)
    if re.search(r"[.,]\d{3}([.,]|$)", raw):  # 1.299,00 oder 1,299.00
        raw = re.sub(r"[.,](?=\d{3}(\D|$))", "", raw)
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return None


async def job_wishlist_prices(svc: Services, now: datetime | None = None) -> None:
    if svc.llm is None:
        return
    for it in svc.store.query("SELECT * FROM list_items WHERE list_name = 'wunsch' AND done = 0 "
                              "AND target_price IS NOT NULL"):
        try:
            res = await svc.llm.search(f"Was ist der aktuell günstigste Preis für '{it['text']}' bei seriösen Shops "
                                       "in Deutschland (neu, in Euro)? Erste Zeile NUR der Preis als Zahl, z. B. "
                                       "49.99. Danach kurz Shop.")
        except Exception:  # noqa: BLE001
            continue
        price = parse_price(res["answer"])
        if price is None:
            continue
        svc.store.execute("UPDATE list_items SET last_price = ? WHERE id = ?", (price, it["id"]))
        if price <= it["target_price"] and (it["alerted_price"] is None or price < it["alerted_price"]):
            src = res["sources"][0]["url"] if res.get("sources") else ""
            await svc.wa.send(f"💸 *Preisalarm:* {it['text']} gibt's gerade für ca. *{price:.2f} €* "
                              f"(dein Wunschpreis: {it['target_price']:.2f} €)." + (f"\n{src}" if src else "") +
                              "\n_Laut Google-Suche – Preis bitte vor dem Kauf prüfen._")
            svc.store.execute("UPDATE list_items SET alerted_price = ? WHERE id = ?", (price, it["id"]))


# --- Selbsttest ------------------------------------------------------------------------
async def job_health(svc: Services) -> None:
    broken = [r for r in await check_all(svc) if r["ok"] is False]
    if broken:
        await svc.wa.send("⚠️ *Selbsttest:* Etwas funktioniert gerade nicht:\n" +
                          "\n".join(f"❌ {r['name']}: {r['detail']}" for r in broken) +
                          "\n\nSchreib /status für die komplette Übersicht.")
