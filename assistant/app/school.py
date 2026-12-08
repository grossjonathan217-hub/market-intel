"""Schule: Lernplan vor Arbeiten, Hausaufgaben, Abfrage-Modus, Notenrechner, Untis-Änderungen."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .reminders import initial_nag
from .services import Services


# --- Lernplan ----------------------------------------------------------------
def plan_days(today: date, exam: date, sessions: int, window: int = 7) -> list[date]:
    """Verteilt Lerneinheiten gleichmäßig auf die Tage vor der Arbeit; die letzte ist am Vortag."""
    first = max(today + timedelta(days=1), exam - timedelta(days=window))
    avail = [first + timedelta(days=i) for i in range((exam - first).days)]
    if not avail:
        return []
    n = max(1, min(sessions, len(avail)))
    if n == 1:
        return [avail[-1]]
    step = (len(avail) - 1) / (n - 1)
    return sorted({avail[round(i * step)] for i in range(n)})


async def study_times(svc: Services, exam_date: str, minutes: int = 45) -> dict[str, str]:
    """Pro Tag vor der Arbeit die erste freie Lücke am Nachmittag (Stundenplan + Kalender), z. B. {'2026-12-10': '15:30'}."""
    from .agent import free_slots
    try:
        exam = date.fromisoformat(exam_date)
    except ValueError:
        return {}
    today = svc.now().date()
    first = max(today + timedelta(days=1), exam - timedelta(days=7))
    out = {}
    for i in range((exam - first).days):
        d = first + timedelta(days=i)
        try:
            slots = await free_slots(svc, d, 1, minutes, "15:00", "20:30")
        except Exception:  # noqa: BLE001
            continue
        if slots:
            h, m = map(int, slots[0]["von"].split(":"))
            m = -(-m // 15) * 15  # auf Viertelstunde aufrunden
            h, m = (h + 1, 0) if m == 60 else (h, m)
            out[d.isoformat()] = f"{h:02d}:{m:02d}"
    return out


def create_study_plan(svc: Services, exam_title: str, exam_date: str, topics: list[str] | None = None,
                      sessions: int | None = None, times: dict[str, str] | None = None) -> dict:
    exam = date.fromisoformat(exam_date)
    today = svc.now().date()
    if exam <= today:
        return {"error": "Die Arbeit ist heute oder schon vorbei – kein Lernplan mehr möglich."}
    tag = f"{exam_title} ({exam:%d.%m.})"
    if svc.store.query("SELECT 1 FROM todos WHERE kind = 'lernen' AND subject = ? AND done = 0", (tag,)):
        return {"error": f"Für {tag} gibt es schon einen Lernplan."}
    topics = [t for t in (topics or []) if t and t.strip()]
    n = len(topics) if topics else (sessions or min(4, max(1, (exam - today).days - 1)))
    days = plan_days(today, exam, n)
    if topics and len(days) < len(topics):  # zu wenig Tage -> Themen zusammenlegen
        per = -(-len(topics) // len(days))
        topics = [", ".join(topics[i:i + per]) for i in range(0, len(topics), per)]
    plan = []
    for i, d in enumerate(days):
        last = i == len(days) - 1
        if topics and i < len(topics):
            what = topics[i]
        elif last and len(days) > 1:
            what = "Generalprobe – schreib „Probeklausur " + exam_title.split("-")[0].split()[0] + "“, dann stell ich dir eine"
        else:
            what = f"Teil {i + 1}/{len(days)}"
        at = (times or {}).get(d.isoformat()) or svc.settings.study_time
        text = f"📚 Lernen für {exam_title}: {what}"
        tid = svc.store.add_todo(text, d.isoformat(), at, "lernen", tag, d.isoformat(),
                                 initial_nag(svc, d.isoformat(), at, d.isoformat()))
        plan.append({"id": tid, "date": d.isoformat(), "weekday": WD[d.weekday()], "time": at, "task": what})
    return {"ok": True, "exam": tag, "sessions": plan}


# --- Hausaufgaben --------------------------------------------------------------
async def next_lesson_date(svc: Services, subject: str, after: date, days: int = 14) -> date | None:
    if not svc.untis.configured:
        return None
    s = subject.strip().lower()
    try:
        lessons = await svc.untis.timetable(after + timedelta(days=1), after + timedelta(days=days))
    except Exception:  # noqa: BLE001
        return None
    for x in lessons:
        if x["cancelled"]:
            continue
        if s in (x["subject"] or "").lower() or s in (x["subject_long"] or "").lower() or \
                (x["subject"] or "").lower() in s.split():
            return x["date"]
    return None


async def add_homework(svc: Services, subject: str, task: str, due: str | None = None) -> dict:
    today = svc.now().date()
    found_by_untis = False
    if due:
        due_d = date.fromisoformat(due)
    else:
        due_d = await next_lesson_date(svc, subject, today)
        found_by_untis = due_d is not None
        if due_d is None:
            return {"error": "Bis wann ist die Hausaufgabe auf? (Ich konnte die nächste Stunde nicht im "
                             "Stundenplan finden.)"}
    remind = max(today, due_d - timedelta(days=1))
    text = f"📝 {subject}: {task}"
    tid = svc.store.add_todo(text, due_d.isoformat(), None, "hausaufgabe", subject, remind.isoformat(),
                             initial_nag(svc, due_d.isoformat(), None, remind.isoformat()))
    return {"ok": True, "id": tid, "due": due_d.isoformat(), "reminder_from": remind.isoformat(),
            "due_found_in_timetable": found_by_untis}


# --- Notenrechner --------------------------------------------------------------
def grade_needed(rows: list[dict], target: float, weight: float = 1.0) -> dict:
    wsum = sum(r["weight"] for r in rows)
    total = sum(r["grade"] * r["weight"] for r in rows)
    current = round(total / wsum, 2) if wsum else None
    need = (target * (wsum + weight) - total) / weight
    res = {"current_average": current, "target": target, "next_weight": weight, "needed_grade": round(need, 2)}
    if need < 1:
        res["hint"] = "Selbst mit einer 1 ist das Ziel mit der nächsten Note allein nicht erreichbar."
    elif need > 6:
        res["hint"] = "Das Ziel ist sicher – selbst eine 6 würde den Schnitt nicht darüber bringen."
    return res


# --- Abfrage-Modus ---------------------------------------------------------------
def quiz_pick(svc: Services, set_name: str) -> dict | None:
    rows = svc.store.query("SELECT * FROM learn_items WHERE lower(set_name) = lower(?)", (set_name.strip(),))
    if not rows:
        return None
    last = svc.store.get("quiz_last_id")

    def score(r):  # unsichere zuerst: oft falsch, selten richtig, lange nicht gefragt
        return (r["wrong_count"] - r["right_count"] * 0.7, -(r["right_count"] + r["wrong_count"]) * 0.1,
                "" if not r["last_asked"] else "~" + r["last_asked"])

    rows.sort(key=lambda r: (-score(r)[0], score(r)[2]))
    choice = next((r for r in rows if r["id"] != last), rows[0])
    svc.store.set("quiz_last_id", choice["id"])
    svc.store.execute("UPDATE learn_items SET last_asked = ? WHERE id = ?", (datetime.now().isoformat(), choice["id"]))
    return choice


# --- Untis-Änderungen -------------------------------------------------------------
WD = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

def _key(x: dict) -> tuple:
    return (x["start"].isoformat() if hasattr(x["start"], "isoformat") else x["start"], x["subject"])


def lesson_changes(old: list[dict], new: list[dict], now: datetime) -> list[str]:
    """Beschreibt neue Ausfälle/Vertretungen/Raumänderungen (nur für noch kommende Stunden)."""
    before = {_key(x): x for x in old}
    out = []
    for x in new:
        if x["end"] <= now:
            continue
        o = before.get(_key(x))
        when = f"{WD[x['start'].weekday()]} {x['start']:%H:%M}"
        if o is None:
            if not x["cancelled"]:
                room = f" ({x['room']})" if x["room"] else ""
                info = f" – {x['info']}" if x["info"] else ""
                out.append(f"➕ {when} neu: {x['subject']}{room}{info}")
            continue
        if x["cancelled"] and not o["cancelled"]:
            out.append(f"❌ {when} *{x['subject']}* fällt aus" + (f" – {x['info']}" if x["info"] else ""))
        elif not x["cancelled"] and o["cancelled"]:
            out.append(f"↩️ {when} {x['subject']} findet doch statt")
        elif x["room"] != o["room"] and x["room"]:
            out.append(f"🚪 {when} {x['subject']}: Raumänderung {o['room'] or '?'} → {x['room']}")
        elif x["info"] and x["info"] != o["info"]:
            out.append(f"ℹ️ {when} {x['subject']}: {x['info']}")
    for k, o in before.items():  # Stunde ganz verschwunden (manche Schulen löschen statt 'entfällt')
        if o["end"] > now and not o["cancelled"] and k not in {_key(x) for x in new}:
            out.append(f"❌ {WD[o['start'].weekday()]} {o['start']:%H:%M} *{o['subject']}* steht nicht mehr im Plan")
    return out
