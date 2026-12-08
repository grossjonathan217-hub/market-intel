"""Deine Notiz „HA“ aus der iPhone-Notizen-App: ein Kurzbefehl schickt sie beim Schließen der Notizen-App her.

Aufbau der Notiz (so wie du sie führst):
    HA
    Mathe S. 45 Nr. 3        <- Fach + Aufgabe = Hausaufgabe, fällig zur nächsten Stunde (Untis)
    Deutsch                  <- Fach ohne Text = nichts auf
    Englisch: Vokabeln Unit 4
    Lebenslauf schreiben     <- alles unter den Fächern = allgemeine To-dos

Steht eine Hausaufgabe nicht mehr in der Notiz, gilt sie als erledigt.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from .reminders import initial_nag
from .services import Services

MAP_KEY = "ha_note_map"      # Schlüssel -> todo-id
META_KEY = "ha_note_meta"    # letzter Abgleich
COMMON = ["mathe", "mathematik", "deutsch", "englisch", "französisch", "spanisch", "latein", "bio", "biologie",
          "chemie", "physik", "geschichte", "erdkunde", "geo", "politik", "sozialkunde", "wirtschaft", "bwl", "vwl",
          "rechnungswesen", "rewe", "informatik", "wirtschaftsinformatik", "religion", "reli", "ethik", "sport",
          "kunst", "musik", "philosophie", "gesellschaftslehre", "gl", "projekt", "datenverarbeitung", "dv"]
BULLET = re.compile(r"^\s*(?:[-–—•◦*▪·]|\[[ xX]?\]|[☐☑✓✔]|\d+[.)])\s*")
SEP = re.compile(r"^[\s:;,\-–—=>|/]+")
EMPTY = {"", "-", "–", "/", "nichts", "keine", "nix", "0", "x", "—"}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def _subject_names(lessons: list[dict]) -> set[str]:
    names = set(COMMON)
    for x in lessons:
        for k in ("subject", "subject_long"):
            if x.get(k):
                names.add(norm(x[k]))
    return names


def _is_subject(word: str, names: set[str]) -> bool:
    w = norm(word).rstrip(".:")
    if len(w) < 2:
        return False
    for n in names:
        if w == n or (len(w) >= 3 and (n.startswith(w) or (len(n) >= 3 and w.startswith(n)))):
            return True
    return False


def parse_note(text: str, names: set[str]) -> dict:
    """-> {'homework': [{'subject','task'}], 'empty': [Fächer ohne HA], 'todos': [Text]}."""
    hw, empty, todos = [], [], []
    mode = "subjects"
    for raw in (text or "").splitlines():
        line = BULLET.sub("", raw).strip()
        if not line or norm(line) in ("ha", "hausaufgaben", "hausaufgabe"):
            continue
        m = re.match(r"([A-Za-zÄÖÜäöüß][\wÄÖÜäöüß.\-]*)(.*)$", line)
        if mode == "subjects" and m and _is_subject(m.group(1), names):
            task = SEP.sub("", m.group(2)).strip()
            if norm(task) in EMPTY:
                empty.append(m.group(1).rstrip(".:"))
            else:
                hw.append({"subject": m.group(1).rstrip(".:"), "task": task})
            continue
        if hw or empty:
            mode = "todos"
        todos.append(line)
    return {"homework": hw, "empty": empty, "todos": todos}


SYN = {"rewe": "rechnungswesen", "reli": "religion", "bio": "biologie", "geo": "erdkunde", "info": "informatik",
       "mathe": "mathematik", "franz": "französisch", "geschi": "geschichte", "powi": "politik", "sowi": "sozialkunde"}


def _matches(subject: str, lesson: dict) -> bool:
    s = norm(subject).rstrip(".:")
    s2 = SYN.get(s, s)
    short, long_ = norm(lesson.get("subject") or ""), norm(lesson.get("subject_long") or "")
    if not s:
        return False
    if s in (short, long_) or s2 in (short, long_):
        return True
    return len(s) >= 3 and any(x and (x.startswith(s) or x.startswith(s2)) for x in (short, long_))


async def _lessons(svc: Services, days: int = 14) -> list[dict]:
    today = svc.now().date()
    out = []
    if not svc.untis.configured:
        return out
    for i in range(1, days + 1):
        try:
            out += await svc.lessons(today + timedelta(days=i)) or []
        except Exception:  # noqa: BLE001
            pass
    return out


def next_lesson(lessons: list[dict], subject: str) -> date | None:
    for x in sorted(lessons, key=lambda x: x["start"]):
        if not x.get("cancelled") and _matches(subject, x):
            return x["date"]
    return None


async def sync(svc: Services, text: str) -> dict:
    """Gleicht die Notiz mit den To-dos ab. Gibt eine kurze Übersicht zurück."""
    lessons = await _lessons(svc)
    parsed = parse_note(text, _subject_names(lessons))
    today = svc.now().date()
    old: dict = svc.store.get(MAP_KEY) or {}
    new_map, added, removed = {}, [], 0
    wanted = {f"ha|{norm(h['subject'])}|{norm(h['task'])}": h for h in parsed["homework"]}
    wanted.update({f"todo|{norm(t)}": {"todo": t} for t in parsed["todos"]})
    for key, item in wanted.items():
        if key in old:
            new_map[key] = old[key]
            continue
        if "todo" in item:
            tid = svc.store.add_todo(f"🗒️ {item['todo']}", None, None, "notiz", "HA-Notiz", None, None)
            added.append({"todo": item["todo"]})
        else:
            due = next_lesson(lessons, item["subject"])
            text_ = f"📝 {item['subject']}: {item['task']}"
            if due:
                remind = max(today, due - timedelta(days=1))
                tid = svc.store.add_todo(text_, due.isoformat(), None, "hausaufgabe", item["subject"],
                                         remind.isoformat(), initial_nag(svc, due.isoformat(), None, remind.isoformat()))
            else:
                tid = svc.store.add_todo(text_, None, None, "hausaufgabe", item["subject"], None, None)
            added.append({**item, "due": due.isoformat() if due else None})
        new_map[key] = tid
    for key, tid in old.items():  # nicht mehr in der Notiz -> erledigt
        if key not in wanted and svc.store.complete_todo(int(tid)):
            removed += 1
    svc.store.set(MAP_KEY, new_map)
    svc.store.set(META_KEY, {"ts": svc.now().isoformat(timespec="minutes"), "homework": len(parsed["homework"]),
                             "todos": len(parsed["todos"])})
    return {"homework": parsed["homework"], "empty": parsed["empty"], "todos": parsed["todos"],
            "added": added, "done": removed}


WD = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def added_message(res: dict) -> str | None:
    hw = [a for a in res["added"] if "subject" in a]
    todos = [a for a in res["added"] if "todo" in a]
    if not hw and not todos:
        return None
    lines = ["🗒️ *Neu aus deiner HA-Notiz:*"]
    for a in hw:
        if a["due"]:
            d = date.fromisoformat(a["due"])
            lines.append(f"• {a['subject']}: {a['task']} – bis {WD[d.weekday()]} {d:%d.%m.}")
        else:
            lines.append(f"• {a['subject']}: {a['task']} – ⚠️ Fach nicht im Stundenplan gefunden")
    lines += [f"• {a['todo']}" for a in todos]
    return "\n".join(lines)


def overview(svc: Services) -> str:
    rows = svc.store.open_todos()
    hw = sorted([t for t in rows if t.get("kind") == "hausaufgabe"], key=lambda t: t.get("due") or "9999")
    notes = [t for t in rows if t.get("kind") == "notiz"]
    if not hw and not notes:
        return "🎉 Keine Hausaufgaben offen."
    lines = []
    if hw:
        lines.append("📝 *Hausaufgaben:*")
        for t in hw:
            due = f" – bis {WD[date.fromisoformat(t['due']).weekday()]} {date.fromisoformat(t['due']):%d.%m.}" \
                if t.get("due") else ""
            lines.append(f"• {t['text'].removeprefix('📝 ')}{due}")
    if notes:
        lines.append("\n🗒️ *Sonstige To-dos (Notiz):*")
        lines += [f"• {t['text'].removeprefix('🗒️ ')}" for t in notes]
    meta = svc.store.get(META_KEY)
    if meta:
        lines.append(f"\n_Notiz zuletzt abgeglichen: {meta['ts'][11:16]} Uhr am {meta['ts'][8:10]}.{meta['ts'][5:7]}._")
    return "\n".join(lines)


QUICK = re.compile(r"^(?:ha|hausaufgaben|meine hausaufgaben|was (?:hab|habe) ich (?:noch )?auf|"
                   r"welche hausaufgaben (?:hab|habe) ich(?: noch)?|hausaufgaben\?)$")


def quick_answer(svc: Services, text: str) -> str | None:
    t = norm(text).rstrip("?!. ")
    return overview(svc) if QUICK.match(t) else None
