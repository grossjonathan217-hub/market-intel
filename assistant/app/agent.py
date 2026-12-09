"""Fähigkeiten, die sonst nur große KI-Assistenten haben:
- KI-Routinen: wiederkehrende Aufträge („jeden Morgen um 7: …“), die die KI selbst ausführt
- Hintergrund-Aufträge: lange Aufgaben, die im Hintergrund laufen und sich melden, wenn sie fertig sind
- Webseiten beobachten: melden, wenn sich etwas ändert oder eine Bedingung erfüllt ist
- Eigene Webseiten/Mini-Apps bauen (wie Claude-Artifacts), gehostet auf deinem Server
- Mindmaps/Flussdiagramme (Graphviz), Formeln als Bild (LaTeX), QR-Codes
- YouTube-Videos zusammenfassen, Währungen umrechnen, freie Zeit im Kalender finden
- E-Mails schreiben und (nur nach deinem „senden“) verschicken
- Langzeit-Gesprächsgedächtnis (rollende Zusammenfassung älterer Chats)
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import io
import json
import logging
import os
import re
import secrets
import smtplib
from datetime import date, datetime, time, timedelta
from email.message import EmailMessage

import httpx

from .db import topic_for
from .services import Services

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_routines (id INTEGER PRIMARY KEY AUTOINCREMENT, prompt TEXT, at TEXT, days TEXT,
                                        next_run TEXT, active INTEGER DEFAULT 1, created TEXT);
CREATE TABLE IF NOT EXISTS watches (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT, condition TEXT, last_hash TEXT,
                                    last_text TEXT, last_check TEXT, every_min INTEGER DEFAULT 60,
                                    active INTEGER DEFAULT 1, created TEXT);
CREATE TABLE IF NOT EXISTS bg_tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT, status TEXT, result TEXT,
                                     created TEXT, finished TEXT);
CREATE TABLE IF NOT EXISTS pages (slug TEXT PRIMARY KEY, title TEXT, created TEXT);
"""
DAY = ["mo", "di", "mi", "do", "fr", "sa", "so"]


def ensure(svc: Services) -> None:
    if not svc.store.get("_agent_schema"):
        for stmt in SCHEMA.split(";"):
            if stmt.strip():
                svc.store.execute(stmt)
        svc.store.set("_agent_schema", 1)
    if svc.store.get("_agent_schema") == 1:  # Routinen bekommen einen Namen (= Name ihres Chats)
        cols = {r["name"] for r in svc.store.query("PRAGMA table_info(ai_routines)")}
        if "name" not in cols:
            svc.store.execute("ALTER TABLE ai_routines ADD COLUMN name TEXT")
        svc.store.set("_agent_schema", 2)


def routine_title(r) -> str:
    name = (r["name"] if "name" in r.keys() else None) or ""
    if not name:
        p = " ".join((r["prompt"] or "").split())
        name = p[:28] + ("…" if len(p) > 28 else "")
    return f"🔁 {name}"


# --- KI-Routinen ------------------------------------------------------------------------
def _next_run(now: datetime, at: time, days: list[int]) -> datetime:
    cand = now.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
    if cand <= now:
        cand += timedelta(days=1)
    while days and cand.weekday() not in days:
        cand += timedelta(days=1)
    return cand


def add_routine(svc: Services, prompt: str, at: str, days: list[int] | None = None, name: str | None = None) -> dict:
    ensure(svc)
    t = datetime.strptime(at.strip(), "%H:%M").time()
    nxt = _next_run(svc.now(), t, days or [])
    name = " ".join((name or "").split())[:40] or None
    rid = svc.store.insert("INSERT INTO ai_routines(prompt, at, days, next_run, created, name) VALUES(?, ?, ?, ?, ?, ?)",
                           (prompt, at.strip(), ",".join(map(str, days or [])), nxt.isoformat(),
                            svc.now().isoformat(), name))
    r = svc.store.query("SELECT * FROM ai_routines WHERE id = ?", (rid,))[0]
    svc.store.topic_chat(f"routine:{rid}", routine_title(r))  # eigener Chat – erscheint mit dem ersten Ergebnis
    return {"ok": True, "id": rid, "erstes_mal": f"{nxt:%a %d.%m. %H:%M}", "chat": routine_title(r),
            "tage": ", ".join(DAY[d].capitalize() for d in days) if days else "täglich",
            "hinweis": f"Die Ergebnisse kommen automatisch in den eigenen Chat „{routine_title(r)}“."}


def list_routines(svc: Services) -> list[dict]:
    ensure(svc)
    out = []
    for r in svc.store.query("SELECT * FROM ai_routines WHERE active = 1 ORDER BY at"):
        days = [int(d) for d in (r["days"] or "").split(",") if d]
        out.append({"id": r["id"], "name": routine_title(r), "auftrag": r["prompt"], "uhrzeit": r["at"],
                    "tage": ", ".join(DAY[d].capitalize() for d in days) if days else "täglich",
                    "naechstes_mal": r["next_run"][:16].replace("T", " ")})
    return out


def delete_routine(svc: Services, rid: int) -> dict:
    ensure(svc)
    return {"ok": bool(svc.store.execute("DELETE FROM ai_routines WHERE id = ?", (int(rid),)))}


ROUTINE_PREFIX = ("AUTOMATISCHER AUFTRAG (eine Routine, die ich eingerichtet habe – ich warte nicht am Handy). "
                  "Erledige ihn komplett mit deinen Tools und schick mir direkt das Ergebnis, ohne Rückfragen und "
                  "ohne zu erwähnen, dass es eine Routine ist:\n")


async def routines_tick(svc: Services, now: datetime) -> None:
    ensure(svc)
    for r in svc.store.query("SELECT * FROM ai_routines WHERE active = 1 AND next_run <= ?", (now.isoformat(),)):
        days = [int(d) for d in (r["days"] or "").split(",") if d]
        nxt = _next_run(now, datetime.strptime(r["at"], "%H:%M").time(), days)
        svc.store.execute("UPDATE ai_routines SET next_run = ? WHERE id = ?", (nxt.isoformat(), r["id"]))
        if now - datetime.fromisoformat(r["next_run"]) > timedelta(hours=2):
            continue  # Server war aus – nicht nachträglich
        asyncio.create_task(_run_routine(svc, r["prompt"], f"routine:{r['id']}", routine_title(r)))


ROUTINE_SPREAD = 120  # Sekunden: Routinen der Nutzerkonten starten zufällig verteilt (keine Lastspitze)


async def _run_routine(svc: Services, prompt: str, key: str = "mitteilungen", title: str | None = None) -> None:
    from . import load
    try:
        with topic_for(key, title):  # jede Routine hat ihren eigenen Chat
            async with load.guest_slot(svc, spread=ROUTINE_SPREAD):  # Nutzerkonten: verteilt über 2 Min., über die KI-Plätze
                reply = await svc.llm.chat([], ROUTINE_PREFIX + prompt, svc.now())
            await svc.wa.send("🔁 " + reply)
    except Exception:  # noqa: BLE001
        log.exception("Routine fehlgeschlagen")


# --- Hintergrund-Aufträge -------------------------------------------------------------------
BG_PREFIX = ("HINTERGRUNDAUFTRAG – du hast Zeit, arbeite gründlich wie ein Profi: plane die Schritte, nutze "
             "deep_research, read_webpage, think_deeply, run_python, create_file usw. so oft wie nötig, prüfe dein "
             "Ergebnis und liefere am Ende eine vollständige, gut gegliederte Antwort. Auftrag:\n")


def start_background(svc: Services, task: str) -> dict:
    ensure(svc)
    tid = svc.store.insert("INSERT INTO bg_tasks(task, status, created) VALUES(?, 'läuft', ?)",
                           (task, svc.now().isoformat()))
    asyncio.create_task(_run_background(svc, tid, task))
    return {"ok": True, "auftrag_id": tid, "hinweis": "Läuft im Hintergrund – ich melde mich, wenn's fertig ist."}


async def _run_background(svc: Services, tid: int, task: str) -> None:
    from . import load
    try:
        async with load.guest_slot(svc):
            reply = await svc.llm.chat([], BG_PREFIX + task, svc.now())
        status = "fertig"
    except Exception as e:  # noqa: BLE001
        log.exception("Hintergrundauftrag fehlgeschlagen")
        reply, status = f"Leider fehlgeschlagen: {e}", "fehler"
    svc.store.execute("UPDATE bg_tasks SET status = ?, result = ?, finished = ? WHERE id = ?",
                      (status, reply[:20000], svc.now().isoformat(), tid))
    with topic_for("auftraege"):
        await svc.wa.send(f"✅ *Hintergrundauftrag #{tid} fertig:* {task[:80]}\n\n{reply}")


def background_status(svc: Services) -> list[dict]:
    ensure(svc)
    return [dict(r) | {"result": (r["result"] or "")[:300]} for r in
            svc.store.query("SELECT id, task, status, created, finished, result FROM bg_tasks ORDER BY id DESC LIMIT 8")]


# --- Webseiten beobachten ---------------------------------------------------------------------
def add_watch(svc: Services, url: str, condition: str | None, every_min: int = 60) -> dict:
    ensure(svc)
    wid = svc.store.insert("INSERT INTO watches(url, condition, every_min, created) VALUES(?, ?, ?, ?)",
                           (url, condition, max(15, int(every_min)), svc.now().isoformat()))
    return {"ok": True, "id": wid, "pruefe_alle_min": max(15, int(every_min))}


def list_watches(svc: Services) -> list[dict]:
    ensure(svc)
    return [{"id": r["id"], "url": r["url"], "bedingung": r["condition"] or "jede Änderung",
             "zuletzt_geprueft": (r["last_check"] or "-")[:16]}
            for r in svc.store.query("SELECT * FROM watches WHERE active = 1")]


def delete_watch(svc: Services, wid: int) -> dict:
    ensure(svc)
    return {"ok": bool(svc.store.execute("UPDATE watches SET active = 0 WHERE id = ?", (int(wid),)))}


def text_diff(old: str, new: str, limit: int = 12) -> list[str]:
    out = []
    for line in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0):
        if line.startswith(("+", "-")) and not line.startswith(("+++", "---")) and line[1:].strip():
            out.append(("🆕 " if line[0] == "+" else "❌ ") + line[1:].strip()[:150])
        if len(out) >= limit:
            break
    return out


async def job_watches(svc: Services, fetch=None) -> None:
    from .brain import read_url
    ensure(svc)
    fetch = fetch or read_url
    now = svc.now()
    for w in svc.store.query("SELECT * FROM watches WHERE active = 1"):
        if w["last_check"] and now - datetime.fromisoformat(w["last_check"]) < timedelta(minutes=w["every_min"] - 1):
            continue
        try:
            page = await fetch(w["url"])
        except Exception as e:  # noqa: BLE001
            log.info("Beobachtung %s nicht erreichbar: %s", w["url"], e)
            continue
        text = page.get("text", "")
        h = hashlib.sha256(text.encode()).hexdigest()
        svc.store.execute("UPDATE watches SET last_check = ?, last_hash = ?, last_text = ? WHERE id = ?",
                          (now.isoformat(), h, text[:20000], w["id"]))
        if not w["last_hash"] or h == w["last_hash"]:
            continue  # erster Durchlauf oder unverändert
        changes = text_diff(w["last_text"] or "", text)
        if w["condition"]:
            from . import load
            async with load.guest_slot(svc):
                raw = await svc.llm.json_task(
                    "Prüfe, ob auf dieser Webseite die Bedingung jetzt erfüllt ist. Antworte als JSON "
                    '{"erfuellt": true/false, "grund": "kurz"}.',
                    f"Bedingung: {w['condition']}\n\nÄnderungen:\n" + "\n".join(changes) + f"\n\nSeite:\n{text[:12000]}")
            try:
                verdict = json.loads(raw)
            except ValueError:
                verdict = {"erfuellt": False}
            if not verdict.get("erfuellt"):
                continue
            svc.store.execute("UPDATE watches SET active = 0 WHERE id = ?", (w["id"],))
            await svc.wa.send(f"🔔 *Es ist so weit!* {w['condition']}\n{verdict.get('grund', '')}\n{w['url']}")
        else:
            await svc.wa.send(f"🔔 *Seite hat sich geändert:* {w['url']}\n" + "\n".join(changes[:8]))


# --- Eigene Webseiten / Mini-Apps --------------------------------------------------------------
PAGE_TASK = (
    "Baue eine vollständige, eigenständige Webseite als EINE HTML-Datei (CSS und JavaScript inline, keine externen "
    "Skripte/Schriften/Bilder, alles offline lauffähig). Modern, schön, mobilfreundlich (iPhone), deutsch. Wenn "
    "interaktiv (Quiz, Rechner, Lernkarten, Spiel, Timer …): voll funktionsfähig, Fortschritt in localStorage. "
    "Antworte NUR mit dem HTML-Code, beginnend mit <!DOCTYPE html>.\n\nAuftrag: ")


def pages_dir(svc: Services) -> str:
    d = os.path.join(svc.settings.data_dir, "pages")
    os.makedirs(d, exist_ok=True)
    return d


def clean_html(raw: str) -> str:
    m = re.search(r"```(?:html)?\s*(.*?)```", raw, re.S)
    html = (m.group(1) if m else raw).strip()
    i = html.lower().find("<!doctype")
    return html[i:] if i > 0 else html


async def create_page(svc: Services, title: str, description: str) -> dict:
    ensure(svc)
    html = clean_html(await svc.llm.deep(PAGE_TASK + f"{title}\n{description}"))
    if "<html" not in html.lower():
        return {"error": "Die Seite konnte nicht erstellt werden – bitte nochmal versuchen."}
    slug = secrets.token_urlsafe(8)
    with open(os.path.join(pages_dir(svc), f"{slug}.html"), "w", encoding="utf-8") as f:
        f.write(html)
    svc.store.execute("INSERT INTO pages(slug, title, created) VALUES(?, ?, ?)", (slug, title, svc.now().isoformat()))
    return {"ok": True, "link": f"{svc.settings.base_url}/p/{slug}", "titel": title}


def read_page(svc: Services, slug: str) -> str | None:
    if not re.fullmatch(r"[\w-]{6,40}", slug):
        return None
    path = os.path.join(pages_dir(svc), f"{slug}.html")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return f.read()


def list_pages(svc: Services) -> list[dict]:
    ensure(svc)
    return [{"titel": r["title"], "link": f"{svc.settings.base_url}/p/{r['slug']}", "erstellt": r["created"][:10]}
            for r in svc.store.query("SELECT * FROM pages ORDER BY created DESC LIMIT 20")]


# --- Diagramme, Formeln, QR-Codes -------------------------------------------------------------
DOT_TASK = ("Schreibe Graphviz-DOT-Code für dieses Diagramm (Mindmap, Ablauf, Stammbaum, Zeitstrahl, Konzept …). "
            "Schön: 'graph [rankdir=LR, bgcolor=white, fontname=\"DejaVu Sans\"]; node [shape=box, style=\"rounded,"
            "filled\", fillcolor=\"#E8F0FE\", fontname=\"DejaVu Sans\"]', Farben pro Ebene, deutsche Beschriftungen, "
            "kurze Knotentexte. Antworte NUR mit dem DOT-Code.\n\nDiagramm: ")


async def render_dot(dot: str) -> bytes:
    proc = await asyncio.create_subprocess_exec("dot", "-Tpng", "-Gdpi=170", stdin=asyncio.subprocess.PIPE,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await asyncio.wait_for(proc.communicate(dot.encode()), 30)
    if proc.returncode != 0:
        raise RuntimeError(err.decode()[:300])
    return out


async def make_diagram(svc: Services, description: str) -> bytes:
    raw = await svc.llm.deep(DOT_TASK + description)
    m = re.search(r"```(?:dot|graphviz)?\s*(.*?)```", raw, re.S)
    dot = (m.group(1) if m else raw).strip()
    return await render_dot(dot)


def formula_png(latex: str) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    lines = [ln.strip().strip("$") for ln in latex.strip().split("\n") if ln.strip()]
    fig = plt.figure(figsize=(8, 0.9 * len(lines) + 0.4), dpi=200)
    for i, ln in enumerate(lines):
        fig.text(0.5, 1 - (i + 0.75) / (len(lines) + 0.2), f"${ln}$", ha="center", va="center", fontsize=22)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", pad_inches=0.25, facecolor="white")
    plt.close(fig)
    return buf.getvalue()


def qr_png(content: str) -> bytes:
    import qrcode
    img = qrcode.make(content, box_size=10, border=3)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue()


# --- YouTube ------------------------------------------------------------------------------
YT_RE = re.compile(r"(https?://)?(www\.|m\.)?(youtube\.com/(watch\?v=|shorts/|live/)|youtu\.be/)[\w\-]{6,}")


async def youtube(svc: Services, url: str, question: str | None = None) -> str:
    llm = svc.llm
    task = question or ("Fasse dieses Video auf Deutsch zusammen: Worum geht's (2 Sätze), die wichtigsten Punkte als "
                        "Stichpunkte mit Zeitstempeln, und ein Fazit.")
    data = await llm._post({"contents": [{"role": "user", "parts": [
        {"fileData": {"fileUri": url if url.startswith("http") else "https://" + url}}, {"text": task}]}]})
    return llm._text(data)


# --- Währungen -------------------------------------------------------------------------------
async def convert_currency(amount: float, src: str, dst: str, client: httpx.AsyncClient | None = None) -> dict:
    src, dst = src.upper().strip(), dst.upper().strip()
    client = client or httpx.AsyncClient(timeout=15)
    last = None
    for url in ("https://api.frankfurter.dev/v1/latest", "https://api.frankfurter.app/latest"):
        try:
            r = await client.get(url, params={"base": src, "symbols": dst})
            r.raise_for_status()
            d = r.json()
            rate = d["rates"][dst]
            return {"betrag": amount, "von": src, "nach": dst, "kurs": rate, "ergebnis": round(amount * rate, 2),
                    "stand": d.get("date"), "quelle": "Europäische Zentralbank (frankfurter)"}
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(f"Kurs nicht verfügbar ({last})")


# --- Freie Zeit finden ---------------------------------------------------------------------------
async def free_slots(svc: Services, start_day: date, days: int = 7, min_minutes: int = 60,
                     day_start: str = "08:00", day_end: str = "21:00") -> list[dict]:
    tz = svc.settings.tz
    ds, de = datetime.strptime(day_start, "%H:%M").time(), datetime.strptime(day_end, "%H:%M").time()
    busy: list[tuple[datetime, datetime, str]] = []
    if svc.calendar.configured:
        try:
            evs = await svc.calendar.list_events(datetime.combine(start_day, time(0), tz),
                                                 datetime.combine(start_day + timedelta(days=days), time(0), tz))
            busy += [(e["start"], e.get("end") or e["start"] + timedelta(hours=1), e.get("summary", ""))
                     for e in evs if not e.get("all_day")]
        except Exception:  # noqa: BLE001
            pass
    out = []
    for i in range(days):
        d = start_day + timedelta(days=i)
        try:
            lessons = await svc.lessons(d)
        except Exception:  # noqa: BLE001
            lessons = []
        day_busy = [(s, e) for s, e, _ in busy if s.date() == d]
        for les in lessons or []:
            if les.get("start") and les.get("end"):
                day_busy.append((les["start"], les["end"]))
        cur = datetime.combine(d, ds, tz)
        if d == svc.now().date():
            cur = max(cur, svc.now().replace(second=0, microsecond=0))
        end = datetime.combine(d, de, tz)
        for s, e in sorted(day_busy):
            if s > cur and (s - cur) >= timedelta(minutes=min_minutes):
                out.append({"tag": f"{d:%a %d.%m.}", "von": f"{cur:%H:%M}", "bis": f"{min(s, end):%H:%M}",
                            "minuten": int((min(s, end) - cur).total_seconds() // 60)})
            cur = max(cur, e)
        if end - cur >= timedelta(minutes=min_minutes):
            out.append({"tag": f"{d:%a %d.%m.}", "von": f"{cur:%H:%M}", "bis": f"{end:%H:%M}",
                        "minuten": int((end - cur).total_seconds() // 60)})
    return [x for x in out if x["minuten"] >= min_minutes]


# --- E-Mail senden (nur nach Bestätigung) ------------------------------------------------------------
SEND_WORDS = {"senden", "ja senden", "abschicken", "ja abschicken", "schick sie ab", "schick ab", "ja schick ab",
              "absenden", "ja absenden"}
CANCEL_WORDS = {"nicht senden", "abbrechen", "verwerfen", "nein nicht senden", "lösch den entwurf"}


def draft_email(svc: Services, to: str, subject: str, body: str) -> dict:
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", to.strip()):
        return {"error": "Ungültige E-Mail-Adresse"}
    if not svc.gmail.configured:
        return {"error": "Gmail ist nicht eingerichtet (./deploy/einrichten.sh gmail)."}
    svc.store.set("email_draft", {"to": to.strip(), "subject": subject, "body": body,
                                  "at": svc.now().isoformat()})
    return {"entwurf": {"an": to, "betreff": subject, "text": body},
            "hinweis": "Zeig mir den Entwurf komplett. Er wird NUR verschickt, wenn ich 'senden' antworte."}


def _smtp_send(user: str, password: str, msg: EmailMessage) -> None:
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(user, password)
        s.send_message(msg)


async def email_quick(svc: Services, text: str, sender=None) -> str | None:
    draft = svc.store.get("email_draft")
    if not draft:
        return None
    t = re.sub(r"[!.?,👍✅]+", "", text.strip().lower()).strip()
    if t in CANCEL_WORDS:
        svc.store.set("email_draft", None)
        return "🗑️ Entwurf verworfen, nichts verschickt."
    if t not in SEND_WORDS:
        return None
    if svc.now() - datetime.fromisoformat(draft["at"]) > timedelta(hours=2):
        svc.store.set("email_draft", None)
        return "⏳ Der Entwurf ist älter als 2 Stunden – sicherheitshalber verworfen. Lass ihn mich neu schreiben."
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = svc.gmail.user, draft["to"], draft["subject"]
    msg.set_content(draft["body"])
    try:
        await asyncio.to_thread(sender or _smtp_send, svc.gmail.user, svc.gmail.password, msg)
    except Exception as e:  # noqa: BLE001
        return f"⚠️ Senden fehlgeschlagen: {e}"
    svc.store.set("email_draft", None)
    return f"📧 Verschickt an {draft['to']} ✅"


# --- Langzeit-Gesprächsgedächtnis ------------------------------------------------------------------
async def condense_history(svc: Services, keep_last: int = 30) -> str | None:
    """Fasst ältere Nachrichten (die nicht mehr im direkten Verlauf sind) in eine rollende Zusammenfassung."""
    state = svc.store.get("conv_summary") or {"upto": 0, "text": ""}
    rows = svc.store.query("SELECT id, role, text FROM messages WHERE id > ? ORDER BY id", (state["upto"],))
    if len(rows) <= keep_last + 10:
        return None
    old = rows[:-keep_last]
    chat = "\n".join(f"{'ICH' if r['role'] == 'user' else 'BOT'}: {r['text'][:400]}" for r in old)
    text = await svc.llm.summarize(
        "Aktualisiere die Langzeit-Zusammenfassung unserer Gespräche: Behalte alles Wichtige aus der alten "
        "Zusammenfassung, füge Neues hinzu (Themen, Entscheidungen, Pläne, offene Fragen, was mich beschäftigt, "
        "Vereinbarungen). Stichpunkte nach Themen, max. 40 Zeilen, Daten mit angeben. Keine Passwörter.",
        f"ALTE ZUSAMMENFASSUNG:\n{state['text'] or '(leer)'}\n\nNEUE ÄLTERE NACHRICHTEN:\n{chat}", svc.now())
    svc.store.set("conv_summary", {"upto": old[-1]["id"], "text": text[:6000]})
    return text


def summary_block(svc: Services) -> str:
    st = svc.store.get("conv_summary")
    if not st or not st.get("text"):
        return ""
    return "Zusammenfassung unserer früheren Gespräche (Langzeitgedächtnis):\n" + st["text"]


async def job_condense(svc: Services) -> None:
    try:
        await condense_history(svc)
    except Exception:  # noqa: BLE001
        log.exception("Gesprächszusammenfassung fehlgeschlagen")
