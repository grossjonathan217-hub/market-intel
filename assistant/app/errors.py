"""Fehler automatisch sammeln und an den Entwickler (Claude) weiterleiten.

- Jeder protokollierte Fehler (log.exception / log.error mit Traceback) landet über einen Logging-Handler hier.
- Gleiche Fehler werden zusammengefasst (Fingerabdruck aus Ort + Fehlerart + Stelle im Code).
- Alle 5 Minuten werden neue Fehler als GitHub-Issue (Label „auto-fehler“) angelegt – wenn GITHUB_TOKEN gesetzt
  ist. Eine geplante Claude-Sitzung liest diese Issues, behebt sie, und das automatische Update spielt es ein.
- Der Nutzer sieht nur: „Es gab einen Fehler – einen Moment, wir arbeiten schon daran.“
Persönliches (Chat-Inhalte, Tokens, E-Mail-Adressen) wird vor dem Melden entfernt.
"""
from __future__ import annotations

import contextvars
import hashlib
import logging
import re
import threading
import traceback
from datetime import datetime, timedelta

import httpx

from .services import Services

log = logging.getLogger(__name__)

FIX_NOTE = "Der Fehler wird automatisch behoben – in etwa 1–1,5 Stunden geht es wieder."
FRIENDLY = "⚠️ Es gab einen Fehler – einen Moment, wir arbeiten schon daran. " + FIX_NOTE
KEY = "error_log"
# Welches App-Konto gerade bedient wird (nur die Konto-Nummer – für die Admin-Übersicht „Fehler bei Nutzern“)
CURRENT_USER: contextvars.ContextVar[int | None] = contextvars.ContextVar("ypa_user", default=None)
MAX_ENTRIES = 200
MAX_ISSUES_PER_DAY = 5
LABEL = "auto-fehler"
# Netz-Aussetzer sind kein Programmierfehler → nur mitzählen, kein Issue
TRANSIENT = ("ConnectError", "ConnectTimeout", "ReadTimeout", "WriteTimeout", "PoolTimeout", "RemoteProtocolError",
             "ReadError", "TimeoutException", "GeminiBusy", "CancelledError", "TimeoutError")

_local = threading.local()


def scrub(text: str) -> str:
    """Geheimes und Persönliches unkenntlich machen."""
    text = re.sub(r"(?i)(token|key|secret|password|passwort|pw|auth|cookie)([=:\"' ]+)[^\s&\"',]+", r"\1\2***", text)
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "<email>", text)
    text = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "<geheim>", text)                  # OpenAI-Schlüssel
    text = re.sub(r"\b\d{6,}:[\w-]{20,}\b", "<bot-token>", text)          # Telegram-Bot-Token
    text = re.sub(r"\b[A-Za-z0-9_-]{32,}\b", "<geheim>", text)            # lange Schlüssel
    text = re.sub(r"\+?\d[\d ]{8,}\d", "<nummer>", text)
    return text


def _app_frame(tb: list[traceback.FrameSummary]) -> str:
    """Die letzte Stelle im eigenen Code (app/…), sonst die letzte überhaupt."""
    mine = [f for f in tb if "/app/" in f.filename.replace("\\", "/") and "/site-packages/" not in f.filename]
    f = (mine or tb or [None])[-1]
    if f is None:
        return "?"
    path = f.filename.replace("\\", "/")
    path = path[path.rfind("/app/") + 1:] if "/app/" in path else path.rsplit("/", 1)[-1]
    return f"{path}:{f.lineno} ({f.name})"


def fingerprint(where: str, etype: str, frame: str, msg: str) -> str:
    norm = re.sub(r"\d+", "N", msg)[:120]
    return hashlib.sha1(f"{where}|{etype}|{frame}|{norm}".encode()).hexdigest()[:12]


def record(svc: Services, where: str, exc: BaseException | None = None, message: str = "") -> dict | None:
    """Einen Fehler festhalten. Gibt den Eintrag zurück (oder None, wenn gerade schon gemeldet wird)."""
    if getattr(_local, "busy", False):
        return None
    _local.busy = True
    try:
        if exc is not None:
            etype = type(exc).__name__
            tb = traceback.extract_tb(exc.__traceback__) if exc.__traceback__ else []
            frame = _app_frame(tb)
            trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-3500:]
            msg = str(exc) or etype
        else:
            etype, frame, trace, msg = "Fehler", where, "", message
        msg = scrub(msg)[:400]
        fp = fingerprint(where, etype, frame, msg)
        now = svc.now().isoformat(timespec="seconds")
        data = svc.store.get(KEY) or {}
        e = data.get(fp) or {"fp": fp, "first": now, "count": 0, "where": where, "type": etype, "frame": frame,
                            "msg": msg, "trace": scrub(trace), "issue": None, "reported": None}
        e["count"] += 1
        e["last"] = now
        uid = CURRENT_USER.get()
        if uid is not None:
            users = e.setdefault("users", {})
            users[str(uid)] = users.get(str(uid), 0) + 1
        # Überlastung/Ausfall fremder Dienste (429, 5xx) ist kein Programmierfehler
        e["transient"] = etype in TRANSIENT or bool(re.search(r"\b(429|50[0-4])\b", msg))
        data[fp] = e
        if len(data) > MAX_ENTRIES:  # älteste zuerst weg
            for k in sorted(data, key=lambda k: data[k].get("last", ""))[:len(data) - MAX_ENTRIES]:
                del data[k]
        svc.store.set(KEY, data)
        return e
    except Exception:  # noqa: BLE001 – Fehlerprotokoll darf selbst nie etwas kaputt machen
        return None
    finally:
        _local.busy = False


class CaptureHandler(logging.Handler):
    """Hängt am Root-Logger: jeder Log-Eintrag mit Traceback (oder ab CRITICAL) wird festgehalten."""

    def __init__(self, svc: Services):
        super().__init__(level=logging.ERROR)
        self.svc = svc

    def emit(self, rec: logging.LogRecord) -> None:
        if rec.name.startswith(__name__):
            return
        exc = rec.exc_info[1] if rec.exc_info else None
        if exc is None and rec.levelno < logging.CRITICAL:
            return
        if getattr(exc, "not_a_bug", False):  # z. B. Lampe offline: Nutzer bekommt schon Bescheid
            return
        where = f"{rec.name}: {rec.getMessage()[:80]}"
        record(self.svc, scrub(where), exc, rec.getMessage())


def install(svc: Services) -> None:
    root = logging.getLogger()
    for h in list(root.handlers):
        if isinstance(h, CaptureHandler):
            root.removeHandler(h)
    root.addHandler(CaptureHandler(svc))


def delete(svc: Services, fp: str) -> bool:
    """Einen Fehler aus der Liste entfernen (tritt er wieder auf, wird er neu erfasst)."""
    data = svc.store.get(KEY) or {}
    if fp not in data:
        return False
    data.pop(fp)
    svc.store.set(KEY, data)
    return True


def recent(svc: Services, n: int = 10) -> list[dict]:
    data = svc.store.get(KEY) or {}
    return sorted(data.values(), key=lambda e: e.get("last", ""), reverse=True)[:n]


def format_list(svc: Services) -> str:
    items = recent(svc, 10)
    if not items:
        return "✅ Keine Fehler aufgezeichnet."
    lines = ["🐞 *Letzte Fehler* (werden automatisch an den Entwickler gemeldet):"]
    for e in items:
        state = (f"Issue #{e['issue']}" if e.get("issue") else "Netz-Aussetzer" if e.get("transient")
                 else "wird gemeldet")
        lines.append(f"• {e['type']} in `{e['frame']}` – {e['count']}× (zuletzt {e['last'][5:16].replace('T', ' ')}) "
                     f"· {state}")
    return "\n".join(lines)


def _issue_body(e: dict) -> str:
    return (f"Automatisch gemeldet vom Assistenten-Server.\n\n"
            f"- **Wo:** `{e['where']}`\n- **Stelle:** `{e['frame']}`\n- **Fehler:** `{e['type']}: {e['msg']}`\n"
            f"- **Wie oft:** {e['count']}× (zuerst {e['first']}, zuletzt {e['last']})\n- **Fingerabdruck:** `{e['fp']}`\n\n"
            f"```\n{e['trace'] or '(kein Traceback)'}\n```\n\n"
            "Bitte beheben, einen Test dafür schreiben und auf den Server-Branch pushen – das automatische Update "
            "spielt die Korrektur ein. Persönliche Daten wurden entfernt.")


async def job_report(svc: Services, client: httpx.AsyncClient | None = None) -> int:
    """Neue (nicht vorübergehende) Fehler als GitHub-Issue melden. Gibt die Zahl neuer Issues zurück."""
    token, repo = svc.settings.github_token, svc.settings.github_repo
    if not token or not repo:
        return 0
    data = svc.store.get(KEY) or {}
    today = svc.now().date().isoformat()
    sent_today = svc.store.get("error_issues_day") or {}
    count = sent_today.get(today, 0)
    todo = [e for e in data.values() if not e.get("issue") and not e.get("transient")]
    # schon erledigte Fehler, die nach einem Tag wieder auftauchen → Kommentar am alten Issue
    again = [e for e in data.values() if e.get("issue") and e.get("reported")
             and e["last"] > e["reported"] and datetime.fromisoformat(e["last"]) -
             datetime.fromisoformat(e["reported"]) > timedelta(hours=24)]
    if not todo and not again:
        return 0
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    own = client is None
    client = client or httpx.AsyncClient(timeout=20)
    made = 0
    try:
        for e in todo:
            if count >= MAX_ISSUES_PER_DAY:
                break
            r = await client.post(f"https://api.github.com/repos/{repo}/issues", headers=headers, json={
                "title": f"[Auto-Fehler] {e['type']} in {e['frame']}"[:120], "body": _issue_body(e),
                "labels": [LABEL]})
            if r.status_code >= 300:
                log.warning("GitHub-Issue nicht angelegt: %s %s", r.status_code, r.text[:200])
                break
            e["issue"] = r.json().get("number")
            e["reported"] = e["last"]
            count += 1
            made += 1
        for e in again[:3]:
            r = await client.post(f"https://api.github.com/repos/{repo}/issues/{e['issue']}/comments",
                                  headers=headers, json={"body": f"Tritt weiter auf: jetzt {e['count']}× "
                                                                 f"(zuletzt {e['last']}). Issue ggf. wieder öffnen."})
            if r.status_code < 300:
                e["reported"] = e["last"]
                await client.patch(f"https://api.github.com/repos/{repo}/issues/{e['issue']}", headers=headers,
                                       json={"state": "open"})
    finally:
        if own:
            await client.aclose()
    cur = svc.store.get(KEY) or {}
    for e in todo + again:
        if e["fp"] in cur:
            cur[e["fp"]].update(issue=e.get("issue"), reported=e.get("reported"))
    svc.store.set(KEY, cur)
    svc.store.set("error_issues_day", {today: count})
    return made
