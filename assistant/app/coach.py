"""Lernen & Coaching:
- Lernmodus (sokratisch): Tipps statt fertiger Lösungen
- Karteikarten mit Wiederholungssystem (Leitner: falsch -> bald wieder, richtig -> immer seltener)
- Probeklausur aus deinen Arbeitsblättern, inkl. Korrektur und Note
- Ziele-Coach mit Etappen und Fortschritt
- Wochenrückblick (sonntags) und Stimmungs-Frühwarnung
- Diagramme aus deinen eigenen Daten
"""
from __future__ import annotations

import io
import json
import logging
import re
from datetime import date, datetime, timedelta

from .services import Services

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS cards (id INTEGER PRIMARY KEY AUTOINCREMENT, deck TEXT, front TEXT, back TEXT,
                                  box INTEGER DEFAULT 0, due TEXT, reviews INTEGER DEFAULT 0, wrong INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS goals (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, deadline TEXT, plan TEXT,
                                  created TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS goal_log (goal_id INTEGER, date TEXT, note TEXT);
"""
BOX_DAYS = [0, 1, 3, 7, 14, 30, 60]


def ensure(svc: Services) -> None:
    if not svc.store.get("_coach_schema"):
        for stmt in SCHEMA.split(";"):
            if stmt.strip():
                svc.store.execute(stmt)
        svc.store.set("_coach_schema", 1)


# --- Lernmodus ---------------------------------------------------------------------
TUTOR = ("LERNMODUS IST AN (sokratisch): Bei Schul-/Hausaufgaben NIE direkt die fertige Lösung geben. Stell eine "
         "Leitfrage oder gib einen kleinen Tipp, lass mich den nächsten Schritt selbst machen und prüfe ihn. Erst "
         "nach 2–3 erfolglosen Versuchen oder wenn ich ausdrücklich 'zeig die Lösung' sage, die Lösung erklären. "
         "Bei Wissensfragen außerhalb der Schule normal antworten.")


def mode_block(svc: Services) -> str:
    return TUTOR if svc.store.get("tutor_mode", False) else ""


# --- Karteikarten ------------------------------------------------------------------
CARD_TASK = ("Erstelle Karteikarten zum Lernen für einen Schüler. Kurze, eindeutige Fragen; knappe Antworten. "
             "Deckt die wichtigsten Inhalte ab. Antworte als JSON-Liste von Objekten {\"q\": ..., \"a\": ...}.")


def add_cards(svc: Services, deck: str, cards: list[dict]) -> int:
    ensure(svc)
    today = svc.now().date().isoformat()
    n = 0
    for c in cards:
        q, a = str(c.get("q", "")).strip(), str(c.get("a", "")).strip()
        if q and a:
            svc.store.insert("INSERT INTO cards(deck, front, back, due) VALUES(?, ?, ?, ?)", (deck, q, a, today))
            n += 1
    return n


async def make_flashcards(svc: Services, deck: str, material: str, count: int = 12) -> dict:
    raw = await svc.llm.json_task(CARD_TASK + f" Genau {count} Karten.", material[:20000])
    try:
        cards = json.loads(raw)
    except ValueError:
        m = re.search(r"\[.*\]", raw, re.S)
        cards = json.loads(m.group(0)) if m else []
    n = add_cards(svc, deck, [c for c in cards if isinstance(c, dict)])
    return {"ok": n > 0, "stapel": deck, "neue_karten": n}


def due_cards(svc: Services, deck: str | None = None, today: date | None = None) -> list[dict]:
    ensure(svc)
    today = (today or svc.now().date()).isoformat()
    sql, args = "SELECT * FROM cards WHERE due <= ?", [today]
    if deck:
        sql, args = sql + " AND LOWER(deck) LIKE ?", args + [f"%{deck.lower()}%"]
    return [dict(r) for r in svc.store.query(sql + " ORDER BY box, wrong DESC, id", tuple(args))]


def next_card(svc: Services, deck: str | None = None) -> dict:
    due = due_cards(svc, deck)
    if not due:
        return {"fertig": True, "hinweis": "Keine Karten fällig 🎉"}
    c = due[0]
    return {"card_id": c["id"], "stapel": c["deck"], "frage": c["front"], "noch_faellig": len(due),
            "hinweis": "Nur die Frage stellen, Antwort NICHT verraten."}


def grade_card(svc: Services, card_id: int, correct: bool) -> dict:
    ensure(svc)
    rows = svc.store.query("SELECT * FROM cards WHERE id = ?", (int(card_id),))
    if not rows:
        return {"error": "Karte nicht gefunden"}
    c = rows[0]
    box = min(c["box"] + 1, len(BOX_DAYS) - 1) if correct else 0
    due = svc.now().date() + timedelta(days=BOX_DAYS[box] if correct else 0)
    svc.store.execute("UPDATE cards SET box = ?, due = ?, reviews = reviews + 1, wrong = wrong + ? WHERE id = ?",
                      (box, due.isoformat(), 0 if correct else 1, c["id"]))
    from .premium import log_study
    log_study(svc)
    return {"richtige_antwort": c["back"], "naechstes_mal": "heute nochmal" if not correct else f"{due:%d.%m.}",
            "noch_faellig_heute": len(due_cards(svc)) - (0 if correct else 0)}


def decks(svc: Services) -> list[dict]:
    ensure(svc)
    today = svc.now().date().isoformat()
    return [dict(r) for r in svc.store.query(
        "SELECT deck AS stapel, COUNT(*) AS karten, SUM(due <= ?) AS faellig, SUM(box >= 4) AS sitzt_sicher "
        "FROM cards GROUP BY deck ORDER BY deck", (today,))]


async def job_cards_due(svc: Services) -> None:
    due = due_cards(svc)
    if not due:
        return
    names = sorted({c["deck"] for c in due})
    await svc.wa.send(f"📇 Heute sind *{len(due)} Karteikarten* fällig ({', '.join(names)}). "
                      "Schreib „Karten abfragen“, dann geht's los – dauert nur ein paar Minuten.")


# --- Probeklausur -------------------------------------------------------------------
async def create_mock_exam(svc: Services, subject: str, topic: str, minutes: int = 45) -> dict:
    from .smart import get_document, search_documents
    docs = search_documents(svc, f"{subject} {topic}")
    material = "\n\n".join((get_document(svc, d["id"]) or {}).get("text", "")[:6000] for d in docs[:4])
    prompt = (
        f"Erstelle eine realistische Probeklassenarbeit für einen Schüler: Fach {subject}, Thema {topic}, "
        f"Bearbeitungszeit {minutes} Minuten. 5–8 Aufgaben mit steigender Schwierigkeit (Wissen, Anwendung, "
        "Transfer), Punkte pro Aufgabe, Gesamtpunktzahl. KEINE Lösungen. Format für Telegram (*fett*, keine "
        "Tabellen). " + ("Orientiere dich am Unterrichtsmaterial:\n" + material if material else
                         "Es gibt kein Unterrichtsmaterial – nimm den üblichen Lehrplanstoff."))
    exam = await svc.llm.deep(prompt)
    svc.store.set("mock_exam", {"subject": subject, "topic": topic, "exam": exam, "date": svc.now().isoformat()})
    return {"probeklausur": exam, "material_genutzt": [d["titel"] for d in docs[:4]],
            "hinweis": "Klausur komplett anzeigen. Sag mir, ich soll meine Lösungen schicken (Text oder Foto)."}


async def grade_mock_exam(svc: Services, answers: str) -> dict:
    exam = svc.store.get("mock_exam")
    if not exam:
        return {"error": "Es gibt noch keine Probeklausur – erst create_mock_exam."}
    prompt = (
        "Korrigiere diese Probeklausur wie ein fairer Lehrer. Pro Aufgabe: erreichte/mögliche Punkte, was richtig "
        "war, was fehlt/falsch ist (kurz erklärt), die richtige Lösung. Am Ende: Gesamtpunkte, Note (1–6, deutsche "
        "Notenskala: ab 87% 1, ab 73% 2, ab 59% 3, ab 45% 4, ab 18% 5, sonst 6) und die 2–3 wichtigsten Dinge zum "
        f"Üben. Format für Telegram.\n\nKLAUSUR ({exam['subject']}, {exam['topic']}):\n{exam['exam']}\n\n"
        f"MEINE LÖSUNGEN:\n{answers}")
    return {"korrektur": await svc.llm.deep(prompt)}


# --- Ziele --------------------------------------------------------------------------
async def add_goal(svc: Services, title: str, deadline: str | None = None) -> dict:
    ensure(svc)
    mems = "\n".join(f"- {m['text']}" for m in svc.store.memories()[-60:])
    plan = await svc.llm.deep(
        f"Ich habe ein Ziel: {title}" + (f" (bis {deadline})" if deadline else "") + f". Heute ist "
        f"{svc.now():%d.%m.%Y}. Mach einen realistischen Plan: 3–6 Etappen mit Datum, je 1–2 konkrete wöchentliche "
        "Aktionen, und woran ich merke, dass ich auf Kurs bin. Kurz, motivierend, Telegram-Format. Was du über mich "
        f"weißt:\n{mems}")
    gid = svc.store.insert("INSERT INTO goals(title, deadline, plan, created) VALUES(?, ?, ?, ?)",
                           (title, deadline, plan, svc.now().date().isoformat()))
    return {"ok": True, "goal_id": gid, "plan": plan}


def goal_checkin(svc: Services, goal_id: int, note: str) -> dict:
    ensure(svc)
    svc.store.insert("INSERT INTO goal_log(goal_id, date, note) VALUES(?, ?, ?)",
                     (int(goal_id), svc.now().date().isoformat(), note))
    return {"ok": True, "log": [dict(r) for r in svc.store.query(
        "SELECT date, note FROM goal_log WHERE goal_id = ? ORDER BY date DESC LIMIT 5", (int(goal_id),))]}


def list_goals(svc: Services, with_plan: bool = True) -> list[dict]:
    ensure(svc)
    out = []
    for g in svc.store.query("SELECT * FROM goals WHERE active = 1 ORDER BY id"):
        logs = svc.store.query("SELECT date, note FROM goal_log WHERE goal_id = ? ORDER BY date DESC LIMIT 3",
                               (g["id"],))
        item = {"id": g["id"], "ziel": g["title"], "bis": g["deadline"], "seit": g["created"],
                "letzte_fortschritte": [f"{r['date']}: {r['note']}" for r in logs]}
        if with_plan:
            item["plan"] = g["plan"]
        out.append(item)
    return out


def close_goal(svc: Services, goal_id: int) -> dict:
    ensure(svc)
    return {"ok": bool(svc.store.execute("UPDATE goals SET active = 0 WHERE id = ?", (int(goal_id),)))}


# --- Wochenrückblick ------------------------------------------------------------------
def week_material(svc: Services, today: date) -> str:
    from .smart import ensure as smart_ensure
    ensure(svc)
    smart_ensure(svc)
    since = (today - timedelta(days=7)).isoformat()
    q = svc.store.query
    mood = q("SELECT date, score, note FROM mood WHERE date > ? ORDER BY date", (since,))
    train = q("SELECT date, title, rating FROM trainings WHERE date > ? ORDER BY date", (since,))
    done = q("SELECT text FROM todos WHERE done_at > ?", (since,)) if _has_col(svc, "todos", "done_at") else []
    open_ = svc.store.open_todos()
    habits = q("SELECT h.name, COUNT(l.date) AS n FROM habits h LEFT JOIN habit_log l ON l.habit_id = h.id "
               "AND l.date > ? GROUP BY h.id", (since,))
    cards = q("SELECT COUNT(*) AS n FROM cards WHERE box > 0")[0]["n"]
    parts = [
        "Stimmung: " + (", ".join(f"{r['date'][5:]}={r['score']}" + (f" ({r['note']})" if r["note"] else "")
                                  for r in mood) or "keine Angaben"),
        "Training: " + (", ".join(f"{r['date'][5:]} {r['title'] or ''} {r['rating'] or ''}/10" for r in train)
                        or "keins eingetragen"),
        f"Erledigte To-dos: {len(done)} ({', '.join(r['text'] for r in done[:10])})",
        f"Noch offen: {len(open_)} ({', '.join(t['text'] for t in open_[:8])})",
        "Gewohnheiten (Tage von 7): " + (", ".join(f"{r['name']} {r['n']}" for r in habits) or "keine"),
        f"Karteikarten, die schon sitzen: {cards}",
        "Ziele: " + json.dumps(list_goals(svc, with_plan=False), ensure_ascii=False),
    ]
    return "\n".join(parts)


def _has_col(svc: Services, table: str, col: str) -> bool:
    return any(r["name"] == col for r in svc.store.query(f"PRAGMA table_info({table})"))


async def week_review(svc: Services, now: datetime | None = None) -> str:
    now = now or svc.now()
    material = week_material(svc, now.date())
    text = await svc.llm.summarize(
        "Schreib mir einen kurzen, ehrlichen und motivierenden Wochenrückblick (Telegram, max. 12 Zeilen): Was lief "
        "gut, was weniger, ein erkennbares Muster (z. B. Stimmung vs. Training), EIN konkreter Tipp für nächste "
        "Woche. Frag am Ende kurz nach dem Fortschritt bei meinen Zielen, falls welche da sind. Beginne mit "
        "'📊 *Dein Wochenrückblick*'.", material, now)
    return text


# --- Stimmungs-Frühwarnung --------------------------------------------------------------
def mood_warning(svc: Services) -> str | None:
    from .smart import ensure as smart_ensure
    smart_ensure(svc)
    rows = svc.store.query("SELECT date, score FROM mood ORDER BY date DESC LIMIT 3")
    if len(rows) < 3 or any(r["score"] > 4 for r in rows):
        return None
    last = svc.store.get("mood_warned")
    if last and (svc.now().date() - date.fromisoformat(last)).days < 5:
        return None
    svc.store.set("mood_warned", svc.now().date().isoformat())
    return ("💛 Mir ist aufgefallen, dass die letzten Tage alle eher schwer für dich waren. Magst du erzählen, was "
            "gerade los ist? Manchmal hilft's schon, es einmal rauszulassen. Und falls es dir richtig schlecht geht: "
            "Rede mit jemandem, dem du vertraust – oder ruf kostenlos und anonym die Nummer gegen Kummer an: 116 111.")


# --- Diagramme ---------------------------------------------------------------------------
def _series(svc: Services, what: str, subject: str | None, days: int):
    from .smart import ensure as smart_ensure
    ensure(svc)
    smart_ensure(svc)
    since = (svc.now().date() - timedelta(days=days)).isoformat()
    q = svc.store.query
    if what == "noten":
        sql, args = "SELECT subject, grade, date FROM grades WHERE date IS NOT NULL", []
        if subject:
            sql, args = sql + " AND LOWER(subject) LIKE ?", [f"%{subject.lower()}%"]
        rows = q(sql + " ORDER BY date", tuple(args))
        series: dict[str, list] = {}
        for r in rows:
            series.setdefault(r["subject"], []).append((r["date"], r["grade"]))
        return series, "Note", True
    if what == "stimmung":
        return {"Stimmung": [(r["date"], r["score"]) for r in
                             q("SELECT date, score FROM mood WHERE date >= ? ORDER BY date", (since,))]}, "1–10", False
    if what == "training":
        return {"Training": [(r["date"], r["rating"] or 0) for r in
                             q("SELECT date, rating FROM trainings WHERE date >= ? ORDER BY date", (since,))]}, \
            "Bewertung", False
    if what == "gewohnheiten":
        rows = q("SELECT h.name, l.date FROM habit_log l JOIN habits h ON h.id = l.habit_id WHERE l.date >= ?",
                 (since,))
        series = {}
        for r in rows:
            series.setdefault(r["name"], []).append((r["date"], 1))
        weeks: dict[str, list] = {}
        for name, pts in series.items():
            cnt: dict[str, int] = {}
            for d, _ in pts:
                wk = date.fromisoformat(d) - timedelta(days=date.fromisoformat(d).weekday())
                cnt[wk.isoformat()] = cnt.get(wk.isoformat(), 0) + 1
            weeks[name] = sorted(cnt.items())
        return weeks, "Tage pro Woche", False
    raise ValueError("Unbekannt – möglich: noten, stimmung, training, gewohnheiten")


def chart_png(svc: Services, what: str, subject: str | None = None, days: int = 60) -> bytes | None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    series, ylabel, invert = _series(svc, what, subject, days)
    series = {k: v for k, v in series.items() if v}
    if not series:
        return None
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)
    for name, pts in series.items():
        xs = [datetime.fromisoformat(d) for d, _ in pts]
        ax.plot(xs, [v for _, v in pts], marker="o", linewidth=2, label=name)
    ax.set_ylabel(ylabel)
    ax.grid(alpha=0.3)
    if invert:
        ax.invert_yaxis()  # Note 1 oben
    if len(series) > 1:
        ax.legend()
    ax.set_title({"noten": "Noten", "stimmung": "Stimmung", "training": "Training",
                  "gewohnheiten": "Gewohnheiten"}[what] + (f" – {subject}" if subject else ""))
    fig.autofmt_xdate()
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()
