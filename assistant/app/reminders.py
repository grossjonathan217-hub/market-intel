"""Erinnerungen (einmalig + wiederkehrend), To-do-Nachhaken und Gewohnheits-Erinnerungen.

To-dos für heute: Ab der geplanten Uhrzeit (oder 30 Min nach dem Anlegen) hakt der Bot alle
TODO_NAG_MINUTES (30) Minuten nach, bis du sagst, dass es erledigt ist. Sagst du „keine Zeit“,
meldet er sich erst nach TODO_SNOOZE_MINUTES (60) wieder. Während der Schulzeit, eines Fokus-Timers
und nachts (TODO_NAG_END bis TODO_NAG_START) ist Ruhe.
"""
from __future__ import annotations

import calendar
import logging
import re
from datetime import date, datetime, time, timedelta

from .integrations.untis import school_span
from .services import Services

log = logging.getLogger(__name__)

REPEATS = ("none", "daily", "weekdays", "weekly", "monthly")
REPEAT_DE = {"none": "einmalig", "daily": "täglich", "weekdays": "werktags (Mo–Fr)", "weekly": "wöchentlich",
             "monthly": "monatlich"}
DAY_NAMES = ["mo", "di", "mi", "do", "fr", "sa", "so"]
DAY_NAMES_EN = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

SNOOZE = {"keine zeit", "hab keine zeit", "habe keine zeit", "gerade keine zeit", "hab gerade keine zeit",
          "habe gerade keine zeit", "grad keine zeit", "grade keine zeit", "jetzt nicht", "nicht jetzt",
          "später", "spaeter", "gerade nicht", "hab grad keine zeit", "keine zeit gerade", "keine zeit jetzt"}
DONE = {"erledigt", "fertig", "done", "hab ich", "habe ich", "hab ich gemacht", "habe ich gemacht", "gemacht",
        "ist erledigt", "schon erledigt", "ja erledigt", "erledigt!", "check", "✅"}


def norm(text: str) -> str:
    return re.sub(r"[!.?,👍✅⏰]+", "", text.strip().lower()).strip()


def parse_weekdays(value: str | None) -> list[int]:
    out = []
    for part in re.split(r"[,\s]+", (value or "").lower()):
        p = part.strip()[:2]
        if p in DAY_NAMES:
            out.append(DAY_NAMES.index(p))
        elif part.strip()[:3] in DAY_NAMES_EN:
            out.append(DAY_NAMES_EN.index(part.strip()[:3]))
        elif p.isdigit() and 0 <= int(p) <= 6:
            out.append(int(p))
    return sorted(set(out))


def next_occurrence(dt: datetime, repeat: str, weekdays: list[int] | None = None) -> datetime | None:
    if repeat == "daily":
        return dt + timedelta(days=1)
    if repeat == "weekdays":
        n = dt + timedelta(days=1)
        while n.weekday() >= 5:
            n += timedelta(days=1)
        return n
    if repeat == "weekly":
        days = weekdays or [dt.weekday()]
        n = dt + timedelta(days=1)
        while n.weekday() not in days:
            n += timedelta(days=1)
        return n
    if repeat == "monthly":
        y, m = (dt.year + 1, 1) if dt.month == 12 else (dt.year, dt.month + 1)
        return dt.replace(year=y, month=m, day=min(dt.day, calendar.monthrange(y, m)[1]))
    return None


def add_reminder(svc: Services, text: str, due: datetime, repeat: str = "none",
                 weekdays: list[int] | None = None) -> int:
    repeat = repeat if repeat in REPEATS else "none"
    if repeat == "weekly" and weekdays and due.weekday() not in weekdays:
        due = next_occurrence(due - timedelta(days=1), "weekly", weekdays) or due
    if repeat == "weekdays" and due.weekday() >= 5:
        due = next_occurrence(due, "weekdays") or due
    return svc.store.insert(
        "INSERT INTO reminders(text, due_at, repeat, weekdays, created) VALUES(?, ?, ?, ?, ?)",
        (text, due.isoformat(), repeat, ",".join(map(str, weekdays or [])) or None, datetime.now().isoformat()))


def list_reminders(svc: Services) -> list[dict]:
    rows = svc.store.query("SELECT id, text, due_at, repeat, weekdays FROM reminders WHERE active = 1 ORDER BY due_at")
    out = []
    for r in rows:
        dt = datetime.fromisoformat(r["due_at"])
        days = ", ".join(DAY_NAMES[int(d)].capitalize() for d in (r["weekdays"] or "").split(",") if d)
        out.append({"id": r["id"], "text": r["text"], "next": f"{dt:%d.%m.%Y %H:%M}",
                    "repeat": REPEAT_DE.get(r["repeat"], r["repeat"]) + (f" ({days})" if days else "")})
    return out


async def reminders_tick(svc: Services, now: datetime) -> None:
    rows = svc.store.query("SELECT * FROM reminders WHERE active = 1")
    for r in rows:
        due = datetime.fromisoformat(r["due_at"])
        if due > now:
            continue
        repeat = r["repeat"]
        days = [int(d) for d in (r["weekdays"] or "").split(",") if d]
        stale = now - due > timedelta(hours=12)  # Server war aus -> alte Termine nicht nachträglich schicken
        if not stale or repeat == "none":
            prefix = "🔁" if repeat != "none" else "⏰"
            await svc.wa.send(f"{prefix} *Erinnerung:* {r['text']}" + (" _(verspätet)_" if stale else ""))
            from .planner import log_saved
            log_saved(svc, "erinnern", 1)
        if repeat == "none":
            svc.store.execute("UPDATE reminders SET active = 0 WHERE id = ?", (r["id"],))
            continue
        nxt = next_occurrence(due, repeat, days)
        while nxt is not None and nxt <= now:
            nxt = next_occurrence(nxt, repeat, days)
        svc.store.execute("UPDATE reminders SET due_at = ? WHERE id = ?", (nxt.isoformat(), r["id"]))


# --- To-dos ----------------------------------------------------------------
def initial_nag(svc: Services, due: str | None, due_time: str | None, remind_date: str | None) -> str | None:
    """Wann das erste Mal nachgehakt wird."""
    now = svc.now()
    day = remind_date or due
    if not day:
        return None  # langfristiges To-do ohne Datum: kein Nachhaken
    d = date.fromisoformat(day)
    if due_time:
        h, m = due_time.split(":")[:2]
        return datetime.combine(d, time(int(h), int(m)), svc.settings.tz).isoformat()
    if d <= now.date():
        return (now + timedelta(minutes=svc.settings.todo_nag_minutes)).isoformat()
    s = svc.settings.t(svc.settings.todo_nag_start)
    return datetime.combine(d, s, svc.settings.tz).isoformat()


async def in_school(svc: Services, now: datetime) -> bool:
    lessons = await svc.lessons(now.date())
    span = school_span(lessons) if lessons else None
    return bool(span and span[0] - timedelta(minutes=svc.settings.focus_buffer_min) <= now < span[1])


def due_todos(svc: Services, now: datetime) -> list[dict]:
    out = []
    for t in svc.store.open_todos():
        if not t.get("next_nag"):
            continue
        if datetime.fromisoformat(t["next_nag"]) <= now:
            out.append(t)
    return out


async def todo_tick(svc: Services, now: datetime) -> None:
    s = svc.settings
    if not (s.t(s.todo_nag_start) <= now.time() < s.t(s.todo_nag_end)):
        return
    todos = due_todos(svc, now)
    if not todos:
        return
    from .lights import pomodoro_focus_active
    if pomodoro_focus_active(svc, now) or await in_school(svc, now):
        return
    lines = []
    for t in todos:
        extra = f" _(seit {t['due_time']} Uhr)_" if t.get("due_time") and t.get("remind_date") == now.date().isoformat() else ""
        if t.get("due") and t["due"] < now.date().isoformat():
            extra = " _(überfällig)_"
        lines.append(f"• {t['text']}{extra}")
        nxt = now + timedelta(minutes=s.todo_nag_minutes)
        svc.store.execute("UPDATE todos SET next_nag = ? WHERE id = ?", (nxt.isoformat(), t["id"]))
    svc.store.set("last_nag", {"at": now.isoformat(), "ids": [t["id"] for t in todos]})
    await svc.wa.send_buttons("⏰ *Noch offen:*\n" + "\n".join(lines) +
                              f"\n\nSag Bescheid, wenn's erledigt ist – oder „keine Zeit“, dann melde ich mich in "
                              f"{s.todo_snooze_minutes} Minuten wieder.",
                              ["✅ Erledigt" if len(todos) == 1 else "✅ Alle erledigt", "⏰ Keine Zeit"])


def snooze_todos(svc: Services, ids: list[int] | None = None, minutes: int | None = None) -> list[int]:
    now = svc.now()
    minutes = int(minutes or svc.settings.todo_snooze_minutes)
    if not ids:
        last = svc.store.get("last_nag") or {}
        ids = last.get("ids") or [t["id"] for t in svc.store.open_todos() if t.get("next_nag")]
    nxt = (now + timedelta(minutes=minutes)).isoformat()
    done = []
    for i in ids:
        if svc.store.execute("UPDATE todos SET next_nag = ? WHERE id = ? AND done = 0", (nxt, int(i))):
            done.append(int(i))
    return done


def recent_nag_ids(svc: Services, now: datetime, hours: int = 3) -> list[int]:
    last = svc.store.get("last_nag") or {}
    if not last.get("at") or now - datetime.fromisoformat(last["at"]) > timedelta(hours=hours):
        return []
    open_ids = {t["id"] for t in svc.store.open_todos()}
    return [i for i in last.get("ids", []) if i in open_ids]


def find_reminders(svc: Services, query: str) -> list[dict]:
    q = norm(query)
    rows = svc.store.query("SELECT id, text, repeat FROM reminders WHERE active = 1")
    if q.isdigit():
        return [r for r in rows if r["id"] == int(q)]
    words = [w for w in re.split(r"\W+", q) if len(w) > 2 and w not in ("die", "der", "das", "erinnerung", "mein",
                                                                         "meine", "jeden", "jede", "an", "uhr")]
    return [r for r in rows if words and all(w in r["text"].lower() for w in words)]


def delete_reminder(svc: Services, reminder_id: int, forever: bool = False) -> dict:
    """forever: endgültig weg (alle Wiederholungen). Sonst bei wiederkehrenden nur das nächste Mal überspringen."""
    rows = svc.store.query("SELECT * FROM reminders WHERE id = ?", (int(reminder_id),))
    if not rows:
        return {"ok": False, "error": "Erinnerung nicht gefunden"}
    r = rows[0]
    if forever or r["repeat"] == "none":
        svc.store.execute("DELETE FROM reminders WHERE id = ?", (r["id"],))
        return {"ok": True, "deleted_forever": True, "text": r["text"]}
    days = [int(d) for d in (r["weekdays"] or "").split(",") if d]
    nxt = next_occurrence(datetime.fromisoformat(r["due_at"]), r["repeat"], days)
    svc.store.execute("UPDATE reminders SET due_at = ? WHERE id = ?", (nxt.isoformat(), r["id"]))
    return {"ok": True, "skipped_once": True, "text": r["text"], "next": f"{nxt:%d.%m. %H:%M}",
            "hint": "Nur dieses eine Mal übersprungen. Für ganz weg: 'für immer löschen'."}


FOREVER = re.compile(r"(?:erinnerung\s+)?(.*?)\s*f(?:ü|ue)r\s+immer\s+l(?:ö|oe)schen\s*(.*)", re.I)


def forever_command(svc: Services, text: str) -> str | None:
    """„für immer löschen Müll“ / „Müll-Erinnerung für immer löschen“ – ohne KI."""
    m = FOREVER.fullmatch(norm(text))
    if not m:
        return None
    query = (m.group(1) + " " + m.group(2)).strip()
    found = find_reminders(svc, query) if query else []
    if len(found) == 1:
        delete_reminder(svc, found[0]["id"], forever=True)
        return f"🗑️ *{found[0]['text']}* ist für immer gelöscht – kommt nie wieder."
    if not found:
        lst = list_reminders(svc)
        if not lst:
            return "Du hast gerade gar keine Erinnerungen."
        return ("Welche genau? Schreib z. B. „für immer löschen 3“:\n"
                + "\n".join(f"{x['id']}. {x['text']} ({x['repeat']}, nächste {x['next']})" for x in lst))
    return ("Da passen mehrere – welche? Schreib „für immer löschen <Nummer>“:\n"
            + "\n".join(f"{x['id']}. {x['text']}" for x in found))


def quick_answer(svc: Services, text: str, now: datetime) -> str | None:
    """Schnelle Antwort ohne KI auf „keine Zeit“ / „erledigt“ direkt nach einer To-do-Erinnerung."""
    fc = forever_command(svc, text)
    if fc:
        return fc
    ids = recent_nag_ids(svc, now)
    if not ids:
        return None
    t = norm(text)
    if t in SNOOZE:
        snooze_todos(svc, ids)
        return f"Alles klar, ich erinnere dich in {svc.settings.todo_snooze_minutes} Minuten wieder ⏰"
    if t in ("alle erledigt", "alles erledigt", "alle fertig"):
        for i in ids:
            svc.store.complete_todo(i)
        return f"Stark, alle {len(ids)} abgehakt ✅"
    if t in DONE and len(ids) == 1:
        todo = next(x for x in svc.store.open_todos() if x["id"] == ids[0])
        svc.store.complete_todo(ids[0])
        return f"Top, *{todo['text']}* ist abgehakt ✅"
    return None


# --- Gewohnheiten ------------------------------------------------------------
def habit_streak(svc: Services, habit_id: int, today: date) -> int:
    days = {r["date"] for r in svc.store.query("SELECT date FROM habit_log WHERE habit_id = ?", (habit_id,))}
    d = today if today.isoformat() in days else today - timedelta(days=1)
    n = 0
    while d.isoformat() in days:
        n += 1
        d -= timedelta(days=1)
    return n


def habits_overview(svc: Services, today: date) -> list[dict]:
    out = []
    for h in svc.store.query("SELECT * FROM habits ORDER BY name"):
        done = bool(svc.store.query("SELECT 1 FROM habit_log WHERE habit_id = ? AND date = ?",
                                    (h["id"], today.isoformat())))
        week = svc.store.query("SELECT COUNT(*) AS n FROM habit_log WHERE habit_id = ? AND date > ?",
                               (h["id"], (today - timedelta(days=7)).isoformat()))[0]["n"]
        out.append({"id": h["id"], "name": h["name"], "done_today": done, "streak": habit_streak(svc, h["id"], today),
                    "last_7_days": week, "remind_time": h["remind_time"]})
    return out


async def habit_tick(svc: Services, now: datetime) -> None:
    key = f"habit_reminded:{now.date().isoformat()}"
    reminded = set(svc.store.get(key, []))
    for h in habits_overview(svc, now.date()):
        if not h["remind_time"] or h["done_today"] or h["id"] in reminded:
            continue
        hh, mm = h["remind_time"].split(":")[:2]
        if now.time() < time(int(hh), int(mm)):
            continue
        streak = h["streak"]
        fire = f"🔥 Deine Serie: *{streak} Tag{'e' if streak != 1 else ''}* – nicht abreißen lassen!" if streak else \
            "Heute ist ein guter Tag, eine Serie zu starten 💪"
        await svc.wa.send(f"✨ *{h['name']}* – schon erledigt heute?\n{fire}")
        reminded.add(h["id"])
    svc.store.set(key, sorted(reminded))


async def tick(svc: Services, now: datetime) -> None:
    for fn in (reminders_tick, todo_tick, habit_tick):
        try:
            await fn(svc, now)
        except Exception:  # noqa: BLE001
            log.exception("%s fehlgeschlagen", fn.__name__)
