"""Premium: Abo- und Fristen-Wächter, Tagesplan, „Morgen“, Rückwärts planen und gesparte Zeit.

Alles hier läuft ohne zusätzliche KI-Aufrufe: Die Planung rechnet nur mit Terminen, Stundenplan und To-dos.
Beim Rückwärts-Planen denkt sich die Chat-KI die Schritte aus; hier werden sie nur geprüft und eingetragen.
"""
from __future__ import annotations

import calendar
import logging
import re
import zlib
from datetime import date, datetime, time, timedelta

log = logging.getLogger(__name__)

WD = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]

# --- Abo- und Fristen-Wächter --------------------------------------------------------------------------------
KINDS = {"abo": "Abo", "probe": "Probe-Abo", "vertrag": "Vertrag", "frist": "Frist"}
PERIODS = {"monat": 1, "quartal": 3, "halbjahr": 6, "jahr": 12}
REMIND_AT = time(9, 0)  # Erinnerungen kommen morgens (pro Konto um ein paar Minuten verteilt)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS watch_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,            -- abo, probe, vertrag, frist
    name TEXT NOT NULL,
    end_date TEXT,                 -- Probe endet / Vertrag endet / Frist läuft ab (YYYY-MM-DD)
    notice_days INTEGER NOT NULL DEFAULT 0,
    cost REAL,
    period TEXT,                   -- monat, quartal, halbjahr, jahr
    note TEXT,
    sent TEXT NOT NULL DEFAULT '', -- schon verschickte Erinnerungs-Stufen
    done INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL
);
"""


def ensure(svc) -> None:
    if not svc.store.get("_watch_items_v1"):
        for stmt in _SCHEMA.strip().split(";"):
            if stmt.strip():
                svc.store.execute(stmt)
        svc.store.set("_watch_items_v1", 1)


def _date(value, what: str = "Datum") -> date | None:
    if value in (None, ""):
        return None
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(s, fmt).date()  # noqa: DTZ007 – nur das Datum zählt
        except ValueError:
            pass
    raise ValueError(f"{what} nicht verstanden: „{s}“. Bitte als TT.MM.JJJJ.")


def _money(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        v = round(float(str(value).replace("€", "").replace(",", ".").strip()), 2)
    except ValueError:
        raise ValueError("Betrag nicht verstanden – bitte nur die Zahl, z. B. 12,99.") from None
    if v < 0 or v > 100000:
        raise ValueError("Der Betrag sieht nicht richtig aus.")
    return v


def _add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def add_item(svc, kind: str, name: str, end_date=None, notice_days=None, cost=None, period=None,
             note: str | None = None) -> dict:
    ensure(svc)
    kind = (kind or "").strip().lower()
    if kind not in KINDS:
        raise ValueError("Art muss abo, probe, vertrag oder frist sein.")
    name = (name or "").strip()[:80]
    if not name:
        raise ValueError("Wie heißt das Abo / der Vertrag / die Frist?")
    end = _date(end_date, "Datum")
    if kind in ("probe", "frist") and end is None:
        raise ValueError("Bis wann läuft das? (Datum fehlt)")
    period = (period or "").strip().lower() or None
    if period and period not in PERIODS:
        raise ValueError("Zeitraum muss monat, quartal, halbjahr oder jahr sein.")
    try:
        notice = max(0, min(366, int(notice_days or 0)))
    except (TypeError, ValueError):
        raise ValueError("Kündigungsfrist bitte in Tagen (z. B. 30).") from None
    iid = svc.store.insert(
        "INSERT INTO watch_items(kind, name, end_date, notice_days, cost, period, note, created) "
        "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
        (kind, name, end.isoformat() if end else None, notice, _money(cost), period, (note or "").strip()[:300] or None,
         svc.now().isoformat(timespec="minutes")))
    return item_view(svc, _row(svc, iid), svc.now().date())


def _row(svc, iid: int) -> dict | None:
    rows = svc.store.query("SELECT * FROM watch_items WHERE id = ?", (int(iid),))
    return rows[0] if rows else None


def act_by(item: dict) -> date | None:
    """Bis wann man handeln muss: Kündigung (Vertragsende minus Frist), Probe-Ende oder Frist."""
    if not item.get("end_date"):
        return None
    end = date.fromisoformat(item["end_date"])
    if item["kind"] in ("vertrag", "abo"):
        return end - timedelta(days=int(item.get("notice_days") or 0))
    return end


def monthly(item: dict) -> float:
    if item.get("cost") is None or item["kind"] == "frist":
        return 0.0
    months = PERIODS.get(item.get("period") or "monat", 1)
    return round(float(item["cost"]) / months, 2)


def item_view(svc, item: dict, today: date) -> dict:
    by = act_by(item)
    left = (by - today).days if by else None
    if item["kind"] == "probe":
        what = "Probe endet – vorher kündigen, wenn du es nicht behalten willst"
    elif item["kind"] == "frist":
        what = "Frist"
    elif by:
        what = "Kündigen bis"
    else:
        what = "läuft"
    return {"id": item["id"], "art": item["kind"], "art_name": KINDS[item["kind"]], "name": item["name"],
            "ende": item.get("end_date"), "handeln_bis": by.isoformat() if by else None, "tage": left,
            "was": what, "kosten": item.get("cost"), "zeitraum": item.get("period"),
            "pro_monat": monthly(item), "notiz": item.get("note") or "", "erledigt": bool(item.get("done"))}


def items(svc, include_done: bool = False) -> list[dict]:
    ensure(svc)
    rows = svc.store.query("SELECT * FROM watch_items" + ("" if include_done else " WHERE done = 0"))
    today = svc.now().date()
    out = [item_view(svc, r, today) for r in rows]
    out.sort(key=lambda x: (x["erledigt"], x["handeln_bis"] is None, x["handeln_bis"] or "", x["name"].lower()))
    return out


def summary(svc) -> dict:
    lst = items(svc)
    return {"liste": lst, "pro_monat": round(sum(x["pro_monat"] for x in lst), 2),
            "abos": sum(1 for x in lst if x["art"] in ("abo", "probe", "vertrag")),
            "bald": [x for x in lst if x["tage"] is not None and x["tage"] <= 30][:3]}


def set_done(svc, iid: int, done: bool = True) -> bool:
    ensure(svc)
    return bool(svc.store.execute("UPDATE watch_items SET done = ? WHERE id = ?", (1 if done else 0, int(iid))))


def delete_item(svc, iid: int) -> bool:
    ensure(svc)
    return bool(svc.store.execute("DELETE FROM watch_items WHERE id = ?", (int(iid),)))


def find_item(svc, ref) -> dict | None:
    """ID oder Name (Teil) – für die Chat-KI."""
    ensure(svc)
    try:
        r = _row(svc, int(ref))
        if r:
            return r
    except (TypeError, ValueError):
        pass
    s = str(ref or "").strip()
    if not s:
        return None
    rows = svc.store.query("SELECT * FROM watch_items WHERE done = 0 AND lower(name) LIKE lower(?) ORDER BY id DESC",
                           (f"%{s}%",))
    return rows[0] if rows else None


def _stages(item: dict) -> list[tuple[str, int]]:
    """(Stufe, Tage vorher) – wann erinnert wird."""
    if item["kind"] == "probe":
        return [("p3", 3), ("p1", 1)]
    if item["kind"] == "frist":
        return [("f3", 3), ("f0", 0)]
    if item.get("end_date"):
        return [("k14", 14), ("k3", 3), ("k0", 0)]
    return []


def _line(v: dict) -> str:
    d = date.fromisoformat(v["handeln_bis"])
    when = "heute" if v["tage"] == 0 else "morgen" if v["tage"] == 1 else f"in {v['tage']} Tagen"
    day = f"{d:%d.%m.}"
    cost = ""
    if v["kosten"] is not None and v["art"] != "frist":
        per = {"monat": "Monat", "quartal": "Quartal", "halbjahr": "Halbjahr", "jahr": "Jahr"}.get(v["zeitraum"] or "")
        cost = f" ({str(v['kosten']).replace('.', ',')} €{' / ' + per if per else ''})"
    if v["art"] == "probe":
        return f"• *{v['name']}*: Probe endet {when} ({day}) – jetzt kündigen, sonst wird es kostenpflichtig{cost}."
    if v["art"] == "frist":
        amount = f" über {str(v['kosten']).replace('.', ',')} €" if v["kosten"] is not None else ""
        return f"• *{v['name']}*{amount}: Frist läuft {when} ab ({day})."
    return f"• *{v['name']}*{cost}: Kündigen bis {day} ({when}) – sonst verlängert er sich."


def _spread(svc) -> timedelta:
    return timedelta(minutes=zlib.crc32(str(svc.settings.data_dir).encode()) % 10)


def remind_at(svc, now: datetime) -> datetime:
    return datetime.combine(now.date(), REMIND_AT, now.tzinfo) + _spread(svc)


def roll_over(svc, today: date) -> None:
    """Abgelaufenes aufräumen: Verträge verlängern sich, Probe-Abos und Fristen sind danach erledigt."""
    ensure(svc)
    for r in svc.store.query("SELECT * FROM watch_items WHERE done = 0 AND end_date IS NOT NULL"):
        end = date.fromisoformat(r["end_date"])
        if end >= today:
            continue
        if r["kind"] in ("vertrag", "abo") and r.get("period"):
            while end < today:
                end = _add_months(end, PERIODS[r["period"]])
            svc.store.execute("UPDATE watch_items SET end_date = ?, sent = '' WHERE id = ?", (end.isoformat(), r["id"]))
        elif (today - end).days > 2:
            svc.store.execute("UPDATE watch_items SET done = 1 WHERE id = ?", (r["id"],))


def due_messages(svc, today: date) -> tuple[list[str], list[tuple[int, str]]]:
    lines, marks = [], []
    for r in svc.store.query("SELECT * FROM watch_items WHERE done = 0"):
        v = item_view(svc, r, today)
        if v["tage"] is None or v["tage"] < 0:
            continue
        sent = set(filter(None, (r.get("sent") or "").split(",")))
        reached = {s for s, days in _stages(r) if v["tage"] <= days}
        if reached - sent:  # neue Stufe erreicht (frühere, übersprungene Stufen gelten mit als erledigt)
            lines.append(_line(v))
            marks.append((r["id"], ",".join(sorted(sent | reached))))
    return lines, marks


async def tick(svc, now: datetime) -> None:
    """Einmal am Morgen: anstehende Kündigungen, Probe-Enden und Fristen melden (je Stufe nur einmal)."""
    day = now.date().isoformat()
    if svc.store.get(f"watch_sent:{day}"):
        return
    at = remind_at(svc, now)
    if not (at <= now < at + timedelta(hours=12)):
        return
    svc.store.set(f"watch_sent:{day}", True)
    ensure(svc)
    roll_over(svc, now.date())
    lines, marks = due_messages(svc, now.date())
    if not lines:
        return
    from .db import topic_for
    with topic_for("fristen"):
        await svc.wa.send("📌 *Fristen & Abos*\n" + "\n".join(lines)
                          + "\n\nErledigt? Sag mir Bescheid oder hak es auf „Heute“ ab.")
    for iid, sent in marks:
        svc.store.execute("UPDATE watch_items SET sent = ? WHERE id = ?", (sent, iid))
    log_saved(svc, "fristen", 5 * len(lines))


def next_due(svc, now: datetime) -> datetime | None:
    if svc.store.get(f"watch_sent:{now.date().isoformat()}"):
        return None
    if not svc.store.get("_watch_items_v1"):
        return None
    if not svc.store.query("SELECT 1 FROM watch_items WHERE done = 0 AND end_date IS NOT NULL LIMIT 1"):
        return None
    return max(remind_at(svc, now), now)


# --- Gesparte Zeit -------------------------------------------------------------------------------------------
# Vorsichtige Schätzung, wie viele Minuten YPA dir abnimmt (lieber zu wenig als zu viel).
SAVED_TOOLS = {
    "add_todo": ("aufgaben", 1), "add_reminder": ("aufgaben", 1), "add_homework": ("aufgaben", 1),
    "add_calendar_event": ("aufgaben", 2), "update_calendar_event": ("aufgaben", 1), "add_list_item": ("aufgaben", 1),
    "create_study_plan": ("planen", 10), "plan_backwards": ("planen", 10), "plan_my_day": ("planen", 5),
    "find_free_time": ("planen", 3), "plan_departure": ("unterwegs", 3), "find_connections": ("unterwegs", 3),
    "plan_wakeup": ("unterwegs", 3), "add_contract": ("fristen", 3), "add_deadline": ("fristen", 3),
    "make_flashcards": ("lernen", 15), "create_mock_exam": ("lernen", 20), "grade_mock_exam": ("lernen", 10),
    "add_learning_items": ("lernen", 5), "deep_research": ("wissen", 20), "web_search": ("wissen", 3),
    "read_webpage": ("wissen", 3), "summarize_youtube": ("wissen", 10), "think_deeply": ("wissen", 10),
    "create_file": ("texte", 15), "draft_email": ("texte", 5), "create_diagram": ("texte", 10),
    "create_webpage": ("texte", 20), "make_chart": ("texte", 5), "calculate": ("wissen", 1),
}
SAVED_LABELS = {"aufgaben": ("✅", "Aufgaben & Termine eintragen"), "planen": ("🗓️", "Planen"),
                "unterwegs": ("🚌", "Verbindungen & Wecker"), "fristen": ("📌", "Fristen & Abos im Blick"),
                "lernen": ("🧠", "Lernmaterial erstellen"), "wissen": ("🔎", "Recherche & Antworten"),
                "texte": ("📝", "Texte, Dateien & Grafiken"), "erinnern": ("⏰", "Erinnerungen")}


def log_saved(svc, kind: str, minutes: int) -> None:
    try:
        key = f"time_saved:{svc.now():%Y-%m}"
        d = dict(svc.store.get(key) or {})
        n, m = d.get(kind, [0, 0])
        d[kind] = [n + 1, m + int(minutes)]
        svc.store.set(key, d)
    except Exception:
        log.exception("Gesparte Zeit nicht gezählt")


def log_tool(svc, name: str, result) -> None:
    if name in SAVED_TOOLS and not (isinstance(result, dict) and result.get("error")):
        kind, minutes = SAVED_TOOLS[name]
        log_saved(svc, kind, minutes)


def saved(svc, month: str | None = None) -> dict:
    month = month or f"{svc.now():%Y-%m}"
    d = svc.store.get(f"time_saved:{month}") or {}
    parts = [{"art": k, "symbol": SAVED_LABELS.get(k, ("•", k))[0], "name": SAVED_LABELS.get(k, ("", k))[1],
              "anzahl": v[0], "minuten": v[1]} for k, v in d.items() if v[1] > 0]
    parts.sort(key=lambda x: -x["minuten"])
    total = sum(x["minuten"] for x in parts)
    return {"monat": month, "minuten": total, "text": minutes_text(total), "teile": parts}


def minutes_text(m: int) -> str:
    h, mm = divmod(int(m), 60)
    if not h:
        return f"{mm} Min"
    return f"{h} Std" + (f" {mm} Min" if mm else "")


# --- Tagesplan -----------------------------------------------------------------------------------------------
DAY_START, DAY_END = time(8, 0), time(21, 0)
BUFFER = timedelta(minutes=10)


def estimate(todo: dict) -> int:
    t = (todo.get("text") or "").lower()
    if todo.get("kind") == "hausaufgabe":
        return 45
    if re.search(r"lern|üb(en|ung)|wiederhol|vokabel|referat|präsentation|aufsatz", t):
        return 45
    if re.search(r"anruf|anrufen|telefon|mail|schreib|antwort|überweis|bezahl|kündig", t):
        return 15
    if re.search(r"putz|aufräum|wäsche|einkauf|kochen|sport|training|joggen", t):
        return 40
    return 30


def _hm(s: str) -> time | None:
    try:
        h, m = (int(x) for x in str(s).split(":")[:2])
        return time(h, m)
    except (TypeError, ValueError):
        return None


def build_plan(today_day: dict, todos: list[dict], now: datetime) -> dict:
    """Verteilt offene To-dos (heute fällig oder überfällig) in die Lücken zwischen Terminen und Unterricht."""
    tz, d = now.tzinfo, now.date()
    start = max(datetime.combine(d, DAY_START, tz), now.replace(second=0, microsecond=0))
    start += timedelta(minutes=(5 - start.minute % 5) % 5)
    end = datetime.combine(d, DAY_END, tz)
    blocks: list[dict] = []
    busy: list[tuple[datetime, datetime]] = []
    for les in today_day.get("lessons") or []:
        s, e = _hm(les.get("start")), _hm(les.get("end"))
        if s and e and not les.get("cancelled"):
            busy.append((datetime.combine(d, s, tz), datetime.combine(d, e, tz)))
    if busy:
        first, last = min(b[0] for b in busy), max(b[1] for b in busy)
        blocks.append({"von": f"{first:%H:%M}", "bis": f"{last:%H:%M}", "titel": "Schule", "art": "schule"})
        busy = [(first, last)]
    for ev in today_day.get("events") or []:
        if ev.get("all_day"):
            continue
        s = _hm(ev.get("time"))
        if not s:
            continue
        sd = datetime.combine(d, s, tz)
        e = _hm(ev.get("end") or "")
        ed = datetime.combine(d, e, tz) if e and datetime.combine(d, e, tz) > sd else sd + timedelta(hours=1)
        busy.append((sd, ed))
        blocks.append({"von": f"{sd:%H:%M}", "bis": f"{ed:%H:%M}", "titel": ev.get("title") or "Termin",
                       "art": "termin"})
    today_iso = d.isoformat()
    fixed, flex = [], []
    for t in todos:
        if t.get("kind") == "notiz":
            continue
        day = t.get("due") or t.get("remind_date")
        if t.get("kind") == "hausaufgabe":
            if not day or day > (d + timedelta(days=1)).isoformat():
                continue
        elif not day or day > today_iso:
            continue
        tm = _hm(t.get("due_time") or "") if day == today_iso else None
        if tm:
            fixed.append((t, datetime.combine(d, tm, tz)))
        else:
            flex.append(t)
    for t, at in fixed:
        mins = estimate(t)
        busy.append((at, at + timedelta(minutes=mins)))
        blocks.append({"von": f"{at:%H:%M}", "bis": f"{at + timedelta(minutes=mins):%H:%M}",
                       "titel": t["text"].removeprefix("📝 "), "art": "todo", "id": t["id"], "fest": True})
    flex.sort(key=lambda t: ((t.get("due") or today_iso) >= today_iso, t.get("kind") != "hausaufgabe", t["id"]))
    busy.sort()
    later: list[dict] = []
    cur = start
    for t in flex:
        mins = timedelta(minutes=estimate(t))
        placed = False
        probe = cur
        while probe + mins <= end:
            clash = next(((s, e) for s, e in busy if s < probe + mins + BUFFER and e > probe - BUFFER), None)
            if clash is None:
                busy.append((probe, probe + mins))
                busy.sort()
                blocks.append({"von": f"{probe:%H:%M}", "bis": f"{probe + mins:%H:%M}",
                               "titel": t["text"].removeprefix("📝 "), "art": "todo", "id": t["id"],
                               "hausaufgabe": t.get("kind") == "hausaufgabe",
                               "ueberfaellig": bool(t.get("due") and t["due"] < today_iso)})
                cur = probe + mins + BUFFER
                placed = True
                break
            probe = max(probe + timedelta(minutes=5), clash[1] + BUFFER)
        if not placed:
            later.append({"id": t["id"], "titel": t["text"].removeprefix("📝 ")})
    blocks = [b for b in blocks if b["bis"] > f"{now:%H:%M}" or b["art"] != "todo"]
    blocks.sort(key=lambda b: b["von"])
    return {"bloecke": blocks, "spaeter": later, "ab": f"{start:%H:%M}", "bis": f"{end:%H:%M}",
            "vorbei": now >= end}


def plan_text(plan: dict) -> str:
    if not plan["bloecke"] and not plan["spaeter"]:
        return "Für heute ist nichts mehr zu planen – genieß den Rest des Tages."
    lines = [f"{b['von']}–{b['bis']} {b['titel']}" for b in plan["bloecke"]]
    if plan["spaeter"]:
        lines.append("Passt heute nicht mehr rein: " + ", ".join(x["titel"] for x in plan["spaeter"]))
    return "\n".join(lines)


# --- Morgen --------------------------------------------------------------------------------------------------
def tomorrow(svc, tmr_day: dict, todos: list[dict], now: datetime) -> dict:
    tmr = now.date() + timedelta(days=1)
    iso = tmr.isoformat()
    lessons = [x for x in (tmr_day.get("lessons") or []) if not x.get("cancelled")]
    cancelled = [x for x in (tmr_day.get("lessons") or []) if x.get("cancelled")]
    out = {"datum": iso, "wochentag": WD[tmr.weekday()], "eintraege": []}
    E = out["eintraege"]
    if lessons:
        E.append({"symbol": "🏫", "zeit": lessons[0].get("start") or "", "titel":
                  f"Schule bis {lessons[-1].get('end') or ''}", "art": "schule"})
    for x in cancelled:
        E.append({"symbol": "🎉", "zeit": x.get("start") or "", "titel": f"{x.get('subject') or 'Stunde'} fällt aus",
                  "art": "ausfall"})
    for ev in tmr_day.get("events") or []:
        E.append({"symbol": "📅", "zeit": "" if ev.get("all_day") else ev.get("time") or "", "titel": ev.get("title")
                  or "Termin", "art": "termin"})
    for t in todos:
        day = t.get("due") or t.get("remind_date")
        if t.get("kind") == "hausaufgabe" and t.get("due") == iso:
            E.append({"symbol": "📝", "zeit": "", "titel": t["text"].removeprefix("📝 ") + " (Abgabe)", "art": "ha"})
        elif t.get("kind") not in ("hausaufgabe", "notiz") and day == iso:
            E.append({"symbol": "✅", "zeit": t.get("due_time") or "", "titel": t["text"], "art": "todo"})
    try:
        tz = now.tzinfo
        a = datetime.combine(tmr, time(0), tz).isoformat()
        b = datetime.combine(tmr + timedelta(days=1), time(0), tz).isoformat()
        for r in svc.store.query("SELECT text, due_at FROM reminders WHERE active = 1 AND due_at >= ? AND due_at < ?",
                                 (a, b)):
            E.append({"symbol": "⏰", "zeit": r["due_at"][11:16], "titel": r["text"], "art": "erinnerung"})
    except Exception:
        log.exception("Erinnerungen für morgen")
    if svc.store.get("_watch_items_v1"):
        for v in items(svc):
            if v["handeln_bis"] == iso:
                E.append({"symbol": "📌", "zeit": "", "titel": f"{v['name']} – {v['was']}", "art": "frist"})
    for p in plans(svc):
        for s in p["schritte"]:
            if s["datum"] == iso and not s["erledigt"]:
                E.append({"symbol": "🎯", "zeit": "", "titel": f"{s['text']} ({p['titel']})", "art": "plan"})
    E.sort(key=lambda e: (e["zeit"] == "", e["zeit"]))
    return out


# --- Rückwärts planen ----------------------------------------------------------------------------------------
PLANS_KEY = "back_plans"


def plan_backwards(svc, title: str, deadline, steps: list) -> dict:
    from . import reminders
    title = (title or "").strip()[:80]
    if not title:
        raise ValueError("Was ist das Ziel?")
    dl = _date(deadline, "Zieldatum")
    today = svc.now().date()
    if dl is None or dl < today:
        raise ValueError("Das Zieldatum muss heute oder in der Zukunft liegen.")
    clean: list[tuple[date, str]] = []
    for s in steps or []:
        if not isinstance(s, dict):
            continue
        text = str(s.get("text") or "").strip()[:120]
        if not text:
            continue
        try:
            d = _date(s.get("date"), "Datum eines Schritts") or dl
        except ValueError:
            d = dl
        clean.append((min(max(d, today), dl), text))
    if not clean:
        raise ValueError("Bitte gib die Schritte mit (Text und Datum je Schritt).")
    if len(clean) > 30:
        clean = clean[:30]
    clean.sort(key=lambda x: x[0])
    ids = []
    for d, text in clean:
        due = d.isoformat()
        ids.append(svc.store.add_todo(f"🎯 {text}", due, None, None, None, due,
                                      reminders.initial_nag(svc, due, None, due)))
    lst = [p for p in (svc.store.get(PLANS_KEY) or []) if p.get("deadline", "") >= (today - timedelta(days=3)).isoformat()]
    pid = max([p.get("id", 0) for p in lst] + [0]) + 1
    lst.append({"id": pid, "title": title, "deadline": dl.isoformat(), "todos": ids,
                "created": today.isoformat()})
    svc.store.set(PLANS_KEY, lst[-20:])
    return {"ok": True, "plan_id": pid, "ziel": title, "bis": dl.isoformat(),
            "schritte": [{"datum": d.isoformat(), "text": t} for d, t in clean],
            "hinweis": "Jeder Schritt ist ein To-do mit Erinnerung an seinem Tag und steht auf „Heute“."}


def plans(svc) -> list[dict]:
    lst = svc.store.get(PLANS_KEY) or []
    if not lst:
        return []
    today = svc.now().date()
    ids = [i for p in lst for i in p.get("todos", [])]
    rows = {}
    if ids:
        q = ",".join("?" * len(ids))
        rows = {r["id"]: r for r in svc.store.query(f"SELECT id, text, due, done FROM todos WHERE id IN ({q})",
                                                     tuple(ids))}
    out = []
    for p in lst:
        steps = [{"id": i, "text": rows[i]["text"].removeprefix("🎯 "), "datum": rows[i]["due"],
                  "erledigt": bool(rows[i]["done"])} for i in p.get("todos", []) if i in rows]
        if not steps:
            continue
        done = sum(s["erledigt"] for s in steps)
        if done == len(steps) and p["deadline"] < today.isoformat():
            continue
        if p["deadline"] < (today - timedelta(days=2)).isoformat():
            continue
        nxt = next((s for s in steps if not s["erledigt"]), None)
        out.append({"id": p["id"], "titel": p["title"], "bis": p["deadline"],
                    "tage": (date.fromisoformat(p["deadline"]) - today).days, "fertig": done, "gesamt": len(steps),
                    "naechster": nxt, "schritte": steps})
    out.sort(key=lambda p: p["bis"])
    return out


def delete_plan(svc, pid: int, with_todos: bool = True) -> bool:
    lst = svc.store.get(PLANS_KEY) or []
    p = next((x for x in lst if x.get("id") == int(pid)), None)
    if not p:
        return False
    if with_todos:
        for i in p.get("todos", []):
            svc.store.execute("DELETE FROM todos WHERE id = ? AND done = 0", (int(i),))
    svc.store.set(PLANS_KEY, [x for x in lst if x.get("id") != int(pid)])
    return True
