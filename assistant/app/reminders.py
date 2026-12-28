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
            await svc.wa.send_buttons(f"{prefix} *Erinnerung:* {r['text']}" + (" _(verspätet)_" if stale else ""),
                                      REM_BUTTONS)
            svc.store.set("last_reminder", {"at": now.isoformat(), "id": r["id"], "text": r["text"]})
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
    """Schnelle Antwort ohne KI: „keine Zeit“ / „erledigt“ nach einer Erinnerung, neue einfache Erinnerung."""
    fc = forever_command(svc, text) or reminder_answer(svc, text, now) or quick_add(svc, text, now)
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


# --- Erinnerungen ohne KI anlegen und beantworten ------------------------------------------------
# „Erinnere mich morgen um 8 an Mathe“, „in 20 Minuten an die Wäsche“, „jeden Montag um 7 an den Müll“,
# „Erinnere mich an Oma anrufen am Freitag um 18 Uhr“. Was nicht sicher passt, geht wie bisher an die KI.
REM_BUTTONS = ["✅ Erledigt", "⏰ In 10 Min nochmal"]
_WD = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]
_WD_RE = "|".join(_WD)
_NUM = {"einer": 1, "einem": 1, "eine": 1, "ein": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "fuenf": 5,
        "zehn": 10, "fünfzehn": 15, "zwanzig": 20, "dreißig": 30, "dreissig": 30, "halben": 0.5, "halbe": 0.5}
_TOKENS = [  # (Name, Muster) – Zeitangaben, in beliebiger Reihenfolge
    ("rel", rf"in (?:einer )?(?P<n>\d{{1,3}}|{'|'.join(_NUM)}) ?(?P<u>min(?:uten?)?|minute|std\.?|stunden?|h|tag(?:en)?)"),
    ("relhalb", r"in einer halben stunde"),
    ("clock", r"um (?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?(?: uhr)?"),
    ("clock2", r"(?P<h>\d{1,2})[:.](?P<m>\d{2})(?: uhr)?|(?P<h3>\d{1,2}) uhr"),
    ("day", r"heute|morgen|übermorgen|uebermorgen"),
    ("date", r"am (?P<d>\d{1,2})\.(?P<mo>\d{1,2})\.?(?P<y>\d{2,4})?"),
    ("wd", rf"(?:am |nächsten |naechsten |diesen )?(?P<wd>{_WD_RE})"),
    ("daily", r"jeden tag|täglich|taeglich|jeden morgen|jeden abend"),
    ("workdays", r"werktags|jeden werktag|montags bis freitags|von montag bis freitag"),
    ("weekly", rf"(?:jeden |immer )(?P<wdw>{_WD_RE})|(?P<wds>{_WD_RE})s"),
    ("weekly2", r"jede woche|wöchentlich|woechentlich"),
    ("monthly", r"jeden monat|monatlich"),
]
_TOK = re.compile("|".join(f"(?P<_{n}>{p.replace('(?P<', f'(?P<{n}_')})" for n, p in _TOKENS))
_START = re.compile(r"^(?:bitte |kannst du mich |hey |ypa,? )*(?:erinnere?|erinner) mich(?: bitte)?\b ?(?P<rest>.*)$")
_SUBJ = re.compile(r"^(?:an |daran,? |dass |,? dass )(?P<s>.+)$")


def _spec(text: str) -> tuple[dict, str] | None:
    """Liest Zeitangaben vom Anfang (sep=start) – gibt (Angaben, Rest) zurück."""
    spec: dict = {}
    rest = text.strip(" ,")
    while rest:
        m = _TOK.match(rest)
        if not m or (m.end() < len(rest) and rest[m.end()] not in " ,"):
            break
        name = next(k[1:] for k, v in m.groupdict().items() if k.startswith("_") and v)
        g = {k.split("_", 1)[1]: v for k, v in m.groupdict().items() if not k.startswith("_") and v and "_" in k
             and k.split("_", 1)[0] == name}
        if name in spec or (name.startswith("clock") and "clock" in spec):
            return None  # doppelte Angabe -> lieber die KI fragen
        spec["clock" if name.startswith("clock") else name] = g if name.startswith("clock") else (g or m.group(0))
        rest = rest[m.end():].strip(" ,")
        rest = re.sub(r"^(?:und |um )(?=\d)", lambda x: "um " if x.group(0).startswith("um") else "", rest)
    return spec, rest


def _due(spec: dict, now: datetime) -> tuple[datetime, str, list[int]] | None:
    """Zeitpunkt, Wiederholung und Wochentage aus den Angaben – None, wenn unklar."""
    repeat, days = "none", []
    if "rel" in spec or "relhalb" in spec:
        if len(spec) > 1:
            return None
        if "relhalb" in spec:
            return now + timedelta(minutes=30), "none", []
        n_raw, u = spec["rel"]["n"], spec["rel"]["u"]
        n = float(n_raw) if n_raw.isdigit() else _NUM[n_raw]
        delta = timedelta(days=n) if u.startswith("tag") else timedelta(hours=n) if u[0] in "sh" else timedelta(minutes=n)
        if not timedelta(minutes=1) <= delta <= timedelta(days=60):
            return None
        return now + delta, "none", []
    c = spec.get("clock")
    if not c:
        return None  # ohne Uhrzeit: lieber nachfragen lassen (KI)
    h = int(c.get("h") or c.get("h3") or -1)
    mi = int(c.get("m") or 0)
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    at = time(h, mi)
    day, explicit = now.date(), False
    if "day" in spec:
        w = spec["day"]
        day += timedelta(days={"heute": 0, "morgen": 1}.get(w, 2))
        explicit = True
    if "date" in spec:
        d = spec["date"]
        y = int(d["y"]) if d.get("y") else now.year
        y = y + 2000 if y < 100 else y
        try:
            day = date(y, int(d["mo"]), int(d["d"]))
        except ValueError:
            return None
        if not d.get("y") and datetime.combine(day, at, now.tzinfo) <= now:
            day = day.replace(year=day.year + 1)
        explicit = True
    if "wd" in spec:
        wd = _WD.index(spec["wd"]["wd"])
        day = now.date() + timedelta(days=(wd - now.weekday()) % 7)
        explicit = True
    for key, rep in (("daily", "daily"), ("workdays", "weekdays"), ("weekly2", "weekly"), ("monthly", "monthly")):
        if key in spec:
            repeat = rep
    if "weekly" in spec:
        g = spec["weekly"]
        days = [_WD.index(g.get("wdw") or g.get("wds"))]
        repeat = "weekly"
        day = now.date() + timedelta(days=(days[0] - now.weekday()) % 7)
    if sum(k in spec for k in ("daily", "workdays", "weekly", "weekly2", "monthly")) > 1:
        return None
    due = datetime.combine(day, at, now.tzinfo)
    if due <= now:
        if explicit and repeat == "none" and "wd" not in spec:
            return None  # „heute um 7“, aber 7 Uhr ist vorbei -> KI fragt nach
        step = 7 if ("wd" in spec or repeat == "weekly") else 1
        while due <= now:
            due += timedelta(days=step)
    if repeat == "weekdays":
        while due.weekday() >= 5:
            due += timedelta(days=1)
    return due, repeat, days


def parse_quick(text: str, now: datetime) -> tuple[str, datetime, str, list[int]] | None:
    """(Text, Zeitpunkt, Wiederholung, Wochentage) – oder None, wenn der Satz nicht eindeutig ist."""
    t = re.sub(r"\s+", " ", (text or "").strip().rstrip(".!?")).strip()
    m = _START.match(t.lower())
    if not m or len(t) > 200:
        return None
    rest_l = m.group("rest")
    rest_o = t[len(t) - len(rest_l):] if rest_l else ""  # gleicher Text in Originalschreibweise
    sp = _spec(rest_l)
    if sp is None:
        return None
    spec, after = sp
    if spec and (sm := _SUBJ.match(after)):  # Zeit zuerst: „morgen um 8 an Mathe“
        subj_o = rest_o[len(rest_o) - len(sm.group("s")):]
    else:  # Sache zuerst: „an Mathe morgen um 8“ – Zeitangaben am Ende suchen
        sm = _SUBJ.match(rest_l)
        if not sm or spec:
            return None
        s = sm.group("s")
        found = None
        for i in [i for i, ch in enumerate(s) if ch == " "]:
            r = _spec(s[i + 1:])
            if r and r[0] and not r[1]:
                found = (i, r[0])
                break
        if not found:
            return None
        spec = found[1]
        subj_o = rest_o[len(rest_o) - len(s):][:found[0]]
    subj = re.sub(r"^(?:dass )?(?:ich )?(?:muss |soll )?", "", subj_o.strip(" ,"), flags=re.I).strip()
    if len(re.sub(r"^(?:den|dem|die|das|der) ", "", subj, flags=re.I)) >= 2:
        subj = re.sub(r"^(?:den|dem|die|das|der) ", "", subj, flags=re.I)
    subj = re.sub(r"\s+(?:zu )?(?:erinnern|denken)$", "", subj, flags=re.I).strip()
    if len(subj) < 2:
        return None
    due = _due(spec, now)
    if not due:
        return None
    return subj[0].upper() + subj[1:], *due


def _when_de(due: datetime, now: datetime) -> str:
    days = (due.date() - now.date()).days
    day = "heute" if days == 0 else "morgen" if days == 1 else f"{['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'][due.weekday()]}, {due:%d.%m.}"
    return f"{day} um {due:%H:%M} Uhr"


def quick_add(svc: Services, text: str, now: datetime) -> str | None:
    """Einfache Erinnerung sofort anlegen – ohne KI (kostet nichts, zählt nicht als Nachricht)."""
    p = parse_quick(text, now)
    if not p:
        return None
    subj, due, repeat, days = p
    add_reminder(svc, subj, due, repeat, days)
    rep = "" if repeat == "none" else f" · {REPEAT_DE[repeat]}" + (f" ({_WD[days[0]].capitalize()})" if days else "")
    return f"⏰ Mach ich: *{subj}* – {_when_de(due, now)}{rep}."


def _last_reminder(svc: Services, now: datetime, hours: int = 3) -> dict | None:
    """Zuletzt verschickte Erinnerung – nur wenn sie jünger ist als das letzte To-do-Nachhaken."""
    last = svc.store.get("last_reminder") or {}
    if not last.get("at") or now - datetime.fromisoformat(last["at"]) > timedelta(hours=hours):
        return None
    nag = svc.store.get("last_nag") or {}
    if nag.get("at") and nag["at"] > last["at"]:
        return None
    return last


AGAIN = {"in 10 min nochmal", "in 10 minuten nochmal", "nochmal in 10 min", "nochmal in 10 minuten", "in 10 min",
         "in 10 minuten"}


def reminder_answer(svc: Services, text: str, now: datetime) -> str | None:
    """Knöpfe unter einer Erinnerung: „✅ Erledigt“ / „⏰ In 10 Min nochmal“ – ohne KI."""
    t = norm(text)
    if t not in DONE and t not in AGAIN and t not in SNOOZE:
        return None
    last = _last_reminder(svc, now)
    if not last:
        return None
    svc.store.set("last_reminder", None)
    if t in DONE:
        return "👍 Erledigt – gut gemacht!"
    add_reminder(svc, last["text"], now + timedelta(minutes=10))
    return f"⏰ Okay, in 10 Minuten nochmal: *{last['text']}*"


# --- Erinnerungen in der App (Seite „Erinnerungen“) – ohne KI, kostet keine Nachricht ---------------------------
def app_list(svc: Services, now: datetime) -> list[dict]:
    """Kommende Erinnerungen für die App: Text, wann (heute/morgen/Datum) und Wiederholung."""
    out = []
    for r in svc.store.query("SELECT id, text, due_at, repeat, weekdays FROM reminders WHERE active = 1 ORDER BY due_at"):
        try:
            due = datetime.fromisoformat(r["due_at"])
        except (TypeError, ValueError):
            continue
        if due.tzinfo is None and now.tzinfo is not None:
            due = due.replace(tzinfo=now.tzinfo)
        days = [int(d) for d in (r["weekdays"] or "").split(",") if d]
        rep = REPEAT_DE.get(r["repeat"], r["repeat"])
        if r["repeat"] == "weekly" and days:
            rep = "jeden " + ", ".join(_WD[d].capitalize() for d in days)
        out.append({"id": r["id"], "text": r["text"], "when": _when_de(due, now).replace("um ", "", 1),
                    "repeat": rep, "at": due.isoformat(timespec="minutes"), "past": due < now})
    return out


def app_add(svc: Services, text: str, day: str, hhmm: str, repeat: str, now: datetime) -> dict:
    """Erinnerung aus dem Formular anlegen. day = JJJJ-MM-TT, hhmm = HH:MM. Fehler -> ValueError mit deutschem Text."""
    text = re.sub(r"\s+", " ", (text or "")).strip()[:200]
    if not text:
        raise ValueError("Woran soll ich dich erinnern?")
    if repeat not in REPEATS:
        raise ValueError("Unbekannte Wiederholung.")
    try:
        d = date.fromisoformat(day)
        h, m = (int(x) for x in (hhmm or "").split(":")[:2])
        due = datetime.combine(d, time(h, m), now.tzinfo)
    except (TypeError, ValueError):
        raise ValueError("Bitte Tag und Uhrzeit angeben.") from None
    if due <= now:
        if repeat == "none":
            raise ValueError("Dieser Zeitpunkt ist schon vorbei.")
        while due <= now:
            due = next_occurrence(due, repeat, [due.weekday()] if repeat == "weekly" else None) or now
    days = [due.weekday()] if repeat == "weekly" else None
    rid = add_reminder(svc, text, due, repeat, days)
    return {"id": rid, "text": text, "when": _when_de(due, now).replace("um ", "", 1)}
