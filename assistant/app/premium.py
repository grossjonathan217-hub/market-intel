"""Premium-Funktionen für Nutzerkonten (und den Admin).

- YPA meldet sich von selbst: Abendcheck (ohne KI, nur wenn es etwas zu sagen gibt) und Wochenrückblick am Sonntag.
- Dokumenten-Gedächtnis: Liste, Lesen, Löschen und Ablegen von Dokumenten ohne Chat.
- Lernfortschritt: Karteikarten und Abfrage-Sets mit Lerntagen und Serie.
- Eigener Assistent: Name, Charakter und Stimme (Vorlesen in der App).
- Daten-Export als ZIP (für alle Konten – DSGVO).
"""
from __future__ import annotations

import io
import json
import logging
import os
import zipfile
import zlib
from datetime import datetime, timedelta

from .services import Services

log = logging.getLogger(__name__)

WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def has(root, svc) -> bool:
    """Premium-Funktionen: Admin immer, Nutzer mit aktivem Premium."""
    if not getattr(svc, "guest", False):
        return True
    from .tenants import is_premium
    return root is not None and is_premium(root, svc)


def feature(root, svc, key: str) -> bool:
    """Darf dieses Konto die Funktion? Premium (und Admin) immer, Pro, wenn sie in seinem Modul-Paket ist."""
    if has(root, svc):
        return True
    from .tenants import pro_extras
    return root is not None and key in pro_extras(root, svc)


def can_share_lists(root, svc) -> bool:
    """Beliebige eigene Listen anlegen, umbenennen und andere einladen: Pro und Premium (und Admin).
    Kostenlos gibt es je eine Einkaufs- und eine Wunschliste; mitmachen per Code kann jeder."""
    return feature(root, svc, "listen")


BASIC_KINDS = ("einkauf", "wunsch")  # das darf jedes Konto anlegen – je einmal


def list_rights(root, svc, L, me: str) -> dict:
    full = can_share_lists(root, svc)
    own = {x["kind"] for x in L.my_lists(root, me) if x["owner"] == me}
    add = list(L.KINDS) if full else [k for k in BASIC_KINDS if k not in own]
    return {"premium": full, "can_add": add, "can_rename": full, "can_invite": full}


# --- YPA meldet sich von selbst ------------------------------------------------------------------------------
PROACTIVE_KEY = "proactive"
PROACTIVE_DEFAULT = {"abend": True, "woche": True, "abend_zeit": "19:30"}
WEEK_AT = (18, 0)  # Sonntag


def proactive(svc) -> dict:
    return {**PROACTIVE_DEFAULT, **(svc.store.get(PROACTIVE_KEY) or {})}


def set_proactive(svc, data: dict) -> dict:
    cur = proactive(svc)
    for k in ("abend", "woche"):
        if k in data:
            cur[k] = bool(data[k])
    t = str(data.get("abend_zeit") or "")
    if t:
        try:
            h, m = (int(x) for x in t.split(":")[:2])
            if not (16 <= h <= 22 and 0 <= m < 60):
                raise ValueError
            cur["abend_zeit"] = f"{h:02d}:{m:02d}"
        except ValueError as e:
            raise ValueError("Der Abendcheck geht zwischen 16:00 und 22:59 Uhr.") from e
    svc.store.set(PROACTIVE_KEY, cur)
    return cur


def _spread(svc) -> timedelta:  # Konten verteilt über 0–9 Minuten, damit der Server nicht auf einmal arbeitet
    return timedelta(minutes=zlib.crc32(str(svc.settings.data_dir).encode()) % 10)


def _evening_at(svc, now: datetime) -> datetime:
    h, m = (int(x) for x in proactive(svc)["abend_zeit"].split(":"))
    return now.replace(hour=h, minute=m, second=0, microsecond=0) + _spread(svc)


def _week_at(svc, now: datetime) -> datetime:
    sunday = now.date() + timedelta(days=(6 - now.weekday()))
    return datetime.combine(sunday, now.timetz()).replace(hour=WEEK_AT[0], minute=WEEK_AT[1], second=0,
                                                          microsecond=0) + _spread(svc)


EXAM_WORDS = ("arbeit", "klausur", "test", "prüfung", "pruefung", "referat", "vortrag", "präsentation", "abfrage",
              "lk ", "kurzkontrolle", "vorstellungsgespräch")


async def evening_check(svc: Services, now: datetime | None = None) -> str | None:
    """Abendcheck ohne KI. Gibt es nichts Wichtiges für morgen, kommt auch keine Nachricht (kein Spam)."""
    now = now or svc.now()
    tmr = now.date() + timedelta(days=1)
    lines: list[str] = []
    ideas: list[str] = []
    events = []
    if getattr(svc.calendar, "configured", False):
        try:
            start = datetime.combine(tmr, datetime.min.time(), svc.settings.tz)
            events = await svc.calendar.list_events(start, start + timedelta(days=1))
        except Exception:  # noqa: BLE001
            events = []
    if events:
        lines.append("📅 *Morgen:* " + ", ".join(
            ("" if e.get("all_day") else f"{e['start']:%H:%M} ") + (e.get("summary") or "") for e in events[:6]))
    exams = [e.get("summary") or "" for e in events if any(w in (e.get("summary") or "").lower() for w in EXAM_WORDS)]
    todos = svc.store.open_todos()
    hw = [t for t in todos if t.get("kind") == "hausaufgabe" and t.get("due") and t["due"] <= tmr.isoformat()]
    exams += [t["text"] for t in todos if t.get("due") == tmr.isoformat()
              and any(w in t["text"].lower() for w in EXAM_WORDS)]
    if exams:
        lines.append("🍀 *Morgen wichtig:* " + ", ".join(dict.fromkeys(exams)))
        ideas.append("Soll ich dich heute noch kurz abfragen?")
    if hw:
        lines.append("📝 *Hausaufgaben bis morgen offen:* " + ", ".join(t["text"] for t in hw[:5]))
        ideas.append("Sag Bescheid, wenn du Hilfe brauchst.")
    tmr_todos = [t for t in todos if t.get("remind_date") == tmr.isoformat() and t.get("kind") != "hausaufgabe"]
    if tmr_todos:
        lines.append(f"✅ Morgen stehen {len(tmr_todos)} To-do{'s' if len(tmr_todos) != 1 else ''} an: "
                     + ", ".join(t["text"] for t in tmr_todos[:4]))
    try:
        from . import coach
        due = coach.due_cards(svc, today=tmr)
        if len(due) >= 3:
            lines.append(f"🧠 Morgen sind {len(due)} Karteikarten fällig.")
            if not exams:
                ideas.append("5 Minuten Karteikarten jetzt? Dann ist morgen weniger.")
    except Exception:
        log.exception("Karteikarten für den Abendcheck")
    if not lines:
        return None
    text = f"🌙 *Abendcheck* – morgen ist {WEEKDAYS[tmr.weekday()]}\n" + "\n".join(lines)
    if ideas:
        text += "\n\n" + ideas[0]
    return text


async def week_review(svc: Services, now: datetime | None = None) -> str | None:
    from . import coach
    return await coach.week_review(svc, now)


async def tick(root, svc: Services, now: datetime) -> None:
    """Jede Minute (wie die Pro-Extras): Abendcheck und Wochenrückblick, wenn eingeschaltet."""
    if not has(root, svc):
        return
    from . import planner
    try:
        await planner.tick(svc, now)  # Abo- und Fristen-Wächter (morgens)
    except Exception:
        log.exception("Fristen-Wächter fehlgeschlagen")
    from .db import topic_for
    p = proactive(svc)
    day = now.date().isoformat()
    if p["abend"] and not svc.store.get(f"evening_sent:{day}"):
        at = _evening_at(svc, now)
        if at <= now < at + timedelta(hours=2):
            svc.store.set(f"evening_sent:{day}", True)
            text = await evening_check(svc, now)
            if text:
                with topic_for("tagesupdate"):
                    await svc.wa.send(text)
                from .planner import log_saved
                log_saved(svc, "erinnern", 3)
    if p["woche"] and now.weekday() == 6 and not svc.store.get(f"week_sent:{day}"):
        at = _week_at(svc, now)
        if at <= now < at + timedelta(hours=3):
            svc.store.set(f"week_sent:{day}", True)
            try:
                text = await week_review(svc, now)
            except Exception:
                log.exception("Wochenrückblick fehlgeschlagen")
                text = None
            if text:
                with topic_for("lernen"):
                    await svc.wa.send(text)


def next_due(root, svc: Services, now: datetime) -> list[datetime]:
    """Wann das Konto für Abendcheck/Wochenrückblick wieder geöffnet werden muss (für den Ruhe-Plan)."""
    if not has(root, svc):
        return []
    p, out, day = proactive(svc), [], now.date().isoformat()
    if p["abend"] and not svc.store.get(f"evening_sent:{day}"):
        out.append(_evening_at(svc, now))
    if p["woche"] and not svc.store.get(f"week_sent:{_week_at(svc, now).date().isoformat()}"):
        out.append(_week_at(svc, now))
    from . import planner
    t = planner.next_due(svc, now)
    if t is not None:
        out.append(t)
    return out


# --- Dokumenten-Gedächtnis -----------------------------------------------------------------------------------
def ensure_docs(svc) -> None:
    from . import smart
    smart.ensure(svc)
    if not svc.store.get("_docs_file_col"):
        cols = {r["name"] for r in svc.store.query("PRAGMA table_info(documents)")}
        if "file" not in cols:
            svc.store.execute("ALTER TABLE documents ADD COLUMN file TEXT")
        svc.store.set("_docs_file_col", 1)


def docs_list(svc) -> list[dict]:
    ensure_docs(svc)
    rows = svc.store.query("SELECT id, ts, title, substr(text, 1, 160) AS snip, length(text) AS n, file "
                           "FROM documents ORDER BY id DESC LIMIT 300")
    return [{"id": r["id"], "datum": (r["ts"] or "")[:10], "titel": r["title"], "ausschnitt": r["snip"],
             "zeichen": r["n"], "file": r["file"]} for r in rows]


def doc_get(svc, doc_id: int) -> dict | None:
    ensure_docs(svc)
    rows = svc.store.query("SELECT id, ts, title, text, file FROM documents WHERE id = ?", (int(doc_id),))
    return dict(rows[0]) if rows else None


def doc_delete(svc, doc_id: int) -> bool:
    ensure_docs(svc)
    return bool(svc.store.execute("DELETE FROM documents WHERE id = ?", (int(doc_id),)))


def doc_rename(svc, doc_id: int, title: str) -> bool:
    ensure_docs(svc)
    title = (title or "").strip()[:120]
    return bool(title) and bool(svc.store.execute("UPDATE documents SET title = ? WHERE id = ?",
                                                  (title, int(doc_id))))


def set_doc_file(svc, doc_id: int | None, url: str | None) -> None:
    if doc_id and url:
        ensure_docs(svc)
        svc.store.execute("UPDATE documents SET file = ? WHERE id = ?", (url, int(doc_id)))


# --- Lernfortschritt -----------------------------------------------------------------------------------------
STUDY_KEY = "study_days"


def log_study(svc) -> None:
    """Zählt Lernschritte pro Tag (Karteikarte bewertet, Abfrage beantwortet) – für Serie und Verlauf."""
    days = dict(svc.store.get(STUDY_KEY) or {})
    today = svc.now().date().isoformat()
    days[today] = days.get(today, 0) + 1
    svc.store.set(STUDY_KEY, dict(sorted(days.items())[-90:]))


def progress(svc) -> dict:
    from . import coach
    today = svc.now().date()
    decks = []
    for d in coach.decks(svc):
        n = d["karten"] or 0
        decks.append({"name": d["stapel"], "karten": n, "faellig": d["faellig"] or 0,
                      "sicher": d["sitzt_sicher"] or 0, "prozent": round((d["sitzt_sicher"] or 0) / n * 100) if n else 0})
    sets = []
    try:
        for r in svc.store.query("SELECT set_name, COUNT(*) AS n, SUM(right_count > wrong_count) AS ok, "
                                 "SUM(right_count + wrong_count = 0) AS neu FROM learn_items GROUP BY lower(set_name) "
                                 "ORDER BY set_name"):
            sets.append({"name": r["set_name"], "karten": r["n"], "sicher": r["ok"] or 0, "neu": r["neu"] or 0,
                         "prozent": round((r["ok"] or 0) / r["n"] * 100) if r["n"] else 0})
    except Exception:  # noqa: BLE001 – Tabelle gibt es in alten Konten evtl. noch nicht
        log.info("Keine Abfrage-Sets")
    days = svc.store.get(STUDY_KEY) or {}
    last14 = [{"tag": (today - timedelta(days=i)).isoformat(), "n": days.get((today - timedelta(days=i)).isoformat(), 0)}
              for i in range(13, -1, -1)]
    streak, d = 0, today
    if not days.get(d.isoformat()):
        d -= timedelta(days=1)  # heute noch nicht gelernt: Serie zählt bis gestern
    while days.get(d.isoformat()):
        streak += 1
        d -= timedelta(days=1)
    total = sum(x["karten"] for x in decks) + sum(x["karten"] for x in sets)
    safe = sum(x["sicher"] for x in decks) + sum(x["sicher"] for x in sets)
    return {"stapel": decks, "sets": sets, "tage": last14, "serie": streak, "heute": days.get(today.isoformat(), 0),
            "gesamt": total, "sicher": safe, "prozent": round(safe / total * 100) if total else 0,
            "faellig": sum(x["faellig"] for x in decks)}


# --- Eigener Assistent ---------------------------------------------------------------------------------------
CHARACTERS = {
    "standard": ("Locker & zuverlässig", None),
    "witzig": ("Witzig", ("witzig und verspielt, mit Humor und mal einem Wortspiel – aber immer hilfreich und nie "
                          "albern, wenn es ernst ist")),
    "kurz": ("Kurz & knapp", "sehr kurz und knapp, nur das Wichtigste, kaum Emojis, keine langen Erklärungen"),
    "coach": ("Motivierend", ("motivierend wie ein guter Coach: ermutigend, positiv, feiert Erfolge, gibt einen "
                              "kleinen Schubs, wenn ich etwas aufschiebe")),
    "ruhig": ("Ruhig & geduldig", "ruhig, geduldig und einfühlsam, erklärt Schritt für Schritt, nie hektisch"),
    "frech": ("Frech", ("frech und schlagfertig wie ein guter Kumpel, mit Augenzwinkern – aber nie gemein oder "
                        "verletzend")),
}
VOICES = {"Kore": "Klar & ruhig", "Puck": "Fröhlich", "Charon": "Tief & sachlich", "Aoede": "Leicht & freundlich",
          "Leda": "Jung & hell", "Fenrir": "Lebhaft"}
SPEAK_LIMIT = 80  # Vorlesen pro Tag (Kostenbremse; im Gespräch zählt eine Antwort einmal, egal in wie vielen Stücken)


def assistant_get(svc) -> dict:
    from . import voice
    p = svc.store.get("persona") or {}
    v = voice.settings(svc)
    return {"name": p.get("name") or "", "charakter": p.get("character") or ("eigen" if p.get("style") else "standard"),
            "eigener_stil": p.get("style") if p.get("character") in (None, "eigen") else "",
            "stimme": v.get("voice") or "Kore", "vorlesen": bool(p.get("autoplay")),
            "charaktere": {k: v[0] for k, v in CHARACTERS.items()}, "stimmen": VOICES}


def assistant_set(svc, data: dict) -> dict:
    from . import voice
    p = dict(svc.store.get("persona") or {})
    if "name" in data:
        name = str(data.get("name") or "").strip()[:24]
        if name:
            p["name"] = name
        else:
            p.pop("name", None)
    ch = data.get("charakter")
    if ch in CHARACTERS:
        p["character"] = ch
        style = CHARACTERS[ch][1]
        if style:
            p["style"] = style
        else:
            p.pop("style", None)
    elif ch == "eigen":
        style = str(data.get("eigener_stil") or "").strip()[:200]
        if not style:
            raise ValueError("Beschreib kurz, wie dein Assistent sein soll.")
        p["character"], p["style"] = "eigen", style
    if "vorlesen" in data:
        p["autoplay"] = bool(data["vorlesen"])
    svc.store.set("persona", p)
    if data.get("stimme") in VOICES:
        v = dict(voice.settings(svc))
        v["voice"] = data["stimme"]
        svc.store.set("voice", v)
    return assistant_get(svc)


def _speak_key(svc) -> str:
    return f"speak_count:{svc.now().date().isoformat()}"


def speak_allowed(svc) -> bool:
    """Noch Vorlesen frei? (zählt nicht – gezählt wird erst, wenn es geklappt hat)"""
    return (svc.store.get(_speak_key(svc)) or 0) < SPEAK_LIMIT


def speak_used(svc) -> None:
    key = _speak_key(svc)
    svc.store.set(key, (svc.store.get(key) or 0) + 1)


# --- Daten-Export --------------------------------------------------------------------------------------------
SKIP_TABLES = {"kv", "sqlite_sequence", "push_subs", "sessions", "seen_ids"}
# Aus dem Schlüssel-Speicher nur ausdrücklich harmlose, eigene Einstellungen (nie Zugangsdaten oder Tokens)
EXPORT_KEYS = ("persona", "voice", PROACTIVE_KEY, STUDY_KEY, "home_actions", "my_integration_wishes", "usage",
               "app_settings", "countdowns", "goals", "auto_learn", "mood_question")


def _tables(svc) -> list[str]:
    return [r["name"] for r in svc.store.query("SELECT name FROM sqlite_master WHERE type = 'table'")
            if r["name"] not in SKIP_TABLES and not r["name"].startswith("_")]


def _chat_html(rows: list[dict]) -> str:
    from html import escape
    out = ["<!DOCTYPE html><meta charset='utf-8'><title>Mein YPA-Chat</title>",
           ("<style>body{font-family:-apple-system,sans-serif;max-width:720px;margin:20px auto;padding:0 12px}"
            ".m{padding:8px 12px;border-radius:14px;margin:6px 0;white-space:pre-wrap}.user{background:#dcf3e6;"
            "margin-left:20%}.model{background:#f1f1f4;margin-right:20%}.t{color:#888;font-size:12px}</style>"),
           "<h1>Mein YPA-Chat</h1>"]
    for r in rows:
        role = "user" if r.get("role") == "user" else "model"
        out.append(f"<div class='m {role}'><div class='t'>{escape(str(r.get('ts') or ''))[:16]}</div>"
                   f"{escape(str(r.get('text') or ''))}</div>")
    return "\n".join(out)


def export_zip(svc, account: dict, files_root: str | None) -> bytes:
    """Alle eigenen Daten als ZIP: daten.json (alle Tabellen), chat.html (lesbar) und hochgeladene Dateien."""
    data: dict = {"konto": account, "erstellt": svc.now().isoformat()}
    for t in _tables(svc):
        try:
            data[t] = svc.store.query(f"SELECT * FROM {t}")
        except Exception:
            log.exception("Export der Tabelle %s", t)
    data["einstellungen"] = {k: svc.store.get(k) for k in EXPORT_KEYS if svc.store.get(k) is not None}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("daten.json", json.dumps(data, ensure_ascii=False, indent=1, default=str))
        z.writestr("chat.html", _chat_html(data.get("messages") or []))
        z.writestr("LIESMICH.txt", "Deine YPA-Daten\n\nchat.html – dein Chat zum Lesen im Browser\n"
                                   "daten.json – alle Daten (To-dos, Erinnerungen, Notizen, Gemerktes, Dokumente …)\n"
                                   "dateien/ – Fotos und Dateien, die du geschickt hast oder die YPA erstellt hat\n")
        if files_root and os.path.isdir(files_root):
            total = 0
            for base, _, names in os.walk(files_root):
                for n in names:
                    p = os.path.join(base, n)
                    size = os.path.getsize(p)
                    if total + size > 300_000_000:  # Sicherheitsgrenze
                        continue
                    total += size
                    z.write(p, os.path.join("dateien", os.path.relpath(p, files_root)))
    return buf.getvalue()
