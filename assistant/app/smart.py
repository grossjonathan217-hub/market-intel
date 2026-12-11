"""Fähigkeiten wie ein großer KI-Assistent:
- Dokument-Gedächtnis: geschickte Fotos/PDFs werden gelesen und später durchsuchbar
- Rückfragen: „Wie lief die Mathe-Arbeit?“ – nach Kalender-Prüfungen automatisch und auf Wunsch per Chat
- Tages-Stimmung: abends „Wie war dein Tag (1–10)?“, daraus Muster erkennen
- Recherche: mehrere Suchen + gründliche Auswertung mit dem großen Modell
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta

from .services import Services

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, title TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS followups (id INTEGER PRIMARY KEY AUTOINCREMENT, due_at TEXT, question TEXT,
                                      sent INTEGER DEFAULT 0, source TEXT);
CREATE TABLE IF NOT EXISTS mood (date TEXT PRIMARY KEY, score INTEGER, note TEXT);
"""


def ensure(svc: Services) -> None:
    if not svc.store.get("_smart_schema"):
        for stmt in SCHEMA.split(";"):
            if stmt.strip():
                svc.store.execute(stmt)
        svc.store.set("_smart_schema", 1)


# --- Dokument-Gedächtnis ----------------------------------------------------------
async def archive_document(svc: Services, attachment: dict, caption: str | None = None,
                           file: str | None = None) -> int | None:
    ensure(svc)
    try:
        raw = await svc.llm.read_file(attachment)
    except Exception:  # noqa: BLE001
        log.exception("Dokument konnte nicht archiviert werden")
        return None
    title, _, text = raw.strip().partition("\n")
    title = re.sub(r"^(titel|title)\s*:\s*", "", title.strip(" #*"), flags=re.I)[:120] or "Dokument"
    if caption:
        text = f"(Nachricht dazu: {caption})\n{text}"
    doc_id = svc.store.insert("INSERT INTO documents(ts, title, text) VALUES(?, ?, ?)",
                              (svc.now().isoformat(), title, text.strip()[:30000]))
    if file:
        from .premium import set_doc_file
        set_doc_file(svc, doc_id, file)
    return doc_id


def search_documents(svc: Services, query: str) -> list[dict]:
    ensure(svc)
    words = [w for w in re.split(r"\W+", query.lower()) if len(w) > 2]
    rows = svc.store.query("SELECT id, ts, title, text FROM documents ORDER BY id DESC")
    scored = []
    for r in rows:
        hay = (r["title"] + " " + r["text"]).lower()
        score = sum(hay.count(w) for w in words) + sum(5 for w in words if w in r["title"].lower())
        if score or not words:
            i = min([hay.find(w) for w in words if w in hay] or [0])
            scored.append((score, {"id": r["id"], "datum": r["ts"][:10], "titel": r["title"],
                                   "ausschnitt": r["text"][max(0, i - 200): i + 600]}))
    return [x for _, x in sorted(scored, key=lambda s: -s[0])[:5]]


def get_document(svc: Services, doc_id: int) -> dict | None:
    ensure(svc)
    rows = svc.store.query("SELECT id, ts, title, text FROM documents WHERE id = ?", (int(doc_id),))
    return dict(rows[0]) if rows else None


# --- Rückfragen ----------------------------------------------------------------------
FOLLOW_WORDS = ("arbeit", "klausur", "test", "prüfung", "pruefung", "referat", "präsentation", "vortrag", "arzt",
                "zahnarzt", "spiel", "turnier", "wettkampf", "vorstellungsgespräch", "bewerbung", "date", "konzert",
                "führerschein", "fahrstunde", "abfrage", "lk ", "kurzkontrolle")


def add_followup(svc: Services, question: str, due: datetime, source: str = "chat") -> int:
    ensure(svc)
    return svc.store.insert("INSERT INTO followups(due_at, question, source) VALUES(?, ?, ?)",
                            (due.isoformat(), question, source))


async def followup_tick(svc: Services, now: datetime) -> None:
    ensure(svc)
    for r in svc.store.query("SELECT * FROM followups WHERE sent = 0"):
        due = datetime.fromisoformat(r["due_at"])
        if due > now:
            continue
        svc.store.execute("UPDATE followups SET sent = 1 WHERE id = ?", (r["id"],))
        if now - due < timedelta(hours=12):
            await svc.wa.send(f"💬 {r['question']}")


async def job_event_followups(svc: Services) -> None:
    """Abends: für heutige Prüfungen/Termine mit wichtigen Stichwörtern nachfragen, wie es lief."""
    if not svc.calendar.configured:
        return
    now = svc.now()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        events = await svc.calendar.list_events(start, now)
    except Exception:  # noqa: BLE001
        return
    asked = set(svc.store.get("followup_asked", []))
    names = []
    for ev in events:
        title = ev.get("summary") or ""
        key = f"{ev.get('uid')}@{now.date()}"
        if key in asked or not any(w in f"{title.lower()} " for w in FOLLOW_WORDS):
            continue
        asked.add(key)
        names.append(title)
    svc.store.set("followup_asked", sorted(asked)[-200:])
    if names:
        await svc.wa.send(f"💬 Und, wie lief's heute bei *{' & '.join(names)}*? Erzähl mal 🙂")


# --- Tages-Stimmung ------------------------------------------------------------------
MOOD_QUESTION = "💭 Wie war dein Tag heute – von 1 bis 10? (gern mit einem Satz warum)"


def mood_question(svc: Services) -> str | None:
    if not svc.store.get("mood_on", True):
        return None
    svc.store.set("mood_asked", svc.now().isoformat())
    return MOOD_QUESTION


def log_mood(svc: Services, score: int, note: str | None = None, day: date | None = None) -> dict:
    ensure(svc)
    score = max(1, min(10, int(score)))
    d = (day or svc.now().date()).isoformat()
    svc.store.execute("INSERT OR REPLACE INTO mood(date, score, note) VALUES(?, ?, ?)", (d, score, note))
    return {"ok": True, "date": d, "score": score}


def mood_quick(svc: Services, text: str, now: datetime) -> str | None:
    """Antwort auf die Abendfrage erkennen ('7', '8/10', '6 war okay')."""
    asked = svc.store.get("mood_asked")
    if not asked or now - datetime.fromisoformat(asked) > timedelta(hours=4):
        return None
    m = re.match(r"^\s*(10|[1-9])(?:\s*/\s*10)?\b[\s,.:;!-]*(.*)$", text, re.S)
    if not m:
        return None
    note = m.group(2).strip() or None
    log_mood(svc, int(m.group(1)), note, now.date() if now.hour >= 4 else now.date() - timedelta(days=1))
    svc.store.set("mood_asked", None)
    from .coach import mood_warning
    warn = mood_warning(svc)
    if warn:
        return warn
    if note and len(note.split()) > 3:
        return None  # mehr erzählt -> die KI antwortet richtig darauf
    s = int(m.group(1))
    return ("Klingt nach einem richtig guten Tag 😄 Notiert!" if s >= 8 else
            "Okay, notiert 👍 Morgen wird's vielleicht noch besser." if s >= 5 else
            "Oh, klingt nach einem harten Tag 😕 Notiert. Willst du erzählen, was los war?")


def mood_insights(svc: Services, days: int = 60) -> dict:
    ensure(svc)
    since = (svc.now().date() - timedelta(days=days)).isoformat()
    rows = svc.store.query("SELECT date, score, note FROM mood WHERE date >= ? ORDER BY date", (since,))
    if not rows:
        return {"hinweis": "Noch keine Stimmungswerte – ich frage jeden Abend nach."}

    def avg(xs):
        return round(sum(xs) / len(xs), 1) if xs else None
    scores = {r["date"]: r["score"] for r in rows}
    wd = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
    by_wd = {wd[i]: avg([s for d, s in scores.items() if date.fromisoformat(d).weekday() == i]) for i in range(7)}
    train = {r["date"] for r in svc.store.query("SELECT date FROM trainings WHERE date >= ?", (since,))}
    habit = {r["date"] for r in svc.store.query("SELECT DISTINCT date FROM habit_log WHERE date >= ?", (since,))}
    last7 = [s for d, s in scores.items() if d >= (svc.now().date() - timedelta(days=7)).isoformat()]
    return {
        "tage_erfasst": len(scores), "schnitt_gesamt": avg(list(scores.values())), "schnitt_7_tage": avg(last7),
        "nach_wochentag": {k: v for k, v in by_wd.items() if v is not None},
        "mit_training": avg([s for d, s in scores.items() if d in train]),
        "ohne_training": avg([s for d, s in scores.items() if d not in train]),
        "mit_gewohnheiten_erledigt": avg([s for d, s in scores.items() if d in habit]),
        "beste_tage": [f"{r['date']}: {r['score']} {r['note'] or ''}".strip() for r in
                       sorted(rows, key=lambda r: -r["score"])[:3]],
        "schlechteste_tage": [f"{r['date']}: {r['score']} {r['note'] or ''}".strip() for r in
                              sorted(rows, key=lambda r: r["score"])[:3]],
    }


# --- Recherche -----------------------------------------------------------------------
PLAN_TASK = ("Zerlege die Rechercheaufgabe in 2 bis 4 konkrete, unterschiedliche Google-Suchanfragen (Deutsch, "
             "bei Produkten mit aktuellem Jahr). Antworte als JSON-Liste von Strings.")


async def research(svc: Services, question: str) -> dict:
    llm = svc.llm
    try:
        queries = json.loads(await llm.json_task(PLAN_TASK, question))
        queries = [str(q) for q in queries if isinstance(q, str)][:4] or [question]
    except Exception:  # noqa: BLE001
        queries = [question]
    findings, sources = [], []
    for q in queries:
        try:
            res = await llm.search(q)
        except Exception as e:  # noqa: BLE001
            findings.append(f"### {q}\n(Suche fehlgeschlagen: {e})")
            continue
        findings.append(f"### {q}\n{res.get('answer', '')}")
        sources += [s for s in res.get("sources", []) if s not in sources]
    prompt = (
        "Du bist ein gründlicher Rechercheur. Beantworte die Aufgabe NUR mit den Suchergebnissen unten. "
        "Format für Telegram (KEINE Tabellen mit |): bei Vergleichen pro Option ein Block mit Fettdruck-Name, "
        "Preis, Vor- und Nachteilen in Stichpunkten; am Ende '👉 Empfehlung' mit Begründung. Sag ehrlich, wenn "
        f"Infos fehlen oder sich widersprechen.\n\nAufgabe: {question}\n\nSuchergebnisse:\n" + "\n\n".join(findings))
    answer = await llm.deep(prompt)
    return {"answer": answer, "suchen": queries, "sources": sources[:8]}
