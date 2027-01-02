"""Web-App (PWA) unter /app: Login per Code aus Telegram, Chat mit demselben Gehirn, Heute-Übersicht,
Licht-Steuerung, Einrichtungs-Anleitungen mit persönlichen Links, Push-Benachrichtigungen.

Mehrnutzerfähig vorbereitet: Konten, Sitzungen und Push-Abos gehören immer einem Nutzer (user_id).
Phase 1 hat genau einen Nutzer (dich, über deinen Telegram-Chat).
"""
from __future__ import annotations

import asyncio
import base64
import dataclasses
import hashlib
import html as _html
import io
import json
import logging
import os
import re
import secrets
import time
from datetime import date, datetime, timedelta

import httpx
from fastapi import FastAPI, HTTPException, Request, UploadFile, WebSocket
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from . import alarm, lights, passkey, schnell, webpush
from .integrations.gmail import Gmail
from .integrations.govee import Govee
from .integrations.icloud_calendar import ICloudCalendar
from .integrations.untis import Untis
from .integrations.weather import Weather
from .services import Services

log = logging.getLogger(__name__)
WEB_DIR = os.path.join(os.path.dirname(__file__), "web")
COOKIE = "asid"
SESSION_IDLE = timedelta(days=90)  # so lange darf ein Gerät unbenutzt bleiben, dann muss man sich neu anmelden
SCHEMA = """
CREATE TABLE IF NOT EXISTS app_users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, telegram_chat INTEGER,
                                      created TEXT);
CREATE TABLE IF NOT EXISTS app_sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER, created TEXT, last_seen TEXT,
                                         device TEXT);
CREATE TABLE IF NOT EXISTS app_codes (code_hash TEXT, user_id INTEGER, expires TEXT, tries INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS push_subs (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, endpoint TEXT UNIQUE,
                                      p256dh TEXT, auth TEXT, created TEXT);
"""
FILE_MARK = re.compile(r"\[\[file:(/app/files/[\w\-]+/[^\]|]+)(?:\|([^\]]*))?\]\]")


def _h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def ensure(svc: Services) -> None:
    ver = svc.store.get("_app_schema") or 0
    if ver < 1:
        for stmt in SCHEMA.split(";"):
            if stmt.strip():
                svc.store.execute(stmt)
    if ver < 2:  # Konto: E-Mail + Passwort
        for col in ("email TEXT", "pw_hash TEXT", "pw_changed TEXT"):
            try:
                svc.store.execute(f"ALTER TABLE app_users ADD COLUMN {col}")
            except Exception:  # noqa: BLE001 – Spalte gibt es schon
                pass
    if ver < 3:  # Mehrere Nutzer: eigener Datentresor (Ordner) pro weiterem Konto
        try:
            svc.store.execute("ALTER TABLE app_users ADD COLUMN folder TEXT")
        except Exception:  # noqa: BLE001
            pass
    if ver < 4:  # Admin: wie wurde das Konto erstellt (Einladung an wen / offene Registrierung)
        try:
            svc.store.execute("ALTER TABLE app_users ADD COLUMN via TEXT")
        except Exception:  # noqa: BLE001
            pass
        svc.store.set("_app_schema", 4)
    if ver < 5:  # eigene Kurzbefehl-Links der App-Konten (nur der Hash liegt hier)
        svc.store.execute("CREATE TABLE IF NOT EXISTS app_tokens (token_hash TEXT PRIMARY KEY, user_id INTEGER)")
        svc.store.set("_app_schema", 5)
    if ver < 6:  # Nachrichten von Nutzern an das Entwickler-Team (mit Screenshots)
        svc.store.execute("CREATE TABLE IF NOT EXISTS app_feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                          "user_id INTEGER, ts TEXT, kind TEXT, text TEXT, files TEXT, status TEXT DEFAULT 'neu', "
                          "reply TEXT, reply_ts TEXT)")
        svc.store.set("_app_schema", 6)
    if ver < 7:  # Registrierung ohne Code: Konto wartet auf Freigabe durch den Admin
        try:
            svc.store.execute("ALTER TABLE app_users ADD COLUMN status TEXT")
        except Exception:  # noqa: BLE001
            pass
        svc.store.set("_app_schema", 7)
    if ver < 8:  # Admin sieht sich Module als Nutzer an: Testkonten + "Ansicht als" je Anmeldung
        for stmt in ("ALTER TABLE app_users ADD COLUMN test TEXT", "ALTER TABLE app_sessions ADD COLUMN view_as INTEGER"):
            try:
                svc.store.execute(stmt)
            except Exception:  # noqa: BLE001 – Spalte gibt es schon
                pass
        svc.store.set("_app_schema", 8)


def hash_pw(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def check_pw(pw: str, stored: str | None) -> bool:
    try:
        _, salt, h = (stored or "").split("$")
        calc = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32)
        return secrets.compare_digest(calc.hex(), h)
    except ValueError:
        return False


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DUMMY_HASH = hash_pw(secrets.token_hex(8))  # für gleich lange Prüfung, wenn es die E-Mail nicht gibt


def owner_id(svc: Services) -> int:
    """Der Besitzer (Telegram, alle Dienste) ist das Konto ohne eigenen Tresor-Ordner."""
    ensure(svc)
    rows = svc.store.query("SELECT id FROM app_users WHERE folder IS NULL ORDER BY id LIMIT 1")
    if rows:
        return rows[0]["id"]
    chat = getattr(svc.wa, "owner_chat_id", None)
    return svc.store.insert("INSERT INTO app_users(name, telegram_chat, created) VALUES(?, ?, ?)",
                            ("Ich", chat, svc.now().isoformat()))


def files_dir(svc: Services) -> str:
    d = os.path.join(svc.settings.data_dir, "app_files")
    os.makedirs(d, exist_ok=True)
    return d


def save_file(svc: Services, data: bytes, filename: str) -> str:
    fid = secrets.token_urlsafe(12)
    safe = re.sub(r"[^\w.\-äöüÄÖÜß ]", "_", filename or "datei")[:80] or "datei"
    d = os.path.join(files_dir(svc), fid)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, safe), "wb") as f:
        f.write(data)
    return f"/app/files/{fid}/{safe}"


# --- Nachrichten an Telegram UND an die App ---------------------------------------------------------
class TeeMessenger:
    """Legt sich um den Telegram-Messenger: Dateien/Bilder landen zusätzlich im App-Verlauf, jede Nachricht
    löst (wenn eingeschaltet) eine Push-Benachrichtigung aus. Alles andere wird einfach durchgereicht."""

    def __init__(self, inner, svc: Services):
        self._inner, self._svc = inner, svc

    def __getattr__(self, name):
        return getattr(self._inner, name)

    async def send(self, text: str, *a, **kw):
        ok = await self._inner.send(text, *a, **kw)
        asyncio.create_task(push_all(self._svc, text))
        return ok

    async def send_buttons(self, text: str, buttons: list[str]):
        ok = await self._inner.send_buttons(text, buttons)
        asyncio.create_task(push_all(self._svc, text))
        return ok

    def _file_note(self, data: bytes, filename: str, caption: str) -> None:
        try:
            url = save_file(self._svc, data, filename)
            self._svc.store.add_message("model", f"📎 {caption or filename}\n[[file:{url}|{filename}]]")
        except Exception:  # noqa: BLE001
            log.exception("Datei für die App nicht gespeichert")

    async def send_document(self, data: bytes, filename: str, mime: str, caption: str = ""):
        self._file_note(data, filename, caption)
        return await self._inner.send_document(data, filename, mime, caption)

    async def send_photo_bytes(self, data: bytes, caption: str = "", filename: str = "bild.png"):
        self._file_note(data, filename, caption)
        return await self._inner.send_photo_bytes(data, caption, filename)

    async def send_photo(self, url: str, caption: str = ""):
        self._svc.store.add_message("model", f"🖼️ {caption}\n{url}".strip())
        return await self._inner.send_photo(url, caption)


_vapid: webpush.Vapid | None = None
# App-Symbole der verbundenen Dienste: App-Store-ID oder Suchbegriff (+ Wort, das im App-Namen vorkommen muss)
_client: httpx.AsyncClient | None = None


_VAPID_DIR: str | None = None  # Push-Schlüssel gehört dem Server (Ordner des Besitzers), nie einem Gast-Tresor


def vapid(svc: Services) -> webpush.Vapid:
    global _vapid
    if _vapid is None:
        _vapid = webpush.Vapid(os.path.join(_VAPID_DIR or svc.settings.data_dir, "vapid.pem"))
    return _vapid


async def push_all(svc: Services, text: str, title: str = "Assistent", url: str = "/app/#chat") -> int:
    """Push an alle Geräte (wenn in der App eingeschaltet). Gibt die Zahl der erfolgreichen Zustellungen zurück."""
    global _client
    cfg = svc.store.get("app_settings") or {}
    if not cfg.get("push", False) or cfg.get("notify_via") == "telegram":
        return 0
    ensure(svc)
    subs = svc.store.query("SELECT * FROM push_subs")
    if not subs:
        return 0
    _client = _client or httpx.AsyncClient()
    body = re.sub(r"[*_`]|\[\[[^\]]*\]\]", "", text).strip()[:180] or "Neue Nachricht"
    ok = 0
    for s in subs:
        try:
            code = await webpush.send(_client, vapid(svc), dict(s), {"title": title, "body": body, "url": url},
                                      svc.settings.base_url or "mailto:assistent@example.invalid")
        except Exception:  # noqa: BLE001
            log.exception("Push fehlgeschlagen")
            continue
        if code in (404, 410):
            svc.store.execute("DELETE FROM push_subs WHERE id = ?", (s["id"],))
        elif code < 300:
            ok += 1
        else:
            log.warning("Push-Dienst antwortet %s", code)
    return ok


# --- Hilfen für die Übersicht ------------------------------------------------------------------------
def _lesson_json(x: dict) -> dict:
    return {"start": f"{x['start']:%H:%M}", "end": f"{x['end']:%H:%M}", "subject": x.get("subject_long") or x["subject"],
            "short": x["subject"], "room": x.get("room", ""), "cancelled": x["cancelled"], "info": x.get("info", "")}


OLD_PRO_SALE = False  # altes Pro (10 €) nicht mehr verkaufen – es gibt keine Bestandskunden
TODAY_TTL = {"lessons": 600, "events": 300}  # Sekunden: so lange gilt der Zwischenstand für „Heute“
EVENTS_KEY = "today_events_cache"


def _fresh_enough(svc: Services, key: str, ttl: int) -> bool:
    ts = svc.store.get(key)
    return bool(ts) and (svc.now() - datetime.fromisoformat(ts)).total_seconds() < ttl


def calendar_changed(svc: Services) -> None:
    """Nach Änderungen am Kalender (über den Assistenten) „Heute“ sofort neu laden."""
    svc.store.set(EVENTS_KEY, None)
    schnell.months_changed(svc)


WEEKDAYS_DE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
UPCOMING_DAYS = 7     # Termine: heute + bis zu 6 Tage (wie viele oben stehen, stellt jeder in der App ein)
SCHOOL_SWITCH_HOUR = 20  # Standard: ab 20 Uhr zeigt „Heute“ schon den Stundenplan des nächsten Schultags
SCHOOL_SWITCH_CHOICES = (0, 14, 16, 18, 20)  # 0 = gleich nach der letzten Stunde (einstellbar in der App)


def school_switch(svc: Services) -> int:
    v = (svc.store.get("app_settings") or {}).get("school_switch", SCHOOL_SWITCH_HOUR)
    return v if v in SCHOOL_SWITCH_CHOICES else SCHOOL_SWITCH_HOUR


async def school_day(svc: Services, now: datetime, days: list[dict]) -> dict | None:
    """Der Schultag, den „Heute“ zeigt: heute (bis zur eingestellten Uhrzeit bzw. bis zur letzten Stunde),
    sonst der nächste Tag mit Unterricht (bis 7 Tage)."""
    sw = school_switch(svc)
    if sw:
        first = 1 if now.hour >= sw else 0
    else:  # gleich nach der letzten Stunde
        act = [x for x in ((days[0].get("lessons") or []) if days else []) if not x["cancelled"]]
        first = 1 if not act or now.strftime("%H:%M") >= max(x["end"] for x in act) else 0
    for i in range(first, 8):
        d = now.date() + timedelta(days=i)
        if i < len(days):
            if days[i].get("lessons_error"):
                return {"error": True}
            lessons = days[i].get("lessons") or []
        else:
            try:
                lessons = [_lesson_json(x) for x in (await svc.lessons(d) or [])]
            except Exception:  # noqa: BLE001
                return {"error": True}
        if any(not x["cancelled"] for x in lessons):
            label = "Heute" if i == 0 else "Morgen" if i == 1 else WEEKDAYS_DE[d.weekday()]
            return {"label": label, "date": d.isoformat(), "lessons": lessons}
    return None


async def today_data(svc: Services, fresh: bool = False, quick: bool = False) -> dict:
    """Überblick für „Heute“. Stundenplan (10 Min.) und Kalender (5 Min.) werden zwischengespeichert – das macht
    die App schnell und spart Anfragen an Untis/iCloud. fresh=True (nach unten ziehen) lädt alles neu.
    quick=True (App): nie auf Untis/iCloud warten – sofort der letzte Stand, out["stale"] = frischer Stand kommt gleich."""
    now = svc.now()
    out: dict = {"now": now.isoformat(timespec="minutes"), "days": []}
    try:
        from .reminders import app_list
        out["reminders"] = app_list(svc, now)[:3]  # Balken „Erinnerungen“ auf Heute (ohne KI)
    except Exception:  # noqa: BLE001
        out["reminders"] = []
    for i, label in ((0, "Heute"), (1, "Morgen")):
        d = now.date() + timedelta(days=i)
        day = {"label": label, "date": d.isoformat(), "lessons": None, "events": []}
        if svc.untis.configured:
            try:
                ts_key = f"untis_ts:{d.isoformat()}"
                use_cache = not fresh and (i > 0 or _fresh_enough(svc, ts_key, TODAY_TTL["lessons"]))
                if not use_cache and quick and not fresh and svc.store.get(f"untis:{d.isoformat()}") is not None:
                    async def load_ls(d=d, ts_key=ts_key):
                        await svc.lessons(d, use_cache=False)
                        svc.store.set(ts_key, svc.now().isoformat())
                    schnell.refresh(svc, f"today:ls:{d}", load_ls)
                    use_cache = out["stale"] = True
                ls = await svc.lessons(d, use_cache=use_cache)
                if not use_cache:
                    svc.store.set(ts_key, now.isoformat())
                day["lessons"] = [_lesson_json(x) for x in ls or []]
            except Exception:  # noqa: BLE001
                day["lessons_error"] = True
        out["days"].append(day)
    if svc.calendar.configured:
        try:
            start = datetime.combine(now.date(), datetime.min.time(), svc.settings.tz)
            cache = svc.store.get(EVENTS_KEY)
            good = bool(not fresh and cache and cache.get("day") == now.date().isoformat())

            async def load_ev() -> list:
                got = await svc.calendar.list_events(start, start + timedelta(days=UPCOMING_DAYS))
                svc.store.set(EVENTS_KEY, {"day": now.date().isoformat(), "ts": now.isoformat(), "events": [
                    {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in e.items()
                     if k in ("summary", "all_day", "start", "end", "location")} for e in got]})
                return got
            if good and (now - datetime.fromisoformat(cache["ts"])).total_seconds() >= TODAY_TTL["events"]:
                if quick:
                    schnell.refresh(svc, "today:ev", load_ev)
                    out["stale"] = True
                else:
                    good = False
            if good:
                evs = [{**e, "start": datetime.fromisoformat(e["start"]),
                        "end": datetime.fromisoformat(e["end"]) if e.get("end") else None} for e in cache["events"]]
            else:
                task = schnell.refresh(svc, "today:ev", load_ev) if quick and not fresh else None
                if task is None:
                    evs = await load_ev()
                elif (await asyncio.wait([task], timeout=0.3))[0]:
                    evs = task.result()
                else:  # dauert länger: „Heute“ schon zeigen, die Termine kommen gleich nach
                    evs, out["stale"] = [], True
            out["upcoming"] = []
            for e in sorted(evs, key=lambda x: x["start"]):
                idx = (e["start"].date() - now.date()).days
                ends = e.get("end") if isinstance(e.get("end"), datetime) else None
                if 0 <= idx < UPCOMING_DAYS and not (ends and not e.get("all_day") and ends <= now):
                    out["upcoming"].append({"date": e["start"].date().isoformat(), "title": e.get("summary", ""),
                                            "all_day": e.get("all_day", False), "location": e.get("location") or "",
                                            "time": "" if e.get("all_day") else f"{e['start']:%H:%M}"})
                if 0 <= idx < 2:
                    out["days"][idx]["events"].append({
                        "title": e.get("summary", ""), "all_day": e.get("all_day", False),
                        "time": "" if e.get("all_day") else f"{e['start']:%H:%M}", "location": e.get("location") or "",
                        "end": f"{e['end']:%H:%M}" if (not e.get("all_day") and isinstance(e.get("end"), datetime)
                                                        and e["end"].date() == e["start"].date()) else ""})
        except Exception:  # noqa: BLE001
            out["events_error"] = True
    if svc.untis.configured:
        out["school"] = await school_day(svc, now, out["days"])
        out["school_switch"] = school_switch(svc)
    todos = svc.store.open_todos()
    out["homework"] = [{"id": t["id"], "text": t["text"].removeprefix("📝 "), "due": t.get("due")}
                       for t in todos if t.get("kind") == "hausaufgabe"]
    out["notes"] = [{"id": t["id"], "text": t["text"].removeprefix("🗒️ ")} for t in todos if t.get("kind") == "notiz"]
    out["todos"] = [{"id": t["id"], "text": t["text"].removeprefix("🎯 "), "due": t.get("due"), "time": t.get("due_time")}
                    for t in todos if t.get("kind") not in ("hausaufgabe", "notiz")]
    try:
        nxt = await alarm.next_alarm(svc)
        out["alarm"] = {"time": f"{nxt[0]:%H:%M}", "day": "heute" if nxt[0].date() == now.date() else "morgen",
                        "reason": nxt[1].get("reason", "")} if nxt else None
    except Exception:  # noqa: BLE001
        out["alarm"] = None
    from .tenants import enabled
    out["ask_prep"] = alarm.ask_prep(svc) and (not svc.guest or "wecker" in enabled(svc))
    out["lights"] = svc.govee.configured
    out["pomodoro"] = lights.pomodoro_state(svc)
    out["wetter"] = await weather_cached(svc, fresh)
    trip = svc.store.get("ab_trip")
    out["ab_trip"] = (trip.get("to_name") or "Ziel") if trip else None
    try:
        from . import ab as _ab
        out["schulweg"] = _ab.watch_line(svc, now)
    except Exception:  # noqa: BLE001
        out["schulweg"] = None
    try:
        from . import geschenke as _g
        nxt = next((b for b in (_g.svc_cached(svc, now)) if b["days"] <= 30), None)
        out["geschenke"] = nxt
    except Exception:  # noqa: BLE001
        out["geschenke"] = None
    try:
        from . import lernen
        out["lernen"] = lernen.summary(svc)
    except Exception:  # noqa: BLE001
        log.exception("Lernen auf Heute")
    return out


WX_KEY, WX_TTL = "wx_overview", 1800
_wx_tasks: dict[int, asyncio.Task] = {}


async def weather_cached(svc: Services, fresh: bool = False) -> dict | None:
    """Wetter für „Heute“: 30 Min. zwischengespeichert. Ist es älter, gibt es sofort den alten Stand und
    im Hintergrund wird neu geladen – „Heute“ wartet nie lange aufs Wetter."""
    if not svc.weather.configured:
        return None
    c = svc.store.get(WX_KEY)
    now = svc.now()
    if c and c.get("city") != svc.weather.city:
        c = None

    async def load():
        data = await asyncio.wait_for(svc.weather.overview(), 6)
        svc.store.set(WX_KEY, {"ts": now.isoformat(), "city": svc.weather.city, "data": data})
        return data
    age = (now - datetime.fromisoformat(c["ts"])).total_seconds() if c else None
    if c and age is not None and age < WX_TTL and not fresh:
        return c["data"]
    if c:
        k = id(svc.store)
        if k not in _wx_tasks or _wx_tasks[k].done():
            async def bg():
                try:
                    await load()
                except Exception:  # noqa: BLE001
                    pass
            _wx_tasks[k] = asyncio.create_task(bg())
        return c["data"]
    try:
        return await load()
    except Exception:  # noqa: BLE001
        return None


PREM_PARTS = {"plan": "tagesplan", "morgen": "tagesplan", "fristen": "abos", "plaene": "ziele", "gespart": None}


def premium_today(svc: Services, d: dict, allow: set | None = None) -> dict:
    """Premium auf „Heute“: Plan für heute, alles für morgen, Fristen & Abos, Rückwärts-Pläne, gesparte Zeit.
    Ohne KI und ohne zusätzliche Abrufe – nur aus den Daten, die „Heute“ ohnehin schon hat."""
    from . import planner
    now, todos, out = svc.now(), svc.store.open_todos(), {}
    for key, fn in (("plan", lambda: planner.build_plan(d["days"][0], todos, now)),
                    ("morgen", lambda: planner.tomorrow(svc, d["days"][1], todos, now)),
                    ("fristen", lambda: planner.summary(svc)),
                    ("plaene", lambda: planner.plans(svc)),
                    ("gespart", lambda: planner.saved(svc))):
        if allow is not None and PREM_PARTS[key] not in allow:  # Pro: nur was im Modul-Paket ist
            continue
        try:
            out[key] = fn()
        except Exception:  # ein Teil darf „Heute“ nie ganz kaputt machen
            log.exception("Premium-Heute: %s", key)
    return out


# --- Wichtige E-Mails (KI sortiert vor, läuft im Hintergrund) ----------------------------------------
MAIL_TASK = (
    "Du bekommst ungelesene E-Mails eines jungen Menschen (Schule/Ausbildung). Entscheide für jede, ob sie WICHTIG ist, "
    "also eine Reaktion, eine Frist oder Aufmerksamkeit braucht: Schule/Lehrer, Ausbildung/Bewerbung, Behörden, "
    "Bank/Rechnungen/Zahlungen, Arzt, Verträge, Sicherheitswarnungen zum eigenen Konto, persönliche Nachrichten "
    "echter Menschen. UNWICHTIG: Newsletter, Werbung, Rabatte, Social-Media-Benachrichtigungen, Versandinfos ohne "
    "Handlungsbedarf, automatische Infos. Antworte als JSON-Liste "
    '[{"uid": "...", "wichtig": true/false, "kurz": "worum es geht, max. 8 Wörter"}].')
_mail_tasks: dict[str, asyncio.Task] = {}  # je Tresor höchstens ein Abruf gleichzeitig


async def refresh_mails(svc: Services) -> None:
    unread = await svc.gmail.unread(15)
    prefs = "\n".join(m["text"] for m in svc.store.memories())[:3000]
    sig = hashlib.sha256(prefs.encode()).hexdigest()[:16]
    cache: dict = svc.store.get("mail_triage") or {}
    if svc.store.get("mail_triage_sig") != sig:  # Vorlieben geändert -> neu bewerten
        cache = {}
        svc.store.set("mail_triage_sig", sig)
    new = [m for m in unread if m["uid"] not in cache]
    if new and svc.llm is not None:
        material = "\n\n".join(f"uid: {m['uid']}\nVon: {m['from']}\nBetreff: {m['subject']}\n{m['text'][:300]}"
                               for m in new)
        try:
            import json as _json
            task = MAIL_TASK + (f"\n\nWas der Nutzer dir über sich und seine Mails gesagt hat (beachten!):\n{prefs}"
                                if prefs else "")
            res = _json.loads(await svc.llm.json_task(task, material))
            verdict = {str(r.get("uid")): r for r in res if isinstance(r, dict)}
        except Exception:  # noqa: BLE001
            log.warning("E-Mails konnten nicht sortiert werden", exc_info=True)
            verdict = None
        if verdict is not None:
            for m in new:
                v = verdict.get(m["uid"], {})
                cache[m["uid"]] = {"wichtig": bool(v.get("wichtig")), "kurz": str(v.get("kurz") or "")[:80]}
    keep = {m["uid"] for m in unread}
    cache = {k: v for k, v in cache.items() if k in keep}  # nur ungelesene merken, bleibt klein
    svc.store.set("mail_triage", cache)
    important = [{"uid": m["uid"], "from": re.sub(r"\s*<[^>]+>", "", m["from"]).strip('" ') or m["from"],
                  "subject": m["subject"], "kurz": cache[m["uid"]]["kurz"]}
                 for m in unread if cache.get(m["uid"], {}).get("wichtig")]
    svc.store.set("mail_important", {"ts": svc.now().isoformat(), "list": important})


ADMIN_MAIL_KEY = "admin_gmail"  # Postfach des Besitzers, in der App verbunden (Passwort verschlüsselt)


ADMIN_SVC_KEY = "admin_services"  # Dienste des Besitzers, in der App verbunden (Passwörter verschlüsselt)
ADMIN_SVC_SECRET = {"kalender": "password", "stundenplan": "password", "licht": "key", "absender": "password"}
SMTP_PORTS = (465, 587, 2525, 25)


def smtp_check(host: str, port: int, user: str, password: str) -> None:
    """Nur anmelden (nichts senden) – prüft die Zugangsdaten des Mail-Dienstes."""
    import smtplib
    import ssl
    ctx_ = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20, context=ctx_) as s:
            s.login(user, password)
    else:
        with smtplib.SMTP(host, port, timeout=20) as s:
            s.starttls(context=ctx_)
            s.login(user, password)


def smtp_send(host: str, port: int, user: str, password: str, msg) -> None:
    import smtplib
    import ssl
    ctx_ = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=30, context=ctx_) as s:
            s.login(user, password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.starttls(context=ctx_)
            s.login(user, password)
            s.send_message(msg)


def app_sender(root: Services) -> dict | None:
    """In der App eingerichteter Absender für App-Mails (z. B. noreply@… über Brevo) – sonst None."""
    from .tenants import unseal
    a = (root.store.get(ADMIN_SVC_KEY) or {}).get("absender")
    if not a:
        return None
    pw = unseal(root.settings.data_dir, a.get("password", ""))
    return a | {"password": pw} if pw else None
_ENV_DEFAULTS: dict[int, object] = {}  # ursprüngliche Einstellungen aus der .env (zum Zurückfallen beim Trennen)


def apply_admin_services(root: Services) -> None:
    """In der App verbundene Dienste des Besitzers übernehmen – sie haben Vorrang vor der .env.
    Läuft nur beim Start und nach einer Änderung (keine Dauerlast)."""
    from .tenants import unseal
    base = _ENV_DEFAULTS.setdefault(id(root), root.settings)
    a = root.store.get(ADMIN_SVC_KEY) or {}
    sec = lambda k: unseal(root.settings.data_dir, (a.get(k) or {}).get(ADMIN_SVC_SECRET[k], ""))  # noqa: E731
    ch: dict = {}
    if (k := a.get("kalender")) and sec("kalender"):
        ch |= {"icloud_user": k["user"], "icloud_app_password": sec("kalender"), "icloud_calendar": k.get("calendar", "")}
    if (u := a.get("stundenplan")) and sec("stundenplan"):
        ch |= {"untis_server": u["server"], "untis_school": u["school"], "untis_user": u["user"],
               "untis_password": sec("stundenplan")}
    if a.get("licht") and sec("licht"):
        ch["govee_api_key"] = sec("licht")
    if o := a.get("ort"):
        ch |= {"home_city": o.get("city") or base.home_city, "home_stop": o.get("stop", ""),
               "school_stop": o.get("school_stop", "")}
    st = dataclasses.replace(base, **ch)
    old = root.settings
    root.settings = st
    if (st.icloud_user, st.icloud_app_password, st.icloud_calendar) != (old.icloud_user, old.icloud_app_password,
                                                                       old.icloud_calendar):
        root.calendar = ICloudCalendar(st.icloud_user, st.icloud_app_password, st.icloud_calendar, st.tz)
    if (st.untis_server, st.untis_school, st.untis_user, st.untis_password) != (
            old.untis_server, old.untis_school, old.untis_user, old.untis_password):
        root.untis = Untis(st.untis_server, st.untis_school, st.untis_user, st.untis_password, st.tz)
    if st.govee_api_key != old.govee_api_key:
        root.govee.api_key, root.govee._devices = st.govee_api_key, None  # gleiche Verbindung weiterverwenden
    if st.home_city != old.home_city:
        root.weather = Weather(st.home_city, st.tz_name, root.store)


def admin_services_view(root: Services) -> dict:
    """Stand der Admin-Dienste für die App (nie Passwörter)."""
    a = root.store.get(ADMIN_SVC_KEY) or {}
    s = root.settings
    pub = lambda k: {f: v for f, v in (a.get(k) or {}).items() if f not in ("password", "key")}  # noqa: E731
    return {
        "email": {"on": root.gmail.configured, "app": bool(root.store.get(ADMIN_MAIL_KEY)), "user": root.gmail.user},
        "kalender": {"on": root.calendar.configured, "app": "kalender" in a, **pub("kalender")},
        "stundenplan": {"on": root.untis.configured, "app": "stundenplan" in a, **pub("stundenplan")},
        "licht": {"on": root.govee.configured, "app": "licht" in a, **pub("licht")},
        "absender": {"on": "absender" in a, "app": "absender" in a, **pub("absender")},
        "ort": {"on": bool(s.home_city), "app": "ort" in a, "city": s.home_city, "stop": s.home_stop,
                "school_stop": s.school_stop},
    }


def migrate_root_secrets(root: Services) -> None:
    """Geheimnisse des Besitzers (PayPal, Gemini-Schlüssel, Postfach) einmalig auf den eigenen Schlüssel umstellen."""
    from . import aikey, paypal
    from .tenants import reseal
    from . import openai_ai
    for key, field in ((paypal.KEY, "secret"), (aikey.KEY, "key"), (openai_ai.KEY, "key"), (ADMIN_MAIL_KEY, "password")):
        c = root.store.get(key)
        if isinstance(c, dict):
            new = reseal(root.settings.data_dir, c.get(field) or "")
            if new:
                c[field] = new
                root.store.set(key, c)
    a = root.store.get(ADMIN_SVC_KEY) or {}
    changed = False
    for k, field in ADMIN_SVC_SECRET.items():
        if isinstance(a.get(k), dict) and (new := reseal(root.settings.data_dir, a[k].get(field) or "")):
            a[k][field], changed = new, True
    if changed:
        root.store.set(ADMIN_SVC_KEY, a)


def apply_admin_mail(root: Services) -> None:
    """In der App verbundenes Postfach des Besitzers nutzen (hat Vorrang vor GMAIL_USER in der .env)."""
    from .tenants import unseal
    m = root.store.get(ADMIN_MAIL_KEY) or {}
    if m.get("user"):
        pw = unseal(root.settings.data_dir, m.get("password", ""))
        if pw:
            root.gmail = Gmail(m["user"], pw)


def important_mails(svc: Services, max_age: int = 600) -> dict | None:
    """Liefert sofort den letzten Stand; ist er älter als 10 Min., wird im Hintergrund neu sortiert."""
    if not svc.gmail.configured:
        return None
    cur = svc.store.get("mail_important") or {}
    stale = not cur or (svc.now() - datetime.fromisoformat(cur["ts"])).total_seconds() > max_age
    running = _mail_tasks.get(svc.settings.data_dir)
    if stale and (running is None or running.done()):
        async def run():
            try:
                await refresh_mails(svc)
            except Exception:  # noqa: BLE001
                log.warning("E-Mails nicht abrufbar", exc_info=True)
                old = svc.store.get("mail_important") or {}
                svc.store.set("mail_important", {"ts": svc.now().isoformat(), "list": old.get("list", []),
                                                 "error": True})
        _mail_tasks[svc.settings.data_dir] = asyncio.create_task(run())
    return {"list": cur.get("list", []), "pending": not cur, "error": bool(cur.get("error"))}


def _todo_json(t: dict) -> dict:
    kind = t.get("kind")
    text = t["text"].removeprefix("📝 ").removeprefix("🗒️ ").removeprefix("🎯 ")
    return {"id": t["id"], "text": text, "due": t.get("due"), "time": t.get("due_time"), "kind": kind or "todo",
            "done": bool(t.get("done"))}


def todos_data(svc: Services) -> dict:
    """Tagesliste: alles Offene bis heute (Altes rutscht mit) + heute Erledigtes; Erledigtes früherer Tage = Verlauf."""
    now = svc.now()
    today = now.date().isoformat()
    cols = "id, text, due, due_time, kind, done, done_at"
    open_ = [dict(r) for r in svc.store.query(
        f"SELECT {cols} FROM todos WHERE done = 0 ORDER BY due IS NULL, due, due_time IS NULL, due_time, id")]
    done = [dict(r) for r in svc.store.query(
        f"SELECT {cols} FROM todos WHERE done = 1 AND done_at IS NOT NULL ORDER BY done_at DESC LIMIT 400")]
    today_done, past = [], {}
    for t in done:
        try:
            d = datetime.fromisoformat(t["done_at"]).astimezone(svc.settings.tz).date()
        except ValueError:
            continue
        if d.isoformat() == today:
            today_done.append(t)
        elif (now.date() - d).days <= 30:
            past.setdefault(d.isoformat(), []).append(_todo_json(t))
    return {
        "today": [_todo_json(t) for t in open_ if not t["due"] or t["due"] <= today] + [_todo_json(t) for t in today_done],
        "later": [_todo_json(t) for t in open_ if t["due"] and t["due"] > today],
        "history": [{"day": k, "items": v} for k, v in sorted(past.items(), reverse=True)],
    }


SHORTCUTS = [("fokus", "Fokus-An / Fokus-Aus", "/api/focus/state"), ("wecker", "Wecker-Sync", "/api/alarm"),
             ("zuhause", "Zuhause angekommen", "/api/arrived"), ("verlassen", "Zuhause verlassen", "/api/left"),
             ("ha", "HA-Sync", "/api/notes"),
             ("screen", "Bildschirmzeit (App geöffnet)", "/api/screen"),
             ("screen_zu", "Bildschirmzeit (App geschlossen)", "/api/screen")]


async def setup_data(svc: Services) -> dict:
    from .jobs import focus_switch_times
    from .status import setup_checks
    base, tok = svc.settings.base_url, svc.settings.focus_token
    links = {}
    for key, name, path in SHORTCUTS:
        extra = {"screen": "&e=auf&app=", "screen_zu": "&e=zu&app="}.get(key, "")
        links[key] = {"name": name, "url": f"{base}{path}?token={tok}{extra}" if base and tok else None,
                      "seen": svc.store.get(f"shortcut_seen:{key.split('_')[0]}")}
    try:
        times = await focus_switch_times(svc)
    except Exception:  # noqa: BLE001
        times = {}
    return {"links": links, "focus_times": times, "checks": setup_checks(svc),
            "school_alarm": alarm.prefs(svc), "app_url": f"{base}/app/" if base else None}


async def run_action(svc: Services, action: str, arg: str | None, due: str | None = None) -> str:
    if action == "light":
        if arg in ("an", "aus"):
            names = await svc.govee.control(None, arg == "an")
            return f"💡 {', '.join(names)}: {arg}"
        if arg and arg.isdigit():
            names = await svc.govee.control(None, True, int(arg))
            return f"💡 Helligkeit {arg} %"
        names = await svc.govee.control(None, True, None, arg)
        return f"💡 {arg}"
    if action == "scene":
        res = await lights.apply_scene(svc, arg or "")
        return res.get("error") or f"💡 Szene {arg}"
    if action == "goodnight":
        return await lights.goodnight_now(svc)
    if action == "pomodoro":
        if arg == "stop":
            lights.stop_pomodoro(svc)
            return "⏹️ Fokus-Timer gestoppt"
        await lights.start_pomodoro(svc)
        return "🍅 Fokus-Timer läuft (4× 25 Min)"
    if action == "todo_add":
        text = (arg or "").strip()[:300]
        if not text:
            raise HTTPException(400, "Bitte einen Text eingeben")
        d = str(due or "")[:10]
        try:
            d = date.fromisoformat(d).isoformat() if d else None
        except ValueError:
            d = None
        svc.store.add_todo(text, d)
        return "✅ Hinzugefügt"
    if action == "todo_undo":
        svc.store.execute("UPDATE todos SET done = 0, done_at = NULL WHERE id = ?", (int(arg or 0),))
        return "↩️ Wieder offen"
    if action == "todo_delete":
        svc.store.execute("DELETE FROM todos WHERE id = ?", (int(arg or 0),))
        return "🗑️ Gelöscht"
    if action == "lights_toggle":
        on = arg == "an"
        await svc.govee.control(None, on)
        return "💡 Licht an" if on else "⚫ Licht aus"
    if action == "todo_done":
        ok = svc.store.complete_todo(int(arg or 0))
        return "✅ Erledigt" if ok else "War schon erledigt"
    raise HTTPException(400, "Unbekannte Aktion")


# --- Routen -------------------------------------------------------------------------------------------
INVITE_DAYS = 7
GUEST_ACTIONS = {"todo_add", "todo_undo", "todo_delete", "todo_done"}


def _pw_ok(pw: str) -> bool:
    return len(pw) >= 8 and not pw.isdigit() and not pw.isalpha()


def create_invite(root: Services, note: str = "") -> str:
    """Einladungscode für ein neues Konto (7 Tage gültig, nur einmal nutzbar). note = für wen (nur für den Admin)."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(2))
    inv = {k: v for k, v in (root.store.get("app_invites") or {}).items()
           if datetime.fromisoformat(v["expires"]) > root.now()}
    inv[_h(code)] = {"expires": (root.now() + timedelta(days=INVITE_DAYS)).isoformat(),
                     "created": root.now().isoformat(), "note": note.strip()[:60]}
    root.store.set("app_invites", inv)
    return code


def use_invite(root: Services, code: str) -> dict | None:
    """Löst einen Code ein: gibt die Einladung zurück (oder None, wenn ungültig/abgelaufen)."""
    code = re.sub(r"[^A-Z0-9]", "", code.upper())
    code = f"{code[:4]}-{code[4:8]}" if len(code) == 8 else code
    inv = root.store.get("app_invites") or {}
    e = inv.pop(_h(code), None)
    if not e or datetime.fromisoformat(e["expires"]) < root.now():
        return None
    root.store.set("app_invites", inv)
    return e


def token_user(root: Services, token: str) -> int | None:
    """Zu welchem App-Konto gehört dieser Kurzbefehl-Link?"""
    if not token or len(token) < 20:
        return None
    rows = root.store.query("SELECT user_id FROM app_tokens WHERE token_hash = ?", (_h(token),))
    return rows[0]["user_id"] if rows else None


def guest_token(root: Services, uid: int, svc: Services, reset: bool = False) -> str:
    """Eigener, geheimer Kurzbefehl-Link eines App-Kontos (steht nur in dessen Tresor, hier nur als Hash)."""
    tok = svc.store.get("shortcut_token")
    if tok and not reset:
        return tok
    root.store.execute("DELETE FROM app_tokens WHERE user_id = ?", (uid,))
    tok = secrets.token_urlsafe(24)
    root.store.execute("INSERT INTO app_tokens(token_hash, user_id) VALUES(?, ?)", (_h(tok), uid))
    svc.store.set("shortcut_token", tok)
    return tok


FEEDBACK_KINDS = {"idee": "💡 Verbesserungsvorschlag", "fehler": "🐞 Fehler", "frage": "❓ Frage",
                  "sonstiges": "💬 Sonstiges", "einrichtung": "🛠️ Individuelle Einrichtung"}
PREMIUM_ONLY_KINDS = {"einrichtung"}   # Wünsche, die die App noch nicht selbst verknüpfen kann – nur Premium
PRIORITY_REPLY_MIN = 30                # Ziel-Antwortzeit für Premium-Anfragen
LOGIN_MAX = 5        # falsche Passwörter pro Konto, dann warten
LOGIN_WAIT = 900     # … so viele Sekunden (15 Minuten)
LOGIN_IP_MAX = 50    # falsche Passwörter pro Adresse in 15 Minuten (verschiedene Konten)
CODE_TRIES = 8       # Eingabeversuche pro E-Mail-Code
CODES_PER_HOUR = 10  # Bestätigungs-/Anmelde-Codes per E-Mail pro Stunde und Adresse
MAIL_RESEND_SEC = 30 # Bestätigungs-E-Mail erneut senden frühestens nach … Sekunden
CODE_MIN = 15                           # E-Mail-Codes gelten so viele Minuten
PRIORITY_REMIND_MIN = 20               # nach so vielen Minuten ohne Antwort: Erinnerung an den Admin
FEEDBACK_MAX_FILES = 5
FEEDBACK_MAX_BYTES = 8_000_000
FEEDBACK_PER_DAY = 10
IMAGE_SIGS = ((b"\xff\xd8\xff", "jpg", "image/jpeg"), (b"\x89PNG", "png", "image/png"),
              (b"RIFF", "webp", "image/webp"))


def feedback_dir(root: Services, fid: int) -> str:
    return os.path.join(root.settings.data_dir, "feedback", str(int(fid)))


def image_kind(data: bytes) -> tuple[str, str] | None:
    for sig, ext, mime in IMAGE_SIGS:
        if data.startswith(sig) and (ext != "webp" or data[8:12] == b"WEBP"):
            return ext, mime
    if data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc"):
        return "heic", "image/heic"
    return None


def forget_user(root: Services, uid: int) -> None:
    import shutil
    try:
        from . import quiz
        quiz.forget(root.store, uid)
        paused = root.store.get(PAUSED_KEY) or {}
        if paused.pop(str(uid), None):
            root.store.set(PAUSED_KEY, paused)
    except Exception:  # noqa: BLE001
        pass
    try:
        for r in root.store.query("SELECT id FROM app_feedback WHERE user_id = ?", (uid,)):
            shutil.rmtree(feedback_dir(root, r["id"]), ignore_errors=True)
        root.store.execute("DELETE FROM app_feedback WHERE user_id = ?", (uid,))
    except Exception:  # noqa: BLE001 – Tabelle gibt es (noch) nicht
        pass
    root.store.execute("DELETE FROM app_sessions WHERE user_id = ?", (uid,))
    root.store.execute("DELETE FROM app_tokens WHERE user_id = ?", (uid,))
    root.store.execute("DELETE FROM app_users WHERE id = ?", (uid,))
    keys = root.store.get("passkeys") or {}  # Passkeys, bekannte Geräte, 2FA-Einstellung mitlöschen
    if any(v.get("uid") == uid for v in keys.values()):
        root.store.set("passkeys", {k: v for k, v in keys.items() if v.get("uid") != uid})
    for k in ("known_devs", "twofa_off"):
        d = root.store.get(k) or {}
        if d.pop(str(uid), None) is not None:
            root.store.set(k, d)
    ages = root.store.get(AGES_KEY) or {}
    if ages.pop(str(uid), None) is not None:
        root.store.set(AGES_KEY, ages)


def open_invites(root: Services) -> list[dict]:
    return sorted(({"note": v.get("note", ""), "created": v.get("created"), "expires": v["expires"]}
                   for v in (root.store.get("app_invites") or {}).values()
                   if datetime.fromisoformat(v["expires"]) > root.now()), key=lambda x: x["expires"])


SAVER_KEY = "guest_saver"  # Gemini-Sparmodus für alle Konten inkl. Admin (Standard: an)
FREE_UPGRADE_KEY = "free_upgrades"  # vor dem Start: Pro/Premium ohne Zahlung freischalten (Standard: an)
FREE_UNTIL = "2099-12-31"
FREE_ID_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
MAIL_SEND = None  # Tests setzen hier eine Ersatzfunktion; sonst Versand über das verbundene Gmail-Postfach


def new_free_id() -> str:
    part = lambda: "".join(secrets.choice(FREE_ID_CHARS) for _ in range(4))  # noqa: E731
    return f"YPA-{part()}-{part()}"
BROADCAST_PREFIX = "📢 *Mitteilung vom Admin*\n\n"


def admin_overview(root: Services) -> dict:
    """Nur Verwaltungsdaten (Name, E-Mail, Datum, wie erstellt, zuletzt aktiv) – nie Inhalte aus den Tresoren."""
    from . import aicost
    rows = root.store.query("SELECT id, name, email, created, via, folder FROM app_users WHERE folder IS NOT NULL "
                            "AND status IS NULL AND test IS NULL ORDER BY created DESC")
    use = aicost.per_user(root.store, root.now().strftime("%Y-%m"))
    paused = root.store.get(PAUSED_KEY) or {}
    seen = {r["user_id"]: r for r in root.store.query(
        "SELECT user_id, MAX(last_seen) AS last_seen, COUNT(*) AS devices FROM app_sessions GROUP BY user_id")}
    users = [{**r, "via": r["via"] or "Einladungscode", "last_seen": (seen.get(r["id"]) or {}).get("last_seen"),
              "devices": (seen.get(r["id"]) or {}).get("devices", 0),
              "use": use.get(r["folder"], {"calls": 0, "eur": 0.0}), "paused": str(r["id"]) in paused} for r in rows]
    for u in users:
        u.pop("folder", None)
    week = (root.now() - timedelta(days=7)).isoformat()
    return {"count": len(users), "active_week": sum(1 for u in users if (u["last_seen"] or "") >= week),
            "users": users, "invites": open_invites(root), "pending": pending_users(root)}


PENDING_MAX = 30          # so viele offene Anfragen gleichzeitig (Schutz vor Spam)
PENDING = "wartet"
PAUSED_KEY = "paused_users"  # {uid: Zeitpunkt} – vom Admin pausierte Konten (kommen nicht in die App)
PAUSED_MSG = "⏸️ Dein Konto ist gerade pausiert. Bei Fragen melde dich beim Admin."
PAUSE_ALLOWED = {"/app/api/me", "/app/api/logout", "/app/api/account/delete", "/app/api/account/export",
                 "/app/api/account/export.zip"}
REJECTED_KEY = "app_rejected"
REJECTED_MAILS_KEY = "app_rejected_mails"  # {Hash der E-Mail: {"at", "pw"}} – 7 Tage: abgelehnt -> klare Meldung beim Anmelden
# Gesperrte Premium-Konten (nicht bezahlt) dürfen nur noch das hier: Status sehen, abmelden, Zahlung anfragen,
# eigene Daten herunterladen und das Konto löschen.
LOCK_ALLOWED = {"/app/api/me", "/app/api/logout", "/app/api/data_ack", "/app/api/premium/request", "/app/api/account/delete",
                "/app/api/account/export", "/app/api/account/export.zip", "/app/api/account", "/app/api/pay/config", "/app/api/pay/consent",
                "/app/api/pay/confirm", "/app/api/pay/cancel", "/app/api/usage", "/app/api/pay/methods",
                "/app/api/pay/methods/setup", "/app/api/pay/methods/save", "/app/api/pay/methods/check",
                "/app/api/pay/methods/default", "/app/api/pay/methods/delete", "/app/api/pay/buy",
                "/app/api/pay/parent"}
METHODS_KEY = "pay_methods"     # {Ordner: [{"id", "type", "brand", "last4", "expiry", "email", "ok", "checked", "default"}]}
PAY_CUSTOMERS_KEY = "pay_customers"   # {Ordner: PayPal-Kunden-ID}
YEAR_REMIND_DAYS = 14          # so viele Tage vor dem Ende eines Jahresabos wird erinnert
BILLING_RETRIES = 3             # so viele Tage hintereinander wird eine fällige Monatszahlung versucht
CONSENTS_KEY = "pay_consents"   # Nachweis der Zustimmungen (Zeit, Text-Version) je Konto
CONSENT_TEXTS = {
    "agb": "Ich habe die AGB gelesen und stimme ihnen zu.",
    "waiver": ("Ich verlange ausdrücklich, dass das gewählte Paket (YPA Premium bzw. Pro) sofort nach der Zahlung – "
               "bei einer Bestellung im Gratis-Test mit dessen Ende – beginnt. Mir ist bekannt, dass "
               "mein Widerrufsrecht damit erlischt bzw. ich bei einem Widerruf Wertersatz für die bereits genutzte "
               "Zeit zahle."),
    "adult": "Ich bin volljährig (mindestens 18 Jahre alt).",
}
CONSENT_YEAR = ("Jahresabo: Ich zahle 12 Monate im Voraus. Nach Ablauf der Widerrufsfrist gibt es kein Geld zurück, "
                "auch nicht bei Kündigung. Das Abo endet nach 12 Monaten von selbst.")
PARENT_CONSENT = "Ich bin volljährig und erziehungsberechtigt für das Kind, für das ich dieses Abo abschließe."
PARENT_PAY_KEY = "parent_pay"   # {Hash des Links: {"uid", "plan", "email", "created"}} – Eltern bezahlen fürs Kind
PARENT_PAY_DAYS = 7
# Bekannte Wegwerf-Adressen: als Eltern-Adresse nicht erlaubt (kostenlose, kleine Liste – Endungen reichen)
DISPOSABLE_DOMAINS = {
    "mailinator.com", "yopmail.com", "yopmail.fr", "guerrillamail.com", "guerrillamail.de", "sharklasers.com",
    "grr.la", "10minutemail.com", "10minutemail.de", "temp-mail.org", "tempmail.com", "tempmail.de", "tempmail.net",
    "temp-mail.io", "tempmailo.com", "throwawaymail.com", "trashmail.com", "trashmail.de", "trash-mail.com",
    "trash-mail.de", "wegwerfmail.de", "wegwerfemail.de", "wegwerf-email.de", "einrot.com", "byom.de",
    "spambog.com", "spambog.de", "getnada.com", "nada.email", "maildrop.cc", "dispostable.com", "fakeinbox.com",
    "emailondeck.com", "mohmal.com", "minuteinbox.com", "mytemp.email", "tempr.email", "discard.email",
    "mailnesia.com", "mintemail.com", "mailcatch.com", "spamgourmet.com", "burnermail.io", "inboxkitten.com",
    "emailfake.com", "fakemail.net", "luxusmail.org", "muellmail.com", "muell.email", "temporary-mail.net",
    "33mail.com", "anonaddy.me", "tmail.ws", "tmpmail.org", "tmpmail.net", "1secmail.com", "1secmail.org",
    "1secmail.net", "mail.tm", "mail.gw", "dropmail.me", "spam4.me", "linshiyouxiang.net",
}
CONSENT_MAX_AGE = timedelta(hours=2)
AGES_KEY = "app_ages"           # {uid: {"birth": JJJJ-MM-TT, "parent": {...}|None, "ptok": Hash}}
AGE_ALLOWED = {"/app/api/me", "/app/api/logout", "/app/api/data_ack", "/app/api/account/birth", "/app/api/parent/link",
               "/app/api/account/delete", "/app/api/account/export", "/app/api/account/export.zip", "/app/api/account"}
CANCEL_REQ_KEY = "cancel_requests"   # Kündigungen über die öffentliche Seite (Nachweis)
WITHDRAW_REQ_KEY = "withdraw_requests"   # Widerrufe über /widerrufen (Nachweis)
TTS_CACHE_MAX = 10  # zuletzt vorgelesene Nachrichten je Konto (im Arbeitsspeicher)


class SpeakLimit(Exception):
    pass


async def tts_wav(svc, text: str, v: str | None = None, count: bool = True) -> bytes:
    """Text -> WAV (eigene Stimme), mit Zwischenspeicher. count: zählt (nach Erfolg) aufs Tageslimit."""
    from . import premium, voice
    v = v or voice.settings(svc).get("voice") or svc.settings.gemini_tts_voice
    cache = getattr(svc, "_tts_cache", None)
    if cache is None:
        cache = svc._tts_cache = {}
    ck = hashlib.sha256(f"{v}|{text}".encode()).hexdigest()
    if ck in cache:
        cache[ck] = cache.pop(ck)
        return cache[ck]
    if count and not premium.speak_allowed(svc):
        raise SpeakLimit()
    if svc.llm is None:
        raise RuntimeError("keine KI")
    pcm = await svc.llm.speak(text, v)
    if count:
        premium.speak_used(svc)
    wav = voice.pcm_to_wav(pcm)
    cache[ck] = wav
    while len(cache) > TTS_CACHE_MAX:
        cache.pop(next(iter(cache)))
    return wav


def talk_parts(text: str) -> list[str]:
    """Gesprächsmodus: erster Satz extra (kommt schneller), Rest danach – kurze Antworten bleiben am Stück."""
    t = re.sub(r"\s+", " ", text).strip()
    m = re.match(r"^.{20,200}?[.!?…](?=\s|$)", t)
    if not m or len(t) - m.end() < 60:
        return [t] if t else []
    return [m.group(0), t[m.end():].strip()]
INACTIVE_WARN_KEY = "inactive_warned"


def years_old(birth: str, today: date) -> int:
    b = date.fromisoformat(birth)
    return today.year - b.year - ((today.month, today.day) < (b.month, b.day))


MAIL_PIN_KEY = "mail_pinned"   # selbst als wichtig markierte Mails {uid: {from, subject, date}}
_inbox_cache: dict[str, tuple[float, list, str]] = {}  # Postfach-Liste kurz merken (schont Gmail und Server)
MAIL_DONE_KEY = "mail_done"   # abgehakte wichtige Mails (UIDs) je Tresor
BDAY_KEY = "birthday_greeted"  # Jahr, in dem schon gratuliert wurde


def is_birthday(root: Services, uid: int, today: date) -> int | None:
    """Neues Alter, wenn heute Geburtstag ist (29.02. wird in Nicht-Schaltjahren am 28.02. gefeiert)."""
    b = age_rec(root, uid).get("birth")
    if not b:
        return None
    bd = date.fromisoformat(b)
    m, d = bd.month, bd.day
    if (m, d) == (2, 29):
        import calendar as _cal
        if not _cal.isleap(today.year):
            d = 28
    return today.year - bd.year if (today.month, today.day) == (m, d) else None


def birthday_text(name: str, age: int) -> str:
    first = (name or "").split(" ")[0]
    return (f"🎉🎂 *Alles Gute zum {age}. Geburtstag{', ' + first if first else ''}!*\n"
            "Ich wünsche dir einen richtig schönen Tag – lass dich feiern! 🥳")


def birthday_greet(root: Services, svc: Services, uid: int) -> dict | None:
    """Für „Heute“: Glückwunsch anzeigen und einmal im Jahr auch in den Chat schreiben."""
    today = root.now().date()
    age = is_birthday(root, uid, today)
    if age is None:
        return None
    rows = root.store.query("SELECT name FROM app_users WHERE id = ?", (uid,))
    name = rows[0]["name"] if rows else ""
    if svc.store.get(BDAY_KEY) != today.year:
        svc.store.set(BDAY_KEY, today.year)
        svc.store.note("mitteilungen", birthday_text(name, age))
    return {"name": (name or "").split(" ")[0], "age": age}


async def birthday_tick(root: Services, svc: Services, uid: int, now: datetime) -> None:
    """Ab 8 Uhr einmal gratulieren – als Chat-Nachricht mit Mitteilung aufs Handy."""
    if now.hour < 8 or svc.store.get(BDAY_KEY) == now.year:
        return
    age = is_birthday(root, uid, now.date())
    if age is None:
        return
    rows = root.store.query("SELECT name FROM app_users WHERE id = ?", (uid,))
    svc.store.set(BDAY_KEY, now.year)
    await svc.wa.send(birthday_text(rows[0]["name"] if rows else "", age))


def age_rec(root: Services, uid: int) -> dict:
    return (root.store.get(AGES_KEY) or {}).get(str(uid)) or {}


def age_status(root: Services, uid: int) -> dict:
    from .legal import ADULT_AGE, PARENT_AGE
    r = age_rec(root, uid)
    if not r.get("birth"):
        return {"birth_missing": True, "needs_parent": False, "adult": False, "age": None}
    a = years_old(r["birth"], root.now().date())
    from .legal import MIN_AGE
    return {"birth_missing": False, "age": a, "adult": a >= ADULT_AGE, "too_young": a < MIN_AGE,
            "needs_parent": a < PARENT_AGE and not r.get("parent") and a >= MIN_AGE}


def parse_birth(v: str, today: date) -> str:
    from .legal import MIN_AGE
    try:
        b = date.fromisoformat(str(v or "")[:10])
    except ValueError:
        raise HTTPException(400, "Bitte gib dein Geburtsdatum ein.") from None
    if b > today or b.year < today.year - 110:
        raise HTTPException(400, "Bitte prüfe dein Geburtsdatum.")
    if years_old(b.isoformat(), today) < MIN_AGE:
        raise HTTPException(400, f"YPA kann man ab {MIN_AGE} Jahren nutzen.")
    return b.isoformat()


def set_age(root: Services, uid: int, **kw) -> dict:
    allr = root.store.get(AGES_KEY) or {}
    r = allr.get(str(uid)) or {}
    r.update(kw)
    allr[str(uid)] = r
    root.store.set(AGES_KEY, allr)
    return r


def pending_users(root: Services) -> list[dict]:
    from . import quiz
    rows = root.store.query("SELECT id, name, email, created FROM app_users WHERE status = ? ORDER BY created",
                            (PENDING,))
    return quiz_info(root, rows, quiz.is_open(root.store))


def recent_users(root: Services, days: int = 14) -> list[dict]:
    """Neu angemeldete, schon freigeschaltete Konten (neueste zuerst) – mit Umfrage-Infos."""
    since = (root.now() - timedelta(days=days)).isoformat()
    rows = root.store.query("SELECT id, name, email, created FROM app_users WHERE status IS NULL AND created >= ? AND COALESCE(email, '') != '' "
                            "ORDER BY created DESC LIMIT 50", (since,))
    return quiz_info(root, rows, False)


def quiz_info(root: Services, rows: list[dict], is_open: bool) -> list[dict]:
    from . import quiz
    for r in rows:  # Kauf-Wert + Empfehlung aus der Kennenlern-Umfrage
        q = quiz.get(root.store, r["id"])
        r["score"] = q["score"] if q else None
        r["plan"] = quiz.PLAN_NAMES.get(q["plan"]) if q else None
        r["payer"] = quiz.PAYER.get((q["a"] if q else {}).get("zahlt", "")) if q else None
        r["source"] = quiz.SOURCES.get((q["a"] if q else {}).get("quelle", "")) if q else None
        r["auto_at"] = quiz.auto_at(q, r["created"]).isoformat() if is_open else None
    return rows


YPA_CSS = '.ypa-logo{line-height:1.1;margin:14px 0 6px}.ypa{position:relative;display:inline-block;font-size:46px;font-weight:800;letter-spacing:3px;background:linear-gradient(135deg,#9fd4ff,#2f8bff 50%,#1557c9);-webkit-background-clip:text;background-clip:text;color:transparent;filter:drop-shadow(0 2px 10px rgba(47,139,255,.35))}.ypa .sp,.ypa-full b::after{content:"";position:absolute;background:#6fb8ff;filter:drop-shadow(0 0 4px #2f8bff);clip-path:polygon(50% 0,62% 38%,100% 50%,62% 62%,50% 100%,38% 62%,0 50%,38% 38%);animation:twinkle 2.6s ease-in-out infinite}.ypa .s1{width:16px;height:16px;top:-6px;right:-16px}.ypa .s2{width:9px;height:9px;top:16px;right:-24px;animation-delay:.8s}.ypa .s3{width:8px;height:8px;bottom:2px;left:-12px;animation-delay:1.6s}.ypa-full{font-size:20px;font-weight:700;margin-top:10px}.ypa-full b{position:relative;color:#2f8bff;font-weight:800}.ypa-full b::after{width:8px;height:8px;top:-5px;right:-5px;background:#7fc4ff}.ypa-full b:nth-child(2)::after{animation-delay:.9s}.ypa-full b:nth-child(3)::after{animation-delay:1.8s}@keyframes twinkle{0%,100%{transform:scale(1) rotate(0);opacity:1}50%{transform:scale(.6) rotate(20deg);opacity:.55}}@media (prefers-reduced-motion:reduce){.ypa .sp,.ypa-full b::after{animation:none}}'
YPA_LOGO = '<div class="ypa-logo"><div class="ypa">YPA<i class="sp s1"></i><i class="sp s2"></i><i class="sp s3"></i></div><div class="ypa-full"><b>Y</b>our <b>P</b>ersonal <b>A</b>ssistant</div></div>'

INSTALL_CSS = ("body{font-family:-apple-system,system-ui,sans-serif;max-width:30rem;margin:0 auto;padding:28px 20px;"
               "line-height:1.5;background:#f2f2f7;color:#111}@media(prefers-color-scheme:dark){body{background:#000;"
               "color:#f2f2f7}.card{background:#1c1c1e!important}}.card{background:#fff;border-radius:14px;padding:16px 18px;"
               "margin:14px 0}h1{font-size:26px;margin:8px 0 4px}.code{font-size:30px;font-weight:700;letter-spacing:2px;"
               "text-align:center}ol{padding-left:20px;margin:0}li{margin:6px 0}.btn{display:block;text-align:center;"
               "background:#0a84ff;color:#fff;border-radius:12px;padding:14px;font-weight:600;text-decoration:none}"
               ".muted{color:#8e8e93;font-size:14px}a{color:#0a84ff}img{border-radius:18px}" + YPA_CSS)


def install_html(code: str, admin: bool) -> str:
    """Seite zum Teilen: Wie installiere ich die App? (enthält keine persönlichen Daten)"""
    if admin:  # ältere Admin-Links zeigen dieselbe App (Admin-Anmeldung oben links in der App)
        intro = YPA_LOGO + "<p>Eine App für alle – als Admin meldest du dich darin oben links an.</p>"
        last = ("<li><b>Assistent</b> vom Home-Bildschirm öffnen → oben links <b>Als Admin anmelden</b> → "
                "<b>Code anfordern</b>. Der Code wird nur an den Entwickler geschickt.</li>")
        extra = ""
    else:
        intro = (YPA_LOGO + "<p>Dein persönlicher Assistent für "
                 "Chat, To-dos und Erinnerungen.</p>")
        last = ("<li><b>Assistent</b> vom Home-Bildschirm öffnen → <b>Konto erstellen</b> → Vorname, E-Mail und "
                "Passwort eingeben" + (" (der Einladungscode steht schon drin)." if code else
                                       ". Der Admin bestätigt dein Konto, danach geht es los.") + "</li>")
        extra = (f'<div class="card"><div class="muted" style="text-align:center">Dein Einladungscode</div>'
                 f'<div class="code">{code}</div><div class="muted" style="text-align:center">gilt {INVITE_DAYS} Tage, '
                 f'nur für ein Konto</div></div>' if code else "")
        extra += ('<div class="card"><b><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="#2f8bff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align:-3px"><rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg> Deine Daten gehören dir</b><p class="muted" style="margin:6px 0 0">'
                  "Jedes Konto hat einen eigenen, getrennten Speicher. Andere Nutzer können deine Chats, To-dos oder "
                  "Notizen nicht sehen, und die App hat keine Funktion, mit der der Administrator sie liest. Du kannst deine Daten "
                  'jederzeit herunterladen oder dein Konto löschen. <a href="/datenschutz">Datenschutzerklärung</a>'
                  "</p></div>")
    join = f"/app/#join={code}" if code else "/app/"
    name, q = "Assistent", ""
    return f"""<!DOCTYPE html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>YPA installieren</title>
<link rel="apple-touch-icon" href="/app/ypa-180.png"><link rel="manifest" href="/app/manifest.webmanifest{q}">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="{name}"><style>{INSTALL_CSS}</style></head><body>
<img src="/app/ypa-180.png" width="72" height="72" alt="">{intro}{extra}
<div class="card"><b>So installierst du die App</b><ol>
<li>Diese Seite in <b>Safari</b> öffnen (iPhone/iPad) und unten auf <b>„App öffnen“</b> tippen.</li>
<li>Dort auf <b>Teilen</b> <span class="muted">(Quadrat mit Pfeil)</span> tippen.</li>
<li><b>Zum Home-Bildschirm</b> wählen → <b>Hinzufügen</b>. Die App heißt dann <b>{name}</b>.</li>{last}</ol>
<p class="muted" style="margin:10px 0 0">Android: Menü ⋮ → „App installieren“.</p></div>
<a class="btn" href="{join}">App öffnen</a></body></html>"""


# Was die App laden darf: nur eigene Inhalte, dazu PayPal (erst beim Bezahlen). Eingeschleuster Code könnte so
# weder fremde Skripte nachladen noch Daten an fremde Server schicken.
_PP = "https://www.paypal.com https://*.paypal.com https://*.paypalobjects.com"
APP_CSP = ("default-src 'self'; "
           f"script-src 'self' 'unsafe-inline' {_PP}; style-src 'self' 'unsafe-inline'; "
           f"img-src 'self' data: blob: {_PP}; connect-src 'self' {_PP}; frame-src {_PP}; "
           "font-src 'self' data:; media-src 'self' data: blob:; worker-src 'self'; manifest-src 'self'; "
           "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


def client_ip(request: Request) -> str:
    """Echte Adresse des Nutzers. Port 8000 ist nur über Caddy erreichbar → X-Forwarded-For ist vertrauenswürdig."""
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() or (request.client.host if request.client else "?")


def mount(app: FastAPI, root: Services, root_assistant) -> None:
    """root = Besitzer (verwaltet auch die Konten). Jede Anfrage arbeitet nur im Tresor des angemeldeten Nutzers."""
    global _VAPID_DIR
    ensure(root)
    tenants = root.tenants
    _VAPID_DIR = root.settings.data_dir
    from . import aikey, openai_ai
    aikey._ROOT = root
    openai_ai._ROOT = root
    migrate_root_secrets(root)
    try:
        n = root.store.sort_old_into_topics()  # einmalig: alte Bot-Nachrichten in Themen-Chats
        if n:
            log.info("%d alte Bot-Nachrichten in Themen-Chats einsortiert", n)
    except Exception:  # noqa: BLE001
        log.exception("Umsortieren der alten Nachrichten fehlgeschlagen")
    apply_admin_mail(root)
    apply_admin_services(root)

    def user_of(request: Request) -> int:
        tok = request.cookies.get(COOKIE)
        if not tok:
            raise HTTPException(401, "Nicht angemeldet")
        th = _h(tok)
        rows = root.store.query("SELECT s.user_id, s.last_seen, s.view_as, u.status FROM app_sessions s "
                                "JOIN app_users u ON u.id = s.user_id WHERE s.token_hash = ?", (th,))
        if not rows:
            raise HTTPException(401, "Nicht angemeldet")
        now = root.now()
        try:
            seen = datetime.fromisoformat(rows[0]["last_seen"] or "")
        except ValueError:
            seen = now
        if now - seen > SESSION_IDLE:  # 90 Tage nicht benutzt -> abgemeldet (verlorene Geräte)
            root.store.execute("DELETE FROM app_sessions WHERE token_hash = ?", (th,))
            raise HTTPException(401, "Nicht angemeldet")
        if rows[0]["status"] == PENDING:
            raise HTTPException(403, "Dein Konto wartet noch auf die Freigabe durch den Admin.")
        stamp = now.isoformat(timespec="minutes")
        if (rows[0]["last_seen"] or "")[:16] != stamp[:16]:  # höchstens einmal pro Minute schreiben
            root.store.execute("UPDATE app_sessions SET last_seen = ? WHERE token_hash = ?", (stamp, th))
        if rows[0]["view_as"]:
            # Nur der Besitzer darf sich ein Testkonto ansehen – sein eigenes Konto bleibt dabei unverändert
            if rows[0]["user_id"] == owner_id(root) and root.store.query(
                    "SELECT 1 FROM app_users WHERE id = ? AND test IS NOT NULL AND folder IS NOT NULL",
                    (rows[0]["view_as"],)):
                return rows[0]["view_as"]
            root.store.execute("UPDATE app_sessions SET view_as = NULL WHERE token_hash = ?", (th,))
        return rows[0]["user_id"]

    def viewing(request: Request) -> int | None:
        """Testkonto, das der Besitzer auf diesem Gerät gerade ansieht (sonst None)."""
        tok = request.cookies.get(COOKIE)
        if not tok:
            return None
        rows = root.store.query("SELECT user_id, view_as FROM app_sessions WHERE token_hash = ?", (_h(tok),))
        if rows and rows[0]["view_as"] and rows[0]["user_id"] == owner_id(root):
            return rows[0]["view_as"]
        return None

    def ctx(request: Request):
        """(Nutzer-ID, Dienste seines Tresors, sein Assistent) – nie die eines anderen Nutzers."""
        uid = user_of(request)
        from .errors import CURRENT_USER
        CURRENT_USER.set(uid)
        if tenants is None:
            return uid, root, root_assistant
        svc, assistant = tenants.get(uid)
        ensure(svc)
        if svc.guest and request.url.path not in AGE_ALLOWED:
            st = age_status(root, uid)
            if st["birth_missing"]:
                raise HTTPException(428, "Bitte gib einmal dein Geburtsdatum ein.")
            if st.get("too_young"):
                raise HTTPException(423, "YPA ist jetzt ab 16 – dein Konto ruht bis zu deinem 16. Geburtstag.")
            if st["needs_parent"]:
                raise HTTPException(423, "Dein Konto wartet auf die Zustimmung deiner Eltern.")
        if svc.guest and request.url.path not in PAUSE_ALLOWED and str(uid) in (root.store.get(PAUSED_KEY) or {}):
            raise HTTPException(403, PAUSED_MSG)
        from .tenants import LOCK_MSG, premium_locked
        if request.url.path not in LOCK_ALLOWED and premium_locked(root, svc):
            raise HTTPException(402, LOCK_MSG)
        return uid, svc, assistant

    def owner_only(svc: Services) -> None:
        if svc.guest:
            raise HTTPException(403, "Nur für den Besitzer")

    # Statische Teile (ohne Login, enthalten keine Daten)
    @app.get("/", include_in_schema=False)
    async def root_redirect():
        return Response(status_code=307, headers={"Location": "/app/"})

    @app.get("/app", include_in_schema=False)
    async def app_redirect():
        return Response(status_code=307, headers={"Location": "/app/"})

    @app.get("/app/", include_in_schema=False)
    async def app_index():
        return FileResponse(os.path.join(WEB_DIR, "index.html"), headers={"Cache-Control": "no-cache",
                                                                         "Content-Security-Policy": APP_CSP})

    @app.get("/app/sw.js", include_in_schema=False)
    async def app_sw():
        return FileResponse(os.path.join(WEB_DIR, "sw.js"), media_type="text/javascript",
                            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/app/"})

    @app.get("/app/talk-worklet.js", include_in_schema=False)
    async def app_talk_worklet():
        return FileResponse(os.path.join(WEB_DIR, "talk-worklet.js"), media_type="text/javascript",
                            headers={"Cache-Control": "no-cache"})

    @app.get("/app/manifest.webmanifest", include_in_schema=False)
    async def app_manifest(admin: int = 0, icon: str = ""):
        icon = icon if icon in ICON_VARIANTS else ""
        if not admin and not icon:
            return FileResponse(os.path.join(WEB_DIR, "manifest.webmanifest"), media_type="application/manifest+json")
        import json as _json
        with open(os.path.join(WEB_DIR, "manifest.webmanifest"), encoding="utf-8") as f:
            m = _json.load(f)
        if admin:  # Früher eigene Admin-App: jetzt dieselbe App wie für alle (alte Home-Bildschirm-Symbole laufen weiter)
            m.update({"start_url": "/app/?admin=1"})
        if icon:  # Premium (Gold) / Pro (Silber): eigenes App-Symbol beim Hinzufügen zum Home-Bildschirm
            for i in m.get("icons", []):
                i["src"] = i["src"] + f"?v={icon}"
            m["start_url"] = m["start_url"] + ("&" if "?" in m["start_url"] else "?") + f"icon={icon}"
        return JSONResponse(m, media_type="application/manifest+json")

    @app.get("/app/ypa-{size}.png", include_in_schema=False)
    async def app_icon(size: int, v: str = ""):
        if size not in (180, 192, 512):
            raise HTTPException(404)
        name = f"{ICON}-{v}" if v in ICON_VARIANTS else ICON
        return FileResponse(os.path.join(WEB_DIR, "icons", f"{name}-{size}.png"), media_type="image/png",
                            headers={"Cache-Control": "no-cache"})

    @app.get("/app/api/signup")
    async def signup_info():
        """Für den Start-Bildschirm: braucht man für ein neues Konto einen Einladungscode?"""
        return {"open": True, "approval": not getattr(root.settings, "app_open_signup", False)}

    # Login: Code kommt per Telegram (nur Besitzer)
    @app.post("/app/api/login/code")
    async def login_code():
        uid = owner_id(root)
        last = root.store.get("app_last_code")
        if last and (root.now() - datetime.fromisoformat(last)).total_seconds() < 45:
            raise HTTPException(429, "Bitte kurz warten, der Code ist schon unterwegs.")
        code = f"{secrets.randbelow(1_000_000):06d}"
        root.store.execute("DELETE FROM app_codes WHERE user_id = ?", (uid,))
        root.store.insert("INSERT INTO app_codes(code_hash, user_id, expires, tries) VALUES(?, ?, ?, 0)",
                          (_h(code), uid, (root.now() + timedelta(minutes=10)).isoformat()))
        root.store.set("app_last_code", root.now().isoformat())
        inner = getattr(root.wa, "_inner", root.wa)
        await inner.send(f"🔐 Dein Code für die YPA-App: *{code}*\nGilt 10 Minuten. Gib ihn niemandem weiter – "
                         "wenn du das nicht warst, ignorier die Nachricht.")
        return {"ok": True}

    @app.post("/app/api/login")
    async def login(request: Request):
        data = await request.json()
        code = re.sub(r"\D", "", str(data.get("code", "")))
        uid = owner_id(root)
        rows = root.store.query("SELECT * FROM app_codes WHERE user_id = ?", (uid,))
        if not rows or datetime.fromisoformat(rows[0]["expires"]) < root.now():
            raise HTTPException(400, "Code abgelaufen – fordere einen neuen an.")
        row = rows[0]
        if row["tries"] >= 5:
            raise HTTPException(429, "Zu viele Versuche – fordere einen neuen Code an.")
        if not secrets.compare_digest(_h(code), row["code_hash"]):
            root.store.execute("UPDATE app_codes SET tries = tries + 1 WHERE user_id = ?", (uid,))
            raise HTTPException(400, "Falscher Code.")
        root.store.execute("DELETE FROM app_codes WHERE user_id = ?", (uid,))
        return new_session(request, uid, "📱 Neue Anmeldung in der YPA-App.")

    # --- Bekannte Geräte (für den E-Mail-Code bei Anmeldung auf einem neuen Gerät) ---
    DEV_COOKIE, DEVS_KEY, TWOFA_OFF_KEY = "ypa_dev", "known_devs", "twofa_off"

    def dev_known(request: Request, uid: int) -> bool:
        tok = request.cookies.get(DEV_COOKIE, "")
        return bool(tok) and _h(tok)[:24] in ((root.store.get(DEVS_KEY) or {}).get(str(uid)) or [])

    def remember_dev(request: Request, resp: Response, uid: int) -> None:
        tok = request.cookies.get(DEV_COOKIE, "")
        if len(tok) < 20:
            tok = secrets.token_urlsafe(24)
        allv = root.store.get(DEVS_KEY) or {}
        lst = [x for x in (allv.get(str(uid)) or []) if x != _h(tok)[:24]] + [_h(tok)[:24]]
        allv[str(uid)] = lst[-30:]
        root.store.set(DEVS_KEY, allv)
        resp.set_cookie(DEV_COOKIE, tok, max_age=400 * 86400, httponly=True, secure=True, samesite="strict",
                        path="/app")

    def twofa_on(uid: int) -> bool:
        return str(uid) not in (root.store.get(TWOFA_OFF_KEY) or {})

    def new_session(request: Request, uid: int, note: str, quiet: bool = False,
                    payload: dict | None = None) -> JSONResponse:
        tok = secrets.token_urlsafe(32)
        root.store.insert("INSERT INTO app_sessions(token_hash, user_id, created, last_seen, device) VALUES(?,?,?,?,?)",
                          (_h(tok), uid, root.now().isoformat(), root.now().isoformat(),
                           request.headers.get("user-agent", "")[:120]))
        resp = JSONResponse(payload or {"ok": True})
        resp.set_cookie(COOKIE, tok, max_age=400 * 86400, httponly=True, secure=True, samesite="strict", path="/app")
        remember_dev(request, resp, uid)
        if not quiet and note.startswith("📱"):  # echte Anmeldung auf einem Gerät -> genau sagen, wo
            dev = device_name(request.headers.get("user-agent", ""))
            notify(uid, f"{note}\n🖥️ Gerät: *{dev}* · {root.now():%d.%m. %H:%M} Uhr\n"
                        "Warst du das nicht? Profil → Konto → Geräte → „Auf allen anderen Geräten abmelden“ "
                        "und danach das Passwort ändern.", login=True)
        elif not quiet:
            notify(uid, note)
        return resp

    def notify(uid: int, text: str, login: bool = False) -> None:
        """Sicherheits-Hinweise nur an den Kontoinhaber selbst: Besitzer per Telegram, Gäste in ihren App-Chat."""
        if root.store.query("SELECT 1 FROM app_users WHERE id = ? AND status = ?", (uid, PENDING)):
            return  # wartet auf Freigabe: noch kein Tresor
        from .db import topic_for

        async def go(messenger, push_svc=None):
            if login:  # Anmelde-Warnungen landen im Chat „Konto & Abo“
                with topic_for("konto"):
                    await messenger.send(text)
            else:
                await messenger.send(text)
            if push_svc is not None and login:
                await push_all(push_svc, text, "Sicherheit", "/app/#chat")
        if tenants is not None and tenants.folder_of(uid):
            svc, _ = tenants.get(uid)
            asyncio.create_task(go(svc.wa))
            return
        inner = getattr(root.wa, "_inner", root.wa)
        asyncio.create_task(go(inner, root))  # Admin: Telegram + App-Chat + Mitteilung aufs Handy

    def fails_key(email: str) -> str:
        return "app_pw_fails:" + _h(email)[:16]

    ip_hits: dict[str, list[float]] = {}

    def ip_limited(kind: str, request: Request, limit: int, window: float, add: bool = False) -> bool:
        """Zählt pro Adresse (z. B. fehlgeschlagene Anmeldungen). True = Grenze erreicht."""
        k, now_ts = f"{kind}:{client_ip(request)}", root.now().timestamp()
        hits = [t for t in ip_hits.get(k, []) if now_ts - t < window]
        if add:
            hits.append(now_ts)
        ip_hits[k] = hits
        if len(ip_hits) > 20000:  # Speicher begrenzen
            ip_hits.clear()
        return len(hits) >= limit + (1 if add else 0)

    @app.post("/app/api/login/password")
    async def login_password(request: Request):
        return await do_login_password(request, await request.json())

    async def do_login_password(request: Request, data: dict):
        if ip_limited("pwfail", request, LOGIN_IP_MAX, 900):  # viele falsche Passwörter von einer Adresse (verschiedene Konten)
            raise HTTPException(429, "Zu viele Versuche – warte 15 Minuten.")
        auto_approve()  # „App offen“: fällige Anmeldungen vorher freischalten
        email = str(data.get("email") or "").strip().lower()
        key = fails_key(email)
        fails = root.store.get(key) or {"n": 0, "since": root.now().isoformat()}
        if (root.now() - datetime.fromisoformat(fails["since"])).total_seconds() > LOGIN_WAIT:
            fails = {"n": 0, "since": root.now().isoformat()}
        if fails["n"] >= LOGIN_MAX:
            raise HTTPException(429, f"Zu viele Versuche – warte {LOGIN_WAIT // 60} Minuten.")
        rows = root.store.query("SELECT id, pw_hash, status, email FROM app_users WHERE lower(email) = ?",
                                (email,)) if email else []
        row = rows[0] if rows else None
        if row and not row["pw_hash"] and not tenants_folder(row["id"]):
            raise HTTPException(400, "Noch kein Passwort festgelegt – melde dich mit dem Telegram-Code an und lege "
                                     "es im Profil → Konto fest.")
        # Immer gleich viel rechnen, damit man an der Antwortzeit nicht erkennt, ob es die E-Mail gibt
        ok = check_pw(str(data.get("password") or ""), row["pw_hash"] if row else DUMMY_HASH)
        if not row or not ok:
            ip_limited("pwfail", request, LOGIN_IP_MAX, 900, add=True)
            fails["n"] += 1
            root.store.set(key, fails)
            if row and fails["n"] == 3:
                notify(row["id"], "⚠️ Mehrere falsche Passwort-Versuche für dein YPA-Konto.")
            rj = (root.store.get(REJECTED_MAILS_KEY) or {}).get(_h(email)) if not row else None
            if rj and rj.get("pw") and check_pw(str(data.get("password") or ""), rj["pw"]):
                raise HTTPException(400, "Dein Konto wurde nicht bestätigt und deshalb gelöscht. Du kannst jederzeit "
                                         "ein neues Konto erstellen – tippe dazu auf „Konto erstellen“.")
            raise HTTPException(400, "E-Mail oder Passwort falsch.")
        root.store.set(key, None)
        if row["id"] == owner_id(root):  # Admin-Konto: nur mit Telegram-Code (geht nur an den Besitzer)
            raise HTTPException(403, "Das ist das Admin-Konto – tippe oben links auf „Als Admin anmelden“ und "
                                     "melde dich mit dem Code an.")
        if row["status"] == PENDING:  # noch nicht freigegeben: nur die Warte-Seite
            return new_session(request, row["id"], "", quiet=True, payload={"ok": True, "pending": True})
        if twofa_on(row["id"]) and not dev_known(request, row["id"]):  # neues Gerät: zusätzlich E-Mail-Code
            await need_code_parked("login", data, "login", str(row["id"]), data.get("code"), row["email"] or email,
                            "Neues Gerät – wir haben dir einen 6-stelligen Code an {mail} geschickt. "
                            "Schau auch im Spam-Ordner nach.")
        return new_session(request, row["id"], "📱 Neue Anmeldung in der YPA-App (mit Passwort).")

    # --- Passkeys (Face ID / Touch ID) ---
    PK_KEY, PK_CHAL = "passkeys", "pk_challenges"  # {Schlüssel-ID: {uid, key, count, name, created, used}}

    def pk_rp(request: Request) -> tuple[str, str]:
        """(RP-ID, Origin) – aus der festen Server-Adresse, sonst aus der Anfrage."""
        from urllib.parse import urlsplit
        base = root.settings.base_url
        if base:
            u = urlsplit(base)
            return u.hostname or "", f"{u.scheme}://{u.netloc}"
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
        name = host.split(":")[0]
        return name, f"{'http' if name in ('localhost', '127.0.0.1') else 'https'}://{host}"

    def pk_challenge(uid: int | None) -> tuple[str, str]:
        chal, cid = passkey.b64u(secrets.token_bytes(32)), secrets.token_urlsafe(12)
        now = root.now()
        allc = {k: v for k, v in (root.store.get(PK_CHAL) or {}).items()
                if datetime.fromisoformat(v["exp"]) > now}
        if len(allc) > 300:
            allc = dict(list(allc.items())[-300:])
        allc[cid] = {"c": chal, "uid": uid, "exp": (now + timedelta(minutes=5)).isoformat()}
        root.store.set(PK_CHAL, allc)
        return cid, chal

    def pk_take(cid: str, uid: int | None) -> str:
        allc = root.store.get(PK_CHAL) or {}
        st = allc.pop(str(cid or ""), None)
        root.store.set(PK_CHAL, allc)
        if not st or datetime.fromisoformat(st["exp"]) < root.now() or st.get("uid") != uid:
            raise HTTPException(400, "Abgelaufen – bitte nochmal versuchen.")
        return st["c"]

    def pk_of(uid: int) -> dict:
        return {k: v for k, v in (root.store.get(PK_KEY) or {}).items() if v.get("uid") == uid}

    def pk_me(request: Request) -> int:
        uid, _, _ = ctx(request)
        if viewing(request):
            raise HTTPException(400, "Im Testkonto geht das nicht.")
        return uid

    @app.get("/app/api/security")
    async def security_get(request: Request):
        uid, _, _ = ctx(request)
        if viewing(request):  # Testkonto, das der Admin ansieht: Bereich zeigen, aber nichts ändern
            return {"passkeys": [], "twofa": False, "mail": False, "view": True}
        keys = sorted(pk_of(uid).items(), key=lambda kv: kv[1].get("created", ""))
        return {"passkeys": [{"id": k[:16], "name": v.get("name") or "Passkey", "created": v.get("created", "")[:10],
                              "used": (v.get("used") or "")[:10]} for k, v in keys],
                "twofa": twofa_on(uid), "mail": mail_ready()}

    @app.post("/app/api/security/twofa")
    async def security_twofa(request: Request):
        uid = pk_me(request)
        data = await request.json()
        allv = root.store.get(TWOFA_OFF_KEY) or {}
        if data.get("on"):
            allv.pop(str(uid), None)
        else:
            row = user_row(uid)
            if row["pw_hash"] and not check_pw(str(data.get("password") or ""), row["pw_hash"]):
                raise HTTPException(400, "Passwort falsch.")
            allv[str(uid)] = root.now().isoformat()
        root.store.set(TWOFA_OFF_KEY, allv)
        notify(uid, "🔐 Code bei neuen Geräten ist jetzt " + ("an." if data.get("on") else "aus."))
        return {"ok": True, "twofa": twofa_on(uid)}

    @app.post("/app/api/passkey/register/options")
    async def pk_reg_options(request: Request):
        uid = pk_me(request)
        row = user_row(uid)
        data = await request.json()
        if row["pw_hash"] and not check_pw(str(data.get("password") or ""), row["pw_hash"]):
            raise HTTPException(400, "Passwort falsch.")
        if len(pk_of(uid)) >= 10:
            raise HTTPException(400, "Du hast schon 10 Passkeys – lösche erst einen.")
        rp_id, _ = pk_rp(request)
        if not rp_id or re.fullmatch(r"[\d.]+", rp_id):
            raise HTTPException(400, "Passkeys gehen nur, wenn die App über eine Web-Adresse (Domain) läuft.")
        cid, chal = pk_challenge(uid)
        return {"id": cid, "publicKey": {
            "challenge": chal, "rp": {"id": rp_id, "name": "YPA"},
            "user": {"id": passkey.b64u(f"ypa{uid}".encode()), "name": row["email"] or row["name"] or "YPA",
                     "displayName": row["name"] or "YPA"},
            "pubKeyCredParams": [{"type": "public-key", "alg": a} for a in (-7, -257, -8)],
            "authenticatorSelection": {"residentKey": "required", "requireResidentKey": True,
                                       "userVerification": "required"},
            "excludeCredentials": [{"type": "public-key", "id": k} for k in pk_of(uid)],
            "attestation": "none", "timeout": 120000}}

    @app.post("/app/api/passkey/register/verify")
    async def pk_reg_verify(request: Request):
        uid = pk_me(request)
        data = await request.json()
        chal = pk_take(data.get("id"), uid)
        rp_id, origin = pk_rp(request)
        try:
            res = passkey.register_verify(data.get("cred") or {}, chal, origin, rp_id)
        except (passkey.PasskeyError, ValueError, KeyError, TypeError) as e:
            raise HTTPException(400, f"Passkey konnte nicht erstellt werden: {e}") from None
        allk = root.store.get(PK_KEY) or {}
        if res["id"] in allk:
            raise HTTPException(400, "Diesen Passkey gibt es schon.")
        dev = device_name(request.headers.get("user-agent", ""))
        allk[res["id"]] = {"uid": uid, "key": res["key"], "count": res["count"], "name": dev,
                           "created": root.now().isoformat(), "used": ""}
        root.store.set(PK_KEY, allk)
        notify(uid, f"🔑 Neuer Passkey für dein YPA-Konto erstellt ({dev}). Warst du das nicht? Lösche ihn im "
                    "Profil → Konto → Anmeldung & Sicherheit und ändere dein Passwort.")
        return {"ok": True}

    @app.post("/app/api/passkey/delete")
    async def pk_delete(request: Request):
        uid = pk_me(request)
        short = str((await request.json()).get("id") or "")
        allk = root.store.get(PK_KEY) or {}
        hit = [k for k, v in allk.items() if v.get("uid") == uid and k[:16] == short and len(short) >= 8]
        if not hit:
            raise HTTPException(400, "Unbekannter Passkey")
        allk.pop(hit[0])
        root.store.set(PK_KEY, allk)
        return {"ok": True}

    @app.post("/app/api/passkey/login/options")
    async def pk_login_options(request: Request):
        if ip_limited("pkopt", request, 60, 900, add=True):
            raise HTTPException(429, "Zu viele Versuche – warte 15 Minuten.")
        rp_id, _ = pk_rp(request)
        cid, chal = pk_challenge(None)
        return {"id": cid, "publicKey": {"challenge": chal, "rpId": rp_id, "userVerification": "required",
                                         "timeout": 120000}}

    @app.post("/app/api/passkey/login/verify")
    async def pk_login_verify(request: Request):
        if ip_limited("pwfail", request, LOGIN_IP_MAX, 900):
            raise HTTPException(429, "Zu viele Versuche – warte 15 Minuten.")
        auto_approve()
        data = await request.json()
        chal = pk_take(data.get("id"), None)
        cred = data.get("cred") or {}
        allk = root.store.get(PK_KEY) or {}
        st = allk.get(str(cred.get("id") or ""))
        if not st:
            ip_limited("pwfail", request, LOGIN_IP_MAX, 900, add=True)
            raise HTTPException(400, "Diesen Passkey kennt YPA nicht (mehr) – melde dich mit Passwort an.")
        rp_id, origin = pk_rp(request)
        try:
            count = passkey.login_verify(cred, st, chal, origin, rp_id)
        except (passkey.PasskeyError, ValueError, KeyError, TypeError) as e:
            ip_limited("pwfail", request, LOGIN_IP_MAX, 900, add=True)
            raise HTTPException(400, f"Anmeldung mit Passkey fehlgeschlagen: {e}") from None
        uid = st["uid"]
        rows = root.store.query("SELECT id, status FROM app_users WHERE id = ?", (uid,))
        if not rows:
            allk.pop(str(cred.get("id")), None)
            root.store.set(PK_KEY, allk)
            raise HTTPException(400, "Dieses Konto gibt es nicht mehr.")
        st.update(count=count, used=root.now().isoformat())
        root.store.set(PK_KEY, allk)
        if rows[0]["status"] == PENDING:
            return new_session(request, uid, "", quiet=True, payload={"ok": True, "pending": True})
        return new_session(request, uid, "📱 Neue Anmeldung in der YPA-App (mit Passkey).")

    # --- Bestätigungs-Codes per E-Mail (Anmeldung, Passwort ändern, Konto löschen) ---
    def mail_ready() -> bool:
        return bool(app_sender(root) or root.gmail.configured)

    def mask_mail(m: str) -> str:
        a, _, b = (m or "").partition("@")
        return f"{a[:2]}•••@{b}" if b else m

    def parent_mail_ok(email: str, own: str) -> str:
        """Eltern-Adresse prüfen: gültig, nicht die eigene, keine Wegwerf-Adresse und nicht die Anmelde-Adresse
        eines Kontos unter 18. (Eine Eltern-Adresse darf für mehrere Kinder gelten.)"""
        email = str(email or "").strip().lower()[:200]
        if not EMAIL_RE.match(email):
            raise HTTPException(400, "Bitte gib die E-Mail-Adresse eines Elternteils ein.")
        if email == (own or "").strip().lower():
            raise HTTPException(400, "Bitte die E-Mail-Adresse eines Elternteils angeben, nicht deine eigene.")
        dom = email.rsplit("@", 1)[1]
        if dom in DISPOSABLE_DOMAINS or any(dom.endswith("." + d) for d in DISPOSABLE_DOMAINS):
            raise HTTPException(400, "Wegwerf-Adressen gehen hier nicht – bitte die echte Adresse eines Elternteils.")
        for r in root.store.query("SELECT id FROM app_users WHERE lower(email) = ?", (email,)):
            a = age_status(root, r["id"])
            if not a["birth_missing"] and not a["adult"]:
                raise HTTPException(400, "Diese Adresse gehört zu einem Konto unter 18 – bitte die Adresse eines "
                                         "Elternteils angeben.")
        return email

    CODE_WHAT = {"register": ("dein neues YPA-Konto zu bestätigen", "Konto bestätigen"),
                 "pmail": ("dass die Eltern-Adresse für das YPA-Konto deines Kindes geändert wird. Gib den Code "
                           "nur weiter, wenn du das möchtest", "Eltern-Adresse ändern"),
                 "password": ("dein YPA-Passwort zu ändern", "Passwort ändern"),
                 "login": ("dass du dich auf einem neuen Gerät bei YPA anmeldest", "Neue Anmeldung"),
                 "delete": ("dein YPA-Konto endgültig zu löschen", "Konto löschen")}

    code_park: dict[str, tuple[float, str, dict]] = {}  # Ticket -> (Ablauf, Art, Formular) – nur im Speicher

    def park(kind: str, data: dict) -> str:
        """Eingaben merken, bis der Code eingegeben ist (falls die App zwischendurch neu lädt). Nur 5 Minuten."""
        now_ts = root.now().timestamp()
        for t in [t for t, v in code_park.items() if v[0] < now_ts]:
            code_park.pop(t, None)
        if len(code_park) > 2000:
            code_park.clear()
        t = secrets.token_urlsafe(18)
        code_park[t] = (now_ts + CODE_MIN * 60, kind, {k: v for k, v in data.items() if k != "code"})
        return t

    async def need_code_parked(kind: str, data: dict, *args, **kw) -> None:
        try:
            await need_code(*args, **kw)
        except HTTPException as e:
            if e.status_code == 412:
                raise HTTPException(412, e.detail, headers={"X-Code-Ticket": park(kind, data)}) from None
            raise

    @app.post("/app/api/code/resume")
    async def code_resume(request: Request):
        """Code nach dem Neuladen der App eingeben – ohne das Formular nochmal auszufüllen."""
        d = await request.json()
        t = str(d.get("ticket") or "")
        v = code_park.get(t)
        if not v or v[0] < root.now().timestamp():
            code_park.pop(t, None)
            raise HTTPException(410, "Der Code ist abgelaufen – bitte fülle das Formular nochmal aus.")
        _, kind, data = v
        run = do_register if kind == "register" else do_login_password
        r = await run(request, {**data, "code": str(d.get("code") or "")})
        code_park.pop(t, None)
        return r

    async def need_code(purpose: str, ident: str, given, to: str, hint: str = "") -> None:
        """Ohne Code: einen 6-stelligen Code an `to` schicken und mit 412 antworten (die App fragt ihn dann ab).
        Mit Code: prüfen (CODE_MIN Minuten gültig, höchstens CODE_TRIES Versuche). Ohne eingerichteten Mail-Versand: kein Code."""
        if not mail_ready():
            return
        key = f"mcode:{purpose}:{_h(ident.lower())[:16]}"
        st = root.store.get(key) or {}
        code = re.sub(r"\D", "", str(given or ""))
        if code:
            if not st.get("code") or datetime.fromisoformat(st["expires"]) < root.now():
                raise HTTPException(400, "Der Code ist abgelaufen – tippe auf „Neuen Code senden“.")
            if st.get("tries", 0) >= CODE_TRIES:
                raise HTTPException(429, "Zu viele Versuche – tippe auf „Neuen Code senden“.")
            if not secrets.compare_digest(_h(code), st["code"]):
                st["tries"] = st.get("tries", 0) + 1
                root.store.set(key, st)
                raise HTTPException(400, "Falscher Code.")
            root.store.set(key, {"sent": st.get("sent", [])})
            return
        sent = [t for t in st.get("sent", []) if (root.now() - datetime.fromisoformat(t)).total_seconds() < 3600]
        if len(sent) >= CODES_PER_HOUR:
            raise HTTPException(429, "Du hast schon viele Codes angefordert – warte bitte etwas.")
        code = f"{secrets.randbelow(10**6):06d}"
        root.store.set(key, {"code": _h(code), "tries": 0, "sent": sent + [root.now().isoformat()],
                             "expires": (root.now() + timedelta(minutes=CODE_MIN)).isoformat()})
        what, subj = CODE_WHAT[purpose]
        if not await mail_to(to, f"{code} ist dein YPA-Code ({subj})", (
                f"Hallo,\n\nmit diesem Code bestätigst du, {what}:\n\n    {code}\n\n"
                f"Er gilt {CODE_MIN} Minuten. Gib ihn in der App ein.\n\n"
                "Du warst das nicht? Dann ignoriere diese E-Mail – es passiert nichts.\n\nDein YPA-Team")):
            raise HTTPException(400, "Die E-Mail mit dem Code konnte gerade nicht gesendet werden – bitte versuch es "
                                     "gleich nochmal.")
        raise HTTPException(412, hint.format(mail=mask_mail(to)) or (
            f"Wir haben dir einen 6-stelligen Code an {mask_mail(to)} geschickt. Schau auch im Spam-Ordner nach."))

    # --- Passwort vergessen: 6-stelliger Code per E-Mail (über das im Admin verbundene Postfach) ---
    def reset_key(email: str) -> str:
        return "pw_reset:" + _h(email)[:16]

    @app.post("/app/api/password/forgot")
    async def password_forgot(request: Request):
        data = await request.json()
        email = str(data.get("email") or "").strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise HTTPException(400, "Bitte gib deine E-Mail-Adresse ein.")
        if not (root.gmail.configured or app_sender(root)):
            raise HTTPException(400, "Das Zurücksetzen per E-Mail ist gerade nicht möglich. Schreib bitte dem "
                                     "Entwickler-Team, dann helfen wir dir.")
        key = reset_key(email)
        st = root.store.get(key) or {}
        sent = [t for t in st.get("sent", []) if (root.now() - datetime.fromisoformat(t)).total_seconds() < 3600]
        if len(sent) >= CODES_PER_HOUR:
            raise HTTPException(429, "Du hast schon viele Codes angefordert – warte bitte etwas.")
        rows = root.store.query("SELECT id FROM app_users WHERE lower(email) = ?", (email,))
        uid = rows[0]["id"] if rows else None
        if uid is not None and uid != owner_id(root):  # Admin setzt nichts per E-Mail zurück (Telegram-Code)
            code = f"{secrets.randbelow(10**6):06d}"
            root.store.set(key, {"uid": uid, "code": _h(code), "tries": 0, "sent": sent + [root.now().isoformat()],
                                 "expires": (root.now() + timedelta(minutes=CODE_MIN)).isoformat()})
            await mail_user(uid, "Dein YPA-Code zum Zurücksetzen des Passworts", (
                f"Hallo,\n\ndein Code zum Zurücksetzen deines YPA-Passworts lautet:\n\n    {code}\n\n"
                f"Er gilt {CODE_MIN} Minuten. Gib ihn in der App ein und lege ein neues Passwort fest.\n\n"
                "Du hast das nicht angefordert? Dann ignoriere diese E-Mail – dein Passwort bleibt unverändert.\n\n"
                "Dein YPA-Team"))
        # Immer dieselbe Antwort: man soll nicht herausfinden können, welche Adressen ein Konto haben
        return {"ok": True}

    @app.post("/app/api/password/reset")
    async def password_reset(request: Request):
        data = await request.json()
        email = str(data.get("email") or "").strip().lower()
        code = re.sub(r"\D", "", str(data.get("code", "")))
        key = reset_key(email)
        st = root.store.get(key) or {}
        if not st.get("code") or datetime.fromisoformat(st["expires"]) < root.now():
            raise HTTPException(400, "Der Code ist abgelaufen – fordere einen neuen an.")
        if st.get("tries", 0) >= CODE_TRIES:
            raise HTTPException(429, "Zu viele Versuche – fordere einen neuen Code an.")
        if not secrets.compare_digest(_h(code), st["code"]):
            st["tries"] = st.get("tries", 0) + 1
            root.store.set(key, st)
            raise HTTPException(400, "Falscher Code.")
        new = str(data.get("new") or "")
        if not _pw_ok(new):
            raise HTTPException(400, "Mindestens 8 Zeichen, mit Buchstaben und Zahlen.")
        uid = st["uid"]
        root.store.set(key, {"sent": st.get("sent", [])})
        root.store.execute("UPDATE app_users SET pw_hash = ?, pw_changed = ? WHERE id = ?",
                           (hash_pw(new), root.now().isoformat(), uid))
        root.store.execute("DELETE FROM app_sessions WHERE user_id = ?", (uid,))  # überall abmelden
        root.store.set(fails_key(email), None)
        notify(uid, "🔐 Dein Passwort wurde mit einem E-Mail-Code zurückgesetzt. Warst du das nicht? Melde dich sofort.")
        rows = root.store.query("SELECT status FROM app_users WHERE id = ?", (uid,))
        if rows and rows[0]["status"] == PENDING:
            return new_session(request, uid, "", quiet=True, payload={"ok": True, "pending": True})
        return new_session(request, uid, "📱 Neue Anmeldung in der YPA-App (Passwort zurückgesetzt).")

    def tenants_folder(uid: int) -> str | None:
        return tenants.folder_of(uid) if tenants is not None else None

    @app.post("/app/api/register")
    async def register(request: Request):
        """Neues Konto mit eigenem, abgeschottetem Datentresor."""
        return await do_register(request, await request.json())

    async def do_register(request: Request, data: dict):
        if tenants is None:
            raise HTTPException(503, "Neue Konten sind gerade nicht möglich.")
        if ip_limited("register", request, 20, 3600, add=True):
            raise HTTPException(429, "Von hier wurden gerade sehr viele Konten angelegt – bitte in einer Stunde nochmal.")
        name = str(data.get("name") or "").strip()[:60]
        email = str(data.get("email") or "").strip().lower()[:200]
        pw = str(data.get("password") or "")
        if not name:
            raise HTTPException(400, "Bitte gib deinen Namen ein.")
        if not EMAIL_RE.match(email):
            raise HTTPException(400, "Das sieht nicht wie eine E-Mail-Adresse aus.")
        if not _pw_ok(pw):
            raise HTTPException(400, "Passwort: mindestens 8 Zeichen, mit Buchstaben und Zahlen.")
        if not data.get("accept"):
            raise HTTPException(400, "Bitte bestätige die Datenschutzhinweise.")
        birth = parse_birth(data.get("birth"), root.now().date())
        from .legal import ADULT_AGE
        pmail = ""
        if years_old(birth, root.now().date()) < ADULT_AGE:
            if not str(data.get("parent_email") or "").strip():
                raise HTTPException(400, "Du bist unter 18 – bitte gib die E-Mail-Adresse eines Elternteils ein.")
            pmail = parent_mail_ok(data.get("parent_email"), email)
        if root.store.query("SELECT id FROM app_users WHERE lower(email) = ?", (email,)):
            raise HTTPException(400, "Für diese E-Mail gibt es schon ein Konto – melde dich an.")
        await need_code_parked("register", data, "register", email, data.get("code"), email)  # E-Mail bestätigen
        from .tenants import FAMILY_INV_KEY, family_invite_valid, family_norm
        code_in = str(data.get("invite") or "").strip()
        fam = family_invite_valid(root, code_in) if code_in else None
        if code_in and not fam and family_norm(code_in) in (root.store.get(FAMILY_INV_KEY) or {}):
            raise HTTPException(400, "Dieser Familien-Link wurde schon benutzt oder das Familien-Abo läuft nicht "
                                     "mehr. Bitte um einen neuen Link.")
        inv = fam or (use_invite(root, code_in) if code_in else None)
        if code_in and not inv:
            raise HTTPException(400, "Einladungscode ungültig oder abgelaufen – lass das Feld einfach leer, dann "
                                     "bestätigt der Admin dein Konto.")
        open_signup = bool(getattr(root.settings, "app_open_signup", False))
        from . import quiz
        answers = quiz.clean(data.get("quiz"))
        app_open = quiz.is_open(root.store)
        # „App offen“: ab Kauf-Wert 30 sofort, darunter erst nach 3 Minuten (bis dahin Warte-Seite)
        approval = not inv and not open_signup and not (app_open and quiz.score(answers) >= quiz.OPEN_MIN)
        if approval and len(pending_users(root)) >= PENDING_MAX:
            raise HTTPException(429, "Gerade warten sehr viele Anmeldungen – bitte versuch es später nochmal.")
        via = "Offene Registrierung" if open_signup else "Registrierung (vom Admin bestätigt)"
        if fam:
            via = "Familien-Einladung"
        elif inv:
            via = "Einladung" + (f" für „{inv['note']}“" if inv.get("note") else "")
            if inv.get("created"):
                via += " vom " + datetime.fromisoformat(inv["created"]).strftime("%d.%m.%Y")
        owner_id(root)  # der Besitzer ist immer Konto Nr. 1
        from .tenants import new_folder
        folder = new_folder()
        uid = root.store.insert("INSERT INTO app_users(name, created, email, pw_hash, pw_changed, folder, via, status) "
                                "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                                (name, root.now().isoformat(), email, hash_pw(pw), root.now().isoformat(), folder, via,
                                 PENDING if approval else None))
        set_age(root, uid, birth=birth, **({"pmail": pmail} if pmail else {}))
        qentry = quiz.save(root.store, uid, answers, root.now())
        rec = {"plan": qentry["plan"]} if qentry else None
        if pmail:
            asyncio.create_task(mail_to(pmail, f"{name} nutzt jetzt YPA", (
                f"Hallo,\n\n{name} hat gerade ein Konto bei YPA – Your Personal Assistant erstellt und dich als "
                "Elternteil angegeben.\n\nYPA ist ein KI-Assistent für Schule und Alltag. Die Nutzung ist kostenlos. "
                f"Möchte {name} Pro oder Premium, bekommst du einen Link per E-Mail: Abschließen und bezahlen "
                f"kannst nur du – {name} selbst kann nichts kaufen.\n\n"
                "Das warst nicht du bzw. kennst du das Konto nicht? Antworte nicht auf diese E-Mail, sondern schreib uns "
                "über das Impressum der App.\n\nDein YPA-Team")))
        data_ack_set(uid)  # Häkchen bei der Registrierung = Datenweitergabe bestätigt
        if data.get("newsletter") is True:  # eigenes, nie vorausgefülltes Häkchen; E-Mail ist per Code bestätigt
            from . import newsletter as _nl
            _nl.subscribe(root.store, uid, root.now(), "Registrierung", confirmed=mail_ready())
        if approval and app_open:  # wird in 3 Minuten automatisch freigeschaltet – keine Meldung an den Admin
            return new_session(request, uid, "", quiet=True, payload={"ok": True, "pending": True, "rec": rec})
        if approval:
            # Erst nach der Freigabe wird der Datentresor angelegt; bis dahin sieht er nur die Warte-Seite
            inner = getattr(root.wa, "_inner", root.wa)
            asyncio.create_task(inner.send(
                "🙋 *Neue Anmeldung* wartet auf Freigabe.\n"
                "Annehmen oder ablehnen direkt in der App: als Admin anmelden → *Heute* (oben)."))
            asyncio.create_task(push_all(root, "Neue Anmeldung – tippe zum Annehmen oder Ablehnen.",
                                         "Neue Anmeldung", "/app/#today"))
            return new_session(request, uid, "", quiet=True, payload={"ok": True, "pending": True, "rec": rec})
        if fam:  # Familien-Link: Link ist ab jetzt verbraucht, das Konto hat Premium über die Familie
            from .tenants import USAGE_KEY, family_join
            if family_join(root, code_in, folder, uid, name):
                gsvc, _ = tenants.get(uid)
                gsvc.store.set(USAGE_KEY, "premium")
                gsvc.store.set("family_was", True)
                tenants.reload(folder)
                head_uid = next((r["id"] for r in root.store.query("SELECT id FROM app_users WHERE folder = ?",
                                                                    (fam["head"],))), None)
                if head_uid:
                    hsvc, _ = tenants.get(head_uid)
                    hsvc.store.note("konto", f"👨‍👩‍👧 *{name.split(' ')[0]}* ist deiner Familie beigetreten. "
                                             "Der Einladungslink ist damit verbraucht.")
                res = welcome(request, uid, name)
                gsvc.store.add_message("model", "💎 Du bist über ein Familien-Abo dabei – du hast Premium mit allen "
                                                "Funktionen und ohne Tageslimit. Deine Daten bleiben trotzdem nur "
                                                "deine: Niemand aus der Familie sieht deine Chats oder To-dos.")
                return res
        return welcome(request, uid, name, {"ok": True, "rec": rec} if rec else None)

    def welcome(request: Request | None, uid: int, name: str, payload: dict | None = None):
        svc, _ = tenants.get(uid)
        ensure(svc)
        from . import quiz
        q = quiz.get(root.store, uid)
        if q and quiz.memory_text(q["a"]):
            try:
                svc.store.add_memory(quiz.memory_text(q["a"]))
            except Exception:  # noqa: BLE001
                log.exception("Ansprache konnte nicht gemerkt werden")
        svc.store.set("app_settings", {"push": False, "notify_via": "app", "tab3": "todos"})
        svc.store.add_message("model", f"👋 Hallo {name}! Ich bin dein persönlicher Assistent. Dein Konto ist "
                                       "privat – andere Nutzer können deine Nachrichten, To-dos oder "
                                       "Notizen nicht sehen.\n\n"
                                       f"ℹ️ Jeden Tag hast du {tenants.soft_limit()} ausführliche Antworten frei, danach "
                                       "antworte ich kürzer. To-dos, Erinnerungen und Wecker zählen nicht mit.\n\n"
                                       "⚙️ Unter *Einrichtung* kannst du Wecker, Wetter, Kalender, E-Mails und "
                                       "Stundenplan freischalten – vieles geht dort automatisch. Erzähl mir am "
                                       "besten gleich, wo du wohnst, dann richte ich Wetter und Bahn für dich ein.")
        if request is None:
            return None
        return new_session(request, uid, "🔐 Dein YPA-Konto wurde erstellt.", payload=payload)

    def wl_sync() -> None:
        """Wartende Anmeldungen stehen automatisch auf der Warteliste (auch ältere)."""
        from . import waitlist as _wl
        for r in root.store.query("SELECT id, name, email, created FROM app_users WHERE status = ?", (PENDING,)):
            if not _wl.by_uid(root, r["id"]):
                _wl.link_account(root, r["id"], r["email"] or "", r["name"] or "", (r["created"] or "")[:19])

    def approve_user(uid: int, name: str, how: str = "freigegeben") -> None:
        from . import waitlist as _wl
        root.store.execute("UPDATE app_users SET status = NULL, via = ? WHERE id = ? AND status = ?",
                           (f"Registrierung, {how} am " + root.now().strftime("%d.%m.%Y"), uid, PENDING))
        if tok := _wl.by_uid(root, uid):
            _wl.mark_invited(root, tok)   # bleibt als „zugelassen“ sichtbar, zählt nicht mehr mit
        welcome(None, uid, name)
        if mail_ready():
            asyncio.create_task(mail_user(uid, "Dein YPA-Konto ist freigeschaltet 🎉", (
                f"Hallo {name},\n\ndein Konto bei YPA – Your Personal Assistant ist jetzt freigeschaltet. "
                "Öffne einfach die App und leg los.\n\nDein YPA-Team")))

    def auto_approve() -> int:
        """„App offen“: wartende Anmeldungen automatisch annehmen (ab Kauf-Wert 30 sofort, sonst nach 3 Min.)."""
        from . import quiz
        if tenants is None or not quiz.is_open(root.store):
            return 0
        n = 0
        for r in pending_users(root):
            if r.get("auto_at") and datetime.fromisoformat(r["auto_at"]) <= root.now():
                try:
                    approve_user(r["id"], r["name"], "automatisch freigegeben")
                    n += 1
                except Exception:  # noqa: BLE001
                    log.exception("Automatische Freigabe fehlgeschlagen")
        return n

    @app.get("/app/api/register/status")
    async def register_status(request: Request):
        """Für die Warte-Seite: wurde mein Konto schon freigegeben?"""
        auto_approve()
        tok = request.cookies.get(COOKIE) or ""
        if tok and _h(tok) in (root.store.get(REJECTED_KEY) or {}):
            return {"status": "abgelehnt"}
        rows = root.store.query("SELECT u.status FROM app_sessions s JOIN app_users u ON u.id = s.user_id "
                                "WHERE s.token_hash = ?", (_h(tok),)) if tok else []
        if not rows:
            raise HTTPException(401, "Nicht angemeldet")
        if rows[0]["status"] != PENDING:
            return {"status": "aktiv"}
        from . import waitlist as _wl
        wl_sync()
        uid = root.store.query("SELECT user_id FROM app_sessions WHERE token_hash = ?", (_h(tok),))[0]["user_id"]
        t = _wl.by_uid(root, uid)
        return {"status": "wartet", "pos": _wl.position(root, t) if t else 0, "waiting": _wl.waiting(root)}

    @app.get("/app/api/admin/pending")
    async def admin_pending(request: Request):
        """Offene Anmeldungen (nur Admin) – für „Heute“ und die Einstellungen."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        auto_approve()
        from . import quiz
        return {"pending": pending_users(root), "recent": recent_users(root), "app_open": quiz.is_open(root.store)}

    @app.post("/app/api/admin/app_open")
    async def admin_app_open(request: Request):
        """Schalter „App offen“: Anmeldungen automatisch annehmen (ab Kauf-Wert 30 sofort, sonst nach 3 Min.)."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        from . import quiz
        root.store.set(quiz.APP_OPEN_KEY, bool((await request.json()).get("on")))
        n = auto_approve()
        return {"ok": True, "app_open": quiz.is_open(root.store), "approved": n}

    @app.post("/app/api/admin/approve")
    async def admin_approve(request: Request):
        """Anmeldung ohne Code bestätigen (ok=true) oder ablehnen (ok=false)."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        data = await request.json()
        uid = int(data.get("id") or 0)
        rows = root.store.query("SELECT id, name, email, pw_hash FROM app_users WHERE id = ? AND status = ?", (uid, PENDING))
        if not rows:
            raise HTTPException(404, "Diese Anfrage gibt es nicht mehr.")
        if data.get("ok"):
            approve_user(uid, rows[0]["name"])
            return {"ok": True, "approved": True}
        rej = {k: v for k, v in (root.store.get(REJECTED_KEY) or {}).items()
               if datetime.fromisoformat(v) > root.now() - timedelta(days=7)}
        for r in root.store.query("SELECT token_hash FROM app_sessions WHERE user_id = ?", (uid,)):
            rej[r["token_hash"]] = root.now().isoformat()
        root.store.set(REJECTED_KEY, rej)
        if rows[0]["email"]:  # Konto wird gelöscht – die E-Mail ist sofort wieder frei für ein neues Konto
            rm = {k: v for k, v in (root.store.get(REJECTED_MAILS_KEY) or {}).items()
                  if datetime.fromisoformat(v["at"]) > root.now() - timedelta(days=7)}
            rm[_h(rows[0]["email"].lower())] = {"at": root.now().isoformat(), "pw": rows[0]["pw_hash"] or ""}
            root.store.set(REJECTED_MAILS_KEY, rm)
        from . import waitlist as _wl
        if tok := _wl.by_uid(root, uid):
            _wl.remove(root, tok)
        folder = tenants_folder(uid)
        forget_user(root, uid)
        if folder and tenants is not None:  # auch der (leere) Datentresor wird gelöscht
            try:
                tenants.delete(folder)
            except Exception:  # noqa: BLE001
                log.exception("Tresor des abgelehnten Kontos konnte nicht gelöscht werden")
        return {"ok": True, "approved": False}

    def links(code: str = "") -> dict:
        base = (root.settings.base_url or "").rstrip("/")
        return {"user": f"{base}/app/installieren" + (f"?code={code}" if code else "")}

    @app.post("/app/api/invite")
    async def invite(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        note = str((await request.json() if (await request.body()) else {}).get("note") or "")
        code = create_invite(root, note)
        return {"code": code, "days": INVITE_DAYS, "link": links(code)["user"]}

    # --- Administrator (nur Besitzer) ---------------------------------------------------------------------
    # --- Eigene Verknüpfungen (Apple Home, Wünsche) ---
    @app.get("/app/api/links")
    async def links_me(request: Request):
        _, svc, _ = ctx(request)
        from . import links
        level = links.home_level(root, svc)
        return {"home_allowed": bool(level), "home_level": level, "can_wish": links.can_wish(root, svc),
                "actions": links.home_actions(svc), "wishes": links.my_wishes(root, svc),
                "status": links.STATUS}

    @app.post("/app/api/links/home")
    async def links_home(request: Request):
        _, svc, _ = ctx(request)
        from . import links
        level = links.home_level(root, svc)
        if not level:
            raise HTTPException(403, "Apple Home ist in deinem Konto noch nicht freigeschaltet.")
        data = await request.json()
        if data.get("schedule") and level != "voll":
            raise HTTPException(403, links.SCHEDULE_PREMIUM)
        if level == "licht" and (data.get("schedule") or not (data.get("unschedule") or data.get("remove")
                                                              or links.is_light(data.get("name", ""), data.get("shortcut")))):
            raise HTTPException(403, links.LIGHT_ONLY)
        if data.get("unschedule"):
            res = links.unschedule_home_action(svc, data.get("name", ""))
        elif data.get("schedule"):
            res = links.schedule_home_action(svc, data.get("name", ""), str(data.get("time") or ""),
                                             str(data.get("days") or "taeglich"))
        elif data.get("remove"):
            res = links.remove_home_action(svc, data.get("name", ""))
        else:
            res = links.add_home_action(svc, data.get("name", ""), data.get("shortcut") or None)
        if res.get("error"):
            raise HTTPException(400, res["error"])
        return res

    @app.post("/app/api/links/wish")
    async def links_wish(request: Request):
        _, svc, _ = ctx(request)
        from . import links
        data = await request.json()
        res = links.wish(root, svc, str(data.get("name") or ""), str(data.get("purpose") or ""))
        if res.get("error"):
            raise HTTPException(400, res["error"].split(" Sag ")[0])
        return res

    @app.get("/app/api/admin/links")
    async def admin_links(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        from . import links
        return links.admin_list(root)

    @app.post("/app/api/admin/links")
    async def admin_links_set(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        from . import links
        data = await request.json()
        key = str(data.get("key") or "")
        res = links.admin_update(root, key, data.get("status"), data.get("modules"), data.get("seen"))
        if res.get("error"):
            raise HTTPException(400, res["error"])
        res["notified"] = await links.notify_ready(root, tenants, key)  # Wünschende bekommen Bescheid
        return res

    # --- Unterstützung für den Entwickler ---
    @app.get("/app/api/donate")
    async def donate_view(request: Request):
        ctx(request)
        from . import donate
        return donate.public_view(root)

    @app.post("/app/api/donate/start")
    async def donate_start(request: Request):
        _, svc, _ = ctx(request)
        from . import donate
        data = await request.json()
        res = donate.start(root, svc, data.get("consent") is True, bool(data.get("public")),
                           str(data.get("name") or ""), str(data.get("greet") or ""))
        if res.get("error"):
            raise HTTPException(400, res["error"])
        return res

    def pending_uid(request: Request) -> int:
        """Nur für die Warte-Seite: Sitzung eines Kontos, das noch auf die Freigabe wartet."""
        tok = request.cookies.get(COOKIE) or ""
        rows = root.store.query("SELECT s.user_id, u.status FROM app_sessions s JOIN app_users u ON u.id = s.user_id "
                                "WHERE s.token_hash = ?", (_h(tok),)) if tok else []
        if not rows or rows[0]["status"] != PENDING:
            raise HTTPException(401, "Nicht angemeldet")
        return rows[0]["user_id"]

    @app.get("/app/api/donate/pending")
    async def donate_view_pending(request: Request):
        pending_uid(request)
        from . import donate
        return donate.public_view(root)

    @app.post("/app/api/donate/pending/start")
    async def donate_start_pending(request: Request):
        uid = pending_uid(request)
        from . import donate
        data = await request.json()
        res = donate.start(root, None, data.get("consent") is True, bool(data.get("public")),
                           str(data.get("name") or ""), str(data.get("greet") or ""), acct=f"wartet-{uid}")
        if res.get("error"):
            raise HTTPException(400, res["error"])
        return res

    @app.get("/app/api/admin/donate")
    async def admin_donate(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        from . import donate
        return donate.admin_view(root)

    @app.post("/app/api/admin/donate")
    async def admin_donate_set(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        from . import donate
        data = await request.json()
        if data.get("config"):
            res = donate.set_config(root, data["config"])
        elif data.get("add"):
            res = donate.admin_add(root, str(data.get("name") or ""), str(data.get("greet") or ""),
                                   bool(data.get("public")))
        else:
            res = donate.admin_set(root, str(data.get("id") or ""), data.get("status"), bool(data.get("delete")),
                                   False if data.get("private") else None)
        if res.get("error"):
            raise HTTPException(400, res["error"])
        return res

    @app.get("/app/api/admin/aicost")
    async def admin_aicost(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        from . import aicost
        now = root.now()
        last = (now.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        from .llm import PREM_BUDGET_EUR
        return {"month": now.strftime("%Y-%m"), "rows": aicost.report(root.store, now.strftime("%Y-%m")),
                "last_month": last, "last_rows": aicost.report(root.store, last), "day": now.day,
                "prem_budget": float(root.store.get("ai_prem_budget") or PREM_BUDGET_EUR)}

    @app.post("/app/api/admin/aicost")
    async def admin_aicost_set(request: Request):
        """KI-Budget je Premium-Konto und Monat (für das starke Modell bei schweren Fragen)."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        try:
            v = round(float(str((await request.json()).get("prem_budget")).replace(",", ".")), 2)
        except (TypeError, ValueError):
            raise HTTPException(400, "Bitte einen Betrag in Euro eingeben.") from None
        if not 0 <= v <= 100:
            raise HTTPException(400, "Bitte einen Betrag zwischen 0 und 100 € eingeben.")
        root.store.set("ai_prem_budget", v)
        return {"ok": True, "prem_budget": v}

    @app.get("/app/api/admin")
    async def admin(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        auto_approve()
        from . import errors as err
        from . import quiz
        ov = admin_overview(root)
        week = (root.now() - timedelta(days=7)).isoformat()
        errs: dict[int, int] = {}
        for e in err.recent(root, 200):
            if (e.get("last") or "") >= week and not e.get("transient"):
                for k, n in (e.get("users") or {}).items():
                    errs[int(k)] = errs.get(int(k), 0) + n
        from .tenants import premium_info, pro_info
        for u in ov["users"]:
            u["errors"] = errs.get(u["id"], 0)
            f = tenants.folder_of(u["id"]) if tenants is not None else None
            u["premium"] = premium_info(root, f) if f else None
            u["pro"] = pro_info(root, f) if f else None
            u["paid_sub"] = bool(f and pay_entry(f).get("sub_id"))
        premium_requests = [{"id": u["id"], "name": u["name"]} for u in ov["users"]
                            if u["premium"] and u["premium"]["requested"] and not u["premium"]["active"]]
        open_errs = sum(1 for e in err.recent(root, 200) if (e.get("last") or "") >= week and not e.get("transient"))
        n_prem = sum(1 for u in ov["users"] if u["premium"] and u["premium"]["active"])
        n_pro = sum(1 for u in ov["users"] if u["pro"] and u["pro"]["active"]
                    and not (u["premium"] and u["premium"]["active"]))
        return {**ov, "links": links(), "limit": tenants.daily_limit() if tenants else 0,
                "soft": tenants.soft_limit() if tenants else 0,
                "tool_stats": root.store.get("tool_stats") or {"routed": 0, "misses": {}},
                "tiers": {"free": len(ov["users"]) - n_prem - n_pro, "pro": n_pro, "premium": n_prem},
                "premium_requests": premium_requests,
                "templates": root.store.get("shortcut_templates") or {}, "errors_week": open_errs,
                "saver": bool(root.store.get(SAVER_KEY, True)),
                "app_open": quiz.is_open(root.store), "sources": quiz.sources(root.store),
                "free_upgrades": bool(root.store.get(FREE_UPGRADE_KEY, True)),
                "links_new": __import__("app.links", fromlist=["x"]).admin_list(root)["new"],
                "donate_open": __import__("app.donate", fromlist=["x"]).admin_view(root)["open"],
                "waitlist": __import__("app.waitlist", fromlist=["x"]).admin_view(root)["waiting"],
                "feedback_new": (root.store.query("SELECT COUNT(*) AS n FROM app_feedback WHERE status = 'neu'")
                                 or [{"n": 0}])[0]["n"],
                "open_signup": bool(getattr(root.settings, "app_open_signup", False)),
                "load": __import__("app.load", fromlist=["x"]).report()}

    @app.post("/app/api/admin/broadcast")
    async def admin_broadcast(request: Request):
        """Allgemeine Mitteilung an alle Nutzer – landet in jedem Chat einzeln (kein Nutzer sieht die anderen)."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        text = str((await request.json()).get("text") or "").strip()[:2000]
        if not text:
            raise HTTPException(400, "Die Nachricht ist leer.")
        n = 0
        tests = {r["folder"] for r in root.store.query("SELECT folder FROM app_users WHERE test IS NOT NULL")}
        for folder in (tenants.guest_folders() if tenants else []):
            if folder in tests:
                continue
            try:
                gsvc, _ = tenants.open(folder)
                await gsvc.wa.send(BROADCAST_PREFIX + text)
                n += 1
            except Exception:  # noqa: BLE001
                log.exception("Mitteilung an ein Konto fehlgeschlagen")
        return {"ok": True, "sent": n}

    # --- Nachrichten an das Entwickler-Team (Nutzer → Admin) -------------------------------------------------
    @app.post("/app/api/feedback")
    async def feedback_send(request: Request):
        """Nutzer schickt ein Anliegen mit Screenshots. Landet NUR beim Admin (Posteingang), nie bei anderen Nutzern."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Als Admin bekommst du die Nachrichten – schicken können sie deine Nutzer.")
        form = await request.form()
        kind = str(form.get("kind") or "sonstiges")
        kind = kind if kind in FEEDBACK_KINDS else "sonstiges"
        from .tenants import tier
        level = tier(root, svc)
        prio = level == "premium"
        if kind in PREMIUM_ONLY_KINDS and not prio:
            raise HTTPException(403, "Individuelle Einrichtungen gibt es mit Premium.")
        if not prio and legal.complete(root) and not viewing(request):  # Kostenlos & Pro: Support per E-Mail
            raise HTTPException(403, f"Schreib uns bitte per E-Mail an {legal.provider(root)['email']} – "
                                     "direkt in der App geht das mit Premium.")
        text = str(form.get("text") or "").strip()[:4000]
        if len(text) < 5:
            raise HTTPException(400, "Beschreib dein Anliegen bitte kurz (ein, zwei Sätze).")
        ups = [f for f in form.getlist("files") if hasattr(f, "read")]
        if not ups and not prio:  # Premium: Screenshot freiwillig
            raise HTTPException(400, "Bitte häng mindestens einen Screenshot an – so verstehen wir dein Anliegen schneller.")
        if len(ups) > FEEDBACK_MAX_FILES:
            raise HTTPException(400, f"Höchstens {FEEDBACK_MAX_FILES} Screenshots pro Nachricht.")
        day = root.now().date().isoformat()
        n_today = root.store.query("SELECT COUNT(*) AS n FROM app_feedback WHERE user_id = ? AND ts >= ?", (uid, day))
        if n_today and n_today[0]["n"] >= FEEDBACK_PER_DAY:
            raise HTTPException(429, "Für heute hast du schon viele Nachrichten geschickt – morgen wieder.")
        images = []
        for f in ups:
            data = await f.read(FEEDBACK_MAX_BYTES + 1)
            if len(data) > FEEDBACK_MAX_BYTES:
                raise HTTPException(413, "Ein Screenshot ist zu groß (max. 8 MB).")
            k = image_kind(data)
            if not k:
                raise HTTPException(400, "Bitte nur Bilder (Screenshots) anhängen.")
            images.append((data, k[0]))
        fid = root.store.insert("INSERT INTO app_feedback(user_id, ts, kind, text, files, status) VALUES(?,?,?,?,?,?)",
                                (uid, root.now().isoformat(timespec="seconds"), kind, text, "[]", "neu"))
        d = feedback_dir(root, fid)
        os.makedirs(d, exist_ok=True)
        names = []
        for i, (data, ext) in enumerate(images, 1):
            name = f"{i}.{ext}"
            with open(os.path.join(d, name), "wb") as fh:
                fh.write(data)
            names.append(name)
        import json as _json
        root.store.execute("UPDATE app_feedback SET files = ? WHERE id = ?", (_json.dumps(names), fid))
        who = user_row(uid)["name"]
        inner = getattr(root.wa, "_inner", root.wa)
        if prio:
            note = (f"💎 *PREMIUM – bitte innerhalb von {PRIORITY_REPLY_MIN} Min. antworten:* "
                    f"{FEEDBACK_KINDS[kind]} – in der App unter Administrator → Nachrichten (steht ganz oben).")
            asyncio.create_task(remind_priority(fid, who))
        elif level == "pro":
            note = (f"🚀 *PRO-Anfrage (Vorrang nach Premium):* {FEEDBACK_KINDS[kind]} – in der App unter "
                    "Administrator → Nachrichten.")
        else:
            note = f"📬 Neue Nachricht: {FEEDBACK_KINDS[kind]} – in der App unter Administrator → Nachrichten."
        asyncio.create_task(inner.send(note))
        asyncio.create_task(push_all(root, note.replace("*", ""), "Premium-Anfrage" if prio else
                                     "Pro-Anfrage" if level == "pro" else "Neue Nutzer-Nachricht"))
        return {"ok": True, "id": fid, "priority": prio, "level": level}

    async def remind_priority(fid: int, who: str) -> None:
        """Premium-Anfrage nach 20 Minuten noch unbeantwortet? Admin erneut erinnern."""
        await asyncio.sleep(PRIORITY_REMIND_MIN * 60)
        rows = root.store.query("SELECT reply FROM app_feedback WHERE id = ?", (fid,))
        if rows and not rows[0]["reply"]:
            inner = getattr(root.wa, "_inner", root.wa)
            txt = f"⏰ Eine Premium-Anfrage ist seit {PRIORITY_REMIND_MIN} Min. offen – noch {PRIORITY_REPLY_MIN - PRIORITY_REMIND_MIN} Min."
            await inner.send(txt)
            await push_all(root, txt, "Premium wartet")

    def premium_uids() -> set[int]:
        if tenants is None:
            return set()
        from .tenants import premium_info
        return {uid for uid, f in tenants.guest_accounts() if premium_info(root, f)["active"]}

    def pro_uids() -> set[int]:
        if tenants is None:
            return set()
        from .tenants import pro_info
        return {uid for uid, f in tenants.guest_accounts() if pro_info(root, f)["active"]}

    @app.get("/app/api/feedback")
    async def feedback_mine(request: Request):
        uid, svc, _ = ctx(request)
        rows = root.store.query("SELECT id, ts, kind, text, status, reply, reply_ts FROM app_feedback "
                                "WHERE user_id = ? ORDER BY id DESC LIMIT 30", (uid,)) if svc.guest else []
        return {"items": [{**r, "kind_label": FEEDBACK_KINDS.get(r["kind"], r["kind"])} for r in rows],
                "kinds": FEEDBACK_KINDS}

    @app.get("/app/api/admin/feedback")
    async def admin_feedback(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        import json as _json
        names = {r["id"]: r["name"] for r in root.store.query("SELECT id, name FROM app_users")}
        rows = root.store.query("SELECT * FROM app_feedback ORDER BY id DESC LIMIT 100")
        prem, pro = premium_uids(), pro_uids()
        items = [{**r, "files": _json.loads(r["files"] or "[]"), "name": names.get(r["user_id"], "gelöschtes Konto"),
                  "kind_label": FEEDBACK_KINDS.get(r["kind"], r["kind"]), "priority": r["user_id"] in prem,
                  "pro": r["user_id"] in pro}
                 for r in rows]
        # Reihenfolge offener Anfragen: Premium, dann Pro, dann alle anderen; danach nach Datum
        def rank(x: dict) -> int:
            if x["reply"] or x["status"] == "erledigt":
                return 3
            return 0 if x["priority"] else 1 if x["pro"] else 2
        items.sort(key=lambda x: (rank(x), -x["id"]))
        return {"items": items}

    @app.get("/app/api/admin/feedback/{fid}/{name}")
    async def admin_feedback_file(request: Request, fid: int, name: str):
        _, svc, _ = ctx(request)
        owner_only(svc)
        if not re.fullmatch(r"\d{1,2}\.(jpg|png|webp|heic)", name):
            raise HTTPException(404)
        path = os.path.join(feedback_dir(root, fid), name)
        if not os.path.isfile(path):
            raise HTTPException(404)
        mime = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "heic": "image/heic"}[name.split(".")[1]]
        return FileResponse(path, media_type=mime, headers={"Cache-Control": "private, max-age=86400"})

    @app.post("/app/api/admin/feedback/{fid}")
    async def admin_feedback_update(request: Request, fid: int):
        """Als erledigt markieren und/oder antworten – die Antwort landet im Chat dieses einen Nutzers."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        rows = root.store.query("SELECT * FROM app_feedback WHERE id = ?", (fid,))
        if not rows:
            raise HTTPException(404, "Nachricht nicht gefunden.")
        fb = rows[0]
        data = await request.json()
        reply = str(data.get("reply") or "").strip()[:3000]
        if reply:
            if tenants is None or not tenants.folder_of(fb["user_id"]):
                raise HTTPException(400, "Das Konto gibt es nicht mehr.")
            gsvc, _ = tenants.get(fb["user_id"])
            short = fb["text"][:80] + ("…" if len(fb["text"]) > 80 else "")
            await gsvc.wa.send(f"💬 *Antwort vom Entwickler-Team* auf deine Nachricht „{short}“:\n\n{reply}")
            root.store.execute("UPDATE app_feedback SET reply = ?, reply_ts = ?, status = 'beantwortet' WHERE id = ?",
                               (reply, root.now().isoformat(timespec="seconds"), fid))
        status = data.get("status")
        if status in ("neu", "gelesen", "erledigt"):
            root.store.execute("UPDATE app_feedback SET status = ? WHERE id = ?", (status, fid))
        return {"ok": True}

    @app.get("/app/api/admin/errors")
    async def admin_errors(request: Request):
        """Fehler-Übersicht: wann, wo, bei wem (nur Name). Inhalte sind vorher bereinigt, Nachrichten nie enthalten."""
        uid, svc, _ = ctx(request)
        owner_only(svc)
        from . import errors as err
        names = {r["id"]: r["name"] for r in root.store.query("SELECT id, name FROM app_users")}
        out = []
        for e in err.recent(root, 40):
            who = [("Du" if int(k) == uid else names.get(int(k), "gelöschtes Konto")) for k in (e.get("users") or {})]
            out.append({"fp": e["fp"], "first": e.get("first"), "last": e.get("last"), "count": e.get("count", 1),
                        "where": e.get("where", ""), "type": e.get("type", ""), "msg": e.get("msg", ""),
                        "users": who, "transient": bool(e.get("transient")), "issue": e.get("issue"),
                        "reported": e.get("reported")})
        return {"errors": out, "repo": root.settings.github_repo if root.settings.github_token else ""}

    @app.post("/app/api/admin/errors/{fp}/delete")
    async def admin_error_delete(request: Request, fp: str):
        _, svc, _ = ctx(request)
        owner_only(svc)
        from . import errors as err
        if not re.fullmatch(r"[0-9a-f]{6,64}", fp) or not err.delete(root, fp):
            raise HTTPException(404, "Fehler nicht gefunden.")
        return {"ok": True}

    @app.post("/app/api/admin/settings")
    async def admin_settings(request: Request):
        """Tageslimit für Nutzer und Kurzbefehl-Vorlagen (iCloud-Links) einstellen."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        data = await request.json()
        if "limit" in data:
            try:
                n = int(data["limit"])
            except (TypeError, ValueError):
                raise HTTPException(400, "Bitte eine Zahl eingeben.") from None
            if not 10 <= n <= 2000:
                raise HTTPException(400, "Das Limit muss zwischen 10 und 2000 liegen.")
            root.store.set("guest_daily_limit", n)
        if "soft" in data:
            try:
                n = int(data["soft"])
            except (TypeError, ValueError):
                raise HTTPException(400, "Bitte eine Zahl eingeben.") from None
            if not 5 <= n <= 2000:
                raise HTTPException(400, "Die ausführlichen Antworten müssen zwischen 5 und 2000 liegen.")
            root.store.set("guest_soft_limit", n)
        if "saver" in data:
            root.store.set(SAVER_KEY, bool(data["saver"]))
        if "free_upgrades" in data:
            root.store.set(FREE_UPGRADE_KEY, bool(data["free_upgrades"]))
        if "templates" in data and isinstance(data["templates"], dict):
            tpl = {}
            for k in ("wecker", "screen", "fokus_an", "fokus_aus"):
                v = str(data["templates"].get(k) or "").strip()
                if v and not re.match(r"^https://(www\.)?icloud\.com/shortcuts/[0-9a-f]{20,}$", v):
                    raise HTTPException(400, "Bitte einen iCloud-Kurzbefehl-Link einfügen (https://www.icloud.com/shortcuts/…).")
                if v:
                    tpl[k] = v
            root.store.set("shortcut_templates", tpl)
        return {"ok": True}

    @app.post("/app/api/admin/pause")
    async def admin_pause(request: Request):
        """Konto pausieren (kommt nicht mehr in die App, Daten bleiben) oder wieder freigeben."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        data = await request.json()
        uid = int(data.get("id") or 0)
        if not root.store.query("SELECT id FROM app_users WHERE id = ? AND folder IS NOT NULL", (uid,)):
            raise HTTPException(404, "Konto nicht gefunden.")
        paused = root.store.get(PAUSED_KEY) or {}
        if data.get("on"):
            paused[str(uid)] = root.now().isoformat()
        else:
            paused.pop(str(uid), None)
        root.store.set(PAUSED_KEY, paused)
        return {"ok": True, "paused": str(uid) in paused}

    @app.post("/app/api/admin/remove")
    async def admin_remove(request: Request):
        """Konto eines Nutzers entfernen (mit allen seinen Daten)."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        uid = int((await request.json()).get("id") or 0)
        rows = root.store.query("SELECT folder FROM app_users WHERE id = ? AND folder IS NOT NULL", (uid,))
        if not rows:
            raise HTTPException(404, "Konto nicht gefunden.")
        forget_user(root, uid)
        tenants.delete(rows[0]["folder"])
        return {"ok": True}

    @app.get("/app/installieren", include_in_schema=False)
    async def install_page(code: str = "", admin: int = 0):
        return HTMLResponse(install_html(re.sub(r"[^A-Z0-9-]", "", code.upper())[:9], bool(admin)),
                            headers={"Cache-Control": "no-store"})

    @app.post("/app/api/logout")
    async def logout(request: Request):
        tok = request.cookies.get(COOKIE)
        if tok and viewing(request):  # in der Testansicht: nur zurück zum Admin-Konto, nicht abmelden
            root.store.execute("UPDATE app_sessions SET view_as = NULL WHERE token_hash = ?", (_h(tok),))
            return JSONResponse({"ok": True, "back": True})
        if tok:
            root.store.execute("DELETE FROM app_sessions WHERE token_hash = ?", (_h(tok),))
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE, path="/app")
        return resp

    # Konto (wie Apple-Account): Name, Bild, Geräte, verbundene Dienste
    def avatar_path(svc: Services) -> str:
        return os.path.join(svc.settings.data_dir, "app_avatar.jpg")

    def device_name(ua: str) -> str:
        ua = ua or ""
        for key, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Macintosh", "Mac"),
                          ("Windows", "Windows-PC"), ("Linux", "Linux")):
            if key in ua:
                return name
        return "Gerät"

    def user_row(uid: int) -> dict:
        rows = root.store.query("SELECT name, created, email, pw_hash, pw_changed, folder FROM app_users WHERE id = ?",
                                (uid,))
        if not rows:
            raise HTTPException(401, "Nicht angemeldet")
        return rows[0]

    @app.get("/app/api/account")
    async def account(request: Request):
        uid, svc, _ = ctx(request)
        me_hash = _h(request.cookies.get(COOKIE, ""))
        user = user_row(uid)
        sessions = [{"id": r["token_hash"][:12], "device": device_name(r["device"]), "created": r["created"],
                     "last_seen": r["last_seen"], "current": r["token_hash"] == me_hash}
                    for r in root.store.query("SELECT * FROM app_sessions WHERE user_id = ? ORDER BY last_seen DESC",
                                              (uid,))]
        services = [] if svc.guest else [
            {"name": "Telegram", "icon": "telegram", "color": "white", "ok": getattr(svc.wa, "owner_chat_id", None) is not None},
            {"name": "Google Mail", "icon": "gmail", "color": "white", "ok": svc.gmail.configured,
             "detail": svc.gmail.user if svc.gmail.configured else ""},
            {"name": "iCloud-Kalender", "icon": "icloud", "color": "white", "ok": svc.calendar.configured},
            {"name": "WebUntis", "icon": "untis", "color": "white", "ok": svc.untis.configured},
            {"name": "Govee-Licht", "icon": "govee", "color": "white", "ok": svc.govee.configured},
        ]
        stats = {
            "messages": svc.store.query("SELECT COUNT(*) AS n FROM messages")[0]["n"],
            "todos_done": svc.store.query("SELECT COUNT(*) AS n FROM todos WHERE done = 1")[0]["n"],
            "memories": len(svc.store.memories()),
        }
        email = user["email"]
        return {"free_upgrades": bool(root.store.get(FREE_UPGRADE_KEY, True)),
                "name": user["name"] or "Ich", "since": user["created"], "avatar": os.path.exists(avatar_path(svc)),
                "email": email, "email_suggest": "" if email or svc.guest else (svc.gmail.user or ""),
                "has_password": bool(user["pw_hash"]), "pw_changed": user["pw_changed"], "guest": svc.guest,
                "sessions": sessions, "services": services, "stats": stats}

    @app.post("/app/api/account")
    async def account_update(request: Request):
        uid, _, _ = ctx(request)
        data = await request.json()
        name = str(data.get("name") or "").strip()[:60]
        if not name:
            raise HTTPException(400, "Bitte einen Namen eingeben")
        root.store.execute("UPDATE app_users SET name = ? WHERE id = ?", (name, uid))
        return {"ok": True, "name": name}

    @app.get("/app/api/account/avatar")
    async def avatar_get(request: Request):
        _, svc, _ = ctx(request)
        if not os.path.exists(avatar_path(svc)):
            raise HTTPException(404)
        return FileResponse(avatar_path(svc), media_type="image/jpeg", headers={"Cache-Control": "no-cache"})

    @app.post("/app/api/account/email")
    async def account_email(request: Request):
        uid, _, _ = ctx(request)
        data = await request.json()
        email = str(data.get("email") or "").strip()
        if not EMAIL_RE.match(email):
            raise HTTPException(400, "Das sieht nicht wie eine E-Mail-Adresse aus.")
        row = user_row(uid)
        if row["pw_hash"] and not check_pw(str(data.get("password") or ""), row["pw_hash"]):
            raise HTTPException(400, "Passwort falsch.")
        if root.store.query("SELECT id FROM app_users WHERE lower(email) = ? AND id != ?", (email.lower(), uid)):
            raise HTTPException(400, "Diese E-Mail gehört schon zu einem anderen Konto.")
        root.store.execute("UPDATE app_users SET email = ? WHERE id = ?", (email, uid))
        notify(uid, f"✉️ Die E-Mail-Adresse deines YPA-Kontos ist jetzt {email}.")
        return {"ok": True}

    @app.post("/app/api/account/password")
    async def account_password(request: Request):
        uid, _, _ = ctx(request)
        data = await request.json()
        row = user_row(uid)
        if row["pw_hash"] and not check_pw(str(data.get("current") or ""), row["pw_hash"]):
            raise HTTPException(400, "Aktuelles Passwort falsch.")
        new = str(data.get("new") or "")
        if not _pw_ok(new):
            raise HTTPException(400, "Mindestens 8 Zeichen, mit Buchstaben und Zahlen.")
        if not row["email"]:
            raise HTTPException(400, "Lege zuerst eine E-Mail-Adresse fest.")
        if uid != owner_id(root):
            await need_code("password", str(uid), data.get("code"), row["email"])
        root.store.execute("UPDATE app_users SET pw_hash = ?, pw_changed = ? WHERE id = ?",
                           (hash_pw(new), root.now().isoformat(), uid))
        # Wie bei Apple: andere Geräte werden abgemeldet
        root.store.execute("DELETE FROM app_sessions WHERE user_id = ? AND token_hash != ?",
                           (uid, _h(request.cookies.get(COOKIE, ""))))
        notify(uid, "🔐 Das Passwort deines YPA-Kontos wurde geändert. Warst du das nicht? Melde dich sofort.")
        return {"ok": True}

    @app.post("/app/api/account/avatar")
    async def avatar_set(request: Request):
        _, svc, _ = ctx(request)
        form = await request.form()
        up = form.get("file")
        if up is None or not hasattr(up, "read"):
            raise HTTPException(400, "Kein Bild")
        data = await up.read()
        try:
            from PIL import Image, ImageOps
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
            side = min(img.size)
            img = img.crop(((img.width - side) // 2, (img.height - side) // 2,
                            (img.width + side) // 2, (img.height + side) // 2)).resize((320, 320))
            img.save(avatar_path(svc), "JPEG", quality=88)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, "Das Bild konnte nicht gelesen werden.") from e
        return {"ok": True}

    @app.get("/app/api/account/export")
    async def account_export(request: Request):
        """Alle eigenen Daten herunterladen (DSGVO-Auskunft)."""
        uid, svc, _ = ctx(request)
        from .tenants import export_data
        user = user_row(uid)
        body = {"konto": {"name": user["name"], "email": user["email"], "seit": user["created"]},
                "daten": export_data(svc)}
        return JSONResponse(body, headers={"Content-Disposition": 'attachment; filename="ypa-meine-daten.json"'})

    @app.get("/app/api/account/export.zip")
    async def account_export_zip(request: Request):
        """Alle eigenen Daten als ZIP: Chat zum Lesen, alle Daten als JSON und alle eigenen Dateien."""
        uid, svc, _ = ctx(request)
        from . import premium
        user = user_row(uid)
        acc = {"name": user["name"], "email": user["email"], "seit": user["created"]}
        data = await asyncio.to_thread(premium.export_zip, svc, acc, files_dir(svc))
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="ypa-meine-daten.zip"'})

    # --- Familien-Abo -----------------------------------------------------------------------------------------
    def family_view(uid: int, svc: Services) -> dict:
        from .tenants import (
            FAMILY_PLANS,
            family_free_slots,
            family_head,
            family_invites,
            family_members,
            family_plan,
            folder_of_svc,
        )
        folder = folder_of_svc(svc)
        names = {r["folder"]: (r["id"], (r["name"] or "").split(" ")[0])
                 for r in root.store.query("SELECT id, folder, name FROM app_users WHERE folder IS NOT NULL")}
        head = family_head(root, folder)
        if head:
            plan = family_plan(root, head)
            return {"role": "member", "plan": plan, "plan_name": FAMILY_PLANS.get(plan or "", {}).get("name"),
                    "head_name": names.get(head, (0, "?"))[1], "active": bool(plan), "plans": FAMILY_PLANS}
        plan = family_plan(root, folder)
        if not plan:
            return {"role": "none", "plans": FAMILY_PLANS}
        base = (root.settings.base_url or "").rstrip("/")
        invs = sorted(family_invites(root, folder), key=lambda i: i["created"], reverse=True)
        return {"role": "head", "plan": plan, "plan_name": FAMILY_PLANS[plan]["name"],
                "slots": FAMILY_PLANS[plan]["slots"], "free": family_free_slots(root, folder), "plans": FAMILY_PLANS,
                "members": [{"id": names.get(m, (0, ""))[0], "name": names.get(m, (0, "?"))[1]}
                            for m in family_members(root, folder)],
                "invites": [{"code": i["code"], "link": f"{base}/app/installieren?code={i['code']}",
                             "note": i.get("note") or "", "created": i["created"], "used": bool(i.get("used_by")),
                             "used_name": i.get("used_name"), "used_at": i.get("used_at"),
                             "left": bool(i.get("left_at"))} for i in invs]}

    @app.get("/app/api/tarife")
    async def tarife_get(request: Request):
        """Für „Tarife vergleichen“: Pro-Pakete je Modul und Preise (Schüler −30 %)."""
        ctx(request)
        from .tenants import PRO_PLANS
        f = lambda v: v.replace(".", ",").removesuffix(",00")  # noqa: E731
        return {"plans": {k: list(v["extras"]) for k, v in PRO_PLANS.items()},
                "names": {k: v["name"] for k, v in PRO_PLANS.items()},
                "price": {k: {"pro": f(paypal.price("pro", "monat", k == "schueler")),
                              "premium": f(paypal.price("premium", "monat", k == "schueler")),
                              "year": f(paypal.price("premium", "jahr", k == "schueler"))} for k in PRO_PLANS}}

    @app.get("/app/api/family")
    async def family_get(request: Request):
        uid, svc, _ = ctx(request)
        if not svc.guest:
            return {"role": "admin", "plans": __import__("app.tenants", fromlist=["x"]).FAMILY_PLANS}
        return family_view(uid, svc)

    @app.post("/app/api/family/invite")
    async def family_invite(request: Request):
        uid, svc, _ = ctx(request)
        from .tenants import family_new_invite, folder_of_svc
        data = await request.json() if await request.body() else {}
        try:
            family_new_invite(root, folder_of_svc(svc), str(data.get("note") or ""))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return family_view(uid, svc)

    @app.post("/app/api/family/revoke")
    async def family_revoke_ep(request: Request):
        uid, svc, _ = ctx(request)
        from .tenants import family_revoke, folder_of_svc
        if not family_revoke(root, folder_of_svc(svc), str((await request.json()).get("code") or "")):
            raise HTTPException(400, "Diesen Link gibt es nicht mehr oder er wurde schon benutzt.")
        return family_view(uid, svc)

    def family_kick(member_folder: str, text: str) -> None:
        from .tenants import family_leave
        family_leave(root, member_folder)
        if tenants is not None:
            msvc, _ = tenants.open(member_folder)
            msvc.store.note("konto", text)
            tenants.reload(member_folder)

    @app.post("/app/api/family/remove")
    async def family_remove(request: Request):
        """Hauptkonto entfernt ein Mitglied (dessen Daten bleiben, nur Premium über die Familie endet)."""
        uid, svc, _ = ctx(request)
        from .tenants import family_members, folder_of_svc
        mid = int((await request.json()).get("id") or 0)
        mf = tenants.folder_of(mid) if tenants is not None else None
        if not mf or mf not in family_members(root, folder_of_svc(svc)):
            raise HTTPException(404, "Dieses Mitglied gibt es nicht.")
        family_kick(mf, "👨‍👩‍👧 Du bist nicht mehr im Familien-Abo. Deine Daten bleiben erhalten. Wähle ein "
                        "kostenloses Modul oder hol dir Premium selbst – im Profil.")
        return family_view(uid, svc)

    @app.post("/app/api/family/leave")
    async def family_leave_ep(request: Request):
        uid, svc, _ = ctx(request)
        from .tenants import family_head, folder_of_svc
        folder = folder_of_svc(svc)
        head = family_head(root, folder)
        if not head:
            raise HTTPException(400, "Du bist in keiner Familie.")
        family_kick(folder, "👨‍👩‍👧 Du hast das Familien-Abo verlassen. Deine Daten bleiben erhalten.")
        hrow = root.store.query("SELECT id FROM app_users WHERE folder = ?", (head,))
        if hrow and tenants is not None:
            hsvc, _ = tenants.get(hrow[0]["id"])
            hsvc.store.note("konto", f"👨‍👩‍👧 {user_name(uid)} hat die Familie verlassen – ein Platz ist wieder frei.")
        return {"ok": True}

    # --- Premium-Funktionen ---------------------------------------------------------------------------------
    def premium_only(svc):
        from . import premium
        if not premium.has(root, svc):
            raise HTTPException(403, "Das gibt es mit Premium.")

    def feature_only(svc, key: str):
        """Premium oder Pro mit dieser Funktion im Modul-Paket (siehe tenants.PRO_PLANS)."""
        from . import premium
        if not premium.feature(root, svc, key):
            raise HTTPException(403, "Das gibt es mit Pro oder Premium.")

    @app.get("/app/api/premium/features")
    async def premium_features(request: Request):
        _, svc, _ = ctx(request)
        from . import premium
        return {"has": premium.has(root, svc), "proactive": premium.proactive(svc),
                "assistant": premium.assistant_get(svc)}

    # --- Einrichtung › Premium: Morgenbrief, Routinen & Beobachtungen (ohne KI) ---
    def _extras(svc) -> set:
        from .tenants import pro_extras
        return set(pro_extras(root, svc)) if svc.guest else {"morgenbrief", "routinen", "beobachten", "hintergrund"}

    @app.get("/app/api/premium/brief")
    async def brief_get(request: Request):
        _, svc, _ = ctx(request)
        from . import pro
        return {"has": "morgenbrief" in _extras(svc), **pro.brief_prefs(svc)}

    @app.get("/app/api/premium/brief/now")
    async def brief_now(request: Request):
        """Morgenbrief jetzt ansehen (ohne KI, nur aus den eigenen Diensten)."""
        _, svc, _ = ctx(request)
        if "morgenbrief" not in _extras(svc):
            raise HTTPException(403, "Der Morgenbrief ist in Premium enthalten.")
        from . import pro
        return {"text": await pro.guest_brief(svc)}

    @app.post("/app/api/premium/brief")
    async def brief_set(request: Request):
        _, svc, _ = ctx(request)
        if "morgenbrief" not in _extras(svc):
            raise HTTPException(403, "Der Morgenbrief ist in Premium enthalten.")
        from . import pro
        try:
            return {"ok": True, **pro.set_brief_prefs(svc, await request.json())}
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @app.get("/app/api/premium/routines")
    async def routines_get(request: Request):
        _, svc, _ = ctx(request)
        from . import agent
        ex = _extras(svc)
        return {"routinen": agent.list_routines(svc) if "routinen" in ex else None,
                "beobachten": agent.list_watches(svc) if "beobachten" in ex else None}

    @app.delete("/app/api/premium/routines/{kind}/{rid}")
    async def routines_delete(request: Request, kind: str, rid: int):
        _, svc, _ = ctx(request)
        from . import agent
        if kind == "routine":
            return agent.delete_routine(svc, rid)
        if kind == "watch":
            return agent.delete_watch(svc, rid)
        raise HTTPException(404, "Unbekannt")

    @app.get("/app/api/premium/watch")
    async def premium_watch(request: Request):
        _, svc, _ = ctx(request)
        feature_only(svc, "abos")
        from . import planner
        return {**planner.summary(svc), "erledigt": [x for x in planner.items(svc, True) if x["erledigt"]][:20]}

    @app.post("/app/api/premium/watch")
    async def premium_watch_set(request: Request):
        """Abo/Vertrag/Frist hinzufügen, abhaken, zurückholen oder löschen."""
        _, svc, _ = ctx(request)
        feature_only(svc, "abos")
        from . import planner
        data = await request.json()
        try:
            if isinstance(data.get("add"), dict):
                a = data["add"]
                planner.add_item(svc, str(a.get("kind") or ""), str(a.get("name") or ""), a.get("end_date"),
                                 a.get("notice_days"), a.get("cost"), a.get("period") or None, a.get("note"))
            elif data.get("id"):
                if data.get("delete"):
                    planner.delete_item(svc, int(data["id"]))
                else:
                    planner.set_done(svc, int(data["id"]), bool(data.get("done", True)))
            else:
                raise ValueError("Nichts zu tun.")
        except (TypeError, ValueError) as e:
            raise HTTPException(400, str(e)) from None
        return {**planner.summary(svc), "erledigt": [x for x in planner.items(svc, True) if x["erledigt"]][:20]}

    @app.post("/app/api/premium/plans")
    async def premium_plans_set(request: Request):
        _, svc, _ = ctx(request)
        feature_only(svc, "ziele")
        from . import planner
        data = await request.json()
        if data.get("delete"):
            planner.delete_plan(svc, int(data.get("id") or 0), bool(data.get("with_todos", True)))
        elif isinstance(data.get("add"), dict):  # Ziel direkt auf der Seite: eigene Schritte, ohne KI
            a = data["add"]
            try:
                planner.plan_backwards(svc, str(a.get("title") or ""), a.get("deadline"), a.get("steps") or [])
            except ValueError as e:
                raise HTTPException(400, str(e))
        return {"plaene": planner.plans(svc)}

    @app.get("/app/api/premium/saved")
    async def premium_saved(request: Request):
        _, svc, _ = ctx(request)
        premium_only(svc)
        from . import planner
        return planner.saved(svc)

    # --- Fehler aus der App (Browser) melden – landen in der automatischen Fehlerprüfung ---------------------
    @app.post("/app/api/client-error")
    async def client_error(request: Request):
        ctx(request)
        try:
            data = await request.json()
        except Exception:  # noqa: BLE001
            data = {}
        where = re.sub(r"[^\w äöüÄÖÜß-]", "", str(data.get("where") or "App"))[:40]
        msg = str(data.get("msg") or "")[:300]
        stack = str(data.get("stack") or "")[:1200]
        from . import errors
        errors.record(root, f"Browser: {where}", message=f"{msg}\n{stack}".strip())
        return {"ok": True}

    # --- Monatsbericht (ohne KI) -------------------------------------------------------------------------------
    @app.get("/app/api/monthly")
    async def monthly_report(request: Request, month: str = "", bar: int = 0):
        _, svc, _ = ctx(request)
        from . import monthly, premium
        if month and not re.fullmatch(r"\d{4}-\d{2}", month):
            raise HTTPException(400, "Monat bitte als JJJJ-MM")
        if bar:
            return monthly.bar_info(svc) | {"premium": premium.feature(root, svc, "monatsbericht")}
        if not premium.feature(root, svc, "monatsbericht"):  # Vorschau: eine Zahl, ganz ab Pro
            r = monthly.report(svc, month or None)
            return {"locked": True, "titel": r["titel"], "erledigt": r["erledigt"], "name": r["name"]}
        r = monthly.report(svc, month or None)
        monthly.mark_seen(svc, r["monat"])
        return r

    # --- Geteilte Listen + Rezepte -------------------------------------------------------------------------
    def lists_me(request: Request):
        uid, svc, _ = ctx(request)
        from . import lists as L
        from .tenants import folder_of_svc
        L.ensure(root)
        return svc, folder_of_svc(svc), L

    def lists_err(e: Exception):
        if isinstance(e, LookupError):
            raise HTTPException(404, str(e).strip("'\"")) from e
        if isinstance(e, PermissionError):
            raise HTTPException(403, str(e)) from e
        raise HTTPException(400, str(e)) from e

    @app.get("/app/api/lists")
    async def lists_overview(request: Request):
        svc, me, L = lists_me(request)
        from . import premium
        can = premium.can_share_lists(root, svc)
        if not svc.store.get("lists_given"):  # jedes Konto bekommt einmal eine Einkaufsliste geschenkt
            svc.store.set("lists_given", 1)
            if not any(x["kind"] == "einkauf" for x in L.my_lists(root, me)):
                L.create(root, me, "Einkaufsliste", "einkauf")
        rights = premium.list_rights(root, svc, L, me)
        todos = svc.store.open_todos() if hasattr(svc.store, "open_todos") else []
        today = svc.now().date().isoformat()
        over = sum(1 for t in todos if (t.get("due") or "9") < today)
        return {"lists": L.overview(root, me), "can_create": can, "mode": True, **rights,
                "todos": {"open": len(todos), "overdue": over}, "favs": L.favs(svc), "kinds": L.KINDS}

    @app.post("/app/api/lists")
    async def lists_change(request: Request):
        svc, me, L = lists_me(request)
        data = await request.json()
        try:
            if "create" in data:
                from . import premium
                c = data["create"] or {}
                kind = c.get("kind", "frei")
                if not premium.can_share_lists(root, svc):
                    if kind not in premium.list_rights(root, svc, L, me)["can_add"]:
                        raise HTTPException(403, "Ohne Premium gibt es je eine Einkaufs- und eine Wunschliste. "
                                                 "Weitere eigene Listen gehen mit Premium.")
                    c = {"name": L.KINDS[kind][1]}  # Name fest – umbenennen geht mit Premium
                return {"ok": True, "list": L.create(root, me, c.get("name", ""), kind, c.get("budget"), c.get("for_name"))}
            if "join" in data:
                r = L.join(root, str(data["join"]), me)
                if not r["schon"]:
                    L.notify(root, r["id"], me, "fertig", f"{L.actor(root, me)} macht jetzt bei der Liste mit.")
                return {"ok": True, "list": r}
            lid = int(data.get("id") or 0)
            if ("rename" in data or data.get("invite")) and not premium_lists(svc):
                raise HTTPException(403, "Umbenennen und andere einladen geht mit Pro oder Premium.")
            if "rename" in data:
                L.rename(root, lid, me, data["rename"])
            elif "notify" in data:
                L.set_notify(root, lid, me, data["notify"])
            elif data.get("delete"):
                return {"ok": True, "result": L.delete_or_leave(root, lid, me)}
            elif "remove_member" in data:
                L.remove_member(root, lid, me, str(data["remove_member"]))
            elif data.get("invite"):
                return {"ok": True, "invite": L.invite(root, lid, me)}
            else:
                raise ValueError("Unbekannte Aktion.")
            return {"ok": True}
        except HTTPException:
            raise
        except (ValueError, LookupError, PermissionError) as e:
            lists_err(e)

    def premium_lists(svc) -> bool:
        from . import premium
        return premium.can_share_lists(root, svc)

    @app.get("/app/api/lists/invite/{code}")
    async def lists_invite_info(code: str, request: Request):
        _svc, _me, L = lists_me(request)
        info = L.invite_info(root, code)
        if not info:
            raise HTTPException(404, "Der Code stimmt nicht oder ist abgelaufen.")
        return info

    @app.get("/app/api/lists/{lid}")
    async def lists_detail(lid: int, request: Request):
        svc, me, L = lists_me(request)
        try:
            d = L.detail(root, lid, me)
        except LookupError as e:
            lists_err(e)
        d["favs"] = L.favs(svc) if d["kind"] == "einkauf" else []  # Gerichte nur bei der Einkaufsliste
        d["can_rename"] = d["can_invite"] = premium_lists(svc)
        if d["kind"] == "wunsch":  # Ideen vom Assistenten, passend zu Interessen & Hobbys
            from . import wunschideen as W
            if W.due(svc) and svc.llm is not None:
                asyncio.create_task(W.run(svc, [i["text"] for i in d["items"]]))
            ws = W.state(svc)
            d["ideen"], d["ideen_laeuft"] = ws["ideas"], W.running(ws, svc.now()) or W.due(svc)
        from . import finanzen as F
        if d["kind"] == "einkauf":
            d["est_summe"], d["angebote"] = F.liste_schaetzen(svc, d["items"])
        elif d["kind"] in ("wunsch", "geschenk"):
            est, _run = F.wish_state(svc)
            tot = 0
            for it in d["items"]:
                e = est.get(str(it["id"]))
                it["est"] = e
                if not it["done"]:
                    tot += it.get("price") or (e or {}).get("cents") or 0
            d["est_summe"], d["est_laeuft"] = tot, F.wish_running(svc, lid)
        return d

    @app.post("/app/api/lists/{lid}/ideas")
    async def lists_ideas(lid: int, request: Request):
        """Wunsch-Idee übernehmen ({take}), wegtippen ({drop}) oder neue holen ({more})."""
        svc, me, L = lists_me(request)
        from . import wunschideen as W
        data = await request.json()
        try:
            d = L.detail(root, lid, me)
        except LookupError as e:
            lists_err(e)
        if d["kind"] != "wunsch":
            raise HTTPException(400, "Ideen gibt es nur bei Wunschlisten.")
        if data.get("take"):
            it = W.take(svc, str(data["take"]))
            if not it:
                raise HTTPException(404, "Diese Idee gibt es nicht mehr.")
            L.add_items(root, lid, me, [it["t"]], None, (it["price"] / 100) if it.get("price") else None)
        elif data.get("drop"):
            W.dismiss(svc, str(data["drop"]))
        elif data.get("more"):
            s = W.state(svc)
            if not W.running(s, svc.now()) and svc.llm is not None:
                asyncio.create_task(W.run(svc, [i["text"] for i in d["items"]]))
        return {"ok": True}

    @app.post("/app/api/lists/{lid}/ask")
    async def lists_ask(lid: int, request: Request):
        """Assistent schätzt im Hintergrund die Preise der Wünsche (Internet-Recherche)."""
        svc, me, L = lists_me(request)
        premium_only(svc)
        from . import finanzen as F
        try:
            d = L.detail(root, lid, me)
        except LookupError as e:
            lists_err(e)
        if d["kind"] not in ("wunsch", "geschenk"):
            raise HTTPException(400, "Das geht nur bei Wunsch- und Geschenklisten.")
        if not F.wish_running(svc, lid):
            asyncio.create_task(F.wish_run(svc, root, lid, me))
        return {"ok": True}

    @app.post("/app/api/lists/{lid}/items")
    async def lists_items(lid: int, request: Request):
        svc, me, L = lists_me(request)
        data = await request.json()
        who = L.actor(root, me)
        try:
            if "add" in data:
                texts = [str(t) for t in (data["add"] if isinstance(data["add"], list) else [data["add"]])][:40]
                ids = L.add_items(root, lid, me, texts, data.get("dish"), data.get("price"))
                if ids:
                    what = f"„{texts[0][:40]}“" if len(ids) == 1 else f"{len(ids)} Sachen" + (
                        f" für {data['dish']}" if data.get("dish") else "")
                    L.notify(root, lid, me, "aenderung", f"{who} hat {what} hinzugefügt.")
                return {"ok": True, "added": len(ids)}
            iid = int(data.get("item") or 0)
            if "done" in data:
                all_done = L.set_done(root, lid, me, iid, bool(data["done"]))
                if data["done"]:
                    it = L._item(root, lid, iid)
                    L.notify(root, lid, me, "aenderung", f"{who} hat „{it['text'][:40]}“ erledigt.")
                if all_done:
                    L.notify(root, lid, me, "fertig", "Alles erledigt 🎉 Die Liste ist leer.")
                return {"ok": True, "all_done": all_done}
            if data.get("delete"):
                L.delete_item(root, lid, me, iid)
                return {"ok": True}
            if data.get("clear_done"):
                return {"ok": True, "removed": L.clear_done(root, lid, me)}
            if data.get("clear_all"):
                n = L.clear_all(root, lid, me)
                if n:
                    L.notify(root, lid, me, "aenderung", f"{who} hat die ganze Liste geleert.")
                return {"ok": True, "removed": n}
            if "edit" in data:
                e = data["edit"] or {}
                it = L.edit_item(root, lid, me, iid, e.get("text"), e.get("assignee", "-"), e.get("due", "-"),
                                 e.get("price", "-"))
                na = it.get("new_assignee")
                if na and na != me and na != it.get("assignee"):
                    due = e.get("due") if e.get("due") not in (None, "-") else it.get("due")
                    when = f" (bis {due[8:10]}.{due[5:7]}.)" if due else ""
                    L.notify(root, lid, me, "zugeteilt", f"{who} hat dir „{it['text'][:40]}“ zugeteilt{when}.", to=[na])
                return {"ok": True}
            raise ValueError("Unbekannte Aktion.")
        except (ValueError, LookupError, PermissionError) as e:
            lists_err(e)

    @app.get("/app/api/recipes")
    async def recipes_search(request: Request, q: str = ""):
        ctx(request)
        from . import rezepte
        return {"results": rezepte.search(q, 12), "chefkoch": rezepte.chefkoch_link(q) if q.strip() else None}

    @app.get("/app/api/recipes/{slug}")
    async def recipe_get(slug: str, request: Request):
        ctx(request)
        from . import rezepte
        r = rezepte.DISHES.get(slug) or rezepte.find(slug)
        if not r:
            raise HTTPException(404, "Dazu habe ich kein Rezept in der Sammlung.")
        return rezepte.full(r)

    @app.post("/app/api/recipes/favs")
    async def recipe_favs(request: Request):
        svc, _me, L = lists_me(request)
        data = await request.json()
        try:
            if data.get("add"):
                return {"favs": L.fav_add(svc, str(data["add"]))}
            if data.get("remove"):
                return {"favs": L.fav_remove(svc, str(data["remove"]))}
        except ValueError as e:
            lists_err(e)
        return {"favs": L.favs(svc)}

    @app.post("/app/api/premium/proactive")
    async def premium_proactive(request: Request):
        _, svc, _ = ctx(request)
        premium_only(svc)
        from . import premium
        try:
            return premium.set_proactive(svc, await request.json())
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/app/api/premium/proactive/test")
    async def premium_proactive_test(request: Request):
        """Abendcheck jetzt einmal zeigen (zum Ausprobieren)."""
        _, svc, _ = ctx(request)
        premium_only(svc)
        from . import premium
        text = await premium.evening_check(svc)
        return {"text": text or "🌙 Für morgen steht nichts Besonderes an – dann bekommst du abends auch keine "
                                 "Nachricht. Kein Spam 🙂"}

    @app.post("/app/api/assistant")
    async def assistant_set(request: Request):
        _, svc, _ = ctx(request)
        premium_only(svc)
        from . import premium
        try:
            return premium.assistant_set(svc, await request.json())
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/app/api/speak")
    async def speak(request: Request):
        """Text vorlesen (eigene Stimme) – Premium, max. 60 Mal am Tag."""
        _, svc, _ = ctx(request)
        premium_only(svc)
        from . import premium, voice
        data = await request.json()
        text = voice.speakable(str(data.get("text") or ""))[:voice.MAX_SPOKEN]
        if not text:
            raise HTTPException(400, "Nichts zum Vorlesen.")
        v = data.get("voice") if data.get("voice") in premium.VOICES else None
        # Gesprächsmodus liest in Stücken vor (erster Satz sofort) – gezählt wird nur das erste Stück
        first = str(data.get("part") or "1") == "1"
        try:
            wav = await tts_wav(svc, text, v, count=first)
        except SpeakLimit:
            raise HTTPException(429, "Für heute ist genug vorgelesen – morgen geht es weiter.")
        except Exception as e:
            log.warning("Vorlesen fehlgeschlagen: %s", str(e)[:120])
            raise HTTPException(502, "Vorlesen hat gerade nicht geklappt – versuch es gleich nochmal.") from e
        return Response(wav, media_type="audio/wav")

    @app.get("/app/api/docs")
    async def docs_list(request: Request):
        _, svc, _ = ctx(request)
        premium_only(svc)
        from . import premium
        return {"docs": premium.docs_list(svc)}

    @app.get("/app/api/docs/{doc_id}")
    async def doc_get(doc_id: int, request: Request):
        _, svc, _ = ctx(request)
        premium_only(svc)
        from . import premium
        d = premium.doc_get(svc, doc_id)
        if not d:
            raise HTTPException(404, "Dokument nicht gefunden.")
        return d

    @app.post("/app/api/docs/edit")
    async def doc_edit(request: Request):
        _, svc, _ = ctx(request)
        premium_only(svc)
        from . import premium
        data = await request.json()
        ok = (premium.doc_delete(svc, int(data.get("id") or 0)) if data.get("delete")
              else premium.doc_rename(svc, int(data.get("id") or 0), str(data.get("title") or "")))
        if not ok:
            raise HTTPException(400, "Das ging nicht.")
        return {"ok": True}

    @app.post("/app/api/docs/upload")
    async def doc_upload(request: Request):
        """Dokument ablegen, ohne es im Chat zu besprechen: YPA liest es und merkt es sich."""
        _, svc, _ = ctx(request)
        premium_only(svc)
        from . import files, premium, smart
        form = await request.form()
        f = form.get("file")
        if f is None or not hasattr(f, "read"):
            raise HTTPException(400, "Keine Datei.")
        data = await f.read()
        name, mime = (f.filename or "Dokument"), (f.content_type or "")
        if len(data) > 19_000_000:
            raise HTTPException(400, "Die Datei ist zu groß (max. ca. 19 MB).")
        url = save_file(svc, data, name)
        premium.ensure_docs(svc)
        if mime.startswith("image/") or mime == "application/pdf":
            doc_id = await smart.archive_document(svc, {"mime": mime, "data": data})
            if not doc_id:
                raise HTTPException(502, "Ich konnte das Dokument gerade nicht lesen – versuch es gleich nochmal.")
        else:
            kind = files.kind_of(mime, name)
            if not kind:
                raise HTTPException(400, "Diese Dateiart kann ich nicht lesen (Fotos, PDF, Word, Excel, Text …).")
            text = files.read_bytes(data, kind)
            doc_id = svc.store.insert("INSERT INTO documents(ts, title, text) VALUES(?, ?, ?)",
                                      (svc.now().isoformat(), name, text[:30000]))
        premium.set_doc_file(svc, doc_id, url)
        return {"ok": True, "doc": premium.doc_get(svc, doc_id)}

    @app.get("/app/api/learn/progress")
    async def learn_progress(request: Request):
        _, svc, _ = ctx(request)
        premium_only(svc)
        from . import premium
        return premium.progress(svc)

    @app.post("/app/api/account/delete")
    async def account_delete(request: Request):
        """Konto endgültig löschen – mit allen Daten im eigenen Tresor."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Das Besitzer-Konto kann hier nicht gelöscht werden.")
        if viewing(request):
            raise HTTPException(400, "Das ist ein Testkonto – zum Zurücksetzen unter Administrator → „Als Nutzer "
                                     "ansehen“ neu starten.")
        row = user_row(uid)
        data = await request.json()
        if not check_pw(str(data.get("password") or ""), row["pw_hash"]):
            raise HTTPException(400, "Passwort falsch.")
        if row["email"]:
            await need_code("delete", str(uid), data.get("code"), row["email"])
        for m in methods_of(row["folder"]):
            await paypal.delete_token(root, m["id"])
        methods_store(row["folder"], [])
        forget_user(root, uid)
        tenants.delete(row["folder"])
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE, path="/app")
        return resp

    @app.post("/app/api/sessions/revoke_all")
    async def revoke_all(request: Request):
        """Auf allen anderen Geräten abmelden – dieses Gerät bleibt angemeldet."""
        uid, _, _ = ctx(request)
        n = root.store.execute("DELETE FROM app_sessions WHERE user_id = ? AND token_hash != ?",
                               (uid, _h(request.cookies.get(COOKIE, ""))))
        notify(uid, f"🔐 Du hast dich auf {n} anderen Gerät{'en' if n != 1 else ''} abgemeldet.")
        return {"ok": True, "n": n}

    @app.post("/app/api/sessions/revoke")
    async def revoke(request: Request):
        uid, _, _ = ctx(request)
        sid = str((await request.json()).get("id") or "")
        if len(sid) < 8:
            raise HTTPException(400, "Unbekanntes Gerät")
        root.store.execute("DELETE FROM app_sessions WHERE user_id = ? AND substr(token_hash, 1, 12) = ?", (uid, sid))
        return {"ok": True}

    DATA_ACK_KEY = "data_ack"  # {uid: {"v": Version, "at": Zeitpunkt}}

    def data_ack_ok(uid: int) -> bool:
        return ((root.store.get(DATA_ACK_KEY) or {}).get(str(uid)) or {}).get("v") == legal.ack_version()

    def data_ack_set(uid: int) -> None:
        allv = root.store.get(DATA_ACK_KEY) or {}
        allv[str(uid)] = {"v": legal.ack_version(), "at": root.now().isoformat()}
        root.store.set(DATA_ACK_KEY, allv)

    @app.get("/app/api/data_ack")
    async def data_ack_get(request: Request):
        uid, _, _ = ctx(request)
        return {"ok": data_ack_ok(uid), "version": legal.ack_version(),
                "recipients": [{"icon": i, "name": n, "what": w} for i, n, w in legal.recipients()]}

    @app.post("/app/api/data_ack")
    async def data_ack_post(request: Request):
        uid, _, _ = ctx(request)
        if not (await request.json()).get("ok"):
            raise HTTPException(400, "Bitte bestätige die Hinweise.")
        data_ack_set(uid)
        return {"ok": True}

    @app.get("/app/api/me")
    async def me(request: Request, response: Response):
        uid, svc, _ = ctx(request)
        if not request.cookies.get(DEV_COOKIE) and not viewing(request):  # schon angemeldete Geräte gelten als bekannt
            remember_dev(request, response, uid)
        if svc.guest:
            from .tenants import folder_of_svc
            await refresh_sub(folder_of_svc(svc))
        st = svc.store.get("app_settings") or {"push": False, "notify_via": "beide"}
        if svc.guest:
            st = {**st, "tab3": "todos", "notify_via": "app"}
        from .tenants import enabled, folder_of_svc, premium_info, premium_locked, usage
        v = viewing(request)
        vrow = root.store.query("SELECT test FROM app_users WHERE id = ?", (v,)) if v else []
        return {"user_id": uid, "guest": svc.guest, "name": user_row(uid)["name"], "settings": st,
                "avatar": os.path.exists(avatar_path(svc)),
                "data_ack": data_ack_ok(uid) or not svc.guest or bool(v),
                "viewing": {"module": vrow[0]["test"]} if vrow else None,
                "usage": usage(svc) if svc.guest else None,
                "support_email": legal.provider(root)["email"] if legal.complete(root) else "",
                "newsletter": nl_me(uid, svc, v),
                "premium": premium_info(root, folder_of_svc(svc)) if svc.guest else None,
                "pro": pro_view(svc) if svc.guest else None,
                "prices": my_prices(svc),
                "sub": sub_view(pay_entry(folder_of_svc(svc))) if svc.guest else None,
                "premium_ended": svc.guest and premium_ended(svc),
                "age": age_status(root, uid) if svc.guest else None,
                "pay_hint": svc.guest and pay_hint(folder_of_svc(svc)),
                "locked": svc.guest and premium_locked(root, svc),
                "paused": bool(svc.guest and str(uid) in (root.store.get(PAUSED_KEY) or {})),
                "family_ended": bool(svc.guest and svc.store.get("family_was") and premium_locked(root, svc)),
                "features": sorted(enabled(svc)) if svc.guest else [],
                "limit": msg_usage(svc),
                "seen": [k for k in ("wecker", "screen") if svc.store.get(f"shortcut_seen:{k}")]}

    # Chat
    def msg_usage(svc: Services) -> dict:
        """Heutiger Nachrichtenzähler für die dünne Leiste im Chat (alle Konten, auch Admin)."""
        if svc.guest and tenants is not None:
            return tenants.usage(svc)
        today = svc.now().date().isoformat()
        return {"used": (svc.store.get("daily_msgs") or {}).get(today, 0), "limit": 0, "unlimited": True}

    def uncount(svc: Services) -> None:
        """Eine gezählte Nachricht zurücknehmen (sie hat keine KI gebraucht)."""
        today = svc.now().date().isoformat()
        n = (svc.store.get("daily_msgs") or {}).get(today, 0)
        svc.store.set("daily_msgs", {today: max(0, n - 1)})

    def count_own(svc: Services) -> None:
        """Konten ohne Limit (Admin) zählen trotzdem mit – nur zur Anzeige."""
        if svc.guest and tenants is not None:
            return  # zählt tenants.allow_message
        today = svc.now().date().isoformat()
        svc.store.set("daily_msgs", {today: (svc.store.get("daily_msgs") or {}).get(today, 0) + 1})

    def hidden_sql(svc: Services) -> tuple[str, list]:
        """Im Verlauf gelöschte Bereiche nur ausblenden – der Assistent behält sein Wissen."""
        ranges = svc.store.get("app_hidden") or []
        if not ranges:
            return "1", []
        return " AND ".join("NOT (id BETWEEN ? AND ?)" for _ in ranges), [x for r in ranges for x in r]

    @app.get("/app/api/messages")
    async def messages(request: Request, after: int = 0, limit: int = 60, seen: int = 1):
        _, svc, assistant = ctx(request)
        limit = max(1, min(int(limit), 200))
        hw, hp = hidden_sql(svc)
        cur = svc.store.current_chat()
        if after > 0:
            rows = svc.store.query(f"SELECT id, ts, role, text FROM messages WHERE id > ? AND chat = ? AND {hw} "
                                   "ORDER BY id LIMIT ?", (after, cur, *hp, limit))
        else:
            rows = list(reversed(svc.store.query(
                f"SELECT id, ts, role, text FROM messages WHERE chat = ? AND {hw} ORDER BY id DESC LIMIT ?",
                (cur, *hp, limit))))
        if seen and (after <= 0 or rows):  # Chat sichtbar offen -> gelesen (nur wenn wirklich etwas Neues kam)
            svc.store.mark_read(cur)
        un = svc.store.unread()
        return {"messages": [dict(r) for r in rows], "busy": assistant.lock.locked(), "chat": cur,
                "title": svc.store.chat_title(cur) if after <= 0 else None,
                "unread": sum(n for c, n in un.items() if c != cur or not seen)}

    @app.get("/app/api/unread")
    async def unread(request: Request):
        """Ungelesene Bot-Nachrichten (für das Symbol unten im Menü) – eine kleine Abfrage."""
        _, svc, _ = ctx(request)
        un = svc.store.unread()
        return {"total": sum(un.values()), "chats": {str(k): v for k, v in un.items()}}

    @app.get("/app/api/chats")
    async def chats_list(request: Request):
        """Alle Chats (neueste zuerst) mit Titel = erste eigene Nachricht."""
        _, svc, _ = ctx(request)
        hw, hp = hidden_sql(svc)
        out = []
        for c in svc.store.chats():
            if hp and not svc.store.query(f"SELECT 1 FROM messages WHERE chat = ? AND {hw} LIMIT 1", (c["chat"], *hp)):
                continue  # früher im Verlauf ausgeblendet
            title = re.sub(r"\s+", " ", (c["title"] or "")).strip()
            out.append({"id": c["chat"], "title": title[:70] or "Chat", "last": re.sub(r"\s+", " ", c["last"] or "")[:90],
                        "ts": c["last_ts"], "count": c["n"], "unread": c.get("unread", 0),
                        "auto": bool(c.get("topic")), "talk": bool(c.get("talk"))})
        return {"current": svc.store.current_chat(), "main": svc.store.main_chat(), "chats": out}

    @app.post("/app/api/chats/main")
    async def chats_main(request: Request):
        """Beim Öffnen der App: in den Hauptchat."""
        _, svc, _ = ctx(request)
        return {"id": svc.store.open_main()}

    @app.post("/app/api/chats/sort")
    async def chats_sort(request: Request):
        """Beim Schließen der App: Hauptchat in die Themen-Chats aufräumen (ohne KI, nur eindeutige Stichworte)."""
        _, svc, assistant = ctx(request)
        if assistant.lock.locked():  # Antwort läuft noch – nächstes Mal
            return {"moved": 0}
        return {"moved": svc.store.sort_main()}

    @app.get("/app/api/search")
    async def chats_search(request: Request, q: str = ""):
        """Nachrichten in allen Chats durchsuchen (ohne KI, nur Text). Ausgeblendetes bleibt verborgen."""
        _, svc, _ = ctx(request)
        q = re.sub(r"\s+", " ", q).strip()[:80]
        if len(q) < 2:
            return {"hits": []}
        hw, hp = hidden_sql(svc)
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        rows = svc.store.query(f"SELECT id, ts, role, text, chat FROM messages WHERE text LIKE ? ESCAPE '\\' AND {hw} "
                               "ORDER BY id DESC LIMIT 50", (like, *hp))
        titles: dict[int, str] = {}
        hits = []
        for r in rows:
            t = re.sub(r"[*_]", "", re.sub(r"\s+", " ", r["text"] or ""))
            i = t.lower().find(q.lower())
            start = max(0, i - 40) if i >= 0 else 0
            snip = ("…" if start else "") + t[start:start + 160]
            if r["chat"] not in titles:
                titles[r["chat"]] = re.sub(r"\s+", " ", svc.store.chat_title(r["chat"]))[:60]
            hits.append({"id": r["id"], "chat": r["chat"], "chat_title": titles[r["chat"]], "ts": r["ts"],
                         "role": r["role"], "snippet": snip})
        return {"hits": hits}

    @app.websocket("/app/api/talk/live")
    async def talk_live(ws: WebSocket, chat: int = 0, bin: int = 0):
        """Gesprächsmodus in Echtzeit (Premium) – siehe talklive.py."""
        from . import premium, talklive
        from .aikey import current
        origin, host = ws.headers.get("origin") or "", ws.headers.get("host") or ""
        if origin and re.sub(r"^https?://", "", origin) != host:  # nur aus der eigenen App
            await ws.close(code=1008)
            return
        try:
            uid = user_of(ws)
            svc = root if tenants is None else tenants.get(uid)[0]
        except HTTPException:
            await ws.close(code=1008)
            return
        from .tenants import premium_locked
        await ws.accept()
        err = None
        if not premium.has(root, svc) or (tenants is not None and premium_locked(root, svc)):
            err = "Das Gespräch gibt es mit Premium."
        elif chat not in svc.store.talk_chats():
            err = "Gespräch nicht gefunden."
        elif talklive.minutes_left(svc) <= 0:
            err = "Für heute ist das Gesprächs-Kontingent aufgebraucht – morgen geht es weiter."
        else:
            from . import openai_ai
            key = current(svc.settings.gemini_api_key)
            if openai_ai.on() or not key:
                err = "Live geht gerade nicht."
        if err:
            await ws.send_text(json.dumps({"error": err, "fallback": err == "Live geht gerade nicht."}))
            await ws.close()
            return
        await talklive.bridge(ws, svc, chat, key, binary=bool(bin))

    @app.post("/app/api/chats/talk")
    async def chats_talk(request: Request):
        """Gesprächsmodus beginnt: eigener Chat, im Verlauf unter „Gespräche“."""
        _, svc, _ = ctx(request)
        return {"id": svc.store.start_talk()}

    @app.post("/app/api/chats/new")
    async def chats_new(request: Request):
        _, svc, _ = ctx(request)
        return {"id": svc.store.new_chat()}

    @app.post("/app/api/chats/switch")
    async def chats_switch(request: Request):
        _, svc, _ = ctx(request)
        if not svc.store.switch_chat(int((await request.json()).get("id", -1))):
            raise HTTPException(404, "Diesen Chat gibt es nicht mehr.")
        return {"ok": True}

    @app.post("/app/api/chats/delete")
    async def chats_delete(request: Request):
        """Chat endgültig löschen. Was der Assistent über dich gelernt hat (Gedächtnis), bleibt."""
        _, svc, _ = ctx(request)
        n = svc.store.delete_chat(int((await request.json()).get("id", -1)))
        return {"ok": True, "deleted": n, "current": svc.store.current_chat()}

    @app.get("/app/api/history")
    async def history(request: Request):
        """Chat-Verlauf: ein Eintrag pro Tag (neueste zuerst) mit Vorschau."""
        _, svc, _ = ctx(request)
        days: dict[str, dict] = {}
        hw, hp = hidden_sql(svc)
        for r in svc.store.query(f"SELECT id, ts, role, substr(text, 1, 160) AS t FROM messages WHERE {hw} ORDER BY id",
                                 hp):
            try:
                day = datetime.fromisoformat(r["ts"]).astimezone(svc.settings.tz).date().isoformat()
            except ValueError:
                continue
            d = days.setdefault(day, {"day": day, "first_id": r["id"], "count": 0, "preview": ""})
            d["last_id"] = r["id"]
            d["count"] += 1
            if not d["preview"] and r["role"] == "user" and r["t"].strip():
                d["preview"] = r["t"].strip()
        out = sorted(days.values(), key=lambda d: d["day"], reverse=True)[:120]
        for d in out:
            d["preview"] = d["preview"] or "Nachrichten vom Assistenten"
        return {"days": out}

    @app.get("/app/api/history/{first_id}/{last_id}")
    async def history_day(request: Request, first_id: int, last_id: int):
        _, svc, _ = ctx(request)
        hw, hp = hidden_sql(svc)
        rows = svc.store.query(f"SELECT id, ts, role, text FROM messages WHERE id BETWEEN ? AND ? AND {hw} "
                               "ORDER BY id LIMIT 1000", (first_id, last_id, *hp))
        return {"messages": [dict(r) for r in rows]}

    @app.post("/app/api/history/delete")
    async def history_delete(request: Request):
        """Blendet einen Tag oder den ganzen Verlauf aus. Die Nachrichten bleiben gespeichert (wenige KB),
        damit der Assistent den Zusammenhang und alles Gelernte behält."""
        _, svc, _ = ctx(request)
        data = await request.json()
        if data.get("all"):
            top = svc.store.query("SELECT MAX(id) AS m FROM messages")[0]["m"] or 0
            new = [0, int(top)]
        else:
            new = [int(data["first_id"]), int(data["last_id"])]
        ranges = sorted((svc.store.get("app_hidden") or []) + [new])
        merged: list[list[int]] = []
        for a, b in ranges:
            if merged and a <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        svc.store.set("app_hidden", merged)
        return {"ok": True}

    @app.get("/app/api/chat/live")
    async def chat_live(request: Request):
        """Während eine Antwort entsteht: bisheriger Text + was die KI gerade tut (nur im Speicher)."""
        from . import livechat as live
        uid = user_of(request)
        return live.view(uid)

    @app.post("/app/api/chat")
    async def chat(request: Request):
        from . import livechat as live
        uid, _, _ = ctx(request)
        sink = live.open_for(uid)
        try:
            return await chat_outer(request)
        finally:
            live.close(uid, sink)

    async def chat_outer(request: Request):
        from .db import CHAT
        _, svc, _ = ctx(request)
        fixed = str((await request.form()).get("chat") or "")
        if not (fixed.isdigit() and int(fixed) in svc.store.talk_chats()):
            return await chat_inner(request)
        tok = CHAT.set(int(fixed))  # Gespräch: Antwort bleibt in diesem Chat (auch in der Warteschlange)
        t0 = time.monotonic()
        try:
            res = await chat_inner(request)
            if isinstance(res, dict) and not res.get("queued"):
                svc.store.mark_read(int(fixed))  # Antwort wurde im Gespräch gehört -> kein roter Punkt
                await talk_audio(svc, res, t0)
            return res
        finally:
            CHAT.reset(tok)

    async def talk_audio(svc, res: dict, t0: float) -> None:
        """Gespräch: erste Stimme gleich mitschicken (spart eine Runde Handy ↔ Server)."""
        from . import premium, voice
        t1 = time.monotonic()
        text = re.sub(r"\[\[[^\]]*\]\]", "", res.get("reply") or "")
        parts = talk_parts(voice.speakable(text)[:voice.MAX_SPOKEN])
        res["parts"] = parts
        if not parts or not premium.has(root, svc):
            return
        try:
            res["audio"] = base64.b64encode(await tts_wav(svc, parts[0])).decode()
        except Exception as e:  # noqa: BLE001 – dann spricht die Gerätestimme
            res["tts_failed"] = True
            log.warning("Gespräch: Stimme fehlgeschlagen (%s)", str(e)[:120])
        log.info("Gespräch: Antwort %.1fs, Stimme %.1fs", t1 - t0, time.monotonic() - t1)

    async def chat_inner(request: Request):
        uid, svc, assistant = ctx(request)
        if svc.guest and not viewing(request) and not data_ack_ok(uid):
            raise HTTPException(428, "Bitte bestätige zuerst die Hinweise zur Datenweitergabe (App neu öffnen).")
        form = await request.form()
        text = str(form.get("text") or "").strip()[:8000]
        up = form.get("file")
        voice = str(form.get("voice") or "") == "1"
        context = str(form.get("context") or "")[:6000]
        from . import livechat
        if (loc := livechat.parse_loc(str(form.get("loc") or ""))):
            from . import onboarding, wxplaces
            place = wxplaces.names.get(loc, "")
            if not place:
                try:
                    place = await asyncio.wait_for(onboarding.reverse_city(*loc), 4)
                    if place and len(wxplaces.names) < 500:
                        wxplaces.names[loc] = place
                except Exception:  # noqa: BLE001 – dann eben nur Koordinaten
                    place = ""
            livechat.HERE.set({"lat": loc[0], "lon": loc[1], "name": place or ""})
        if svc.guest and str(form.get("own") or "") != "1":
            context = ""  # Einrichtungshilfe betrifft nur die Dienste des Besitzers (eigene Hinweise wie Foto/Gespräch sind ok)
        data, mime, name = None, None, None
        if up is not None and hasattr(up, "read"):
            data = await up.read()
            mime, name = up.content_type or "application/octet-stream", up.filename or "datei"
            if len(data) > 19_000_000:
                raise HTTPException(413, "Datei zu groß (max. ca. 19 MB)")
        from .tenants import LOCK_MSG, premium_locked
        if tenants is not None and premium_locked(root, svc):
            return {"reply": LOCK_MSG, "buttons": [], "locked": True}
        if text and data is None:  # „Rezept für …“ kommt aus der eigenen Sammlung: ohne KI, zählt nicht
            from . import rezepte
            rec = rezepte.match_request(text)
            if rec:
                svc.store.add_message("user", text)
                reply = rezepte.chat_text(rec)
                svc.store.add_message("model", reply)
                return {"reply": reply, "buttons": [], "free": True, "limit": msg_usage(svc)}
        if tenants is not None and text and data is None and svc.guest and tenants.usage(svc).get("left", 1) <= 0:
            # Limit erreicht: Antworten ohne KI (Erinnerung, „erledigt“, Wecker …) gehen trotzdem
            quick = await assistant.quick_reply(text) if hasattr(assistant, "quick_reply") else None
            if quick:
                svc.store.add_message("user", text)
                svc.store.add_message("model", quick)
                return {"reply": quick, "buttons": [], "free": True, "limit": msg_usage(svc)}
        if tenants is not None and not tenants.allow_message(svc):
            u = tenants.usage(svc)
            reply = (f"⏳ Du hast heute alle {u['limit']} Nachrichten genutzt. Ab Mitternacht geht's weiter – "
                     "deine To-dos, Erinnerungen und Notizen funktionieren natürlich trotzdem.")
            if text:
                svc.store.add_message("user", text)
            svc.store.add_message("model", reply)
            return {"reply": f"⏳ Du hast heute alle {u['limit']} Nachrichten genutzt. Ab Mitternacht geht's weiter – "
                             "deine To-dos, Erinnerungen und Notizen funktionieren natürlich trotzdem.",
                    "buttons": [], "limit": u}
        count_own(svc)
        calls_before = getattr(getattr(svc, "llm", None), "calls", None)
        if svc.guest:  # Nutzerkonten teilen sich wenige KI-Plätze – der Besitzer hat immer Vorrang
            from . import load
            if not await load.gate.acquire(load.WAIT_INLINE):
                asyncio.create_task(answer_later(svc, assistant, text, data, mime, name, voice, context))
                return {"reply": "", "queued": True, "buttons": [],
                        "notice": "🕐 Der Server ist gerade stark ausgelastet. Deine Nachricht ist gespeichert – die "
                                  "Antwort kommt automatisch hier in den Chat (mit Mitteilung). Du musst nichts "
                                  "nochmal schicken.", "limit": tenants.usage(svc) if tenants else None}
            try:
                res = await assistant.app_message(text, data, mime, name, voice, context)
            finally:
                load.gate.release()
        else:
            res = await assistant.app_message(text, data, mime, name, voice, context)
        if (data is None and isinstance(calls_before, int) and isinstance(res, dict) and not res.get("queued")
                and getattr(svc.llm, "calls", None) == calls_before):
            uncount(svc)  # ganz ohne KI beantwortet (Erinnerung, Wecker, „erledigt“ …): zählt nicht als Nachricht
            res["free"] = True
        elif svc.guest and tenants is not None:
            tenants.refund(svc, getattr(getattr(svc, "llm", None), "last_tools", []))
            note = tenants.limit_notice(svc)
            if note and isinstance(res, dict) and res.get("reply"):
                res["reply"] += note
                svc.store.execute("UPDATE messages SET text = text || ? WHERE id = (SELECT MAX(id) FROM messages "
                                  "WHERE role = 'model')", (note,))
        if isinstance(res, dict):
            res["limit"] = msg_usage(svc)
        return res

    async def answer_later(svc: Services, assistant, text, data, mime, name, voice, context) -> None:
        """Warteschlange bei Überlastung: Nachricht geht nicht verloren, die Antwort kommt nach (mit Push)."""
        from . import load
        await load.gate.acquire(None)
        try:
            res = await assistant.app_message(text, data, mime, name, voice, context)
            reply = res.get("reply") if isinstance(res, dict) else None
            if reply:
                asyncio.create_task(push_all(svc, reply))
        except Exception:  # noqa: BLE001
            log.exception("Nachgereichte Antwort fehlgeschlagen")
            from .errors import FRIENDLY
            if text:
                svc.store.add_message("user", text)
            svc.store.add_message("model", FRIENDLY)
        finally:
            load.gate.release()

    @app.get("/app/files/{fid}/{name}")
    async def app_file(request: Request, fid: str, name: str):
        _, svc, _ = ctx(request)
        if not re.fullmatch(r"[\w\-]+", fid) or "/" in name or ".." in name:
            raise HTTPException(404)
        path = os.path.join(files_dir(svc), fid, name)  # nur im eigenen Tresor
        if not os.path.isfile(path):
            raise HTTPException(404)
        return FileResponse(path, filename=name)

    # Übersicht & Aktionen
    # --- Wetter: weitere Orte (Lupe) und aktueller Standort ---
    @app.get("/app/api/weather/places")
    async def wx_places_get(request: Request):
        from . import wxplaces
        _, svc, _ = ctx(request)
        return {"places": wxplaces.places(svc.store)}

    @app.post("/app/api/weather/places")
    async def wx_places_set(request: Request):
        from . import wxplaces
        _, svc, _ = ctx(request)
        data = await request.json()
        if not isinstance(data, dict):
            raise HTTPException(400, "Ungültige Anfrage")
        try:
            if data.get("remove") is not None:
                return {"places": wxplaces.remove(svc.store, int(data["remove"]))}
            return {"places": wxplaces.add(svc.store, data.get("name"), data.get("region"), data.get("lat"), data.get("lon"))}
        except (TypeError, ValueError) as e:
            raise HTTPException(400, str(e) or "Ungültige Angaben")

    @app.get("/app/api/weather/search")
    async def wx_search(request: Request, q: str = ""):
        _, svc, _ = ctx(request)
        q = q.strip()[:60]
        if len(q) < 2:
            return {"results": []}
        try:
            return {"results": await asyncio.wait_for(svc.weather.search(q), 8)}
        except Exception:  # noqa: BLE001
            raise HTTPException(502, "Ortssuche gerade nicht erreichbar")

    @app.get("/app/api/weather/at")
    async def wx_at(request: Request, lat: float, lon: float, name: str = "", here: int = 0):
        from . import onboarding, wxplaces
        _, svc, _ = ctx(request)
        try:
            label = name.strip()[:60]
            if here and not label:
                k = (round(lat, 2), round(lon, 2))
                label = wxplaces.names.get(k, "")
                if not label:
                    try:
                        label = await asyncio.wait_for(onboarding.reverse_city(*k), 5)
                        if label and len(wxplaces.names) < 500:
                            wxplaces.names[k] = label
                    except Exception:  # noqa: BLE001
                        label = ""
            return await asyncio.wait_for(wxplaces.at(svc.weather, lat, lon, label or "Dein Standort"), 8)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except Exception:  # noqa: BLE001
            raise HTTPException(502, "Wetter gerade nicht erreichbar")

    @app.get("/app/api/today")
    async def today(request: Request, fresh: int = 0, wait: int = 0):
        uid, svc, _ = ctx(request)
        if wait:  # die App zeigt schon den letzten Stand und holt jetzt den frischen nach
            await schnell.settle(svc, "today:")
        out = await today_data(svc, bool(fresh), quick=True)
        if svc.guest:
            out["birthday"] = birthday_greet(root, svc, uid)
            try:  # Morgenbrief oben in „Heute steht an“ (Premium)
                from . import pro
                out["brief"] = pro.brief_info(svc, svc.now()) if "morgenbrief" in _extras(svc) else None
            except Exception:  # noqa: BLE001
                out["brief"] = None
            try:  # Balken „Licht“ auf Heute: Apple-Home-Szenen (Premium / Privat)
                from . import links
                lvl = links.home_level(root, svc)
                out["home"] = {"allowed": bool(lvl), "level": lvl,
                               "actions": [{"name": a["name"], "shortcut": a["shortcut"]} for a in links.home_actions(svc)][:6]}
            except Exception:  # noqa: BLE001
                out["home"] = None
        from . import premium
        from .tenants import PRO_EXTRAS, PRO_PLANS, pro_extras, tier
        full = premium.has(root, svc)
        ex = set() if full or tenants is None else pro_extras(root, svc)
        # Für die App: Tarif + Pro-Funktionen (für Schilder „ab Pro“/„Premium“ und den Hinweis für Kostenlos)
        out["tier"] = "admin" if not svc.guest else tier(root, svc)
        out["extras"] = sorted(PRO_EXTRAS) if full else sorted(ex)
        if out["tier"] == "free":
            plan = PRO_PLANS.get(svc.store.get("usage") or "", {})
            out["pro_preview"] = {"name": plan.get("name", "Pro"),
                                  "items": [PRO_EXTRAS[k]["name"] for k in plan.get("extras", [])],
                                  "price": my_prices(svc)["pro"]}
        if full or ex & {"tagesplan", "abos", "ziele"}:
            out["prem"] = premium_today(svc, out, None if full else ex)
            try:  # Balken „Läuft für dich“ ganz unten auf Heute: nur zählen, keine KI
                from . import agent
                ex = _extras(svc)
                out["prem"]["mehr"] = {
                    "routinen": len(agent.list_routines(svc)) if "routinen" in ex else None,
                    "beobachten": len(agent.list_watches(svc)) if "beobachten" in ex else None,
                    "melden": premium.proactive(svc) if full else None}
            except Exception:  # noqa: BLE001
                log.exception("Premium-Heute: mehr")
        mails = important_mails(svc)
        if mails is not None:
            done = set(svc.store.get(MAIL_DONE_KEY) or [])
            pins = svc.store.get(MAIL_PIN_KEY) or {}
            seen_uids = {m["uid"] for m in mails["list"]}
            lst = mails["list"] + [{"uid": u, "from": p.get("from", ""), "subject": p.get("subject", ""),
                                    "kurz": "", "pinned": True} for u, p in pins.items() if u not in seen_uids]
            out["mails"] = {"list": [m for m in lst if m["uid"] not in done], "pending": mails["pending"] and not pins,
                            "error": mails["error"], "account": svc.gmail.user}
        else:
            out["mails"] = {"setup": True, "list": []}  # noch kein Postfach verbunden: Hinweis auf „Heute“
        return out

    @app.get("/app/api/admin/update")
    async def admin_update_view(request: Request):
        """Updates: was bei GitHub bereitliegt, ob gerade installiert wird, ob der Zeitplan auf dem Server läuft."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        from . import updates
        return updates.view(root.settings.data_dir)

    @app.post("/app/api/admin/update")
    async def admin_update(request: Request):
        """„Jetzt installieren“ oder „automatisch installieren“ ein/aus. Gebaut wird vom Skript auf dem Server."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        from . import updates
        data = await request.json()
        d = root.settings.data_dir
        if "auto" in data:
            updates.set_auto(d, bool(data["auto"]))
        if data.get("action") == "install":
            if not updates.view(d)["timer_ok"]:
                raise HTTPException(409, "Der Update-Zeitplan auf dem Server ist noch nicht eingerichtet.")
            updates.request(d)
        return updates.view(d)

    @app.post("/app/api/admin/mail")
    async def admin_mail(request: Request):
        """Postfach des Besitzers in der App verbinden (Gmail-Adresse + App-Passwort) oder trennen."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        from .tenants import seal
        data = await request.json()
        if data.get("off"):
            root.store.set(ADMIN_MAIL_KEY, None)
            root.gmail = Gmail(root.settings.gmail_user, root.settings.gmail_app_password)
            for k in ("mail_important", "mail_triage", MAIL_DONE_KEY):
                root.store.set(k, None)
            return {"ok": True, "account": root.gmail.user}
        user = str(data.get("user") or "").strip()[:200]
        pw = re.sub(r"\s", "", str(data.get("password") or ""))[:100]
        if not (EMAIL_RE.match(user.lower()) and pw):
            raise HTTPException(400, "Bitte Gmail-Adresse und App-Passwort eingeben.")
        try:
            await asyncio.wait_for(Gmail(user, pw).unread(1), 30)
        except Exception:  # noqa: BLE001 – Anmeldung fehlgeschlagen: nichts speichern
            log.info("Admin-Postfach verbinden fehlgeschlagen", exc_info=True)
            raise HTTPException(400, "Das hat nicht geklappt – bitte Gmail-Adresse und App-Passwort prüfen "
                                     "(nicht dein normales Google-Passwort).") from None
        root.store.set(ADMIN_MAIL_KEY, {"user": user, "password": seal(root.settings.data_dir, pw),
                                        "since": root.now().isoformat(timespec="minutes")})
        for k in ("mail_important", "mail_triage", MAIL_DONE_KEY):
            root.store.set(k, None)
        apply_admin_mail(root)
        important_mails(root)  # gleich im Hintergrund sortieren
        return {"ok": True, "account": user}

    @app.get("/app/api/admin/services")
    async def admin_services_get(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        return admin_services_view(root)

    @app.post("/app/api/admin/services")
    async def admin_services_set(request: Request):
        """Dienste des Besitzers in der App verbinden: vorher kurz prüfen, dann verschlüsselt speichern.
        Nur ein Prüf-Aufruf pro Speichern – danach keine zusätzliche Last."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        from .tenants import seal
        data = await request.json()
        key = str(data.get("key") or "")
        if key not in ("kalender", "stundenplan", "licht", "ort", "absender"):
            raise HTTPException(400, "Unbekannter Dienst")
        a = root.store.get(ADMIN_SVC_KEY) or {}
        if data.get("off"):
            a.pop(key, None)
            root.store.set(ADMIN_SVC_KEY, a)
            apply_admin_services(root)
            return {"ok": True, "services": admin_services_view(root)}
        g = lambda f, n=200: str(data.get(f) or "").strip()[:n]  # noqa: E731
        dd = root.settings.data_dir
        entry: dict = {"since": root.now().isoformat(timespec="minutes")}
        try:
            if key == "kalender":
                if not (EMAIL_RE.match(g("user").lower()) and g("password")):
                    raise ValueError("Bitte Apple-ID (E-Mail) und App-spezifisches Passwort eingeben.")
                names = await asyncio.wait_for(ICloudCalendar(g("user"), g("password"), g("calendar"),
                                                              root.settings.tz).calendar_names(), 30)
                entry |= {"user": g("user"), "calendar": g("calendar"), "calendars": ", ".join(names)[:300],
                          "password": seal(dd, g("password"))}
            elif key == "stundenplan":
                server = re.sub(r"^https?://|/.*$", "", g("server").lower())
                if not (server and g("school") and g("user") and g("password")):
                    raise ValueError("Bitte Server, Schule, Benutzername und Passwort eingeben.")
                await asyncio.wait_for(Untis(server, g("school"), g("user"), g("password"), root.settings.tz)
                                       .timetable(root.now().date()), 30)
                entry |= {"server": server, "school": g("school"), "user": g("user"),
                          "password": seal(dd, g("password"))}
            elif key == "absender":
                host = re.sub(r"^\w+://|/.*$", "", re.sub(r"\s+", "", g("host").lower()))  # iPhone setzt gern „. de“
                port = int(g("port") or 587) if g("port").isdigit() or not g("port") else 0
                frm = g("from").lower()
                if not (re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host) and port in SMTP_PORTS and g("user")
                        and g("password", 300) and EMAIL_RE.match(frm)):
                    raise ValueError("Bitte Server, Port (587 oder 465), Benutzer, Passwort/Schlüssel und Absender-Adresse eingeben.")
                await asyncio.wait_for(asyncio.to_thread(smtp_check, host, port, g("user"), g("password", 300)), 30)
                entry |= {"host": host, "port": port, "user": g("user"), "from": frm,
                          "name": g("name", 60) or "YPA", "password": seal(dd, g("password", 300))}
            elif key == "licht":
                if len(g("apikey")) < 10:
                    raise ValueError("Bitte den Govee-API-Schlüssel einfügen (kommt per E-Mail von Govee).")
                devs = await asyncio.wait_for(Govee(g("apikey"), client=root.govee.client).devices(refresh=True), 30)
                entry |= {"lamps": ", ".join(str(d.get("deviceName") or d.get("sku") or "") for d in devs)[:300],
                          "key": seal(dd, g("apikey"))}
            elif key == "ort":
                if not g("city"):
                    raise ValueError("Bitte gib deinen Wohnort ein.")
                loc = await Weather(g("city"), root.settings.tz_name, root.store).locate()
                entry |= {"city": loc.get("name") or g("city"), "stop": g("stop"), "school_stop": g("school_stop")}
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except Exception:  # noqa: BLE001 – Anmeldung fehlgeschlagen: nichts speichern
            log.info("Admin-Dienst %s verbinden fehlgeschlagen", key, exc_info=True)
            raise HTTPException(400, "Das hat nicht geklappt – bitte prüf deine Angaben (bei Apple das "
                                     "App-spezifische Passwort, nicht dein normales).") from None
        a[key] = entry
        root.store.set(ADMIN_SVC_KEY, a)
        apply_admin_services(root)
        return {"ok": True, "services": admin_services_view(root)}

    @app.post("/app/api/mails/done")
    async def mail_done(request: Request):
        """Wichtige E-Mail auf „Heute“ abhaken (nur in YPA – im Postfach ändert sich nichts)."""
        _, svc, _ = ctx(request)
        uid_ = str((await request.json()).get("uid") or "")[:40]
        cur = {m["uid"] for m in (svc.store.get("mail_important") or {}).get("list", [])}
        done = [u for u in (svc.store.get(MAIL_DONE_KEY) or []) if u in cur]  # nur aktuelle merken
        pins = svc.store.get(MAIL_PIN_KEY) or {}
        if pins.pop(uid_, None) is not None:  # selbst markierte: Abhaken nimmt sie wieder raus
            svc.store.set(MAIL_PIN_KEY, pins)
        elif uid_ and uid_ not in done:
            done.append(uid_)
        svc.store.set(MAIL_DONE_KEY, done)
        return {"ok": True}

    @app.get("/app/api/mails/inbox")
    async def mail_inbox(request: Request, fresh: int = 0, wait: int = 0):
        """Das ganze Postfach (neueste 40, nur Kopfzeilen) – zum Durchsehen und als wichtig Markieren."""
        _, svc, _ = ctx(request)
        if not svc.gmail.configured:
            raise HTTPException(400, "Noch kein Postfach verbunden.")
        import time as _t
        key = svc.settings.data_dir
        hit, stale = _inbox_cache.get(key), False
        if hit and hit[2] != svc.gmail.user:  # anderes Postfach verbunden
            hit = None

        async def load_inbox() -> list:
            got = await asyncio.wait_for(svc.gmail.inbox(40), 40)
            _inbox_cache[key] = (_t.monotonic(), got, svc.gmail.user)
            while len(_inbox_cache) > 200:
                _inbox_cache.pop(next(iter(_inbox_cache)))
            return got
        if hit and not fresh and _t.monotonic() - hit[0] < 120:
            items = hit[1]
        elif hit and not fresh and not wait and _t.monotonic() - hit[0] < 3600:  # sofort der letzte Stand
            schnell.refresh(svc, "inbox", load_inbox)
            items, stale = hit[1], True
        else:
            try:
                items = await asyncio.shield(schnell.refresh(svc, "inbox", load_inbox))
            except Exception:  # noqa: BLE001
                log.info("Postfach nicht abrufbar", exc_info=True)
                raise HTTPException(502, "Postfach gerade nicht erreichbar – bitte gleich nochmal.") from None
        ai = {m["uid"] for m in (svc.store.get("mail_important") or {}).get("list", [])}
        pins, done = svc.store.get(MAIL_PIN_KEY) or {}, set(svc.store.get(MAIL_DONE_KEY) or [])
        clean = lambda f: re.sub(r"\s*<[^>]+>", "", f).strip('" ') or f  # noqa: E731
        return {"account": svc.gmail.user, "stale": stale, "mails": [
            {**m, "from": clean(m["from"]), "important": (m["uid"] in ai and m["uid"] not in done) or m["uid"] in pins,
             "pinned": m["uid"] in pins} for m in items]}

    @app.get("/app/api/mails/read")
    async def mail_read(request: Request, uid: str):
        """Eine Mail lesen (im Postfach wird sie dabei NICHT als gelesen markiert)."""
        _, svc, _ = ctx(request)
        if not svc.gmail.configured or not re.fullmatch(r"\d{1,12}", uid):
            raise HTTPException(400, "Unbekannte Mail")
        try:
            m = await asyncio.wait_for(svc.gmail.read(uid), 40)
        except Exception:  # noqa: BLE001
            raise HTTPException(502, "Postfach gerade nicht erreichbar – bitte gleich nochmal.") from None
        if not m:
            raise HTTPException(404, "Diese Mail gibt es nicht mehr.")
        return {"uid": uid, "from": m["from"], "subject": m["subject"], "date": m["date"], "text": m["text"]}

    @app.post("/app/api/mails/pin")
    async def mail_pin(request: Request):
        """Mail selbst als wichtig markieren (erscheint dann auf „Heute“) – oder die Markierung entfernen."""
        _, svc, _ = ctx(request)
        d = await request.json()
        uid_ = str(d.get("uid") or "")
        if not re.fullmatch(r"\d{1,12}", uid_):
            raise HTTPException(400, "Unbekannte Mail")
        pins = svc.store.get(MAIL_PIN_KEY) or {}
        done = [u for u in (svc.store.get(MAIL_DONE_KEY) or []) if u != uid_]
        if d.get("on"):
            pins[uid_] = {"from": str(d.get("from") or "")[:120], "subject": str(d.get("subject") or "")[:200],
                          "at": svc.now().isoformat(timespec="minutes")}
            while len(pins) > 100:
                pins.pop(next(iter(pins)))
        else:
            pins.pop(uid_, None)
            if uid_ in {m["uid"] for m in (svc.store.get("mail_important") or {}).get("list", [])}:
                done.append(uid_)  # von der KI als wichtig erkannt, aber für dich nicht -> ausblenden
        svc.store.set(MAIL_PIN_KEY, pins)
        svc.store.set(MAIL_DONE_KEY, done)
        return {"ok": True}

    @app.get("/app/api/reminders")
    async def reminders_list(request: Request):
        """Seite „Erinnerungen“: alle kommenden Erinnerungen – ohne KI, zählt nicht als Nachricht."""
        _, svc, _ = ctx(request)
        from .reminders import app_list
        return {"items": app_list(svc, svc.now())}

    @app.post("/app/api/reminders")
    async def reminders_add(request: Request):
        _, svc, _ = ctx(request)
        from .reminders import app_add
        d = await request.json()
        try:
            item = app_add(svc, str(d.get("text") or ""), str(d.get("day") or ""), str(d.get("time") or ""),
                           str(d.get("repeat") or "none"), svc.now())
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"ok": True, "item": item}

    @app.delete("/app/api/reminders/{rid}")
    async def reminders_delete(request: Request, rid: int):
        _, svc, _ = ctx(request)
        from .reminders import delete_reminder
        return delete_reminder(svc, rid, forever=True)

    @app.get("/app/api/todos")
    async def todos(request: Request):
        _, svc, _ = ctx(request)
        return todos_data(svc)

    @app.post("/app/api/alarm/prep")
    async def alarm_prep(request: Request):
        """Einmalige Frage: Wie lange brauchst du morgens zum Fertigmachen?"""
        _, svc, _ = ctx(request)
        d = await request.json()
        try:
            m = int(d.get("min") or 0)
        except (TypeError, ValueError):
            m = 0
        if not 5 <= m <= 240:
            raise HTTPException(400, "Bitte eine Zeit zwischen 5 und 240 Minuten.")
        p = alarm.set_prep(svc, m)
        nxt = None
        try:
            nxt = await alarm.alarm_for(svc, svc.now().date() + timedelta(days=1))
        except Exception:  # noqa: BLE001
            pass
        return {"ok": True, "prep_min": p["prep_min"], "morgen": nxt["time"] if nxt else None}

    # --- A nach B ---
    @app.get("/app/api/ab")
    async def ab_get(request: Request):
        from . import ab
        _, svc, _ = ctx(request)
        return {"places": ab.places(svc), "trip": ab.status(svc), "last": svc.store.get(ab.LAST),
                "home": bool(getattr(svc.settings, "home_stop", ""))}

    @app.get("/app/api/ab/watch")
    async def ab_watch_get(request: Request):
        from . import ab, premium
        _, svc, _ = ctx(request)
        if not premium.feature(root, svc, "schulweg"):
            return {"locked": True}
        return await ab.watch_view(svc, svc.now())

    @app.post("/app/api/ab/watch")
    async def ab_watch_set(request: Request):
        from . import ab
        _, svc, _ = ctx(request)
        feature_only(svc, "schulweg")
        try:
            ab.watch_set(svc, await request.json())
        except (TypeError, ValueError) as e:
            raise HTTPException(400, "Ungültige Einstellung.") from e
        return await ab.watch_view(svc, svc.now())

    async def gifts_view(svc, me):
        from . import geschenke as G
        now = svc.now()
        out = []
        for b in await G.upcoming(svc, now):
            p = G.person(svc, b["name"])
            lid = G.list_for(root, me, b["name"])
            items = []
            if lid is not None:
                try:
                    items = [i["text"] for i in L_detail(lid, me)["items"]][:8]
                except LookupError:
                    lid = None
            out.append({**b, "budget": p["budget"], "ideas": p["ideas"], "running": G.running(p, now),
                        "list": lid, "on_list": items})
        return {"people": out}

    def L_detail(lid, me):
        from . import lists as L
        return L.detail(root, lid, me)

    @app.get("/app/api/gifts")
    async def gifts_get(request: Request):
        from . import premium
        svc, me, _ = lists_me(request)
        if not premium.has(root, svc):
            return {"locked": True}
        return await gifts_view(svc, me)

    @app.post("/app/api/gifts")
    async def gifts_post(request: Request):
        """{name, budget} · {name, ideas: true} (neue Ideen) · {name, take: id} · {name, drop: id}"""
        from . import geschenke as G
        svc, me, _ = lists_me(request)
        premium_only(svc)
        data = await request.json()
        name = str(data.get("name") or "").strip()[:30]
        if not name:
            raise HTTPException(400, "Für wen?")
        try:
            if "budget" in data:
                G.set_budget(svc, name, data["budget"])
            if data.get("take"):
                G.take(svc, root, me, name, str(data["take"]))
            if data.get("drop"):
                G.dismiss(svc, name, str(data["drop"]))
        except (LookupError, ValueError) as e:
            lists_err(e)
        if data.get("ideas") and not G.running(G.person(svc, name), svc.now()):
            if svc.llm is None:
                raise HTTPException(400, "Der Assistent ist gerade nicht verfügbar.")
            asyncio.create_task(G.run(svc, name))
        return await gifts_view(svc, me)

    def notes_err(e: Exception):
        if isinstance(e, LookupError):
            raise HTTPException(404, str(e).strip("'\"")) from e
        raise HTTPException(400, str(e)) from e

    @app.get("/app/api/notes")
    async def notes_list(request: Request):
        from . import mitschrift as M
        from . import premium
        _, svc, _ = ctx(request)
        if not premium.has(root, svc):
            return {"locked": True}
        return {"notes": M.overview(svc)}

    @app.get("/app/api/notes/{nid}")
    async def notes_get(nid: str, request: Request):
        from . import mitschrift as M
        _, svc, _ = ctx(request)
        premium_only(svc)
        try:
            return M.get(svc, nid)
        except LookupError as e:
            notes_err(e)

    @app.post("/app/api/notes")
    async def notes_start(request: Request):
        from . import mitschrift as M
        _, svc, _ = ctx(request)
        premium_only(svc)
        if svc.llm is None:
            raise HTTPException(400, "Der Assistent ist gerade nicht verfügbar.")
        return M.start(svc)

    @app.post("/app/api/notes/{nid}/part")
    async def notes_part(nid: str, request: Request):
        """Ein Stück Aufnahme (ca. 5 Min.) – wird sofort abgeschrieben, der Ton nicht gespeichert."""
        from . import mitschrift as M
        _, svc, _ = ctx(request)
        premium_only(svc)
        form = await request.form()
        up = form.get("file")
        if up is None or not hasattr(up, "read"):
            raise HTTPException(400, "Keine Aufnahme.")
        data = await up.read()
        try:
            n = await M.add_part(svc, nid, data, up.content_type or "audio/mp4")
        except (LookupError, ValueError) as e:
            notes_err(e)
        except Exception as e:  # noqa: BLE001
            log.exception("Mitschrift-Stück nicht abgeschrieben")
            raise HTTPException(502, "Dieses Stück konnte ich nicht abschreiben.") from e
        return {"parts": n["parts"], "chars": len(n["text"])}

    @app.post("/app/api/notes/{nid}")
    async def notes_do(nid: str, request: Request):
        """{finish: Minuten} · {todo: i} · {title} · {delete: true}"""
        from . import mitschrift as M
        _, svc, _ = ctx(request)
        premium_only(svc)
        data = await request.json()
        try:
            if data.get("delete"):
                M.delete(svc, nid)
                return {"ok": True}
            if "finish" in data:
                if M.get(svc, nid)["state"] in ("rec", "err"):
                    asyncio.create_task(M.finish(svc, nid, int(data.get("finish") or 0)))
                return {"ok": True}
            if "todo" in data:
                M.add_todo(svc, nid, int(data["todo"]))
            if "title" in data:
                M.rename(svc, nid, str(data["title"]))
            return M.get(svc, nid)
        except (LookupError, ValueError, TypeError) as e:
            notes_err(e)

    @app.get("/app/api/ab/stops")
    async def ab_stops(request: Request, q: str = ""):
        from . import ab
        _, svc, _ = ctx(request)
        try:
            return {"stops": await ab.stops(svc, q)}
        except Exception:  # noqa: BLE001
            return {"stops": []}

    @app.get("/app/api/ab/nearby")
    async def ab_nearby(request: Request, lat: float = 0, lon: float = 0):
        _, svc, _ = ctx(request)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or not (lat or lon) or not hasattr(svc.transit, "nearby"):
            return {"stop": None}
        try:
            return {"stop": await svc.transit.nearby(lat, lon)}
        except Exception:  # noqa: BLE001
            return {"stop": None}

    @app.get("/app/api/ab/departures")
    async def ab_departures(request: Request, stop: str = ""):
        _, svc, _ = ctx(request)
        if not stop.strip() or not hasattr(svc.transit, "departures"):
            raise HTTPException(400, "Haltestelle fehlt.")
        try:
            sid = stop.strip()
            if not sid.isdigit():
                sid = (await svc.transit.find_stop(sid)).get("id") or sid
            return {"departures": await svc.transit.departures(sid)}
        except Exception:  # noqa: BLE001
            raise HTTPException(502, "Die Abfahrtstafel ist gerade nicht erreichbar.") from None

    @app.post("/app/api/ab/search")
    async def ab_search(request: Request):
        from . import ab
        from .integrations.db_transport import geo
        _, svc, _ = ctx(request)
        data = await request.json()
        when, now = None, svc.now()
        from_geo = str(data.get("from_geo") or "")
        t, day = str(data.get("time") or ""), str(data.get("day") or "heute")
        if t:
            try:
                hh, mm = (int(x) for x in t.split(":")[:2])
                d = now.date() + timedelta(days=1) if day == "morgen" else (
                    date.fromisoformat(day) if len(day) == 10 else now.date())
                when = datetime.combine(d, datetime.min.time(), svc.settings.tz).replace(hour=hh, minute=mm)
            except (ValueError, TypeError):
                raise HTTPException(400, "Uhrzeit nicht verstanden.") from None
        try:
            return await ab.search(svc, str(data.get("from") or ""), str(data.get("to") or ""), when,
                                   bool(data.get("arrive")), str(data.get("from_name") or ""), str(data.get("to_name") or ""),
                                   from_geo if geo(from_geo) else "")
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except Exception:  # noqa: BLE001
            log.warning("A nach B: Suche fehlgeschlagen", exc_info=True)
            raise HTTPException(502, "Die Fahrplanauskunft ist gerade nicht erreichbar. Versuch es gleich nochmal.") from None

    @app.post("/app/api/ab/trip")
    async def ab_trip(request: Request):
        from . import ab
        _, svc, _ = ctx(request)
        data = await request.json()
        act = str(data.get("action") or "")
        try:
            if act == "start":
                ab.start(svc, data.get("journey") or {}, str(data.get("to_name") or ""))
                from .db import topic_for
                with topic_for("unterwegs"):
                    await ab.tick(svc, svc.now())
            elif act == "stop":
                ab.stop(svc)
            elif act == "in":
                ab.confirm(svc, int(data.get("leg") or 0), True)
            elif act == "fav":
                ab.add_fav(svc, str(data.get("name") or ""), str(data.get("stop") or ""), str(data.get("e") or "📍"),
                           str(data.get("stop_name") or ""))
            elif act == "unfav":
                ab.del_fav(svc, str(data.get("name") or ""))
            else:
                raise HTTPException(400, "Unbekannte Aktion")
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"ok": True, "trip": ab.status(svc), "places": ab.places(svc)}

    # --- Lernplan ---
    @app.get("/app/api/lernen")
    async def lernen_get(request: Request):
        from . import lernen
        _, svc, _ = ctx(request)
        return lernen.overview(svc)

    @app.post("/app/api/lernen")
    async def lernen_post(request: Request):
        from . import lernen
        _, svc, _ = ctx(request)
        data = await request.json()
        act = str(data.get("action") or "unit")
        try:
            if act == "unit":
                return {"ok": True, "unit": lernen.add_unit(svc, data.get("date"), data.get("time"), data.get("fach"),
                                                             data.get("thema", ""), data.get("min") or 25)}
            if act == "exam":
                return {"ok": True, **lernen.plan_for_exam(svc, data.get("date"), data.get("fach"), data.get("thema", ""),
                                                           data.get("time") or "16:30", data.get("min") or 30,
                                                           data.get("tage") or 5)}
            if act == "done":
                return {"ok": lernen.set_done(svc, str(data.get("id")), bool(data.get("done", True)))}
            if act == "delete":
                return {"ok": lernen.delete(svc, str(data.get("id")))}
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e)) from None
        raise HTTPException(400, "Unbekannte Aktion")

    @app.get("/app/api/lights")
    async def lights_state(request: Request):
        _, svc, _ = ctx(request)
        if not svc.govee.configured:
            return {"configured": False, "devices": []}
        try:
            return {"configured": True, "devices": await svc.govee.power_states()}
        except Exception:  # noqa: BLE001
            log.exception("Lichtstatus nicht abrufbar")
            return {"configured": True, "devices": [], "error": "Licht gerade nicht erreichbar"}

    @app.post("/app/api/action")
    async def action(request: Request):
        _, svc, _ = ctx(request)
        data = await request.json()
        act = str(data.get("action", ""))
        if svc.guest and act not in GUEST_ACTIONS:
            raise HTTPException(403, "Gibt es in deinem Konto nicht")
        try:
            msg = await run_action(svc, act, data.get("arg"), data.get("due"))
        except HTTPException:
            raise
        except Exception:  # noqa: BLE001
            log.exception("App-Aktion fehlgeschlagen")
            from .errors import FRIENDLY
            return {"ok": False, "message": FRIENDLY}
        return {"ok": True, "message": msg}

    @app.get("/app/api/setup")
    async def setup(request: Request):
        uid, svc, _ = ctx(request)
        if svc.guest:  # Gäste: nur ihre EIGENEN Links und Funktionen (nie die des Besitzers)
            return guest_setup(uid, svc)
        return await setup_data(svc)

    def guest_setup(uid: int, svc: Services) -> dict:
        from .tenants import DEFAULT_ON, FEATURES, SECRET_FIELDS, enabled, features
        base = (root.settings.base_url or "").rstrip("/")
        on, active = features(svc), enabled(svc)
        links = {}
        if base and active & DEFAULT_ON:
            tok = guest_token(root, uid, svc)
            for key, path, extra in (("wecker", "/api/alarm", ""),
                                     ("screen", "/api/screen", "&e=auf&app="), ("screen_zu", "/api/screen", "&e=zu&app=")):
                links[key] = {"url": f"{base}{path}?token={tok}{extra}",
                              "seen": svc.store.get(f"shortcut_seen:{key.split('_')[0]}")}
        feats = {k: {"on": k in active, **{f: v for f, v in (on.get(k) or {}).items()
                                                if f not in SECRET_FIELDS and isinstance(v, str)}}
                 for k in FEATURES}
        return {"guest": True, "links": links, "features": feats, "checks": [], "focus_times": {},
                "school_alarm": alarm.prefs(svc) if "wecker" in active else {},
                "templates": root.store.get("shortcut_templates") or {},
                "limit": tenants.usage(svc), "app_url": f"{base}/app/" if base else None}

    # --- Nicht stören (Schule laut Untis + Schlafenszeit) ---
    @app.get("/app/api/fokus")
    async def fokus_get(request: Request):
        from .jobs import focus_prefs, focus_state, focus_switch_times
        uid, svc, _ = ctx(request)
        base = (root.settings.base_url or "").rstrip("/")
        if svc.guest:
            tok = guest_token(root, uid, svc) if base else ""
        else:
            tok = root.settings.focus_token
        try:
            times = await focus_switch_times(svc)
        except Exception:  # noqa: BLE001
            times = {"error": "Stundenplan gerade nicht erreichbar"}
        try:
            state = await focus_state(svc)
        except Exception:  # noqa: BLE001
            state = {"dnd": False, "reason": "gerade nicht prüfbar"}
        untis = bool(svc.untis.configured)
        return {"prefs": focus_prefs(svc), "state": state, "times": times, "untis": untis,
                "url": f"{base}/api/focus/state?token={tok}" if base and tok else None,
                "seen": svc.store.get("shortcut_seen:fokus"),
                "templates": {k: v for k, v in (root.store.get("shortcut_templates") or {}).items()
                              if k.startswith("fokus")}}

    @app.post("/app/api/fokus")
    async def fokus_set(request: Request):
        from .jobs import FOCUS_KEY, focus_prefs
        _, svc, _ = ctx(request)
        data = await request.json()
        p = focus_prefs(svc)
        for k in ("on", "school", "sleep"):
            if k in data:
                p[k] = bool(data[k])
        for k in ("sleep_from", "sleep_to"):
            if k in data:
                v = str(data[k] or "")
                if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
                    raise HTTPException(400, "Bitte eine Uhrzeit wie 22:30 wählen.")
                p[k] = v
        svc.store.set(FOCUS_KEY, p)
        return {"ok": True, "prefs": p}

    ONB_PICK_KEY = "onb_pick_at"   # wann das Modul bei der Anmeldung gewählt wurde

    @app.post("/app/api/usage")
    async def usage_set(request: Request):
        """Nutzung (Schüler / Berufstätig / Privat / Premium) einmalig wählen – danach nicht mehr änderbar."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Das Admin-Konto hat keine Nutzungsart.")
        from .tenants import USAGE_KEY, USAGES, folder_of_svc, usage
        body = await request.json()
        val = str(body.get("usage") or "")
        if val not in USAGES or (val == "privat" and usage(svc) != "privat"):   # Privat gibt es für neue Konten nicht mehr
            raise HTTPException(400, "Bitte wähle Schüler, Berufstätig oder Premium.")
        from .tenants import is_premium, is_pro
        # Anmeldung: Modul vor dem Kauf noch ändern können (Zurück im letzten Schritt) – nur in den ersten 24 h, ohne Abo
        onb = svc.store.get(ONB_PICK_KEY)
        if body.get("onboarding") and usage(svc) and val != "premium" and onb and not is_premium(root, svc) and not is_pro(root, svc) \
                and root.now() - datetime.fromisoformat(onb) < timedelta(hours=24):
            svc.store.set(USAGE_KEY, val)
            if tenants is not None:
                tenants.reload(folder_of_svc(svc))
            return {"ok": True, "usage": val}
        if usage(svc) == "premium" and val != "premium" and not is_premium(root, svc):
            # Premium ist abgelaufen und es gab kein anderes Modul: kostenloses Modul wählen – Konto bleibt
            svc.store.set(USAGE_KEY, val)
            e = pay_entry(folder_of_svc(svc))
            if e.get("until"):  # gerade selbst gewählt – nicht nochmal nachfragen
                e["ended_ack"] = e["until"]
                pay_store(folder_of_svc(svc), e)
            if tenants is not None:
                tenants.reload(folder_of_svc(svc))
            return {"ok": True, "usage": val}
        if usage(svc):
            raise HTTPException(409, "Die Nutzung ist fest mit deinem Konto verknüpft und kann nicht mehr geändert "
                                     "werden – nur mit einem neuen Konto (Konto löschen oder andere E-Mail-Adresse).")
        svc.store.set(USAGE_KEY, val)
        if body.get("onboarding") and val != "premium":
            svc.store.set(ONB_PICK_KEY, root.now().isoformat(timespec="seconds"))
        if tenants is not None and body.get("onboarding"):
            tenants.reload(folder_of_svc(svc))
        if val == "premium":  # Premium gewählt: direkt 7 Tage kostenlos testen (falls noch nicht genutzt)
            try:
                start_trial(uid, svc)
            except HTTPException:
                premium_request(uid, svc)
        return {"ok": True, "usage": val}

    @app.post("/app/api/usage/switch")
    async def usage_switch(request: Request):
        """Modul wechseln (z. B. Schüler → Berufstätig). Alle Daten im Konto werden dabei gelöscht –
        Anmeldung, Name, Profilbild, Abo und Zahlungsmittel bleiben."""
        _, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Das Admin-Konto hat keine Nutzungsart.")
        if viewing(request):
            raise HTTPException(400, "Das ist ein Testkonto – hier kann das Modul nicht gewechselt werden.")
        from .tenants import USAGE_KEY, folder_of_svc, usage
        data = await request.json()
        val = str(data.get("usage") or "")
        if val not in ("schueler", "beruf"):
            raise HTTPException(400, "Bitte wähle Schüler oder Berufstätig.")
        if str(data.get("confirm") or "").strip().upper() != "WECHSELN":
            raise HTTPException(400, "Bitte tippe WECHSELN ein, um zu bestätigen.")
        if usage(svc) == val:
            return {"ok": True, "usage": val}
        folder = folder_of_svc(svc)
        av = None
        try:
            with open(avatar_path(svc), "rb") as f:
                av = f.read()
        except OSError:
            pass
        tenants.delete(folder)
        svc2, _ = tenants.open(folder)
        if av:
            with open(avatar_path(svc2), "wb") as f:
                f.write(av)
        svc2.store.set(USAGE_KEY, val)
        tenants.reload(folder)
        return {"ok": True, "usage": val}

    def premium_request(uid: int, svc: Services) -> None:
        from .tenants import PREMIUM_KEY, folder_of_svc
        allp = root.store.get(PREMIUM_KEY) or {}
        e = allp.get(folder_of_svc(svc)) or {}
        if e.get("requested"):
            return
        e["requested"] = root.now().isoformat(timespec="minutes")
        allp[folder_of_svc(svc)] = e
        root.store.set(PREMIUM_KEY, allp)
        inner = getattr(root.wa, "_inner", root.wa)
        asyncio.create_task(inner.send("💎 *Premium-Anfrage* eingegangen. Nach der Zahlung in der App "
                                       "freischalten: Profil → Administrator → Konto antippen."))
        asyncio.create_task(push_all(root, "Neue Premium-Anfrage.", "Premium-Anfrage", "/app/#admin"))

    @app.post("/app/api/premium/trial")
    async def premium_trial(request: Request):
        """Premium 7 Tage kostenlos testen – einmal pro Konto und E-Mail-Adresse. Danach endet es von selbst."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Das Admin-Konto braucht kein Premium.")
        return start_trial(uid, svc)

    def start_trial(uid: int, svc: Services) -> dict:
        from .tenants import (
            PREMIUM_KEY,
            TRIAL_DAYS,
            TRIAL_USED_KEY,
            folder_of_svc,
            premium_info,
        )
        folder = folder_of_svc(svc)
        cur = premium_info(root, folder)
        if cur["active"]:
            raise HTTPException(409, "Premium ist bei dir schon aktiv.")
        from .tenants import pro_info
        if pro_info(root, folder)["active"]:
            raise HTTPException(409, "Du hast schon Pro – du kannst direkt zu Premium wechseln, dein Pro-Rest wird "
                                     "angerechnet.")
        mail_h = _h((user_row(uid)["email"] or "").strip().lower())[:24]
        used = root.store.get(TRIAL_USED_KEY) or []
        if cur["trial_used"] or mail_h in used:
            raise HTTPException(409, "Den kostenlosen Test hast du schon genutzt. Premium kannst du jederzeit anfragen.")
        allp = root.store.get(PREMIUM_KEY) or {}
        e = allp.get(folder) or {}
        until = (root.now().date() + timedelta(days=TRIAL_DAYS)).isoformat()
        e.update({"until": until, "trial": True, "trial_used": True})
        allp[folder] = e
        root.store.set(PREMIUM_KEY, allp)
        root.store.set(TRIAL_USED_KEY, [*used, mail_h][-5000:])
        svc.store.note("konto", f"💎 Dein kostenloser Premium-Test läuft bis "
                                       f"{date.fromisoformat(until).strftime('%d.%m.%Y')}: alle Funktionen, kein "
                                       "Tageslimit. Danach endet er automatisch – zum Weiternutzen kostet Premium "
                                       "20 € / Monat. Ohne deine Bestellung wird nichts abgebucht.")
        inner = getattr(root.wa, "_inner", root.wa)
        asyncio.create_task(inner.send("💎 Ein Konto testet Premium 7 Tage kostenlos (bis "
                                       f"{date.fromisoformat(until).strftime('%d.%m.%Y')})."))
        tenants.reload(folder)
        return {"ok": True, "premium": premium_info(root, folder)}

    def premium_ended(svc: Services) -> bool:
        """Premium (Abo oder Test) ist abgelaufen und das Konto hat ein kostenloses Modul: einmal nachfragen."""
        from .tenants import folder_of_svc, premium_info, usage
        if usage(svc) in (None, "premium"):
            return False
        e = pay_entry(folder_of_svc(svc))
        return e.get("plan") != "pro" and bool(e.get("until")) and not premium_info(root, folder_of_svc(svc))["active"] \
            and e.get("ended_ack") != e.get("until")

    @app.post("/app/api/premium/ended")
    async def premium_ended_ack(request: Request):
        """„Weiter mit meinem bisherigen Modul“ – die Frage nach dem Ablauf nicht erneut zeigen."""
        _, svc, _ = ctx(request)
        from .tenants import folder_of_svc
        folder = folder_of_svc(svc)
        e = pay_entry(folder)
        e["ended_ack"] = e.get("until")
        pay_store(folder, e)
        return {"ok": True}

    @app.post("/app/api/premium/request")
    async def premium_req(request: Request):
        """Premium anfragen (der Admin schaltet nach der Zahlung frei)."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Das Admin-Konto braucht kein Premium.")
        premium_request(uid, svc)
        return {"ok": True}

    @app.post("/app/api/admin/premium")
    async def admin_premium(request: Request):
        """Premium für ein Konto freischalten/verlängern (+1 Monat) oder beenden – nur Admin."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        from .tenants import PREMIUM_KEY, premium_info
        data = await request.json()
        uid = int(data.get("id") or 0)
        folder = tenants.folder_of(uid) if tenants is not None else None
        if not folder:
            raise HTTPException(404, "Dieses Konto gibt es nicht.")
        allp = root.store.get(PREMIUM_KEY) or {}
        e = allp.get(folder) or {}
        today = root.now().date()
        from .tenants import plan_of
        if data.get("action") == "end":
            if plan_of(e) == "premium":
                e.pop("until", None)
            e.pop("requested", None)
        else:  # einen Monat freischalten bzw. verlängern (ein laufendes Pro wird dabei zu Premium)
            cur = premium_info(root, folder)
            start = date.fromisoformat(cur["until"]) if cur["active"] and not cur["trial"] else today
            e.pop("trial", None)
            e.pop("plan", None)
            y, m = (start.year + (start.month // 12), start.month % 12 + 1)
            import calendar as _cal
            e["until"] = start.replace(year=y, month=m, day=min(start.day, _cal.monthrange(y, m)[1])).isoformat()
            e.setdefault("since", today.isoformat())
            e.pop("requested", None)
            gsvc, _ = tenants.get(uid)
            gsvc.store.note("konto", "💎 Premium ist aktiv – alle Funktionen, kein Tageslimit. "
                                            f"Gültig bis {date.fromisoformat(e['until']).strftime('%d.%m.%Y')}.")
            tenants.reload(folder)
        allp[folder] = e
        root.store.set(PREMIUM_KEY, allp)
        return {"ok": True, "premium": premium_info(root, folder)}

    # --- Admin: jedes Modul wie ein Nutzer ansehen (eigene Testkonten, Admin-Konto bleibt unverändert) ----------
    VIEW_TIERS = ("free", "pro", "premium")

    def test_account(module: str) -> tuple[int, str]:
        from .tenants import USAGE_KEY, USAGES, new_folder
        rows = root.store.query("SELECT id, folder FROM app_users WHERE test = ? AND folder IS NOT NULL "
                                "ORDER BY id LIMIT 1", (module,))
        if rows:
            return rows[0]["id"], rows[0]["folder"]
        owner_id(root)
        folder = new_folder()
        name = f"Test {USAGES[module]['name']}"
        uid = root.store.insert("INSERT INTO app_users(name, created, folder, via, test) VALUES(?, ?, ?, ?, ?)",
                                (name, root.now().isoformat(), folder, "Admin-Testkonto", module))
        set_age(root, uid, birth="2000-01-01")
        welcome(None, uid, name)
        gsvc, _ = tenants.get(uid)
        gsvc.store.set(USAGE_KEY, module)
        return uid, folder

    def copy_admin_services(uid: int, folder: str, module: str) -> list[str]:
        """Verbundene Dienste des Admins (Kalender, E-Mails, Stundenplan, Wohnort) verschlüsselt ins Testkonto
        übernehmen – nur, was dort noch nie eingerichtet oder ausgeschaltet wurde."""
        from .tenants import USAGES, features, seal
        gsvc, _ = tenants.get(uid)
        cur = features(gsvc)
        s, now = root.settings, root.now().isoformat(timespec="minutes")
        sl = lambda pw: seal(root.settings.data_dir, pw, folder)  # noqa: E731
        avail = {}
        if s.icloud_user and s.icloud_app_password:
            avail["kalender"] = {"user": s.icloud_user, "calendar": s.icloud_calendar, "password": sl(s.icloud_app_password)}
        if root.gmail.configured:
            avail["email"] = {"user": root.gmail.user, "password": sl(root.gmail.password)}
        if s.untis_user and s.untis_password and "stundenplan" not in USAGES[module]["hide"]:
            avail["stundenplan"] = {"server": s.untis_server, "school": s.untis_school, "user": s.untis_user,
                                    "password": sl(s.untis_password)}
        if s.home_city:
            avail["wetter"] = {"city": s.home_city, "stop": s.home_stop}
        added = []
        for k, v in avail.items():
            if k not in cur:
                cur[k] = {"since": now, **v}
                added.append(k)
        if added:
            gsvc.store.set("features", cur)
            tenants.reload(folder)
        return added

    @app.post("/app/api/admin/view")
    async def admin_view(request: Request):
        """Besitzer: ein Modul (Schüler/Berufstätig/Privat) als Kostenlos, Pro oder Premium ansehen und benutzen."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        from .tenants import PREMIUM_KEY, PRO_PLANS
        d = await request.json()
        module, tier = str(d.get("module") or ""), str(d.get("tier") or "free")
        if module not in PRO_PLANS or tier not in VIEW_TIERS:
            raise HTTPException(400, "Bitte wähle Schüler, Berufstätig oder Privat und Kostenlos, Pro oder Premium.")
        if d.get("reset"):
            for r in root.store.query("SELECT id, folder FROM app_users WHERE test = ?", (module,)):
                allp = root.store.get(PREMIUM_KEY) or {}
                if allp.pop(r["folder"] or "", None) is not None:
                    root.store.set(PREMIUM_KEY, allp)
                forget_user(root, r["id"])
                if r["folder"]:
                    tenants.delete(r["folder"])
        uid, folder = test_account(module)
        allp = root.store.get(PREMIUM_KEY) or {}
        if tier == "free":
            allp.pop(folder, None)
        else:
            allp[folder] = {"until": "2099-12-31", "since": root.now().date().isoformat(), "test": True,
                            **({"plan": "pro"} if tier == "pro" else {})}
        root.store.set(PREMIUM_KEY, allp)
        added = copy_admin_services(uid, folder, module)
        tenants.reload(folder)
        root.store.execute("UPDATE app_sessions SET view_as = ? WHERE token_hash = ?",
                           (uid, _h(request.cookies.get(COOKIE, ""))))
        return {"ok": True, "copied": added}

    @app.post("/app/api/view/back")
    async def view_back(request: Request):
        """Aus der Testansicht zurück zum Admin-Konto (nur auf diesem Gerät)."""
        tok = request.cookies.get(COOKIE)
        if not tok or not viewing(request):
            raise HTTPException(400, "Du siehst gerade kein Testkonto an.")
        root.store.execute("UPDATE app_sessions SET view_as = NULL WHERE token_hash = ?", (_h(tok),))
        return {"ok": True}

    @app.post("/app/api/admin/pro")
    async def admin_pro(request: Request):
        """Pro (Erweiterung des Moduls) für ein Konto freischalten/verlängern (+1 Monat) oder beenden – nur Admin."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        from .tenants import (
            PREMIUM_KEY,
            PRO_PLANS,
            USAGE_KEY,
            plan_of,
            premium_info,
            pro_info,
        )
        data = await request.json()
        uid = int(data.get("id") or 0)
        folder = tenants.folder_of(uid) if tenants is not None else None
        if not folder:
            raise HTTPException(404, "Dieses Konto gibt es nicht.")
        allp = root.store.get(PREMIUM_KEY) or {}
        e = allp.get(folder) or {}
        today = root.now().date()
        if data.get("action") == "end":
            if plan_of(e) == "pro":
                e.pop("until", None)
        else:
            gsvc, _ = tenants.get(uid)
            plan = PRO_PLANS.get(gsvc.store.get(USAGE_KEY) or "")
            if not plan:
                raise HTTPException(400, "Für dieses Konto gibt es kein Pro – es hat noch kein Modul "
                                         "(Schüler, Berufstätig oder Privat) gewählt.")
            prem = premium_info(root, folder)
            if prem["active"] and not prem["trial"]:
                raise HTTPException(400, "Dieses Konto hat Premium – darin ist Pro schon enthalten. "
                                         "Erst Premium beenden, dann Pro freischalten.")
            cur = pro_info(root, folder)
            start = date.fromisoformat(cur["until"]) if cur["active"] else today
            y, m = (start.year + (start.month // 12), start.month % 12 + 1)
            import calendar as _cal
            e.pop("trial", None)  # ein laufender Premium-Test endet mit Pro
            e["plan"] = "pro"
            e["until"] = start.replace(year=y, month=m, day=min(start.day, _cal.monthrange(y, m)[1])).isoformat()
            e.setdefault("since", today.isoformat())
            e.pop("requested", None)
            gsvc.store.note("konto", f"🚀 {plan['name']} ist aktiv – kein Tageslimit, bessere KI und deine Extras. "
                                     f"Gültig bis {date.fromisoformat(e['until']).strftime('%d.%m.%Y')}.")
            tenants.reload(folder)
        allp[folder] = e
        root.store.set(PREMIUM_KEY, allp)
        return {"ok": True, "pro": pro_info(root, folder), "premium": premium_info(root, folder)}

    # ---- Bezahlung (PayPal-Abo), Rechtstexte, Gemini-Umschaltung ----
    from . import aikey, legal, paypal

    def pay_entry(folder: str) -> dict:
        from .tenants import PREMIUM_KEY
        return (root.store.get(PREMIUM_KEY) or {}).get(folder) or {}

    def pay_store(folder: str, e: dict) -> None:
        from .tenants import PREMIUM_KEY
        allp = root.store.get(PREMIUM_KEY) or {}
        allp[folder] = e
        root.store.set(PREMIUM_KEY, allp)

    def pro_view(svc: Services) -> dict:
        from .tenants import PRO_EXTRAS, PRO_PLANS, USAGE_KEY, folder_of_svc, pro_info
        u = svc.store.get(USAGE_KEY) or ""
        p = PRO_PLANS.get(u)
        # Neue Tarife (2027): nur Kostenlos und Pro (= früheres Premium). Das alte Pro wird nicht mehr angeboten.
        return {**pro_info(root, folder_of_svc(svc)), "available": bool(p) and OLD_PRO_SALE, "name": p["name"] if p else "",
                "price": float(my_price(svc, "pro")),
                "extras": [{"key": k, "name": PRO_EXTRAS[k]["name"]} for k in (p["extras"] if p else [])]}

    def plan_key(e: dict) -> str:
        """Paket eines Abo-Eintrags: "pro", "premium", "familie" oder "familie_plus"."""
        from .tenants import FAMILY_PLANS
        p = e.get("plan")
        return p if p == "pro" or p in FAMILY_PLANS else "premium"

    def plan_price(plan: str) -> str:
        from .tenants import FAMILY_PLANS
        if plan in FAMILY_PLANS:
            return FAMILY_PLANS[plan]["price"]
        return paypal.PRO_MONTHLY if plan == "pro" else paypal.MONTHLY

    def plan_name(folder_or_svc, plan: str) -> str:
        from .tenants import FAMILY_PLANS, PRO_PLANS, USAGE_KEY
        if plan in FAMILY_PLANS:
            return "YPA " + FAMILY_PLANS[plan]["name"]
        if plan != "pro":
            return "YPA Premium"
        if isinstance(folder_or_svc, str):
            if tenants is None:
                return "YPA Pro"
            gsvc, _ = tenants.open(folder_or_svc)
        else:
            gsvc = folder_or_svc
        return "YPA " + PRO_PLANS.get(gsvc.store.get(USAGE_KEY) or "", {}).get("name", "Pro")

    def sub_view(e: dict) -> dict | None:
        if not e.get("sub_id"):
            return None
        return {"status": e.get("sub_status"), "cancelled": e.get("cancelled"), "until": e.get("until"),
                "started": e.get("paid_since"), "billing": e.get("billing", "paypal_abo"), "number": e["sub_id"],
                "failed": e.get("failed"), "first_due": e.get("first_due"),
                "plan": plan_key(e), "price": float(e.get("price") or plan_price(plan_key(e))),
                "cycle": e.get("cycle") or "monat"}

    async def refresh_sub(folder: str) -> None:
        """Abo bei PayPal nachfragen, wenn der bezahlte Zeitraum abgelaufen ist (Verlängerung/Kündigung)."""
        e = pay_entry(folder)
        today = root.now().date().isoformat()
        if e.get("billing") == "vault" or not e.get("sub_id") or (e.get("until") or "") >= today \
                or e.get("checked") == today:
            return
        try:
            sub = await paypal.subscription(root, e["sub_id"])
        except paypal.PayPalError as ex:
            log.warning("PayPal-Abo %s nicht abrufbar: %s", e["sub_id"], ex)
            return
        e["checked"] = today
        e["sub_status"] = sub.get("status")
        until = paypal.paid_until(sub) if sub.get("status") in paypal.ACTIVE else None
        if until and until > (e.get("until") or ""):
            e["until"] = until
        pay_store(folder, e)

    @app.get("/impressum", response_class=HTMLResponse, include_in_schema=False)
    async def impressum_page():
        return legal.impressum(root)

    @app.get("/agb", response_class=HTMLResponse, include_in_schema=False)
    async def agb_page():
        return legal.agb(root)

    @app.get("/widerruf", response_class=HTMLResponse, include_in_schema=False)
    async def widerruf_page():
        return legal.widerruf(root)

    @app.get("/app/api/pay/config")
    async def pay_config(request: Request):
        """Was die Kasse braucht: öffentliche PayPal-Client-ID, Plan, Preise, Zustimmungstexte, eigenes Abo."""
        uid, svc, _ = ctx(request)
        from .tenants import folder_of_svc, premium_info
        e = pay_entry(folder_of_svc(svc)) if svc.guest else {}
        pub = paypal.public(root)
        ok = pub["ready"] and legal.complete(root)
        return {"free": bool(root.store.get(FREE_UPGRADE_KEY, True)), "ready": ok, "client_id": pub["client_id"] if ok else "", "plan_id": pub["plan_id"] if ok else "",
                "mode": pub["mode"], "monthly": my_price(svc, "premium") if svc.guest else paypal.MONTHLY,
                "pro_monthly": my_price(svc, "pro") if svc.guest else paypal.PRO_MONTHLY,
                "yearly": my_price(svc, "premium", "jahr") if svc.guest else paypal.YEARLY,
                "student": svc.guest and is_student(svc), "consent_year": CONSENT_YEAR,
                "year_renew": bool(e.get("cycle") == "jahr" and not e.get("cancelled") and e.get("until") and
                                   (date.fromisoformat(e["until"]) - root.now().date()).days <= 30),
                "family": __import__("app.tenants", fromlist=["x"]).FAMILY_PLANS,
                "pro_name": plan_name(svc, "pro") if svc.guest else "",
                "price_note": legal.price_note(root), "consents": CONSENT_TEXTS, "agb_version": legal.AGB_VERSION,
                "custom_id": folder_of_svc(svc) if svc.guest else "", "sub": sub_view(e),
                "adult": (not svc.guest) or age_status(root, uid)["adult"],
                "parent_email": age_rec(root, uid).get("pmail", "") if svc.guest else "",
                "trial_until": (premium_info(root, folder_of_svc(svc)) if svc.guest else {}).get("until")
                if svc.guest and premium_info(root, folder_of_svc(svc))["trial"] else None,
                "has_ok_method": svc.guest and any(m.get("ok") for m in methods_of(folder_of_svc(svc)))}

    async def mail_user(uid: int, subject: str, body: str, html_body: str = "") -> bool:
        """E-Mail an die Adresse des Nutzerkontos – über das in der App verbundene Postfach des Admins."""
        rows = root.store.query("SELECT email FROM app_users WHERE id = ?", (uid,))
        return await mail_to((rows[0]["email"] if rows else "") or "", subject, body, html_body)

    async def send_receipt(uid: int, pkg: str, sub_id: str, item: str, amount: str, method: str, next_txt: str,
                           id_label: str = "Abo-ID") -> bool:
        """Kaufbeleg nach dem Abschluss (Text + HTML, Abo-ID zum Kündigen hervorgehoben)."""
        from .beleg import receipt
        rows = root.store.query("SELECT email FROM app_users WHERE id = ?", (uid,))
        now = root.now()
        sub, text, html_ = receipt(provider=legal.provider(root), price_note=legal.price_note(root),
                                   customer=(rows[0]["email"] if rows else "") or "", name=user_name(uid), pkg=pkg,
                                   sub_id=sub_id, receipt_no=f"{sub_id}-{now:%Y%m%d}", when=now.strftime("%d.%m.%Y, %H:%M Uhr"),
                                   item=item, amount=amount, method=method, next_txt=next_txt,
                                   base_url=root.settings.base_url or "", id_label=id_label)
        return await mail_user(uid, sub, text, html_)

    async def mail_to(to: str, subject: str, body: str, html_body: str = "", headers: dict | None = None,
                      frm: str = "", frm_name: str = "") -> bool:
        """E-Mail an eine beliebige Adresse (z. B. Warteliste) – über das Postfach des Admins.
        frm/frm_name: anderer Absender (z. B. newsletter@…, muss im Postfach als Adresse angelegt sein)."""
        snd = app_sender(root)
        if not to or not (snd or root.gmail.configured):
            return False
        from email.message import EmailMessage
        from email.utils import formataddr, formatdate, make_msgid

        from .agent import _smtp_send
        msg = EmailMessage()
        msg["To"], msg["Subject"] = to, subject
        msg["Date"] = formatdate(localtime=True)          # fehlendes Datum wirkt auf Spamfilter verdächtig
        if not headers:
            msg["Auto-Submitted"] = "auto-generated"      # ehrlich als automatische Mail kennzeichnen
        for k, v in (headers or {}).items():
            msg[k] = v
        msg.set_content(body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")
        try:
            if snd:  # eigener Absender (z. B. noreply@… über einen EU-Mail-Dienst)
                f_addr = frm or snd["from"]
                msg["From"] = formataddr((frm_name or snd.get("name") or "YPA", f_addr))
                msg["Message-ID"] = make_msgid(domain=f_addr.split("@")[1])
                if MAIL_SEND:
                    await asyncio.to_thread(MAIL_SEND, snd["user"], snd["password"], msg)
                else:
                    await asyncio.to_thread(smtp_send, snd["host"], int(snd["port"]), snd["user"], snd["password"], msg)
                log.info("App-Mail gesendet über %s an %s: %s", snd["host"], mask_mail(to), re.sub(r"\d{6}", "······", subject)[:60])
                return True
            msg["From"] = formataddr(("YPA", root.gmail.user))
            msg["Message-ID"] = make_msgid(domain=root.gmail.user.split("@")[-1])
            await asyncio.to_thread(MAIL_SEND or _smtp_send, root.gmail.user, root.gmail.password, msg)
            log.info("App-Mail gesendet über Gmail an %s: %s", mask_mail(to), re.sub(r"\d{6}", "······", subject)[:60])
            return True
        except Exception:  # noqa: BLE001
            log.exception("App-Mail an %s konnte nicht gesendet werden", mask_mail(to))
            return False

    def free_mail(kind: str, name: str, pkg: str, fid: str) -> tuple[str, str]:
        base = (root.settings.base_url or "").rstrip("/")
        when = root.now().strftime("%d.%m.%Y, %H:%M Uhr")
        if kind == "start":
            return (f"Bestätigung: YPA {pkg} ist aktiv – Abo-ID {fid}", (
                f"Hallo {name},\n\ndein Upgrade auf YPA {pkg} ist aktiv (seit {when}).\n\n"
                f"Deine Abo-ID: {fid}\n\n"
                "Bitte bewahre diese E-Mail auf: Zum Kündigen brauchst du die Abo-ID.\n"
                "Kündigen: in der App unter Profil → Rechtliches → „Verträge hier kündigen“"
                + (f" oder auf {base}/kuendigen" if base else "") + ".\n\n"
                "Kosten: Vor dem offiziellen Start kostet das Abo nichts, es wird nichts abgebucht. Bevor Bezahlen "
                "eingeführt wird, fragen wir dich vorher.\n\nViele Grüße\nYPAssistant"))
        return (f"Kündigung bestätigt: YPA {pkg} – Abo-ID {fid}", (
            f"Hallo {name},\n\ndein Abo YPA {pkg} (Abo-ID {fid}) ist gekündigt ({when}).\n"
            "Du nutzt jetzt wieder die kostenlose Version. Es wurde nichts abgebucht.\n\nViele Grüße\nYPAssistant"))

    def user_name(uid: int) -> str:
        rows = root.store.query("SELECT name FROM app_users WHERE id = ?", (uid,))
        return ((rows[0]["name"] if rows else "") or "").split(" ")[0] or "du"

    @app.post("/app/api/pay/free")
    async def pay_free(request: Request):
        """Vor dem Start: Pro oder Premium ohne Zahlung freischalten (mit Abo-ID per E-Mail) –
        oder kündigen (plan=free, nur mit der Abo-ID)."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Das Admin-Konto braucht kein Upgrade.")
        from .tenants import (
            PREMIUM_KEY,
            PRO_PLANS,
            USAGE_KEY,
            folder_of_svc,
            premium_info,
            pro_info,
        )
        data = await request.json()
        folder = folder_of_svc(svc)
        plan = str(data.get("plan") or "")
        if plan != "free" and not root.store.get(FREE_UPGRADE_KEY, True):
            raise HTTPException(403, "Kostenlose Upgrades sind beendet – bitte über die Kasse abonnieren.")
        if plan != "free" and not age_status(root, uid)["adult"]:
            raise HTTPException(403, "Du bist unter 18 – das Abo schließen deine Eltern über den Link per E-Mail ab.")
        from .tenants import FAMILY_PLANS, family_head
        if plan not in ("pro", "premium", "free", *FAMILY_PLANS):
            raise HTTPException(400, "Unbekanntes Paket.")
        if plan in FAMILY_PLANS and family_head(root, folder):
            raise HTTPException(409, "Du bist schon in einer Familie. Verlass sie zuerst, um selbst ein "
                                     "Familien-Abo abzuschließen.")
        if plan == "pro" and (svc.store.get(USAGE_KEY) or "") not in PRO_PLANS:
            raise HTTPException(400, "Pro gibt es für Schüler, Berufstätig und Privat – Premium enthält schon alles.")
        allp = root.store.get(PREMIUM_KEY) or {}
        e = allp.get(folder) or {}
        if e.get("sub_id") and not e.get("cancelled") and not e.get("free_upgrade"):
            raise HTTPException(409, "Du hast schon ein bezahltes Abo.")
        keep = {k: e[k] for k in ("trial_used", "requested") if k in e}
        pkg_of = lambda en: plan_name(folder, plan_key(en)).removeprefix("YPA ")  # noqa: E731
        if plan == "free":
            if not e.get("free_upgrade"):
                raise HTTPException(400, "Du hast kein kostenloses Upgrade.")
            given = re.sub(r"\s+", "", str(data.get("sub_id") or "")).upper()
            if given != e.get("free_id", ""):
                raise HTTPException(400, "Die Abo-ID stimmt nicht. Du findest sie in der Bestätigungs-E-Mail.")
            allp[folder] = keep
            root.store.set(PREMIUM_KEY, allp)
            sub, body = free_mail("end", user_name(uid), pkg_of(e), e["free_id"])
            sent = await mail_user(uid, sub, body)
            if (e.get("payer") or {}).get("email"):  # von den Eltern freigeschaltet: sie bekommen die Info auch
                await mail_to(e["payer"]["email"], sub, body)
            svc.store.note("konto", body)
            return {"ok": True, "premium": premium_info(root, folder), "pro": pro_info(root, folder), "mail_sent": sent}
        fid = e.get("free_id") if e.get("free_upgrade") and e.get("free_id") else new_free_id()
        new = {**keep, "until": FREE_UNTIL, "since": root.now().date().isoformat(), "free_upgrade": True, "free_id": fid,
               **({"plan": plan} if plan == "pro" or plan in FAMILY_PLANS else {})}
        allp[folder] = new
        root.store.set(PREMIUM_KEY, allp)
        sub, body = free_mail("start", user_name(uid), pkg_of(new), fid)
        sent = await send_receipt(uid, pkg_of(new), fid, f"YPA {pkg_of(new)} – kostenloses Upgrade vor dem Start", "0,00",
                                  "keine (kostenlos)", "Vor dem offiziellen Start wird nichts abgebucht. Bevor Bezahlen "
                                  "eingeführt wird, fragen wir dich vorher.")
        svc.store.note("konto", body)
        return {"ok": True, "premium": premium_info(root, folder), "pro": pro_info(root, folder), "free_id": fid,
                "mail_sent": sent}

    @app.post("/app/api/pay/free/resend")
    async def pay_free_resend(request: Request):
        """Bestätigungs-E-Mail mit der Abo-ID nochmal schicken (höchstens alle 2 Minuten)."""
        uid, svc, _ = ctx(request)
        from .tenants import folder_of_svc
        folder = folder_of_svc(svc) if svc.guest else None
        e = pay_entry(folder) if folder else {}
        if not (e.get("free_upgrade") and e.get("free_id")):
            raise HTTPException(404, "Du hast kein Abo mit Abo-ID.")
        last = svc.store.get("free_mail_resent") or 0
        if root.now().timestamp() - last < MAIL_RESEND_SEC:
            raise HTTPException(429, "Bitte warte kurz – die E-Mail wurde gerade erst geschickt.")
        svc.store.set("free_mail_resent", root.now().timestamp())
        pkg = plan_name(folder, plan_key(e)).removeprefix("YPA ")
        return {"ok": True, "mail_sent": await send_receipt(
            uid, pkg, e["free_id"], f"YPA {pkg} – kostenloses Upgrade vor dem Start", "0,00", "keine (kostenlos)",
            "Vor dem offiziellen Start wird nichts abgebucht. Bevor Bezahlen eingeführt wird, fragen wir dich vorher.")}

    @app.post("/app/api/pay/consent")
    async def pay_consent(request: Request):
        """Zustimmungen VOR der Zahlung festhalten (Zeitpunkt + genauer Wortlaut) – Nachweis für den Fall eines Streits."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Das Admin-Konto braucht kein Premium.")
        data = await request.json()
        if not all(data.get(k) is True for k in CONSENT_TEXTS):
            raise HTTPException(400, "Bitte alle drei Punkte bestätigen.")
        from .tenants import FAMILY_PLANS
        plan = data.get("plan") if data.get("plan") in ("pro", *FAMILY_PLANS) else "premium"
        if not age_status(root, uid)["adult"]:
            raise HTTPException(403, "Premium kaufen ist erst ab 18 Jahren möglich.")
        if not (paypal.ready(root) and legal.complete(root)):
            raise HTTPException(503, "Die Bezahlung ist noch nicht eingerichtet.")
        from .tenants import folder_of_svc
        cycle = "jahr" if plan == "premium" and data.get("cycle") == "jahr" else "monat"
        return {"ok": True, "at": consent_save(uid, folder_of_svc(svc), plan, request, cycle=cycle)["at"]}

    def consent_save(uid: int, folder: str, plan: str, request: Request, payer: dict | None = None,
                     cycle: str = "monat") -> dict:
        """Zustimmung festhalten; payer = Name/E-Mail der Eltern, wenn sie für ihr Kind abschließen."""
        rec = {"at": paypal.stamp(root), "user": uid, "folder": folder, "agb_version": legal.AGB_VERSION,
               "texts": {**CONSENT_TEXTS, **({"adult": PARENT_CONSENT} if payer else {}),
                         **({"jahr": CONSENT_YEAR} if cycle == "jahr" else {})}, "plan": plan,
               "cycle": cycle, "price": f"{my_price(folder, plan, cycle)} € / {'Jahr' if cycle == 'jahr' else 'Monat'}",
               "ip_hash": _h(client_ip(request))[:16],
               **({"payer": payer} if payer else {})}
        allc = root.store.get(CONSENTS_KEY) or []
        root.store.set(CONSENTS_KEY, [*allc, rec][-20000:])
        return rec

    def last_consent(folder: str) -> dict | None:
        for c in reversed(root.store.get(CONSENTS_KEY) or []):
            if c.get("folder") == folder:
                return c
        return None

    @app.post("/app/api/pay/confirm")
    async def pay_confirm(request: Request):
        """Nach der Zahlung: Abo direkt bei PayPal prüfen und Premium bis zum nächsten Abbuchungstag freischalten."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Das Admin-Konto braucht kein Premium.")
        from .tenants import folder_of_svc, premium_info
        folder = folder_of_svc(svc)
        sub_id = str((await request.json()).get("subscription_id") or "").strip()
        if not age_status(root, uid)["adult"]:
            raise HTTPException(403, "Premium kaufen ist erst ab 18 Jahren möglich.")
        if not re.match(r"^I-[A-Z0-9]{6,40}$", sub_id):
            raise HTTPException(400, "Ungültige Abo-Nummer.")
        c = last_consent(folder)
        if not c or root.now() - datetime.fromisoformat(c["at"]).replace(tzinfo=root.now().tzinfo) > CONSENT_MAX_AGE:
            raise HTTPException(400, "Bitte zuerst den AGB und dem Widerrufsverzicht zustimmen.")
        try:
            sub = await paypal.subscription(root, sub_id)
        except paypal.PayPalError as ex:
            raise HTTPException(502, str(ex)) from None
        if not paypal.is_ours(root, sub, folder):
            raise HTTPException(403, "Dieses Abo gehört nicht zu deinem Konto.")
        if sub.get("status") not in paypal.ACTIVE:
            raise HTTPException(409, "PayPal hat die Zahlung noch nicht bestätigt – bitte in einer Minute erneut "
                                     "öffnen. Es wurde nichts doppelt abgebucht.")
        until = paypal.paid_until(sub) or (root.now().date() + timedelta(days=31)).isoformat()
        e = pay_entry(folder)
        first = e.get("sub_id") != sub_id
        e.update({"sub_id": sub_id, "sub_status": sub.get("status"), "until": max(until, e.get("until") or ""),
                  "paid_since": e.get("paid_since") or root.now().date().isoformat(), "consent_at": c["at"]})
        for k in ("trial", "requested", "cancelled"):
            e.pop(k, None)
        e.setdefault("since", root.now().date().isoformat())
        pay_store(folder, e)
        if tenants is not None:
            tenants.reload(folder)
        if first:
            svc.store.note("konto", (
                "💎 *Danke! Premium ist aktiv.*\n"
                f"Abo-Nummer: {sub_id}\nBezahlt: {paypal.MONTHLY} € erster Monat\n"
                f"Nächste Abbuchung: {date.fromisoformat(until).strftime('%d.%m.%Y')} ({paypal.MONTHLY} €)\n"
                f"Zugestimmt am {c['at'][:16].replace('T', ' ')}: AGB (Stand {c['agb_version']}), sofortiger Beginn "
                "mit Kenntnis vom Erlöschen des Widerrufsrechts.\n"
                "Kündigen jederzeit zum Monatsende: Profil → Rechtliches → „Verträge hier kündigen“.\n"
                "AGB: /agb · Widerrufsbelehrung: /widerruf"))
            await send_receipt(uid, "Premium", sub_id, "YPA Premium: erster Monat", str(paypal.MONTHLY).replace(".", ","),
                               "PayPal", f"Nächste Abbuchung am {date.fromisoformat(until).strftime('%d.%m.%Y')}: "
                               f"{str(paypal.MONTHLY).replace('.', ',')} €, danach monatlich.", "Abo-Nummer")
            inner = getattr(root.wa, "_inner", root.wa)
            asyncio.create_task(inner.send(f"💶 *Neues Premium-Abo* bezahlt ({sub_id})."))
            asyncio.create_task(push_all(root, "Neues Premium-Abo bezahlt.", "Neues Abo", "/app/#admin"))
        return {"ok": True, "premium": premium_info(root, folder)}

    # ---- Hinterlegte Zahlungsmittel und eigene Abbuchung ----
    def methods_of(folder: str) -> list[dict]:
        return list((root.store.get(METHODS_KEY) or {}).get(folder) or [])

    def methods_store(folder: str, ms: list[dict]) -> None:
        allm = root.store.get(METHODS_KEY) or {}
        if ms:
            if not any(m.get("default") for m in ms):
                ms[0]["default"] = True
            allm[folder] = ms
        else:
            allm.pop(folder, None)
        root.store.set(METHODS_KEY, allm)

    def method_label(m: dict) -> str:
        if m["type"] == "card":
            exp = (m.get("expiry") or "")[:7]
            return f"{paypal.CARD_BRANDS.get(m.get('brand'), m.get('brand') or 'Karte')} •••• {m.get('last4', '')}" + \
                   (f" · {exp[5:7]}/{exp[2:4]}" if len(exp) == 7 else "")
        mail = m.get("email") or ""
        if "@" in mail:
            a, b = mail.split("@", 1)
            mail = f"{a[:2]}•••@{b}"
        return f"PayPal{(' · ' + mail) if mail else ''}"

    def method_view(m: dict) -> dict:
        exp = (m.get("expiry") or "")[:7]
        expired = bool(exp) and exp < root.now().strftime("%Y-%m")
        return {"id": m["id"], "type": m["type"], "label": method_label(m), "default": bool(m.get("default")),
                "ok": False if expired else m.get("ok"), "checked": m.get("checked"),
                "reason": "abgelaufen" if expired else m.get("reason")}

    def adult_guest(uid: int, svc: Services, parent: bool = False) -> str:
        """parent=True: die Eltern bezahlen über ihren E-Mail-Link für ihr minderjähriges Kind."""
        if not svc.guest:
            raise HTTPException(400, "Das Admin-Konto bezahlt nichts.")
        if not parent and not age_status(root, uid)["adult"]:
            raise HTTPException(403, "Zahlungsmittel und Premium-Kauf gibt es erst ab 18 Jahren.")
        if not (paypal.ready(root) and legal.complete(root)):
            raise HTTPException(503, "Die Bezahlung ist noch nicht eingerichtet.")
        from .tenants import folder_of_svc
        return folder_of_svc(svc)

    async def check_method(folder: str, mid: str) -> dict:
        ms = methods_of(folder)
        m = next((x for x in ms if x["id"] == mid), None)
        if not m:
            raise HTTPException(404, "Dieses Zahlungsmittel gibt es nicht.")
        try:
            ok = await paypal.verify(root, m["type"], m["id"], f"chk-{folder[:12]}-{secrets.token_hex(4)}")
        except paypal.PayPalError as ex:
            raise HTTPException(502, f"Prüfung gerade nicht möglich: {ex}") from None
        m.update(ok=ok, checked=paypal.stamp(root), reason=None if ok else "von Bank/PayPal abgelehnt")
        methods_store(folder, ms)
        return m

    @app.get("/app/api/pay/methods")
    async def pay_methods(request: Request):
        uid, svc, _ = ctx(request)
        if not svc.guest:
            return {"methods": [], "ready": False, "adult": True}
        from .tenants import folder_of_svc
        pub = paypal.public(root)
        ok = pub["ready"] and legal.complete(root)
        return {"methods": [method_view(m) for m in methods_of(folder_of_svc(svc))], "ready": ok,
                "client_id": pub["client_id"] if ok else "", "mode": pub["mode"],
                "adult": age_status(root, uid)["adult"]}

    @app.post("/app/api/pay/methods/setup")
    async def pay_method_setup(request: Request):
        """Einrichtungs-Token für PayPal-Konto oder Karte (die Daten gibt der Kunde nur bei PayPal ein)."""
        uid, svc, _ = ctx(request)
        folder = adult_guest(uid, svc)
        return {"id": await method_setup(folder, (await request.json()).get("type"), request, "/app/")}

    async def method_setup(folder: str, kind: str, request: Request, back: str) -> str:
        if len(methods_of(folder)) >= 5:
            raise HTTPException(400, "Höchstens 5 Zahlungsmittel – entferne zuerst eins.")
        kind = "card" if kind == "card" else "paypal"
        cust = (root.store.get(PAY_CUSTOMERS_KEY) or {}).get(folder)
        base = (root.settings.base_url or str(request.base_url)).rstrip("/")
        if base.startswith("http://") and "127.0.0.1" not in base and "localhost" not in base:
            base = "https://" + base[7:]
        try:
            return await paypal.setup_token(root, kind, cust, f"{base}{back}")
        except paypal.PayPalError as ex:
            raise HTTPException(502, str(ex)) from None

    @app.post("/app/api/pay/methods/save")
    async def pay_method_save(request: Request):
        """Bestätigtes Zahlungsmittel speichern und gleich auf Belastbarkeit prüfen."""
        uid, svc, _ = ctx(request)
        folder = adult_guest(uid, svc)
        rec = await method_save(uid, folder, str((await request.json()).get("setup_token") or "").strip())
        return {"ok": True, "method": method_view(rec)}

    async def method_save(uid: int, folder: str, setup: str) -> dict:
        if not re.match(r"^[A-Za-z0-9-]{6,64}$", setup):
            raise HTTPException(400, "Ungültiges Zahlungsmittel.")
        try:
            m = await paypal.payment_token(root, setup)
        except paypal.PayPalError as ex:
            raise HTTPException(502, f"PayPal konnte das Zahlungsmittel nicht speichern: {ex}") from None
        if m["type"] == "card" and m.get("brand") not in paypal.CARD_BRANDS:
            await paypal.delete_token(root, m["id"])
            raise HTTPException(400, "Bitte eine Visa- oder Mastercard verwenden.")
        if m.get("customer"):
            cs = root.store.get(PAY_CUSTOMERS_KEY) or {}
            cs[folder] = m["customer"]
            root.store.set(PAY_CUSTOMERS_KEY, cs)
        ms = [x for x in methods_of(folder) if x["id"] != m["id"]]
        rec = {"id": m["id"], "type": m["type"], "brand": m.get("brand"), "last4": m.get("last4"),
               "expiry": m.get("expiry"), "email": m.get("email"), "added": paypal.stamp(root),
               "default": not ms, "ok": None}
        methods_store(folder, [*ms, rec])
        try:
            rec = await check_method(folder, rec["id"])
        except HTTPException:
            pass
        await retry_due(uid, folder)
        return rec

    @app.post("/app/api/pay/methods/check")
    async def pay_method_check(request: Request):
        uid, svc, _ = ctx(request)
        folder = adult_guest(uid, svc)
        m = await check_method(folder, str((await request.json()).get("id") or ""))
        if m.get("ok"):
            await retry_due(uid, folder)
        return {"ok": True, "method": method_view(m)}

    @app.post("/app/api/pay/methods/default")
    async def pay_method_default(request: Request):
        uid, svc, _ = ctx(request)
        if svc.guest and not age_status(root, uid)["adult"]:
            raise HTTPException(403, "Zahlungsmittel verwalten deine Eltern.")
        from .tenants import folder_of_svc
        folder = folder_of_svc(svc)
        mid = str((await request.json()).get("id") or "")
        ms = methods_of(folder)
        if not any(m["id"] == mid for m in ms):
            raise HTTPException(404, "Dieses Zahlungsmittel gibt es nicht.")
        for m in ms:
            m["default"] = m["id"] == mid
        methods_store(folder, ms)
        return {"ok": True}

    @app.post("/app/api/pay/methods/delete")
    async def pay_method_delete(request: Request):
        uid, svc, _ = ctx(request)
        if svc.guest and not age_status(root, uid)["adult"]:
            raise HTTPException(403, "Zahlungsmittel verwalten deine Eltern.")
        from .tenants import folder_of_svc
        folder = folder_of_svc(svc)
        mid = str((await request.json()).get("id") or "")
        ms = methods_of(folder)
        if not any(m["id"] == mid for m in ms):
            raise HTTPException(404, "Dieses Zahlungsmittel gibt es nicht.")
        e = pay_entry(folder)
        if e.get("billing") == "vault" and not e.get("cancelled") and len(ms) == 1:
            raise HTTPException(409, "Dein Premium-Abo wird von diesem Zahlungsmittel abgebucht. Füge zuerst ein "
                                     "anderes hinzu oder kündige Premium.")
        await paypal.delete_token(root, mid)
        rest = [m for m in ms if m["id"] != mid]
        methods_store(folder, rest)
        return {"ok": True}

    def pay_hint(folder: str) -> bool:
        """Gratis-Test läuft, aber ohne bestelltes Abo mit belastbarem Zahlungsmittel: dann endet er einfach."""
        from .tenants import premium_info
        if not premium_info(root, folder)["trial"]:
            return False
        e = pay_entry(folder)
        ordered = e.get("billing") == "vault" and not e.get("cancelled") and e.get("first_due")
        return not (ordered and any(m.get("ok") for m in methods_of(folder)))

    def billing_method(folder: str) -> dict | None:
        ms = methods_of(folder)
        return next((m for m in ms if m.get("default")), ms[0] if ms else None)

    def add_month(d: date) -> date:
        import calendar as _cal
        y, m = d.year + d.month // 12, d.month % 12 + 1
        return d.replace(year=y, month=m, day=min(d.day, _cal.monthrange(y, m)[1]))

    def add_year(d: date) -> date:
        import calendar as _cal
        return d.replace(year=d.year + 1, day=min(d.day, _cal.monthrange(d.year + 1, d.month)[1]))

    def is_student(folder_or_svc) -> bool:
        from .tenants import USAGE_KEY
        try:
            gsvc = tenants.open(folder_or_svc)[0] if isinstance(folder_or_svc, str) else folder_or_svc
            return (gsvc.store.get(USAGE_KEY) or "") == "schueler"
        except Exception:  # noqa: BLE001
            return False

    def my_prices(svc) -> dict:
        """Persönliche Preise für die App-Texte (Schüler −30 %)."""
        st = bool(svc.guest) and is_student(svc)
        f = lambda v: v.replace(".", ",").removesuffix(",00")  # noqa: E731
        return {"premium": f(paypal.price("premium", "monat", st)), "pro": f(paypal.price("pro", "monat", st)),
                "year": f(paypal.price("premium", "jahr", st)), "student": st, "off": round(paypal.STUDENT_OFF * 100)}

    def my_price(folder_or_svc, plan: str, cycle: str = "monat") -> str:
        """Persönlicher Preis: Familie fest, sonst Pro/Premium (monatlich/jährlich, Schüler −30 %)."""
        from .tenants import FAMILY_PLANS
        if plan in FAMILY_PLANS:
            return FAMILY_PLANS[plan]["price"]
        return paypal.price(plan, cycle if plan == "premium" else "monat", is_student(folder_or_svc))

    @app.post("/app/api/pay/buy")
    async def pay_buy(request: Request):
        """Premium (20 €/Monat) oder Pro des eigenen Moduls (10 €/Monat) vom gewählten Zahlungsmittel abonnieren.
        Im Premium-Test bestellt: erste Abbuchung am letzten Testtag. Von Pro auf Premium: Pro-Rest wird angerechnet."""
        uid, svc, _ = ctx(request)
        folder = adult_guest(uid, svc)
        return await do_buy(uid, svc, folder, await request.json())

    async def do_buy(uid: int, svc: Services, folder: str, data: dict, mail: bool = True) -> dict:
        from .tenants import PRO_PLANS, USAGE_KEY, premium_info, pro_info
        mid = str(data.get("method_id") or "")
        from .tenants import FAMILY_PLANS, family_head
        plan = data.get("plan") if data.get("plan") in ("pro", *FAMILY_PLANS) else "premium"
        if plan == "pro" and (svc.store.get(USAGE_KEY) or "") not in PRO_PLANS:
            raise HTTPException(400, "Pro gibt es für Schüler, Berufstätig und Privat – Premium enthält schon alles.")
        if plan in FAMILY_PLANS and family_head(root, folder):
            raise HTTPException(409, "Du bist schon in einer Familie. Verlass sie zuerst, um selbst ein "
                                     "Familien-Abo abzuschließen.")
        cycle = "jahr" if plan == "premium" and data.get("cycle") == "jahr" else "monat"
        c = last_consent(folder)
        if not c or root.now() - datetime.fromisoformat(c["at"]).replace(tzinfo=root.now().tzinfo) > CONSENT_MAX_AGE \
                or (c.get("plan") or "premium") != plan or (c.get("cycle") or "monat") != cycle:
            raise HTTPException(400, "Bitte zuerst den AGB und dem Widerrufsverzicht zustimmen.")
        e = pay_entry(folder)
        prem, pro = premium_info(root, folder), pro_info(root, folder)
        open_sub = e.get("billing") == "vault" and not e.get("cancelled")
        # Jahresabo läuft bald ab: vorab um ein weiteres Jahr verlängern (schließt nahtlos an)
        renew = (plan == "premium" and cycle == "jahr" and open_sub and e.get("cycle") == "jahr" and e.get("until")
                 and (date.fromisoformat(e["until"]) - root.now().date()).days <= 30)
        if renew:
            open_sub = False
        if plan == "premium" and prem["active"] and open_sub and cycle == "jahr":
            raise HTTPException(409, "Du hast Premium schon monatlich abonniert. Kündige das Monatsabo – wenn es "
                                     "abgelaufen ist, kannst du das Jahresabo abschließen.")
        if plan == "premium" and prem["active"] and open_sub:
            raise HTTPException(409, "Du hast Premium schon abonniert.")
        if plan in FAMILY_PLANS and open_sub:
            raise HTTPException(409, "Du hast schon ein Abo. Zum Wechseln aufs Familien-Abo schreib uns kurz über "
                                     "Profil → Nachricht ans Entwickler-Team – wir rechnen den Rest an.")
        if plan == "pro" and pro["active"] and open_sub:
            raise HTTPException(409, "Du hast Pro schon abonniert.")
        if plan == "pro" and prem["active"] and not prem["trial"]:
            raise HTTPException(409, "Premium enthält schon alles aus Pro. Kündige Premium, wenn du später zu Pro "
                                     "wechseln möchtest.")
        ms = methods_of(folder)
        m = next((x for x in ms if x["id"] == mid), None)
        if not m:
            raise HTTPException(400, "Bitte wähle ein Zahlungsmittel.")
        if m.get("ok") is not True:
            raise HTTPException(402, "Dieses Zahlungsmittel ist nicht belastbar – bitte unter Konto → Zahlungsmittel "
                                     "ein belastbares hinterlegen.")
        price = my_price(svc, plan, cycle)
        yearly = cycle == "jahr"
        period = "erstes Jahr" if yearly else "erster Monat"
        name = plan_name(svc, plan)
        number = "YPA-" + secrets.token_hex(4).upper()
        today = root.now().date()
        if plan == "premium" and prem["trial"]:
            # Gratis-Test läuft: Abo jetzt bestellen, erste Abbuchung am letzten Testtag
            for x in ms:
                x["default"] = x["id"] == mid
            methods_store(folder, ms)
            e.update({"billing": "vault", "plan": "premium", "sub_id": number, "sub_status": "ACTIVE",
                      "first_due": prem["until"], "consent_at": c["at"], "failed": None, "tries": 0,
                      "ordered": paypal.stamp(root), "cycle": cycle, "price": price})
            e.pop("reminded", None)
            for k in ("requested", "cancelled", "ended_ack"):
                e.pop(k, None)
            pay_store(folder, e)
            svc.store.note("konto", (
                "💎 *Premium bestellt.*\n"
                f"Vertragsnummer: {number}\nDein Gratis-Test läuft bis {date.fromisoformat(prem['until']).strftime('%d.%m.%Y')}. "
                f"An diesem Tag werden {price} € ({period}) von {method_label(m)} abgebucht"
                + (", das Jahresabo endet nach 12 Monaten von selbst.\n" if yearly else f", danach monatlich {price} €.\n") +
                f"Zugestimmt am {c['at'][:16].replace('T', ' ')}: AGB (Stand {c['agb_version']}), Beginn nach dem Test "
                "mit Kenntnis vom Erlöschen des Widerrufsrechts.\n"
                "Kündigen jederzeit – auch vor der ersten Abbuchung: Profil → Rechtliches → „Verträge hier kündigen“."))
            if mail:
                await send_receipt(uid, "Premium", number, "YPA Premium – bestellt im Gratis-Test", "0,00 € heute",
                                   method_label(m), f"Erste Abbuchung am {date.fromisoformat(prem['until']).strftime('%d.%m.%Y')} "
                                   f"(Ende des Gratis-Tests): {price.replace('.', ',')} €"
                                   + (" für 12 Monate." if yearly else ", danach monatlich."), "Abo-Nummer")
            inner = getattr(root.wa, "_inner", root.wa)
            asyncio.create_task(inner.send(f"💶 *Premium bestellt* nach dem Test ({number})."))
            return {"ok": True, "premium": premium_info(root, folder), "number": number, "first_due": prem["until"]}
        # Wechsel Pro -> Premium: bezahlte, ungenutzte Pro-Tage werden angerechnet
        credit = 0.0
        if plan == "premium" and pro["active"] and e.get("paid_since") and not e.get("first_due"):
            end = date.fromisoformat(pro["until"])
            start = date.fromisoformat(e.get("period_start") or e["paid_since"])
            days = max(1, (end - start).days)
            credit = round(float(e.get("price") or paypal.PRO_MONTHLY) * max(0, (end - today).days) / days, 2)
        amount = f"{max(0.0, float(price) - credit):.2f}"
        cap = None
        if float(amount) > 0:
            try:
                cap = await paypal.charge(root, m["type"], m["id"], amount, f"{name}: {period}",
                                          folder, f"{number}-1", merchant=False)
            except paypal.PayPalDeclined:
                m.update(ok=False, checked=paypal.stamp(root), reason="Abbuchung abgelehnt")
                methods_store(folder, ms)
                raise HTTPException(402, "Dein Zahlungsmittel wurde abgelehnt – es wurde nichts abgebucht. Bitte ein "
                                         "anderes wählen.") from None
            except paypal.PayPalError as ex:
                raise HTTPException(502, f"{ex} Es wurde nichts abgebucht.") from None
        for x in ms:
            x["default"] = x["id"] == mid
        m.update(ok=True, checked=paypal.stamp(root), reason=None)
        methods_store(folder, ms)
        e = pay_entry(folder)
        start = date.fromisoformat(e["until"]) if renew else today
        until = (add_year(start) if yearly else add_month(start)).isoformat()
        charges = list(e.get("charges") or [])
        if cap:
            charges.append({"at": paypal.stamp(root), "amount": float(amount), "capture": cap,
                            "what": f"{name}: " + ("Jahr ab " + start.strftime("%d.%m.%Y") if yearly else "1. Monat")
                            + (f" (abzgl. {credit:.2f} € Pro-Guthaben)" if credit else "")})
        e.update({"billing": "vault", "plan": plan, "sub_id": number, "sub_status": "ACTIVE", "until": until,
                  "paid_since": e.get("paid_since") if renew else today.isoformat(), "period_start": start.isoformat(),
                  "consent_at": c["at"], "failed": None, "tries": 0, "charges": charges, "cycle": cycle, "price": price})
        for k in ("trial", "requested", "cancelled", "ended_ack", "first_due", "reminded"):
            e.pop(k, None)
        e.setdefault("since", today.isoformat())
        pay_store(folder, e)
        if tenants is not None:
            tenants.reload(folder)
        emoji = "🚀" if plan == "pro" else "💎"
        svc.store.note("konto", (
            f"{emoji} *Danke! {name} ist aktiv.*\n"
            f"Vertragsnummer: {number}\nBezahlt: {amount} € {period} (von {method_label(m)})"
            + (f" – {credit:.2f} € aus deinem Pro-Abo angerechnet" if credit else "") + "\n"
            + (f"Gültig bis {date.fromisoformat(until).strftime('%d.%m.%Y')} – das Jahresabo endet dann von selbst, "
               "vorher erinnern wir dich.\n" if yearly else
               f"Nächste Abbuchung: {date.fromisoformat(until).strftime('%d.%m.%Y')} ({price} €, danach monatlich)\n") +
            f"Zugestimmt am {c['at'][:16].replace('T', ' ')}: AGB (Stand {c['agb_version']}), sofortiger Beginn "
            "mit Kenntnis vom Erlöschen des Widerrufsrechts.\n"
            + ("Nach Ablauf der Widerrufsfrist gibt es kein Geld zurück, auch nicht bei Kündigung.\n" if yearly else
               "Kündigen jederzeit zum Monatsende: Profil → Rechtliches → „Verträge hier kündigen“ (oder /kuendigen).\n")
            + "AGB: /agb · Widerrufsbelehrung: /widerruf"))
        if mail:
            await send_receipt(uid, name.removeprefix("YPA "), number,
                               f"{name}: {'erstes Jahr' if yearly else 'erster Monat'}"
                               + (f" (abzgl. {credit:.2f} € Pro-Guthaben)".replace(".", ",") if credit else ""),
                               amount.replace(".", ","), method_label(m),
                               f"Gültig bis {date.fromisoformat(until).strftime('%d.%m.%Y')} – das Jahresabo endet dann von selbst."
                               if yearly else f"Nächste Abbuchung am {date.fromisoformat(until).strftime('%d.%m.%Y')}: "
                               f"{price.replace('.', ',')} €, danach monatlich.", "Abo-Nummer")
        inner = getattr(root.wa, "_inner", root.wa)
        asyncio.create_task(inner.send(f"💶 *Neues Abo: {name}* bezahlt ({number}, {amount} €)."))
        asyncio.create_task(push_all(root, f"Neues Abo: {name}.", "Neues Abo", "/app/#admin"))
        return {"ok": True, "premium": premium_info(root, folder), "pro": pro_info(root, folder), "number": number,
                "plan": plan}

    async def charge_month(uid: int, folder: str) -> str:
        """Fällige Monatszahlung abbuchen. Ergebnis: "ok", "declined", "error" oder "skip"."""
        e = pay_entry(folder)
        today = root.now().date()
        if e.get("billing") != "vault" or e.get("cancelled") or not e.get("until") or e["until"] > today.isoformat():
            return "skip"
        m = billing_method(folder)
        if not m:
            return "declined"
        due = e["until"]
        initial = bool(e.get("first_due"))
        plan = plan_key(e)
        yearly = e.get("cycle") == "jahr"
        name = plan_name(folder, plan)
        if yearly and not initial:  # Jahresabo: endet nach 12 Monaten von selbst – keine Abbuchung
            e.update({"cancelled": paypal.stamp(root), "sub_status": "EXPIRED", "cancel_kind": "Laufzeitende",
                      "cancel_via": "Jahresende"})
            pay_store(folder, e)
            if tenants is not None:
                gsvc, _ = tenants.get(uid)
                msg = (f"📅 *Dein {name.removeprefix('YPA ')}-Jahr ist zu Ende.* Es wurde nichts abgebucht. "
                       "Weitermachen: Profil → Premium → Jahresabo oder monatlich.")
                gsvc.store.note("konto", msg)
                await push_all(gsvc, msg, "Jahresabo beendet")
                tenants.reload(folder)
            return "ended"
        amount = e.get("price") or plan_price(plan)
        try:
            cap = await paypal.charge(root, m["type"], m["id"], amount,
                                      (f"{name}: erstes Jahr" if yearly else f"{name}: erster Monat") if initial
                                      else f"{name}: Monatsbeitrag",
                                      folder, f"{e['sub_id']}-{due}", merchant=True)
        except paypal.PayPalDeclined:
            ms = methods_of(folder)
            for x in ms:
                if x["id"] == m["id"]:
                    x.update(ok=False, checked=paypal.stamp(root), reason="Monatszahlung abgelehnt")
            methods_store(folder, ms)
            e = pay_entry(folder)
            first = not e.get("failed")
            e.update(failed=e.get("failed") or paypal.stamp(root), tries=int(e.get("tries") or 0) + 1,
                     sub_status="PAYMENT_FAILED")
            pay_store(folder, e)
            if first and tenants is not None:
                gsvc, _ = tenants.get(uid)
                msg = (f"⚠️ *Zahlung fehlgeschlagen:* Der Betrag ({amount} €) konnte nicht von "
                       f"{method_label(m)} abgebucht werden – das Zahlungsmittel ist *nicht belastbar*. {name} ist "
                       "pausiert. Bitte im Profil → Konto → Zahlungsmittel ein anderes hinterlegen; dann "
                       "wird sofort erneut versucht.")
                gsvc.store.note("konto", msg)
                await push_all(gsvc, msg, "Zahlung fehlgeschlagen")
            if int(e["tries"]) >= BILLING_RETRIES:
                await do_cancel(uid, folder, "Zahlungsausfall", "Zahlungsausfall")
            return "declined"
        except paypal.PayPalError as ex:
            log.warning("Monatszahlung %s nicht möglich: %s", folder, ex)
            return "error"
        e = pay_entry(folder)
        e["until"] = (add_year if yearly else add_month)(date.fromisoformat(due)).isoformat()
        e.setdefault("charges", []).append({"at": paypal.stamp(root), "amount": float(amount), "capture": cap,
                                           "what": f"{'Jahr' if yearly else 'Monat'} ab "
                                                   f"{date.fromisoformat(due).strftime('%d.%m.%Y')}"})
        e["period_start"] = due
        e.update(failed=None, tries=0, sub_status="ACTIVE")
        if initial:
            e.pop("first_due", None)
            e.pop("trial", None)
            e["paid_since"] = root.now().date().isoformat()
        pay_store(folder, e)
        ms = methods_of(folder)
        for x in ms:
            if x["id"] == m["id"]:
                x.update(ok=True, checked=paypal.stamp(root), reason=None)
        methods_store(folder, ms)
        if tenants is not None:
            gsvc, _ = tenants.get(uid)
            gsvc.store.note("konto", f"🧾 {name + (' gestartet: ' if initial else ' – Monatsbeitrag: ')}"
                                            + ("(ganzes Jahr) " if yearly else "") +
                                            f"{amount} € von {method_label(m)} "
                                            f"abgebucht. Gültig bis {date.fromisoformat(e['until']).strftime('%d.%m.%Y')}.")
            tenants.reload(folder)
        return "ok"

    async def retry_due(uid: int, folder: str) -> None:
        e = pay_entry(folder)
        if e.get("billing") == "vault" and e.get("failed") and not e.get("cancelled"):
            e["tries"] = 0
            pay_store(folder, e)
            await charge_month(uid, folder)

    async def run_billing() -> dict:
        """Täglich: fällige Monatsbeiträge abbuchen (einmal pro Tag und Konto)."""
        out: dict[str, int] = {}
        if tenants is None:
            return out
        today = root.now().date().isoformat()
        for uid, folder in tenants.guest_accounts():
            e = pay_entry(folder)
            await year_reminder(uid, folder, e)
            if e.get("billing") != "vault" or e.get("last_try") == today or e.get("cancelled") \
                    or not e.get("until") or e["until"] > today:
                continue
            e["last_try"] = today
            pay_store(folder, e)
            r = await charge_month(uid, folder)
            out[r] = out.get(r, 0) + 1
        return out

    async def year_reminder(uid: int, folder: str, e: dict) -> None:
        """Jahresabo: 14 Tage vor dem Ende einmal erinnern (es verlängert sich nicht von selbst)."""
        if e.get("cycle") != "jahr" or e.get("cancelled") or e.get("reminded") or not e.get("until") \
                or e.get("first_due"):
            return
        left = (date.fromisoformat(e["until"]) - root.now().date()).days
        if not 0 <= left <= YEAR_REMIND_DAYS:
            return
        e["reminded"] = paypal.stamp(root)
        pay_store(folder, e)
        if tenants is not None:
            gsvc, _ = tenants.get(uid)
            msg = (f"📅 *Dein Premium-Jahr endet am {date.fromisoformat(e['until']).strftime('%d.%m.%Y')}.* "
                   "Es verlängert sich nicht von selbst. Verlängern: Profil → Premium → Jahresabo – das neue Jahr "
                   "schließt nahtlos an.")
            gsvc.store.note("konto", msg)
            await push_all(gsvc, msg, "Jahresabo endet bald")

    root.run_billing = run_billing

    async def do_cancel(uid: int, folder: str, via: str, kind: str = "ordentlich", reason: str = "") -> dict:
        """Abo bei PayPal beenden; Premium läuft bis zum Ende des bezahlten Zeitraums (außer bei Erstattung)."""
        e = pay_entry(folder)
        if e.get("cancelled"):
            return e
        try:
            if e.get("billing") != "vault":  # eigene Abbuchung: einfach nicht mehr abbuchen
                await paypal.cancel(root, e["sub_id"], f"Kündigung ({kind}) über {via}")
        except paypal.PayPalError as ex:
            raise HTTPException(502, f"{ex} Bitte erneut versuchen oder per E-Mail kündigen (siehe Impressum).") from None
        e.update({"cancelled": paypal.stamp(root), "sub_status": "CANCELLED", "cancel_kind": kind,
                  "cancel_reason": reason[:500], "cancel_via": via})
        pay_store(folder, e)
        until = e.get("until")
        name = plan_name(folder, plan_key(e))
        txt = (f"✅ *Kündigung bestätigt* ({e['cancelled'][:16].replace('T', ' ')})\nVertrag: {name}\n"
               f"Abo-Nummer: {e['sub_id']}\nArt: {kind} Kündigung\nEs wird nichts mehr abgebucht. " +
               (f"{name.removeprefix('YPA ')} bleibt bis {date.fromisoformat(until).strftime('%d.%m.%Y')} aktiv."
                if until and until >= root.now().date().isoformat() else ""))
        if tenants is not None:
            gsvc, _ = tenants.get(uid)
            gsvc.store.note("konto", txt)
        if (e.get("payer") or {}).get("email"):  # Abo der Eltern: Bestätigung immer auch an sie
            asyncio.create_task(mail_to(e["payer"]["email"], f"Kündigung bestätigt: {name} ({e['sub_id']})",
                                        txt.replace("*", "") + "\n\nViele Grüße\nYPAssistant"))
        inner = getattr(root.wa, "_inner", root.wa)
        asyncio.create_task(inner.send(f"📭 Ein Abo wurde gekündigt ({name}, {e['sub_id']}, {kind}, über {via})."))
        return {**e, "message": txt}

    @app.post("/app/api/pay/cancel")
    async def pay_cancel(request: Request):
        """„Verträge hier kündigen“ (§ 312k BGB): Abo bei PayPal beenden, Premium läuft bis Ende des bezahlten Monats."""
        uid, svc, _ = ctx(request)
        from .tenants import folder_of_svc, premium_info
        folder = folder_of_svc(svc)
        e = pay_entry(folder)
        if not e.get("sub_id"):
            raise HTTPException(404, "Du hast kein laufendes Abo.")
        if e.get("cancelled"):
            return {"ok": True, "premium": premium_info(root, folder), "already": True}
        r = await do_cancel(uid, folder, "App")
        return {"ok": True, "premium": premium_info(root, folder), "message": r["message"]}

    # ---- Warteliste (öffentlich, ohne Konto) ----
    from . import waitlist as WL
    wl_hits: dict[str, list[float]] = {}
    btn = ("width:100%;padding:14px;font-size:17px;font-weight:700;border:0;border-radius:12px;"
           "background:#1d4fc4;color:#fff")
    inp = "width:100%;padding:10px;font-size:16px"

    def wl_base() -> str:
        return (root.settings.base_url or "").rstrip("/")

    def wl_form(err: str = "", v: dict | None = None) -> str:
        v = v or {}
        e = _html.escape
        n = WL.admin_view(root)["total"]
        sel = lambda k: "checked" if v.get("use") == k else ""  # noqa: E731
        return legal._page("YPA – Warteliste", f"""
<p><b>YPA</b> ist dein persönlicher Assistent: Du schreibst ihm, was ansteht, und er erinnert dich an Termine,
Aufgaben und deine Einkaufsliste.</p>
<p>Gerade ist der Platz auf dem Server noch begrenzt. Trag dich ein – wir schreiben dir, sobald dein Platz frei ist.</p>
{f'<p class="muted">Schon {n} Personen warten.</p>' if n >= 10 else ""}
{f'<p style="color:#ff3b30"><b>{e(err)}</b></p>' if err else ""}
<form method="post" action="/warteliste" class="box">
<p><label>Vorname (freiwillig)<br><input name="name" maxlength="40" autocomplete="given-name" value="{e(v.get('name', ''))}" style="{inp}"></label></p>
<p><label>E-Mail-Adresse<br><input name="email" type="email" required maxlength="200" autocomplete="email" value="{e(v.get('email', ''))}" style="{inp}"></label></p>
<p><b>Wofür möchtest du YPA nutzen?</b> (freiwillig)<br>
<label><input type="radio" name="use" value="schule" {sel("schule")}> Schule</label><br>
<label><input type="radio" name="use" value="beruf" {sel("beruf")}> Beruf</label></p>
<p style="display:none"><label>Bitte leer lassen<input name="website" tabindex="-1" autocomplete="off"></label></p>
<p><label><input type="checkbox" name="ok" value="1" required> Ich bin mindestens {legal.PARENT_AGE} Jahre alt oder ein Elternteil ist
einverstanden. Meine E-Mail-Adresse wird nur für die Warteliste genutzt (<a href="/datenschutz">Datenschutz</a>).</label></p>
<p><button type="submit" style="{btn}">Auf die Warteliste</button></p>
</form>""")

    def wl_mail_text(name: str, lines: str, tok: str) -> str:
        hi = f"Hallo {name}," if name else "Hallo,"
        return (f"{hi}\n\n{lines}\n\nDu möchtest doch nicht mehr auf der Warteliste stehen? Hier austragen:\n"
                f"{wl_base()}/warteliste/austragen?t={tok}\n\nViele Grüße\nDein YPA-Team")

    @app.get("/warteliste", response_class=HTMLResponse, include_in_schema=False)
    async def waitlist_page():
        return wl_form()

    @app.post("/warteliste", response_class=HTMLResponse, include_in_schema=False)
    async def waitlist_submit(request: Request):
        ip = client_ip(request)
        now_ts = root.now().timestamp()
        hits = [t for t in wl_hits.get(ip, []) if now_ts - t < 3600]
        if len(hits) >= 10:
            return HTMLResponse(wl_form("Zu viele Versuche – bitte in einer Stunde nochmal."), 429)
        wl_hits[ip] = [*hits, now_ts]
        f = await request.form()
        v = {k: str(f.get(k) or "").strip() for k in ("name", "email", "use", "ok", "website")}
        done = legal._page("Fast geschafft!", "<p>Wir haben dir eine E-Mail geschickt. Tippe auf den Link darin, "
                           "um deinen Platz auf der Warteliste zu bestätigen.</p><p class=\"muted\">Keine E-Mail da? "
                           "Schau auch im Spam-Ordner nach.</p>")
        if v["website"]:  # Spam-Schutz: Bots füllen das versteckte Feld aus
            return HTMLResponse(done)
        if not WL.EMAIL_RE.match(v["email"].lower()):
            return HTMLResponse(wl_form("Bitte gib eine gültige E-Mail-Adresse an.", v), 400)
        if not v["ok"]:
            return HTMLResponse(wl_form("Bitte setze das Häkchen unten.", v), 400)
        tok, _new = WL.add(root, v["email"], v["name"], v["use"])
        if not tok:
            return HTMLResponse(wl_form("Die Warteliste ist gerade voll – bitte versuch es später nochmal.", v), 429)
        e = WL.get(root, tok)
        if e and not e["confirmed"]:
            sent = await mail_to(e["email"], "Bitte bestätige deinen Platz auf der YPA-Warteliste", wl_mail_text(
                e["name"], "schön, dass du YPA ausprobieren möchtest! Bitte bestätige deinen Platz auf der "
                f"Warteliste mit diesem Link:\n{wl_base()}/warteliste/ok?t={tok}\n\nOhne Bestätigung wird dein "
                f"Eintrag nach {WL.CONFIRM_DAYS} Tagen automatisch gelöscht.", tok))
            if not sent:  # kein Postfach verbunden: Eintrag bleibt, der Admin sieht ihn als unbestätigt
                return HTMLResponse(legal._page("Du stehst auf der Liste!", "<p>Danke! Wir schreiben dir, "
                                                "sobald dein Platz frei ist.</p>"))
        return HTMLResponse(done)

    @app.get("/warteliste/ok", response_class=HTMLResponse, include_in_schema=False)
    async def waitlist_confirm(t: str = ""):
        before = WL.get(root, t)
        e = WL.confirm(root, t)
        if not e:
            return HTMLResponse(legal._page("Link ungültig", "<p>Dieser Link ist ungültig oder du wurdest "
                                            'schon ausgetragen. <a href="/warteliste">Neu eintragen</a></p>'), 404)
        pos = WL.position(root, t)
        if before and not before["confirmed"]:
            await mail_to(e["email"], "Du bist auf der YPA-Warteliste!", wl_mail_text(
                e["name"], f"du bist dabei – auf Platz {pos} der Warteliste. Sobald dein Platz frei ist, "
                "bekommst du von uns eine E-Mail mit deinem persönlichen Einladungscode.", t))
        what = (f"<p>Du bist auf <b>Platz {pos}</b>. Sobald dein Platz frei ist, bekommst du eine E-Mail mit "
                "deinem Einladungscode.</p>") if pos else "<p>Du hast deine Einladung schon bekommen – schau in dein Postfach.</p>"
        return HTMLResponse(legal._page("Du bist dabei!", what))

    @app.get("/warteliste/austragen", response_class=HTMLResponse, include_in_schema=False)
    async def waitlist_leave_page(t: str = ""):
        if not WL.get(root, t):
            return HTMLResponse(legal._page("Ausgetragen", "<p>Du stehst nicht (mehr) auf der Warteliste.</p>"))
        return HTMLResponse(legal._page("Von der Warteliste austragen", f"""<p>Möchtest du dich wirklich austragen?
Deine E-Mail-Adresse wird dann gelöscht.</p><form method="post" action="/warteliste/austragen">
<input type="hidden" name="t" value="{_html.escape(t)}"><p><button type="submit" style="{btn};background:#ff3b30">Austragen</button></p></form>"""))

    @app.post("/warteliste/austragen", response_class=HTMLResponse, include_in_schema=False)
    async def waitlist_leave(request: Request):
        f = await request.form()
        WL.remove(root, str(f.get("t") or ""))
        return HTMLResponse(legal._page("Ausgetragen", "<p>Du wurdest ausgetragen und deine E-Mail-Adresse "
                                        "gelöscht.</p>"))

    # --- Newsletter ----------------------------------------------------------------------------------------
    from . import newsletter as NL
    nl_state: dict = {"task": None}

    def nl_from() -> str:
        snd = app_sender(root) or {}
        cfg = root.store.get(NL.CFG_KEY) or {}
        dom = (snd.get("from") or "").split("@")[-1]
        return cfg.get("from") or (f"newsletter@{dom}" if dom else "")

    def nl_user(uid: int):
        rows = root.store.query("SELECT id, name, email, created FROM app_users WHERE id = ?", (uid,))
        return rows[0] if rows else None

    def nl_urls(tok: str) -> dict:
        b = wl_base()
        return {"app_url": f"{b}/app/", "unsub_url": f"{b}/newsletter/abmelden?t={tok}",
                "imprint_url": f"{b}/impressum", "privacy_url": f"{b}/datenschutz"}

    def nl_provider() -> str:
        p = legal.provider(root)
        return " · ".join(x for x in (p["name"], p["address"].replace(chr(10), ", ")) if x)

    def nl_me(uid: int, svc, v) -> dict | None:
        if not svc.guest or v:
            return None
        u = nl_user(uid)
        ask = bool(u) and mail_ready() and NL.should_ask(root.store, uid, u["created"], root.now())
        return {"status": NL.status(root.store, uid), "ask": ask}

    async def nl_send_one(uid: int, d: dict) -> bool:
        u, e = nl_user(uid), NL.subs(root.store).get(str(uid)) or {}
        if not u or not u["email"] or not e.get("tok"):
            return False
        urls = nl_urls(e["tok"])
        subject, text, page = NL.render(d, u["name"], urls["app_url"], urls["unsub_url"], urls["imprint_url"],
                                        urls["privacy_url"], nl_provider())
        hdr = {"List-Unsubscribe": f"<{urls['unsub_url']}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
               "Precedence": "bulk"}
        return await mail_to(u["email"], subject, text, html_body=page, headers=hdr, frm=nl_from(),
                             frm_name="YPA Newsletter")

    async def nl_confirm_mail(uid: int) -> bool:
        u, e = nl_user(uid), NL.subs(root.store).get(str(uid)) or {}
        if not u or not e.get("tok"):
            return False
        link = f"{wl_base()}/newsletter/bestaetigen?t={e['tok']}"
        return await mail_to(u["email"], "Bitte bestätige den YPA-Newsletter", (
            f"Hallo {u['name'].split(' ')[0]},\n\ndu möchtest Tipps und neue Funktionen von YPA per E-Mail bekommen "
            f"(ca. 1× im Monat). Bitte bestätige das mit einem Klick:\n\n{link}\n\nWarst du das nicht? Dann "
            "ignoriere diese Mail einfach – du bekommst dann nichts.\n\nDein YPA-Team"))

    async def nl_run() -> None:
        """Arbeitet die Warteschlange ab: PER_HOUR Mails pro Stunde, übersteht Neustarts (Stand im Speicher)."""
        import time as _t
        gap = 3600 / max(1, NL.PER_HOUR)
        while True:
            q = root.store.get(NL.QUEUE_KEY)
            if not q or not q.get("todo"):
                if q:
                    sent = root.store.get(NL.SENT_KEY) or {}
                    sent[q["draft"]] = {"at": root.now().isoformat(), "n": q.get("n", 0), "fail": q.get("fail", 0),
                                        "subject": q.get("subject", "")}
                    root.store.set(NL.SENT_KEY, sent)
                    root.store.set(NL.QUEUE_KEY, None)
                    log.info("Newsletter %s fertig: %s gesendet, %s Fehler", q["draft"], q.get("n", 0), q.get("fail", 0))
                return
            d = NL.draft(q["draft"])
            uid = q["todo"].pop(0)
            t0 = _t.monotonic()
            ok = bool(d) and NL.status(root.store, uid) == "on" and await nl_send_one(uid, d)
            q["n" if ok else "fail"] = q.get("n" if ok else "fail", 0) + 1
            root.store.set(NL.QUEUE_KEY, q)
            await asyncio.sleep(max(0.0, gap - (_t.monotonic() - t0)) if q["todo"] else 0)

    def nl_resume() -> None:
        t = nl_state.get("task")
        if (t is None or t.done()) and (root.store.get(NL.QUEUE_KEY) or {}).get("todo"):
            nl_state["task"] = asyncio.create_task(nl_run())

    @app.get("/app/api/newsletter")
    async def nl_get(request: Request):
        uid, svc, _ = ctx(request)
        return {"status": NL.status(root.store, uid)}

    @app.post("/app/api/newsletter")
    async def nl_set(request: Request):
        """on=true: anmelden (Bestätigungs-Link per Mail), on=false: abmelden, asked=true: Hinweis nicht mehr zeigen."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Der Admin bekommt keinen Newsletter.")
        if viewing(request):
            raise HTTPException(403, "In der Testansicht nicht möglich.")
        body = await request.json()
        NL.mark_asked(root.store, uid, root.now())
        if body.get("on") is True:
            if not mail_ready():
                raise HTTPException(503, "E-Mail-Versand ist gerade nicht eingerichtet.")
            if NL.status(root.store, uid) != "on":
                if ip_limited("nl", request, 5, 3600, add=True):
                    raise HTTPException(429, "Bitte versuch es später nochmal.")
                NL.subscribe(root.store, uid, root.now(), "Profil", confirmed=False)
                await nl_confirm_mail(uid)
        elif body.get("on") is False:
            NL.unsubscribe(root.store, uid, root.now())
        return {"ok": True, "status": NL.status(root.store, uid)}

    @app.get("/newsletter/bestaetigen")
    async def nl_confirm_page(t: str = ""):
        ok = NL.confirm(root.store, t, root.now())
        app_url = f"{wl_base()}/app/"
        if ok is None:
            return HTMLResponse(NL.page("Link ungültig", "Dieser Link ist abgelaufen oder wurde schon benutzt. In der App "
                                        "unter Profil → Mitteilungen kannst du den Newsletter jederzeit einschalten.",
                                        app_url), status_code=404)
        return HTMLResponse(NL.page("Danke! 📬", "Du bist jetzt beim YPA-Newsletter dabei. Abmelden geht jederzeit "
                                    "mit dem Link in jeder Mail.", app_url))

    @app.get("/newsletter/abmelden")
    async def nl_unsub_page(t: str = ""):
        uid = NL.by_token(root.store, t)
        app_url = f"{wl_base()}/app/"
        if uid is None:
            return HTMLResponse(NL.page("Link ungültig", "Dieser Abmelde-Link ist nicht (mehr) gültig.", app_url),
                                status_code=404)
        if NL.status(root.store, uid) == "off":
            return HTMLResponse(NL.page("Abgemeldet", "Du bekommst keinen Newsletter mehr.", app_url))
        form = (f'<form method="post"><input type="hidden" name="t" value="{_html.escape(t)}"><button type="submit" '
                'style="background:#ff3b30;color:#fff;border:0;border-radius:12px;padding:13px 22px;font-size:16px;'
                'font-weight:600">Newsletter abbestellen</button></form>')
        return HTMLResponse(NL.page("Newsletter abbestellen?", "Ein Klick genügt – danach bekommst du keine "
                                    "Newsletter-Mails mehr.", app_url, form))

    @app.post("/newsletter/abmelden")
    async def nl_unsub_post(request: Request, t: str = ""):
        tok = t
        if not tok:
            try:
                tok = str((await request.form()).get("t") or "")
            except Exception:  # noqa: BLE001
                tok = ""
        uid = NL.by_token(root.store, tok)
        if uid is not None:
            NL.unsubscribe(root.store, uid, root.now())
        return HTMLResponse(NL.page("Abgemeldet ✓", "Du bekommst keinen Newsletter mehr. Schade – du kannst ihn in "
                                    "der App jederzeit wieder einschalten.", f"{wl_base()}/app/"),
                            status_code=200 if uid is not None else 404)

    @app.get("/app/api/admin/newsletter")
    async def nl_admin(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        nl_resume()
        allv = NL.subs(root.store)
        ids = {r["id"] for r in root.store.query("SELECT id FROM app_users")}
        stale = [u for u in allv if int(u) not in ids]
        for u in stale:  # gelöschte Konten: Newsletter-Daten mit entfernen
            NL.forget(root.store, int(u))
        allv = NL.subs(root.store)
        week = root.now().timestamp() - 7 * 86400
        from datetime import datetime as _dt
        on = [e for e in allv.values() if e.get("st") == "on"]
        sent = root.store.get(NL.SENT_KEY) or {}
        q = root.store.get(NL.QUEUE_KEY) or None
        return {"subs": len(on), "pending": sum(1 for e in allv.values() if e.get("st") == "pending"),
                "off": sum(1 for e in allv.values() if e.get("st") == "off"),
                "new_week": sum(1 for e in on if _dt.fromisoformat(e.get("ok_at") or e["at"]).timestamp() >= week),
                "drafts": [{"id": d["id"], "subject": d["subject"], "sent": sent.get(d["id"])} for d in NL.drafts()],
                "queue": {"draft": q["draft"], "left": len(q.get("todo") or []), "n": q.get("n", 0),
                          "fail": q.get("fail", 0)} if q else None,
                "from": nl_from(), "mail_ok": bool(app_sender(root)), "legal_ok": legal.complete(root),
                "per_hour": NL.PER_HOUR}

    @app.post("/app/api/admin/newsletter")
    async def nl_admin_post(request: Request):
        """action: preview (HTML zurück) · test (an die Admin-Adresse) · send (an alle Abonnenten) · from (Absender)."""
        uid, svc, _ = ctx(request)
        owner_only(svc)
        body = await request.json()
        act = str(body.get("action") or "")
        if act == "from":
            f = str(body.get("from") or "").strip().lower()
            if f and not EMAIL_RE.match(f):
                raise HTTPException(400, "Das sieht nicht wie eine E-Mail-Adresse aus.")
            root.store.set(NL.CFG_KEY, {**(root.store.get(NL.CFG_KEY) or {}), "from": f})
            return {"ok": True, "from": nl_from()}
        d = NL.draft(str(body.get("draft") or ""))
        if not d:
            raise HTTPException(404, "Entwurf nicht gefunden.")
        if act == "preview":
            urls = nl_urls("vorschau")
            subject, _, page = NL.render(d, user_row(uid)["name"], urls["app_url"], urls["unsub_url"],
                                         urls["imprint_url"], urls["privacy_url"], nl_provider())
            return {"subject": subject, "html": page}
        if not app_sender(root):
            raise HTTPException(400, "Erst unter „App-Mails“ einen Absender einrichten.")
        if not legal.complete(root):
            raise HTTPException(400, "Erst die Anbieter-Angaben ausfüllen – ohne Impressum darf kein Newsletter raus.")
        if act == "test":
            to = str(body.get("to") or user_row(uid)["email"] or "").strip().lower()
            if not EMAIL_RE.match(to):
                raise HTTPException(400, "Für den Test fehlt eine E-Mail-Adresse.")
            urls = nl_urls("test")
            subject, text, page = NL.render(d, user_row(uid)["name"], urls["app_url"], urls["unsub_url"],
                                            urls["imprint_url"], urls["privacy_url"], nl_provider())
            ok = await mail_to(to, "[Test] " + subject, text, html_body=page, frm=nl_from(), frm_name="YPA Newsletter",
                               headers={"Precedence": "bulk"})
            if not ok:
                raise HTTPException(502, f"Test-Mail ging nicht raus. Gibt es die Adresse {nl_from()} im Postfach "
                                         "(bei checkdomain als „Weitere E-Mail-Adresse“)?")
            return {"ok": True, "to": to}
        if act == "send":
            if (root.store.get(NL.QUEUE_KEY) or {}).get("todo"):
                raise HTTPException(409, "Es wird gerade schon ein Newsletter verschickt.")
            if (root.store.get(NL.SENT_KEY) or {}).get(d["id"]) and not body.get("again"):
                raise HTTPException(409, "Dieser Newsletter wurde schon verschickt.")
            todo = NL.active(root.store)
            if not todo:
                raise HTTPException(400, "Noch keine Abonnenten.")
            root.store.set(NL.QUEUE_KEY, {"draft": d["id"], "subject": d["subject"], "todo": todo, "n": 0, "fail": 0,
                                          "started": root.now().isoformat()})
            nl_resume()
            return {"ok": True, "count": len(todo), "hours": round(len(todo) / NL.PER_HOUR, 1)}
        raise HTTPException(400, "Unbekannte Aktion.")

    @app.get("/app/api/admin/waitlist")
    async def admin_waitlist(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        wl_sync()
        return {**WL.admin_view(root), "mail_ok": bool(root.gmail.configured or app_sender(root)), "link": f"{wl_base()}/warteliste",
                "days": INVITE_DAYS}

    @app.post("/app/api/admin/waitlist/invite")
    async def admin_waitlist_invite(request: Request):
        """Lädt Einträge ein: ids = bestimmte, sonst die nächsten n Bestätigten. Schickt je einen Einladungscode."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        data = await request.json()
        ids = [str(i) for i in (data.get("ids") or [])] or WL.next_up(root, min(int(data.get("next") or 0), 50))
        sent, manual = 0, []
        approved = 0
        for tok in ids:
            e = WL.get(root, tok)
            if not e or e["invited"]:
                continue
            if e.get("uid"):  # hat schon ein Konto (wartet auf Freigabe) → direkt zulassen statt Code schicken
                rows = root.store.query("SELECT name FROM app_users WHERE id = ? AND status = ?", (e["uid"], PENDING))
                if rows:
                    approve_user(e["uid"], rows[0]["name"])
                    approved += 1
                else:
                    WL.mark_invited(root, tok)
                continue
            code = create_invite(root, f"Warteliste: {e['name'] or e['email']}")
            ok = await mail_to(e["email"], "Dein Platz bei YPA ist frei!", wl_mail_text(
                e["name"], f"gute Nachrichten: Dein Platz bei YPA ist frei!\n\nDein Einladungscode: {code}\n"
                f"(gilt {INVITE_DAYS} Tage, nur für ein Konto)\n\nHier installierst du YPA und meldest dich an:\n"
                f"{links(code)['user']}", tok))
            WL.mark_invited(root, tok)
            if ok:
                sent += 1
            else:
                manual.append({"email": e["email"], "code": code, "link": links(code)["user"]})
        return {"ok": True, "sent": sent, "approved": approved, "manual": manual, **WL.admin_view(root)}

    @app.post("/app/api/admin/waitlist/remove")
    async def admin_waitlist_remove(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        WL.remove(root, str((await request.json()).get("id") or ""))
        return {"ok": True, **WL.admin_view(root)}

    # ---- öffentliche Kündigungsseite (ohne Anmeldung, § 312k BGB) ----
    cancel_hits: dict[str, list[float]] = {}

    def cancel_form(err: str = "", v: dict | None = None) -> str:
        v = v or {}
        e = _html.escape
        sel = lambda k: "checked" if v.get("art", "ordentlich") == k else ""  # noqa: E731
        return legal._page("Verträge hier kündigen", f"""
<p>Hier kündigst du dein Abo <b>YPA Premium</b> – ohne Anmeldung. Wir brauchen nur Angaben, um deinen Vertrag
zu finden.</p>{f'<p style="color:#ff3b30"><b>{e(err)}</b></p>' if err else ""}
<form method="post" action="/kuendigen" class="box">
<p><label>Dein Name<br><input name="name" required maxlength="80" value="{e(v.get('name', ''))}" style="width:100%;padding:10px;font-size:16px"></label></p>
<p><label>E-Mail-Adresse deines YPA-Kontos<br><input name="email" type="email" required maxlength="200" value="{e(v.get('email', ''))}" style="width:100%;padding:10px;font-size:16px"></label></p>
<p><label>Abo-ID bzw. Abo-Nummer (aus der Bestätigungs-E-Mail, beginnt mit „YPA-“ oder „I-“)<br><input name="sub" maxlength="40" value="{e(v.get('sub', ''))}" style="width:100%;padding:10px;font-size:16px"></label></p>
<p><b>Art der Kündigung</b><br><label><input type="radio" name="art" value="ordentlich" {sel("ordentlich")}> Ordentlich – zum Ende des bezahlten Monats</label><br>
<label><input type="radio" name="art" value="außerordentlich" {sel("außerordentlich")}> Außerordentlich (fristlos) – bitte Grund angeben</label></p>
<p><label>Grund (nur bei außerordentlicher Kündigung)<br><textarea name="grund" maxlength="500" rows="3" style="width:100%;padding:10px;font-size:16px">{e(v.get('grund', ''))}</textarea></label></p>
<p><b>Zeitpunkt:</b> zum nächstmöglichen Zeitpunkt.</p>
<p><button type="submit" style="width:100%;padding:14px;font-size:17px;font-weight:700;border:0;border-radius:12px;background:#ff3b30;color:#fff">jetzt kündigen</button></p>
</form>""")

    @app.get("/kuendigen", response_class=HTMLResponse, include_in_schema=False)
    async def cancel_page():
        return cancel_form()

    @app.post("/kuendigen", response_class=HTMLResponse, include_in_schema=False)
    async def cancel_submit(request: Request):
        ip = client_ip(request)
        now_ts = root.now().timestamp()
        hits = [t for t in cancel_hits.get(ip, []) if now_ts - t < 3600]
        if len(hits) >= 10:
            return HTMLResponse(cancel_form("Zu viele Versuche – bitte in einer Stunde erneut oder per E-Mail kündigen."), 429)
        cancel_hits[ip] = [*hits, now_ts]
        f = await request.form()
        v = {k: str(f.get(k) or "").strip() for k in ("name", "email", "sub", "art", "grund")}
        v["art"] = "außerordentlich" if v["art"] == "außerordentlich" else "ordentlich"
        if len(v["name"]) < 2 or not EMAIL_RE.match(v["email"].lower()):
            return HTMLResponse(cancel_form("Bitte Name und E-Mail-Adresse angeben.", v), 400)
        at = paypal.stamp(root)
        rec = {"at": at, "name": v["name"][:80], "email": v["email"].lower()[:200], "sub": v["sub"][:40],
               "art": v["art"], "grund": v["grund"][:500], "ip_hash": _h(ip)[:16], "status": "eingegangen"}
        rows = root.store.query("SELECT id, folder FROM app_users WHERE lower(email) = ? AND folder IS NOT NULL",
                                (rec["email"],))
        if not rows and rec["sub"]:  # Eltern kündigen das Abo ihres Kindes (Zahler-E-Mail + Abo-Nummer)
            from .tenants import PREMIUM_KEY
            given = re.sub(r"\s+", "", rec["sub"]).upper()
            for fo, pe in (root.store.get(PREMIUM_KEY) or {}).items():
                if (pe.get("payer") or {}).get("email") == rec["email"] and given in (
                        str(pe.get("sub_id") or "").upper(), str(pe.get("free_id") or "").upper()):
                    rows = root.store.query("SELECT id, folder FROM app_users WHERE folder = ?", (fo,))
                    break
        e = pay_entry(rows[0]["folder"]) if rows else {}
        done = None
        given = re.sub(r"\s+", "", rec["sub"]).upper()
        if rows and e.get("free_upgrade") and e.get("free_id") and given == e["free_id"]:
            from .tenants import PREMIUM_KEY
            allp = root.store.get(PREMIUM_KEY) or {}
            allp[rows[0]["folder"]] = {k: e[k] for k in ("trial_used", "requested") if k in e}
            root.store.set(PREMIUM_KEY, allp)
            rec["status"], done = "gekündigt", {"sub_id": e["free_id"]}
            sub, body = free_mail("end", user_name(rows[0]["id"]), plan_name(rows[0]["folder"], plan_key(e)).removeprefix("YPA "),
                                  e["free_id"])
            await mail_user(rows[0]["id"], sub, body)
        elif rows and e.get("sub_id") and (not rec["sub"] or rec["sub"] == e["sub_id"]):
            if e.get("cancelled"):
                rec["status"], done = "war schon gekündigt", e
            else:
                try:
                    done = await do_cancel(rows[0]["id"], rows[0]["folder"], "Kündigungsseite", rec["art"], rec["grund"])
                    rec["status"] = "gekündigt"
                except HTTPException:
                    rec["status"] = "PayPal-Fehler – manuell bearbeiten"
        if done and e.get("free_upgrade") and (e.get("payer") or {}).get("email"):  # Gratis-Abo der Eltern
            await mail_to(e["payer"]["email"], "Kündigung bestätigt: YPA-Abo deines Kindes", (
                f"Hallo {e['payer'].get('name', '')},\n\ndas Abo {done.get('sub_id') or e.get('free_id', '')} ist gekündigt "
                f"({at[:16].replace('T', ' ')} Uhr). Es wird nichts mehr abgebucht.\n\nViele Grüße\nYPAssistant"))
        reqs = root.store.get(CANCEL_REQ_KEY) or []
        root.store.set(CANCEL_REQ_KEY, [*reqs, rec][-5000:])
        if rec["status"] not in ("gekündigt", "war schon gekündigt"):
            inner = getattr(root.wa, "_inner", root.wa)
            asyncio.create_task(inner.send("📭 *Kündigung über die Webseite* eingegangen, die nicht automatisch "
                                           "zugeordnet werden konnte – bitte in der App prüfen (Administrator)."))
        e_ = _html.escape
        until = (done or {}).get("until")
        lines = [f"Eingang: {e_(at[:16].replace('T', ' '))} Uhr", "Vertrag: YPA Premium",
                 f"Name: {e_(rec['name'])}", f"E-Mail: {e_(rec['email'])}", f"Art: {e_(rec['art'])} Kündigung",
                 "Zeitpunkt: zum nächstmöglichen Zeitpunkt"]
        if done:
            lines.append(f"Abo-Nummer: {e_(done.get('sub_id', ''))}")
            lines.append("Status: <b>gekündigt</b> – es wird nichts mehr abgebucht." +
                         (f" Premium bleibt bis {date.fromisoformat(until).strftime('%d.%m.%Y')} aktiv." if until else ""))
        else:
            lines.append("Status: <b>eingegangen</b> – deine Kündigung ist wirksam zugegangen. Wir ordnen sie "
                         "deinem Vertrag zu und bestätigen sie dir umgehend.")
        return legal._page("Kündigung eingegangen", '<div class="box">' + "<br>".join(lines) + "</div>"
                           '<p>Bitte speichere diese Bestätigung (Bildschirmfoto oder Drucken → „Als PDF sichern“).</p>'
                           '<p><button onclick="print()" style="padding:12px 18px;font-size:16px;border:0;'
                           'border-radius:10px;background:#0a84ff;color:#fff">Bestätigung drucken / speichern</button></p>')

    # ---- Widerrufsfunktion (EU-RL 2023/2673, gilt seit 19.06.2026): zwei Schritte, Eingangsbestätigung per E-Mail ----
    def withdraw_form(err: str = "", v: dict | None = None, confirm: bool = False) -> str:
        v = v or {}
        e = _html.escape
        if confirm:
            hidden = "".join(f'<input type="hidden" name="{k}" value="{e(v.get(k, ""))}">' for k in ("name", "email", "sub"))
            return legal._page("Vertrag widerrufen", f"""
<p>Bitte prüfe deine Angaben und bestätige den Widerruf.</p>
<div class="box">Name: {e(v.get('name', ''))}<br>E-Mail: {e(v.get('email', ''))}<br>Vertrag: YPA-Abonnement
{f"<br>Abo-Nummer: {e(v.get('sub', ''))}" if v.get('sub') else ""}</div>
<form method="post" action="/widerrufen">{hidden}<input type="hidden" name="step" value="ok">
<p><button type="submit" style="width:100%;padding:14px;font-size:17px;font-weight:700;border:0;border-radius:12px;background:#d70015;color:#fff">Widerruf bestätigen</button></p></form>
<p><a href="/widerrufen">Angaben ändern</a></p>""")
        return legal._page("Vertrag widerrufen", f"""
<p>Hier widerrufst du deinen Vertrag über ein YPA-Abonnement (Premium, Pro oder Familie) innerhalb der
Widerrufsfrist von 14 Tagen – ohne Anmeldung und ohne Angabe von Gründen. Du bekommst eine Eingangsbestätigung
per E-Mail. Nach dem Widerruf erhältst du dein Geld zurück, abzüglich des Wertersatzes für die Tage, an denen das
Abo auf deinen Wunsch schon lief (siehe <a href="/widerruf">Widerrufsbelehrung</a>).</p>
{f'<p style="color:#d70015"><b>{e(err)}</b></p>' if err else ""}
<form method="post" action="/widerrufen" class="box"><input type="hidden" name="step" value="pruefen">
<p><label>Dein Name<br><input name="name" required maxlength="80" value="{e(v.get('name', ''))}" style="width:100%;padding:10px;font-size:16px"></label></p>
<p><label>E-Mail-Adresse deines YPA-Kontos (dorthin geht die Bestätigung)<br><input name="email" type="email" required maxlength="200" value="{e(v.get('email', ''))}" style="width:100%;padding:10px;font-size:16px"></label></p>
<p><label>Abo-Nummer (freiwillig, aus der Bestätigungs-E-Mail)<br><input name="sub" maxlength="40" value="{e(v.get('sub', ''))}" style="width:100%;padding:10px;font-size:16px"></label></p>
<p><button type="submit" style="width:100%;padding:14px;font-size:17px;font-weight:700;border:0;border-radius:12px;background:#0a6cff;color:#fff">Weiter</button></p>
</form>""")

    @app.get("/widerrufen", response_class=HTMLResponse, include_in_schema=False)
    async def withdraw_page():
        return withdraw_form()

    @app.post("/widerrufen", response_class=HTMLResponse, include_in_schema=False)
    async def withdraw_submit(request: Request):
        f = await request.form()
        v = {k: str(f.get(k) or "").strip()[:200] for k in ("name", "email", "sub")}
        v["name"], v["sub"], v["email"] = v["name"][:80], v["sub"][:40], v["email"].lower()
        if len(v["name"]) < 2 or not EMAIL_RE.match(v["email"]):
            return HTMLResponse(withdraw_form("Bitte Name und E-Mail-Adresse angeben.", v), 400)
        if str(f.get("step") or "") != "ok":
            return withdraw_form(v=v, confirm=True)
        ip = client_ip(request)
        now_ts = root.now().timestamp()
        hits = [t for t in cancel_hits.get("w" + ip, []) if now_ts - t < 3600]
        if len(hits) >= 10:
            return HTMLResponse(withdraw_form("Zu viele Versuche – bitte in einer Stunde erneut oder per E-Mail widerrufen.", v), 429)
        cancel_hits["w" + ip] = [*hits, now_ts]
        at = paypal.stamp(root)
        rec = {"at": at, **v, "ip_hash": _h(ip)[:16], "status": "eingegangen"}
        reqs = root.store.get(WITHDRAW_REQ_KEY) or []
        root.store.set(WITHDRAW_REQ_KEY, [*reqs, rec][-5000:])
        when = at[:16].replace("T", " ")
        lines = [f"Eingang: {when} Uhr", "Erklärung: Widerruf des Vertrags über ein YPA-Abonnement",
                 f"Name: {v['name']}", f"E-Mail: {v['email']}"] + ([f"Abo-Nummer: {v['sub']}"] if v["sub"] else [])
        await mail_to(v["email"], "Eingangsbestätigung deines Widerrufs", "Hallo,\n\nwir haben deinen Widerruf erhalten:\n\n"
                      + "\n".join(lines) + "\n\nWir bearbeiten ihn umgehend und zahlen dir das Geld innerhalb von "
                      "14 Tagen über PayPal zurück (abzüglich Wertersatz für bereits genutzte Tage, siehe Widerrufsbelehrung).")
        inner = getattr(root.wa, "_inner", root.wa)
        asyncio.create_task(inner.send("↩️ *Widerruf über die Webseite* eingegangen – bitte in der App unter "
                                       "Administrator → Nutzer → Widerruf / Erstattung bearbeiten."))
        e_ = _html.escape
        return legal._page("Widerruf eingegangen", '<div class="box">' + "<br>".join(e_(x) for x in lines) + "</div>"
                           "<p>Dein Widerruf ist bei uns eingegangen. Eine Bestätigung geht an deine E-Mail-Adresse.</p>"
                           '<p><button onclick="print()" style="padding:12px 18px;font-size:16px;border:0;'
                           'border-radius:10px;background:#0a6cff;color:#fff">Bestätigung drucken / speichern</button></p>')

    # ---- Eltern-Zustimmung (unter 16, Art. 8 DSGVO) ----
    def parent_url(uid: int) -> str:
        tok = secrets.token_urlsafe(24)
        set_age(root, uid, ptok=_h(tok))
        base = (root.settings.base_url or "").rstrip("/")
        return f"{base}/eltern?t={tok}"

    def parent_uid(tok: str) -> int | None:
        if len(tok) < 20:
            return None
        th = _h(tok)
        for k, r in (root.store.get(AGES_KEY) or {}).items():
            if r.get("ptok") and secrets.compare_digest(r["ptok"], th):
                return int(k)
        return None

    @app.post("/app/api/parent/link")
    async def parent_link(request: Request):
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Nur für Nutzerkonten.")
        if not age_status(root, uid)["needs_parent"]:
            raise HTTPException(409, "Die Zustimmung der Eltern ist schon da oder nicht nötig.")
        return {"url": parent_url(uid)}

    def parent_page(uid: int, tok: str, err: str = "") -> str:
        e = _html.escape
        row = user_row(uid)
        birth = date.fromisoformat(age_rec(root, uid)["birth"]).strftime("%d.%m.%Y")
        return legal._page("Zustimmung der Eltern", f"""
<p><b>{e(row['name'])}</b> (geboren am {birth}) möchte <b>YPA – Your Personal Assistant</b> nutzen, einen
KI-Assistenten für Schule und Alltag. Weil {e(row['name'])} unter 16 ist, brauchen wir deine Zustimmung als
Erziehungsberechtigte(r) (Art. 8 DSGVO).</p>
<ul><li>Die Nutzung ist kostenlos (mit Tageslimit). Kostenpflichtige Abos kann nur ein Elternteil abschließen und bezahlen.</li>
<li>Nachrichten werden zur Beantwortung an Google Gemini geschickt. Details:
<a href="/datenschutz" target="_blank">Datenschutzerklärung</a>.</li>
<li>Du kannst die Zustimmung jederzeit per E-Mail widerrufen (siehe <a href="/impressum" target="_blank">Impressum</a>);
dann wird das Konto gelöscht.</li></ul>
{f'<p style="color:#ff3b30"><b>{e(err)}</b></p>' if err else ""}
<form method="post" action="/eltern" class="box"><input type="hidden" name="t" value="{e(tok)}">
<p><label>Dein Name<br><input name="name" required maxlength="80" style="width:100%;padding:10px;font-size:16px"></label></p>
<p><label>Deine E-Mail-Adresse<br><input name="email" type="email" required maxlength="200" style="width:100%;padding:10px;font-size:16px"></label></p>
<p><label><input type="checkbox" name="ok" value="1" required> Ich bin erziehungsberechtigt für {e(row['name'])} und
stimme zu, dass mein Kind YPA nutzt und seine Daten wie in der Datenschutzerklärung beschrieben verarbeitet
werden.</label></p>
<p><button type="submit" style="width:100%;padding:14px;font-size:17px;font-weight:700;border:0;border-radius:12px;background:#0a84ff;color:#fff">Zustimmen</button></p>
</form>""")

    @app.get("/eltern", response_class=HTMLResponse, include_in_schema=False)
    async def parent_get(t: str = ""):
        uid = parent_uid(t)
        if uid is None:
            return HTMLResponse(legal._page("Link ungültig", "<p>Dieser Link ist ungültig oder wurde schon benutzt. "
                                                             "Bitte in der App einen neuen Link erzeugen.</p>"), 404)
        return parent_page(uid, t)

    @app.post("/eltern", response_class=HTMLResponse, include_in_schema=False)
    async def parent_post(request: Request):
        f = await request.form()
        tok = str(f.get("t") or "")
        uid = parent_uid(tok)
        if uid is None:
            return HTMLResponse(legal._page("Link ungültig", "<p>Dieser Link ist ungültig oder wurde schon benutzt.</p>"), 404)
        name, email = str(f.get("name") or "").strip()[:80], str(f.get("email") or "").strip().lower()[:200]
        if len(name) < 2 or not EMAIL_RE.match(email) or f.get("ok") != "1":
            return HTMLResponse(parent_page(uid, tok, "Bitte Name, E-Mail und das Häkchen ausfüllen."), 400)
        if email == (user_row(uid)["email"] or "").lower():
            return HTMLResponse(parent_page(uid, tok, "Bitte die E-Mail-Adresse eines Elternteils angeben, nicht die des Kindes."), 400)
        ip = client_ip(request)
        set_age(root, uid, ptok=None, parent={"name": name, "email": email, "at": paypal.stamp(root),
                                               "ip_hash": _h(ip)[:16], "privacy_version": legal.PRIVACY_VERSION})
        if tenants is not None and tenants.folder_of(uid) and not root.store.query(
                "SELECT 1 FROM app_users WHERE id = ? AND status = ?", (uid, PENDING)):
            gsvc, _ = tenants.get(uid)
            gsvc.store.note("mitteilungen", "✅ Deine Eltern haben zugestimmt – du kannst YPA jetzt nutzen.")
        return legal._page("Danke!", "<p>Deine Zustimmung ist gespeichert. Dein Kind kann YPA jetzt nutzen.</p>")

    CAL_IMPORT_HELLO = ("📅 **Kalender übertragen**\n\nSchick mir Screenshots aus deiner Kalender-App – am besten die "
                        "**Monatsansicht**, ein Monat pro Bild. Ich lese alle Termine ab und zeig dir zuerst eine "
                        "Vorschau. Erst wenn du Ja sagst, trage ich sie ein.\n\n🔁 Schick **zwei Monate** "
                        "hintereinander, dann erkenne ich auch, was jede Woche oder jeden Monat wiederkommt.\n\n"
                        "🔒 Deine Termine bleiben nur in der App – keine Verbindung zu Apple oder Google.")

    # ---- Monats-Kalender (Anstehend → Termine) ----
    def cal_ev(e: dict, cols: dict) -> dict:
        return {"date": e["start"].date().isoformat(), "title": e.get("summary", ""), "all_day": e.get("all_day", False),
                "time": "" if e.get("all_day") else f"{e['start']:%H:%M}", "location": e.get("location") or "",
                "calendar": e.get("calendar") or "", "color": cols.get((e.get("calendar") or "").strip(), "")}

    @app.get("/app/api/calendar/month")
    async def calendar_month(request: Request, m: str = "", wait: int = 0):
        """Termine eines Monats (mit den Tagen davor/danach, die im Raster stehen) samt Kalenderfarben."""
        uid, svc, _ = ctx(request)
        if not re.fullmatch(r"\d{4}-\d{2}", m) or not 1 <= int(m[5:]) <= 12:
            raise HTTPException(400, "Monat bitte als JJJJ-MM.")
        if not svc.calendar.configured:
            if svc.store.get(schnell.MONTHS_KEY):  # getrennt: gemerkte Termine löschen
                svc.store.set(schnell.MONTHS_KEY, None)
            return {"connected": False, "events": []}
        first = datetime(int(m[:4]), int(m[5:]), 1, tzinfo=svc.settings.tz)
        start, end = first - timedelta(days=7), first + timedelta(days=45)

        async def load() -> list:
            async def colors() -> dict:
                return await svc.calendar.calendar_colors() if hasattr(svc.calendar, "calendar_colors") else {}
            evs, cols = await asyncio.gather(svc.calendar.list_events(start, end), colors())
            return [cal_ev(e, cols) for e in sorted(evs, key=lambda x: x["start"])]
        try:
            out, stale = await schnell.month(svc, m, load, bool(wait))
        except Exception as ex:  # noqa: BLE001
            raise HTTPException(503, f"Kalender gerade nicht erreichbar: {str(ex)[:120]}") from None
        return {"connected": True, "events": out, "stale": stale}

    @app.post("/app/api/calendar/import/start")
    async def calendar_import_start(request: Request):
        """„Jetzt einrichten“: App-Kalender einschalten und den Chat „Kalender übertragen“ öffnen."""
        uid, svc, _ = ctx(request)
        from .db import TOPICS_EXTRA
        if svc.guest and tenants is not None:
            from .tenants import enabled, features
            if "kalender" not in enabled(svc):
                cur = features(svc)
                cur["kalender"] = {"since": svc.now().isoformat(timespec="minutes"), "local": True}
                svc.store.set("features", cur)
                tenants.reload(tenants.folder_of(uid))
                uid, svc, _ = ctx(request)
        cid = svc.store.topic_chat("kalender", TOPICS_EXTRA["kalender"])
        if not svc.store.query("SELECT 1 FROM messages WHERE chat = ? LIMIT 1", (cid,)):
            svc.store.add_message("model", CAL_IMPORT_HELLO, cid)
        svc.store.set("chat_cur", cid)
        return {"id": cid}

    # ---- Finanzen (Premium, alles im eigenen Tresor) ----
    FIN_HELLO = ("💶 **Beleg oder Überweisung**\n\nSchick mir ein **Foto von einem Kassenzettel** oder einen **Screenshot "
                 "einer Überweisung**. Einen Beleg ziehe ich vom Kontostand ab; eine Überweisung auf dein Sparkonto buche "
                 "ich dort ein und ziehe sie vom Girokonto ab. Alles siehst du unter Finanzen und kannst es dort löschen.\n\n"
                 "🔒 Es gibt keine Verbindung zur Bank – ich lese nur das Bild, das du mir schickst.")

    @app.get("/app/api/fin")
    async def fin_get(request: Request):
        _, svc, _ = ctx(request)
        from . import finanzen, premium
        if not premium.has(root, svc):
            return {"locked": True}
        return finanzen.view(svc, True)

    @app.post("/app/api/fin")
    async def fin_change(request: Request):
        _, svc, _ = ctx(request)
        premium_only(svc)
        from . import finanzen as F
        data = await request.json()
        try:
            if "konto" in data:
                F.set_konto(svc, data["konto"])
            elif "plan" in data:
                p = data["plan"] or {}
                F.set_plan(svc, p.get("einnahmen"), p.get("reserve"))
            elif "buchen" in data:
                b = data["buchen"] or {}
                F.buchen(svc, str(b.get("art") or "sonstiges"), b.get("betrag"), b.get("text", ""), b.get("konto"))
            elif "undo" in data:
                F.undo(svc, str(data["undo"]))
            elif "regel" in data:
                a = data["regel"] or {}
                F.set_regel(svc, str(a.get("art") or "taschengeld"), a.get("betrag"), str(a.get("rhythmus") or "monat"),
                            a.get("tag", 1), a.get("id") or None, a.get("name", ""), bool(a.get("delete")))
            elif "spar_add" in data:
                a = data["spar_add"] or {}
                F.add_spar(svc, a.get("name", ""), a.get("ziel"), bool(a.get("invest")), a.get("saldo") or 0)
            elif "spar_edit" in data:
                a = data["spar_edit"] or {}
                F.edit_spar(svc, str(a.get("id") or ""), a.get("name"), a.get("ziel", "-"), a.get("saldo"),
                            bool(a.get("delete")))
            else:
                raise ValueError("Unbekannte Aktion.")
        except LookupError as e:
            raise HTTPException(404, str(e).strip("'\"")) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True, **F.view(svc, True)}

    @app.post("/app/api/fin/chat")
    async def fin_chat(request: Request):
        _, svc, _ = ctx(request)
        premium_only(svc)
        from .db import TOPICS_EXTRA
        cid = svc.store.topic_chat("finanzen", TOPICS_EXTRA["finanzen"])
        if not svc.store.query("SELECT 1 FROM messages WHERE chat = ? LIMIT 1", (cid,)):
            svc.store.add_message("model", FIN_HELLO, cid)
        svc.store.set("chat_cur", cid)
        return {"id": cid}

    @app.get("/app/api/calendar/names")
    async def calendar_list(request: Request):
        _, svc, _ = ctx(request)
        if not svc.calendar.configured:
            return {"connected": False, "calendars": []}
        try:
            names = await svc.calendar.calendar_names() if hasattr(svc.calendar, "calendar_names") else []
            cols = await svc.calendar.calendar_colors() if hasattr(svc.calendar, "calendar_colors") else {}
        except Exception:  # noqa: BLE001
            names, cols = [], {}
        return {"connected": True, "calendars": [{"name": n, "color": cols.get(n, "")} for n in names if n]}

    @app.post("/app/api/calendar/add")
    async def calendar_add(request: Request):
        """Termin selbst eintragen – landet direkt im verbundenen Kalender."""
        uid, svc, _ = ctx(request)
        if not svc.calendar.configured:
            raise HTTPException(400, "Verbinde zuerst deinen Kalender unter Einrichtung.")
        data = await request.json()
        title = str(data.get("title") or "").strip()[:120]
        if not title:
            raise HTTPException(400, "Bitte gib einen Titel ein.")
        try:
            day = date.fromisoformat(str(data.get("date") or ""))
        except ValueError:
            raise HTTPException(400, "Bitte wähle ein Datum.") from None
        tm = str(data.get("time") or "").strip()
        if tm:
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", tm):
                raise HTTPException(400, "Bitte prüfe die Uhrzeit.")
            start = datetime.combine(day, datetime.strptime(tm, "%H:%M").time(), svc.settings.tz)
            end = start + timedelta(hours=1)
        else:
            start, end = day, None
        cal = str(data.get("calendar") or "").strip()[:80] or None
        try:
            name = await svc.calendar.add_event(title, start, end, calendar=cal)
        except Exception as ex:  # noqa: BLE001
            raise HTTPException(503, f"Der Termin konnte nicht gespeichert werden: {str(ex)[:120]}") from None
        svc.store.set(EVENTS_KEY, None)  # „Heute“ neu laden
        schnell.months_changed(svc, {"date": day.isoformat(), "title": title, "all_day": not tm, "time": tm, "location": "",
                                     "calendar": name or "", "color": ""})
        return {"ok": True, "calendar": name}

    # ---- Eltern bezahlen für ihr minderjähriges Kind (Link per E-Mail, Vertragspartner sind die Eltern) ----
    def ppay_get(t: str) -> dict | None:
        if not t or len(t) > 100:
            return None
        r = (root.store.get(PARENT_PAY_KEY) or {}).get(_h(t))
        if not r or datetime.fromisoformat(r["created"]) + timedelta(days=PARENT_PAY_DAYS) < root.now():
            return None
        if tenants is None or not tenants.folder_of(r["uid"]) or age_status(root, r["uid"])["adult"]:
            return None
        return r

    def ppay_drop(t: str) -> None:
        allt = root.store.get(PARENT_PAY_KEY) or {}
        allt.pop(_h(t), None)
        root.store.set(PARENT_PAY_KEY, allt)

    @app.post("/app/api/pay/parent")
    async def pay_parent(request: Request):
        """Minderjährige: Link zum Abschließen und Bezahlen an ein Elternteil schicken."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Nur für Nutzerkonten.")
        if age_status(root, uid)["adult"]:
            raise HTTPException(400, "Du bist volljährig – du kannst selbst abonnieren.")
        from .tenants import PRO_PLANS, USAGE_KEY
        data = await request.json()
        plan = "pro" if data.get("plan") == "pro" else "premium"
        if plan == "pro" and (svc.store.get(USAGE_KEY) or "") not in PRO_PLANS:
            raise HTTPException(400, "Pro gibt es für Schüler, Berufstätig und Privat – Premium enthält schon alles.")
        stored = age_rec(root, uid).get("pmail") or ""
        given = str(data.get("email") or "").strip().lower()
        if stored and given and given != stored:
            raise HTTPException(400, "Die Eltern-Adresse ist festgelegt. Zum Ändern tippe auf „Eltern-Adresse ändern“ "
                                     "– deine Eltern müssen das mit einem Code bestätigen.")
        email = stored or parent_mail_ok(given, user_row(uid)["email"])
        if not mail_ready():
            raise HTTPException(400, "E-Mails können gerade nicht verschickt werden – bitte versuch es später nochmal.")
        sent = [t for t in (svc.store.get("parent_pay_sent") or []) if root.now().timestamp() - t < 3600]
        if len(sent) >= 5:
            raise HTTPException(429, "Du hast schon mehrere Links geschickt – warte bitte eine Stunde.")
        t = secrets.token_urlsafe(24)
        base = (root.settings.base_url or str(request.base_url)).rstrip("/")
        name, pkg = user_name(uid), plan_name(svc, plan).removeprefix("YPA ")
        free = bool(root.store.get(FREE_UPGRADE_KEY, True))
        cost = ("Vor dem offiziellen Start ist das Abo kostenlos – es wird nichts abgebucht." if free else
                f"Kosten: {my_price(svc, plan)} € pro Monat, jederzeit zum Monatsende kündbar.")
        if not await mail_to(email, f"{name} möchte YPA {pkg} – bitte bestätigen", (
                f"Hallo,\n\n{name} nutzt YPA – Your Personal Assistant (KI-Assistent für Schule und Alltag) und möchte "
                f"{pkg}. Weil {name} unter 18 ist, kannst nur du das Abo abschließen.\n\n{cost}\n\n"
                f"Hier abschließen (der Link gilt {PARENT_PAY_DAYS} Tage):\n{base}/eltern/zahlen?t={t}\n\n"
                f"Du möchtest das nicht? Dann ignoriere diese E-Mail – {name} nutzt YPA einfach weiter kostenlos.\n\n"
                "Dein YPA-Team")):
            raise HTTPException(400, "Die E-Mail konnte gerade nicht gesendet werden – bitte versuch es gleich nochmal.")
        allt = {k: v for k, v in (root.store.get(PARENT_PAY_KEY) or {}).items() if v["uid"] != uid}
        allt[_h(t)] = {"uid": uid, "plan": plan, "email": email, "created": root.now().isoformat()}
        root.store.set(PARENT_PAY_KEY, allt)
        svc.store.set("parent_pay_sent", sent + [root.now().timestamp()])
        set_age(root, uid, pmail=email)
        return {"ok": True, "email": mask_mail(email)}

    @app.post("/app/api/parent/email")
    async def parent_email_change(request: Request):
        """Eltern-Adresse festlegen bzw. ändern – ändern nur mit Code an die bisherige Eltern-Adresse."""
        uid, svc, _ = ctx(request)
        if not svc.guest or age_status(root, uid)["adult"]:
            raise HTTPException(400, "Nur für Konten unter 18.")
        data = await request.json()
        new = parent_mail_ok(data.get("email"), user_row(uid)["email"])
        old = age_rec(root, uid).get("pmail") or ""
        if new == old:
            return {"ok": True, "email": new}
        name = user_name(uid)
        if old:
            if not mail_ready():
                raise HTTPException(400, "E-Mails können gerade nicht verschickt werden – bitte später nochmal.")
            await need_code("pmail", str(uid), data.get("code"), old,
                            "Wir haben einen Code an die bisherige Eltern-Adresse ({mail}) geschickt. Frag deine Eltern "
                            "nach dem Code – nur mit ihm kann die Adresse geändert werden.")
            asyncio.create_task(mail_to(old, f"Eltern-Adresse für {name} geändert", (
                f"Hallo,\n\ndu hast bestätigt, dass die Eltern-Adresse für das YPA-Konto von {name} auf "
                f"{mask_mail(new)} geändert wird. Ab jetzt gehen Infos und Abo-Links dorthin.\n\nDein YPA-Team")))
        set_age(root, uid, pmail=new)
        allt = {k: v for k, v in (root.store.get(PARENT_PAY_KEY) or {}).items() if v["uid"] != uid}
        root.store.set(PARENT_PAY_KEY, allt)  # alte Links gelten nicht mehr
        asyncio.create_task(mail_to(new, f"Du bist jetzt als Elternteil für {name} eingetragen", (
            f"Hallo,\n\n{name} nutzt YPA – Your Personal Assistant und hat dich als Elternteil eingetragen. "
            f"Möchte {name} Pro oder Premium, bekommst du einen Link per E-Mail: Abschließen und bezahlen kannst nur "
            "du.\n\nKennst du das Konto nicht? Schreib uns über das Impressum der App.\n\nDein YPA-Team")))
        return {"ok": True, "email": new}

    def ppay_page(t: str, r: dict, err: str = "") -> str:
        import json as _json
        e = _html.escape
        uid, plan = r["uid"], r["plan"]
        gsvc, _ = tenants.get(uid)
        name, pkg = user_name(uid), plan_name(gsvc, plan).removeprefix("YPA ")
        age = age_status(root, uid)["age"]
        free = bool(root.store.get(FREE_UPGRADE_KEY, True))
        ready = paypal.ready(root) and legal.complete(root)
        price = "kostenlos bis zum offiziellen Start" if free else f"{my_price(gsvc, plan).replace('.', ',')} € pro Monat · monatlich kündbar"
        head = f"""<p><b>{e(name)}</b> ({age}) nutzt <b>YPA – Your Personal Assistant</b> und möchte <b>{e(pkg)}</b>.
Weil {e(name)} unter 18 ist, schließt du als Elternteil das Abo ab{"" if free else " und bezahlst es"}. {e(name)} kann danach
alle Funktionen nutzen – eine Zahlungsmöglichkeit bekommt {e(name)} nicht.</p>
<div class="box"><p style="margin:0"><b>YPA {e(pkg)}</b> für {e(name)}<br>{price}<br>
<span class="muted">Vertragspartner{"" if free else " und Zahler"}: du</span></p></div>
{f'<p style="color:#ff3b30"><b>{e(err)}</b></p>' if err else ""}"""
        checks = f"""<p><label>Dein Name<br><input name="name" id="pn" required maxlength="80" style="width:100%;padding:10px;font-size:16px"></label></p>
<p><label><input type="checkbox" name="parent" value="1" class="ck" required> Ich bin volljährig und erziehungsberechtigt für {e(name)}.</label></p>
<p><label><input type="checkbox" name="agb" value="1" class="ck" required> Ich stimme den <a href="/agb" target="_blank">AGB</a> zu
und verlange den sofortigen Beginn; mir ist bekannt, dass mein Widerrufsrecht damit erlischt
(<a href="/widerruf" target="_blank">Widerrufsbelehrung</a>).</label></p>"""
        btn = "width:100%;padding:14px;font-size:17px;font-weight:700;border:0;border-radius:12px"
        if free:
            return legal._page(f"Abo für {e(name)}", head + f"""<form method="post" action="/eltern/zahlen" class="box">
<input type="hidden" name="t" value="{e(t)}">{checks}
<p><button type="submit" style="{btn};background:#0a84ff;color:#fff">{e(pkg)} freischalten</button></p>
<p class="muted" style="text-align:center">Du bekommst eine Bestätigung mit der Abo-ID per E-Mail.</p></form>""")
        if not ready:
            return legal._page(f"Abo für {e(name)}", head + "<p>Die Online-Bezahlung wird gerade eingerichtet – bitte "
                                                           "öffne den Link in ein paar Tagen nochmal.</p>")
        cid = paypal.public(root)["client_id"]
        return legal._page(f"Abo für {e(name)} bezahlen", head + f"""<div class="box">{checks}
<p style="margin-bottom:6px"><b>Bezahlen mit PayPal</b></p><div id="ppb"></div>
<p class="muted">Für Eltern geht nur PayPal: Ein PayPal-Konto gibt es erst ab 18 – so ist sicher, dass ein
Erwachsener bezahlt.</p>
<p id="msg" style="font-weight:600"></p>
<p class="muted" style="text-align:center">Heute wird der erste Monat abgebucht (läuft bei {e(name)} gerade der
Gratis-Test, erst an dessen letztem Tag). Kündigen jederzeit über den Link in der Bestätigungs-E-Mail.</p></div>
<script src="https://www.paypal.com/sdk/js?client-id={e(cid)}&currency=EUR&locale=de_DE&components=buttons"></script>
<script>
const T={_json.dumps(t)}, msg=document.getElementById("msg");
const ok=()=>document.getElementById("pn").value.trim().length>=2&&[...document.querySelectorAll(".ck")].every(x=>x.checked);
const need=()=>{{msg.textContent="Bitte zuerst deinen Namen eintragen und beide Häkchen setzen.";}};
const api=async(step,b)=>{{const r=await fetch("/eltern/zahlen/api",{{method:"POST",headers:{{"Content-Type":"application/json"}},
  body:JSON.stringify({{t:T,step,...b}})}});const d=await r.json().catch(()=>({{}}));if(!r.ok)throw new Error(d.detail||"Fehler "+r.status);return d;}};
const setup=async(type)=>{{try{{return (await api("setup",{{type}})).id;}}catch(e){{msg.textContent=e.message;throw e;}}}};
const saved=async(st)=>{{msg.textContent="Wird geprüft und abgeschlossen …";
  try{{const m=await api("save",{{setup_token:st}});
    const r=await api("buy",{{method_id:m.id,name:document.getElementById("pn").value,parent:true,agb:true,waiver:true}});
    document.body.innerHTML="<h1>Danke!</h1><p>"+r.text+"</p>";}}catch(e){{msg.textContent=e.message;}}}};
if(!window.paypal){{msg.textContent="PayPal konnte nicht geladen werden – bitte die Seite neu laden.";}}
else paypal.Buttons({{fundingSource:paypal.FUNDING.PAYPAL,style:{{shape:"pill",label:"paypal"}},
  onClick:(d,a)=>ok()?a.resolve():(need(),a.reject()),createVaultSetupToken:()=>setup("paypal"),
  onApprove:(d)=>saved(d.vaultSetupToken),onCancel:()=>{{msg.textContent="Abgebrochen.";}},
  onError:()=>{{msg.textContent=msg.textContent||"Bei PayPal ist etwas schiefgegangen.";}}}}).render("#ppb");
</script>""")

    def ppay_html(body: str, status: int = 200) -> HTMLResponse:
        return HTMLResponse(body, status, headers={"Content-Security-Policy": APP_CSP, "X-Robots-Tag": "noindex",
                                                   "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})

    PPAY_BAD = "<p>Dieser Link ist ungültig, abgelaufen oder wurde schon benutzt. Dein Kind kann in der App einen neuen schicken.</p>"

    @app.get("/eltern/zahlen", response_class=HTMLResponse, include_in_schema=False)
    async def ppay_get_page(t: str = ""):
        r = ppay_get(t)
        if r is None:
            return ppay_html(legal._page("Link ungültig", PPAY_BAD), 404)
        return ppay_html(ppay_page(t, r))

    def ppay_payer(r: dict, name: str, request: Request) -> dict:
        return {"name": name, "email": r["email"], "at": paypal.stamp(root), "ip_hash": _h(client_ip(request))[:16]}

    async def ppay_done(r: dict, payer: dict, what: str) -> None:
        """Abo gehört den Eltern: Zahler merken, Bestätigung an die Eltern, Mitteilung ans Kind."""
        folder = tenants.folder_of(r["uid"])
        e = pay_entry(folder)
        e["payer"] = payer
        pay_store(folder, e)
        name = user_name(r["uid"])
        base = (root.settings.base_url or "").rstrip("/")
        await mail_to(r["email"], f"Bestätigung: Abo für {name}", (
            f"Hallo {payer['name']},\n\n{what}\n\nKündigen kannst du jederzeit"
            + (f" auf {base}/kuendigen" if base else " über „Verträge hier kündigen“ auf der YPA-Seite")
            + " – mit dieser E-Mail-Adresse und der Abo-Nummer.\n\nViele Grüße\nYPAssistant"))
        gsvc, _ = tenants.get(r["uid"])
        gsvc.store.note("mitteilungen", "🎉 Deine Eltern haben dein Abo abgeschlossen – viel Spaß!")
        tenants.reload(folder)

    @app.post("/eltern/zahlen", response_class=HTMLResponse, include_in_schema=False)
    async def ppay_free(request: Request):
        """Vor dem Start: die Eltern schalten Pro/Premium fürs Kind kostenlos frei."""
        f = await request.form()
        t = str(f.get("t") or "")
        r = ppay_get(t)
        if r is None:
            return ppay_html(legal._page("Link ungültig", PPAY_BAD), 404)
        name = str(f.get("name") or "").strip()[:80]
        if len(name) < 2 or f.get("parent") != "1" or f.get("agb") != "1":
            return ppay_html(ppay_page(t, r, "Bitte deinen Namen eintragen und beide Häkchen setzen."), 400)
        if not root.store.get(FREE_UPGRADE_KEY, True):
            return ppay_html(ppay_page(t, r), 409)
        from .tenants import PREMIUM_KEY
        folder = tenants.folder_of(r["uid"])
        e = pay_entry(folder)
        if e.get("sub_id") and not e.get("cancelled") and not e.get("free_upgrade"):
            return ppay_html(legal._page("Schon abgeschlossen", "<p>Für dieses Konto läuft schon ein bezahltes Abo.</p>"), 409)
        fid = e.get("free_id") if e.get("free_upgrade") and e.get("free_id") else new_free_id()
        keep = {k: e[k] for k in ("trial_used", "requested") if k in e}
        new = {**keep, "until": FREE_UNTIL, "since": root.now().date().isoformat(), "free_upgrade": True, "free_id": fid,
               **({"plan": "pro"} if r["plan"] == "pro" else {})}
        allp = root.store.get(PREMIUM_KEY) or {}
        allp[folder] = new
        root.store.set(PREMIUM_KEY, allp)
        consent_save(r["uid"], folder, r["plan"], request, ppay_payer(r, name, request))
        pkg = plan_name(folder, r["plan"]).removeprefix("YPA ")
        ppay_drop(t)
        await ppay_done(r, ppay_payer(r, name, request),
                        f"du hast YPA {pkg} für {user_name(r['uid'])} freigeschaltet. Abo-ID: {fid}\n"
                        "Vor dem offiziellen Start kostet das Abo nichts. Bevor Bezahlen eingeführt wird, fragen wir dich vorher.")
        return ppay_html(legal._page("Danke!", f"<p>{_html.escape(pkg)} ist jetzt für {_html.escape(user_name(r['uid']))} "
                                               f"aktiv. Abo-ID: <b>{fid}</b> – wir haben sie dir auch per E-Mail geschickt.</p>"))

    @app.post("/eltern/zahlen/api", include_in_schema=False)
    async def ppay_api(request: Request):
        """Bezahl-Schritte der Eltern-Seite: Zahlungsmittel einrichten, speichern, Abo abschließen."""
        if ip_limited("ppay", request, 60, 3600, add=True):
            raise HTTPException(429, "Zu viele Versuche – bitte in einer Stunde nochmal.")
        data = await request.json()
        t = str(data.get("t") or "")
        r = ppay_get(t)
        if r is None:
            raise HTTPException(404, "Dieser Link ist ungültig oder abgelaufen.")
        uid = r["uid"]
        gsvc, _ = tenants.get(uid)
        folder = adult_guest(uid, gsvc, parent=True)
        step = data.get("step")
        if step == "setup":
            if data.get("type") != "paypal":
                raise HTTPException(400, "Eltern bezahlen über PayPal (ein PayPal-Konto gibt es erst ab 18).")
            return {"id": await method_setup(folder, "paypal", request, "/eltern/zahlen?t=" + t)}
        if step == "save":
            m = await method_save(uid, folder, str(data.get("setup_token") or "").strip())
            if m.get("type") != "paypal":
                await paypal.delete_token(root, m["id"])
                methods_store(folder, [x for x in methods_of(folder) if x["id"] != m["id"]])
                raise HTTPException(400, "Eltern bezahlen über PayPal (ein PayPal-Konto gibt es erst ab 18).")
            if m.get("ok") is not True:
                raise HTTPException(402, "Dieses Zahlungsmittel wurde abgelehnt – bitte ein anderes wählen.")
            return {"id": m["id"]}
        if step != "buy":
            raise HTTPException(400, "Unbekannter Schritt.")
        name = str(data.get("name") or "").strip()[:80]
        if len(name) < 2 or data.get("parent") is not True or data.get("agb") is not True or data.get("waiver") is not True:
            raise HTTPException(400, "Bitte deinen Namen eintragen und beide Häkchen setzen.")
        payer = ppay_payer(r, name, request)
        pm = next((x for x in methods_of(folder) if x["id"] == str(data.get("method_id") or "")), None)
        if not pm or pm.get("type") != "paypal":
            raise HTTPException(400, "Bitte mit PayPal bezahlen.")
        payer["paypal"] = pm.get("email") or ""
        consent_save(uid, folder, r["plan"], request, payer)
        res = await do_buy(uid, gsvc, folder, {"method_id": str(data.get("method_id") or ""), "plan": r["plan"]},
                           mail=False)  # Bestätigung geht an die Eltern (ppay_done), nicht ans Kind
        ppay_drop(t)
        pkg = plan_name(folder, r["plan"]).removeprefix("YPA ")
        price = my_price(folder, r["plan"]).replace(".", ",")
        when = (f"Erste Abbuchung am {date.fromisoformat(res['first_due']).strftime('%d.%m.%Y')} (Ende des Gratis-Tests)"
                if res.get("first_due") else "Der erste Monat wurde heute abgebucht")
        await ppay_done(r, payer, f"du hast YPA {pkg} für {user_name(uid)} abgeschlossen.\nAbo-Nummer: {res['number']}\n"
                                  f"{when}, danach monatlich {price} €.")
        return {"ok": True, "text": _html.escape(f"{pkg} ist für {user_name(uid)} aktiv. Abo-Nummer: {res['number']}. "
                                                 "Die Bestätigung kommt per E-Mail.")}

    @app.post("/app/api/account/birth")
    async def account_birth(request: Request):
        """Geburtsdatum einmal nachtragen (ältere Konten). Danach nicht mehr änderbar."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Nur für Nutzerkonten.")
        if age_rec(root, uid).get("birth"):
            raise HTTPException(409, "Dein Geburtsdatum ist schon eingetragen.")
        set_age(root, uid, birth=parse_birth((await request.json()).get("birth"), root.now().date()))
        return {"ok": True, "age": age_status(root, uid)}

    # ---- Widerruf / Erstattung (nur Admin) ----
    def refund_suggestion(e: dict) -> dict:
        start = e.get("paid_since")
        if not start:
            return {"paid": 0, "suggest": 0, "days": 0, "in_withdrawal": False}
        days = (root.now().date() - date.fromisoformat(start)).days
        first = (e.get("charges") or [{}])[0].get("amount")
        paid = float(first) if first else float(e.get("price") or plan_price(plan_key(e)))
        span = 365 if e.get("cycle") == "jahr" else 30   # Wertersatz: genutzte Tage des bezahlten Zeitraums
        used = round(paid * min(days, span) / span, 2)
        return {"paid": paid, "days": days, "in_withdrawal": days <= 14,
                "suggest": round(paid - used, 2) if days <= 14 else 0.0}

    @app.get("/app/api/admin/refund/{uid}")
    async def admin_refund_info(request: Request, uid: int):
        _, svc, _ = ctx(request)
        owner_only(svc)
        folder = tenants.folder_of(uid) if tenants is not None else None
        e = pay_entry(folder) if folder else {}
        if not e.get("sub_id"):
            raise HTTPException(404, "Dieses Konto hat kein bezahltes Abo.")
        return {"sub_id": e["sub_id"], "paid_since": e.get("paid_since"), "cancelled": e.get("cancelled"),
                "refunds": e.get("refunds", []), **refund_suggestion(e)}

    @app.post("/app/api/admin/refund")
    async def admin_refund(request: Request):
        """Widerruf/Erstattung: Betrag über PayPal zurückzahlen, Abo beenden, Premium sofort beenden."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        d = await request.json()
        uid = int(d.get("id") or 0)
        folder = tenants.folder_of(uid) if tenants is not None else None
        e = pay_entry(folder) if folder else {}
        if not e.get("sub_id"):
            raise HTTPException(404, "Dieses Konto hat kein bezahltes Abo.")
        try:
            amount = round(float(str(d.get("amount") or "0").replace(",", ".")), 2)
        except ValueError:
            raise HTTPException(400, "Bitte einen Betrag eingeben.") from None
        if amount < 0:
            raise HTTPException(400, "Bitte einen Betrag eingeben.")
        refunded = []
        try:
            left = amount
            for c in reversed(e.get("charges", []) if e.get("billing") == "vault" else []):
                part = round(min(left, float(c["amount"]) - float(c.get("refunded", 0))), 2)
                if part > 0:
                    await paypal.refund_capture(root, c["capture"], f"{part:.2f}")
                    c["refunded"] = round(float(c.get("refunded", 0)) + part, 2)
                    refunded.append({"tx": c["capture"], "amount": part})
                    left = round(left - part, 2)
                    pay_store(folder, e)
            for t in ([] if e.get("billing") == "vault" else
                      await paypal.transactions(root, e["sub_id"], e.get("paid_since") or "2020-01-01")):
                if left <= 0:
                    break
                val = float(((t.get("amount_with_breakdown") or {}).get("gross_amount") or {}).get("value") or 0)
                part = round(min(left, val), 2)
                if part > 0:
                    await paypal.refund(root, t["id"], f"{part:.2f}")
                    refunded.append({"tx": t["id"], "amount": part})
                    left = round(left - part, 2)
            if left > 0:
                raise HTTPException(400, f"Bei PayPal sind nur {amount - left:.2f} € erstattbar gewesen – der Rest "
                                         "bitte direkt in PayPal prüfen.")
            if not e.get("cancelled"):
                await do_cancel(uid, folder, "Admin (Widerruf/Erstattung)", "Widerruf")
        except paypal.PayPalError as ex:
            raise HTTPException(502, f"{ex} Erstattung ggf. direkt auf paypal.com (Aktivitäten → Zahlung → "
                                     "Rückerstattung) vornehmen.") from None
        e = pay_entry(folder)
        e.setdefault("refunds", []).append({"at": paypal.stamp(root), "amount": amount, "parts": refunded})
        e["until"] = None
        pay_store(folder, e)
        if tenants is not None:
            gsvc, _ = tenants.get(uid)
            gsvc.store.note("konto", f"↩️ *Widerruf bearbeitet:* {amount:.2f} € werden über PayPal "
                                            "zurückerstattet (meist innerhalb weniger Tage). Dein Abo ist beendet.")
            tenants.reload(folder)
        return {"ok": True, "refunded": amount}

    # ---- inaktive Konten (12 Monate) ----
    async def cleanup_inactive() -> int:
        from .legal import INACTIVE_MONTHS
        if tenants is None:
            return 0
        now = root.now()
        warn_at = (now - timedelta(days=30 * INACTIVE_MONTHS - 30)).isoformat()
        del_at = (now - timedelta(days=30 * INACTIVE_MONTHS)).isoformat()
        warned = root.store.get(INACTIVE_WARN_KEY) or {}
        seen = {r["user_id"]: r["last"] for r in root.store.query(
            "SELECT user_id, MAX(last_seen) AS last FROM app_sessions GROUP BY user_id")}
        removed = 0
        for r in root.store.query("SELECT id, created, folder FROM app_users WHERE folder IS NOT NULL "
                                  "AND test IS NULL"):
            last = seen.get(r["id"]) or r["created"] or ""
            from .tenants import sub_active
            if sub_active(root, r["folder"]):
                continue
            if last < del_at and str(r["id"]) in warned:
                forget_user(root, r["id"])
                tenants.delete(r["folder"])
                warned.pop(str(r["id"]), None)
                removed += 1
            elif last < warn_at and str(r["id"]) not in warned:
                warned[str(r["id"])] = now.isoformat(timespec="minutes")
                try:
                    gsvc, _ = tenants.get(r["id"])
                    msg = ("ℹ️ Du hast YPA lange nicht benutzt. Wenn du dich in den nächsten 30 Tagen nicht "
                           "anmeldest, wird dein Konto mit allen Daten automatisch gelöscht (Datenschutz). "
                           "Einfach einmal die App öffnen, dann bleibt alles erhalten.")
                    gsvc.store.note("konto", msg)
                    await push_all(gsvc, msg, "Dein YPA-Konto")
                except Exception:  # noqa: BLE001
                    log.warning("Hinweis an inaktives Konto %s nicht zustellbar", r["id"], exc_info=True)
            elif last >= warn_at and str(r["id"]) in warned:
                warned.pop(str(r["id"]))
        root.store.set(INACTIVE_WARN_KEY, warned)
        return removed

    root.cleanup_inactive = cleanup_inactive

    @app.get("/app/api/admin/pay")
    async def admin_pay(request: Request):
        _, svc, _ = ctx(request)
        owner_only(svc)
        from .tenants import PREMIUM_KEY
        subs = [e for e in (root.store.get(PREMIUM_KEY) or {}).values() if e.get("sub_id")]
        return {"paypal": paypal.public(root), "provider": legal.provider(root), "legal_ok": legal.complete(root),
                "gemini": aikey.status(root), "openai": openai_ai.status(root),
                "subs": {"active": sum(1 for e in subs if not e.get("cancelled") and e.get("sub_status") in
                                       paypal.ACTIVE), "total": len(subs)}}

    @app.post("/app/api/admin/pay/connect")
    async def admin_pay_connect(request: Request):
        """PayPal-Geschäftskonto verbinden: Zugangsdaten prüfen, Abo-Plan anlegen, verschlüsselt speichern."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        data = await request.json()
        cid, sec = str(data.get("client_id") or "").strip(), str(data.get("secret") or "").strip()
        if len(cid) < 20 or len(sec) < 20:
            raise HTTPException(400, "Bitte Client-ID und Secret aus developer.paypal.com einfügen.")
        try:
            return {"ok": True, "paypal": await paypal.connect(root, cid, sec, str(data.get("mode") or "sandbox"))}
        except paypal.PayPalError as ex:
            raise HTTPException(400, str(ex)) from None

    @app.post("/app/api/admin/provider")
    async def admin_provider(request: Request):
        """Anbieter-Angaben für Impressum, AGB und Widerrufsbelehrung."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        d = await request.json()
        p = {"name": str(d.get("name") or "").strip()[:120], "address": str(d.get("address") or "").strip()[:300],
             "email": str(d.get("email") or "").strip()[:120], "phone": str(d.get("phone") or "").strip()[:40],
             "small_business": bool(d.get("small_business", True))}
        if not (p["name"] and p["address"] and re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", p["email"])):
            raise HTTPException(400, "Bitte vollständigen Namen, ladungsfähige Anschrift und E-Mail eintragen.")
        root.store.set(legal.KEY, p)
        return {"ok": True, "provider": legal.provider(root), "legal_ok": legal.complete(root)}

    oai_fails: list[float] = []

    @app.post("/app/api/admin/openai")
    async def admin_openai(request: Request):
        """OpenAI-Schlüssel eintragen/umschalten/entfernen – nur Besitzer, nur mit Passwort, jede Änderung per Telegram."""
        uid, svc, _ = ctx(request)
        owner_only(svc)
        now_ts = root.now().timestamp()
        oai_fails[:] = [t for t in oai_fails if now_ts - t < 3600]
        if len(oai_fails) >= 5:
            raise HTTPException(429, "Zu viele falsche Versuche – bitte in einer Stunde erneut.")
        d = await request.json()
        row = user_row(uid)
        if not (row and row["pw_hash"]):
            raise HTTPException(400, "Lege zuerst im Profil ein Passwort für dein Admin-Konto fest – damit wird der Schlüssel geschützt.")
        if not check_pw(str(d.get("password") or ""), row["pw_hash"]):
            oai_fails.append(now_ts)
            raise HTTPException(400, "Passwort falsch.")
        action = str(d.get("action") or "")
        inner = getattr(root.wa, "_inner", root.wa)
        if action == "remove":
            st = openai_ai.remove(root)
            asyncio.create_task(inner.send("🔑 *OpenAI-Schlüssel wurde entfernt.* YPA nutzt wieder Gemini. "
                                           "Warst du das nicht? Sofort Passwort ändern und den Schlüssel bei OpenAI löschen."))
            return {"ok": True, "openai": st}
        k = str(d.get("key") or "").strip()
        if k:
            if not openai_ai.valid_format(k):
                raise HTTPException(400, "Das sieht nicht wie ein OpenAI-API-Schlüssel aus (beginnt mit „sk-“).")
            try:
                ok = await openai_ai.verify(k)
            except httpx.HTTPError:
                raise HTTPException(502, "OpenAI ist gerade nicht erreichbar – bitte später erneut.") from None
            if not ok:
                raise HTTPException(400, "OpenAI lehnt diesen Schlüssel ab oder er darf GPT-5 mini nicht nutzen.")
        try:
            st = openai_ai.save(root, k=k or None, on_=d["on"] if isinstance(d.get("on"), bool) else None)
        except ValueError as ex:
            raise HTTPException(400, str(ex)) from None
        asyncio.create_task(inner.send(
            "🔑 *OpenAI-Einstellung geändert:* " + ("neuer Schlüssel (…" + st["last4"] + "), " if k else "")
            + ("OpenAI ist AN" if st["on"] else "OpenAI ist AUS (Gemini)")
            + ". Warst du das nicht? Sofort Passwort ändern und den Schlüssel bei OpenAI löschen."))
        return {"ok": True, "openai": st}

    @app.post("/app/api/admin/gemini")
    async def admin_gemini(request: Request):
        """Gemini kostenlos/kostenpflichtig: Schlüssel prüfen, Abrechnung bestätigen, umschalten."""
        _, svc, _ = ctx(request)
        owner_only(svc)
        d = await request.json()
        key = str(d.get("key") or "").strip()
        if key:
            if not re.match(r"^[A-Za-z0-9_\-]{30,60}$", key):
                raise HTTPException(400, "Das sieht nicht wie ein Gemini-API-Schlüssel aus.")
            try:
                ok = await aikey.verify(key)
            except httpx.HTTPError:
                raise HTTPException(502, "Google ist gerade nicht erreichbar – bitte später erneut.") from None
            if not ok:
                raise HTTPException(400, "Google lehnt diesen Schlüssel ab.")
        try:
            st = aikey.save(root, key=key or None,
                            billing=d["billing"] if isinstance(d.get("billing"), bool) else None,
                            on=d["on"] if isinstance(d.get("on"), bool) else None)
        except ValueError as ex:
            raise HTTPException(400, str(ex)) from None
        return {"ok": True, "gemini": st}

    @app.post("/app/api/features")
    async def feature_set(request: Request):
        """Eine Funktion im EIGENEN Konto freischalten/ausschalten. Zugangsdaten werden vorher geprüft und
        verschlüsselt nur im eigenen Tresor gespeichert."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Beim Besitzer-Konto werden Dienste auf dem Server eingerichtet.")
        from .tenants import DEFAULT_ON, FEATURES, enabled, features, seal
        data = await request.json()
        key = str(data.get("key") or "")
        if key not in FEATURES:
            raise HTTPException(400, "Unbekannte Funktion")
        from .tenants import hidden_features
        if data.get("on") and key in hidden_features(root, svc):
            raise HTTPException(400, "Diese Funktion gibt es in deiner Variante des Assistenten nicht.")
        cur = features(svc)
        if not data.get("on"):
            cur[key] = False  # Zugangsdaten sind damit weg
            svc.store.set("features", cur)
            if not enabled(svc) & DEFAULT_ON:
                root.store.execute("DELETE FROM app_tokens WHERE user_id = ?", (uid,))
                svc.store.set("shortcut_token", None)
            tenants.reload(tenants.folder_of(uid))
            return {"ok": True}
        g = lambda f, n=200: str(data.get(f) or "").strip()[:n]  # noqa: E731
        entry: dict = {"since": svc.now().isoformat(timespec="minutes")}
        try:
            if key == "wetter":
                if not g("city"):
                    raise ValueError("Bitte gib deinen Wohnort ein.")
                loc = await Weather(g("city"), root.settings.tz_name, svc.store).locate()
                entry |= {"city": loc.get("name") or g("city"), "stop": g("stop")}
            elif key == "kalender":
                entry |= {"local": True}  # eigener App-Kalender – keine Verbindung zu Apple/Google mehr
            elif key == "email":
                if not (EMAIL_RE.match(g("user").lower()) and g("password")):
                    raise ValueError("Bitte Gmail-Adresse und App-Passwort eingeben.")
                pw = re.sub(r"\s", "", g("password"))
                await asyncio.wait_for(Gmail(g("user"), pw).unread(1), 30)
                entry |= {"user": g("user"), "password": seal(root.settings.data_dir, pw, tenants.folder_of(uid))}
            elif key == "stundenplan":
                server = re.sub(r"^https?://|/.*$", "", g("server").lower())
                if not (server and g("school") and g("user") and g("password")):
                    raise ValueError("Bitte Server, Schule, Benutzername und Passwort eingeben.")
                un = Untis(server, g("school"), g("user"), g("password"), root.settings.tz)
                await asyncio.wait_for(un.timetable(svc.now().date()), 30)
                entry |= {"server": server, "school": g("school"), "user": g("user"),
                          "password": seal(root.settings.data_dir, g("password"), tenants.folder_of(uid))}
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except Exception:  # noqa: BLE001 – Anmeldung fehlgeschlagen: Daten NICHT speichern
            log.info("Freischalten von %s fehlgeschlagen", key, exc_info=True)
            raise HTTPException(400, "Das hat nicht geklappt – bitte prüf deine Angaben (bei Apple/Google das "
                                     "App-spezifische Passwort, nicht dein normales).") from None
        cur[key] = entry
        svc.store.set("features", cur)
        tenants.reload(tenants.folder_of(uid))
        return {"ok": True}

    @app.post("/app/api/features/locate")
    async def feature_locate(request: Request):
        """GPS (einmalig, auf Knopfdruck) → Wohnort + nächste Haltestelle. Der genaue Standort wird nicht gespeichert."""
        ctx(request)
        from . import onboarding
        data = await request.json()
        try:
            lat, lon = float(data.get("lat")), float(data.get("lon"))
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError
        except (TypeError, ValueError):
            raise HTTPException(400, "Standort ungültig") from None
        try:
            city = await onboarding.reverse_city(lat, lon)
        except Exception:  # noqa: BLE001
            log.info("Ort nicht erkannt", exc_info=True)
            city = ""
        stop = await onboarding.nearby_stop(root.settings.db_api_base, lat, lon)
        if not city and not stop:
            raise HTTPException(400, "Ort konnte nicht erkannt werden – bitte von Hand eintragen.")
        return {"city": city, "stop": stop}

    @app.get("/app/api/features/schools")
    async def feature_schools(request: Request, q: str = ""):
        """Schule bei WebUntis suchen (füllt Server und Schulkennung automatisch aus)."""
        ctx(request)
        from . import onboarding
        q = q.strip()[:80]
        if len(q) < 3:
            return {"schools": []}
        try:
            return {"schools": await onboarding.untis_schools(q)}
        except Exception:  # noqa: BLE001
            log.info("Schulsuche fehlgeschlagen", exc_info=True)
            raise HTTPException(400, "Die Schulsuche geht gerade nicht – bitte von Hand eintragen.") from None

    @app.post("/app/api/features/new-link")
    async def feature_new_link(request: Request):
        """Neuen Kurzbefehl-Link erzeugen (falls der alte in falsche Hände geraten ist)."""
        uid, svc, _ = ctx(request)
        if not svc.guest:
            raise HTTPException(400, "Beim Besitzer-Konto: ./deploy/einrichten.sh server")
        guest_token(root, uid, svc, reset=True)
        return {"ok": True}

    @app.get("/app/api/status")
    async def status(request: Request):
        _, svc, _ = ctx(request)
        if svc.guest:
            return {"text": "✅ Dein Konto ist aktiv. Deine Daten liegen in deinem eigenen, getrennten Speicher."}
        from .status import check_all, format_setup, format_status, setup_checks
        return {"text": format_status(await check_all(svc)) + "\n\n" + format_setup(setup_checks(svc))}

    @app.post("/app/api/settings")
    async def settings_(request: Request):
        _, svc, _ = ctx(request)
        data = await request.json()
        cur = svc.store.get("app_settings") or {"push": False, "notify_via": "beide"}
        if "push" in data:
            cur["push"] = bool(data["push"])
        if data.get("notify_via") in ("beide", "app", "telegram") and not svc.guest:
            cur["notify_via"] = data["notify_via"]
        if data.get("tab3") in ("light", "todos") and not svc.guest:
            cur["tab3"] = data["tab3"]
        if isinstance(data.get("today_layout"), dict):  # Heute anpassen: Reihenfolge + ausgeblendete Balken
            tl = data["today_layout"]
            clean = lambda v: [str(x)[:40] for x in (v if isinstance(v, list) else []) if isinstance(x, str)][:40]
            cur["today_layout"] = {"order": clean(tl.get("order")), "hidden": clean(tl.get("hidden"))}
            if isinstance(tl.get("show"), list):  # neues Design: was unter „Für dich“ auf Heute steht
                cur["today_layout"]["show"] = clean(tl.get("show"))
        if data.get("school_switch") in SCHOOL_SWITCH_CHOICES:
            cur["school_switch"] = data["school_switch"]
        svc.store.set("app_settings", cur)
        return cur

    # Push
    @app.get("/app/api/push/key")
    async def push_key(request: Request):
        ctx(request)
        return {"key": vapid(root).public_key}

    @app.post("/app/api/push/subscribe")
    async def push_subscribe(request: Request):
        uid, svc, _ = ctx(request)
        if viewing(request):  # Testansicht: Mitteilungen gehen weiter an das Admin-Konto
            return {"ok": True, "viewing": True}
        sub = await request.json()
        keys = sub.get("keys") or {}
        if not (sub.get("endpoint", "").startswith("https://") and keys.get("p256dh") and keys.get("auth")):
            raise HTTPException(400, "Ungültiges Push-Abo")
        # Ein Gerät gehört immer nur EINEM Konto: aus allen anderen Tresoren entfernen
        if tenants is not None:
            for other in [root] + [tenants.open(f)[0] for f in tenants.guest_folders()]:
                if other is not svc:
                    ensure(other)
                    other.store.execute("DELETE FROM push_subs WHERE endpoint = ?", (sub["endpoint"],))
        svc.store.execute("DELETE FROM push_subs WHERE endpoint = ?", (sub["endpoint"],))
        svc.store.insert("INSERT INTO push_subs(user_id, endpoint, p256dh, auth, created) VALUES(?,?,?,?,?)",
                         (uid, sub["endpoint"], keys["p256dh"], keys["auth"], svc.now().isoformat()))
        cur = svc.store.get("app_settings") or {"notify_via": "beide"}
        cur["push"] = True
        svc.store.set("app_settings", cur)
        return {"ok": True}

    @app.get("/app/api/about")
    async def about_get(request: Request):
        """„Über dich“: Wohnorte, Schule, Klasse, Arbeit, Hobby."""
        from . import about
        _, svc, _ = ctx(request)
        d = about.get(svc)
        return {"about": d, "filled": about.filled(d), "total": len(about.PLACES) + len(about.TEXTS)}

    @app.post("/app/api/about")
    async def about_save(request: Request):
        from . import about
        _, svc, _ = ctx(request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "Ungültige Daten.")
        d = about.save(svc, body)
        from .tenants import folder_of_svc
        folder = folder_of_svc(svc)
        if tenants is not None and folder:
            try:
                tenants.reload(folder)  # Haltestellen für Bus-Wecker & Co. übernehmen
            except Exception:  # noqa: BLE001
                pass
        return {"ok": True, "about": d, "filled": about.filled(d)}

    @app.post("/app/api/push/unsubscribe")
    async def push_unsubscribe(request: Request):
        """Benachrichtigungen auf DIESEM Gerät ausschalten."""
        _, svc, _ = ctx(request)
        ep = str((await request.json()).get("endpoint") or "")
        if ep:
            svc.store.execute("DELETE FROM push_subs WHERE endpoint = ?", (ep,))
        if not svc.store.query("SELECT 1 FROM push_subs LIMIT 1"):
            cur = svc.store.get("app_settings") or {"notify_via": "beide"}
            cur["push"] = False
            svc.store.set("app_settings", cur)
        return {"ok": True}

    @app.post("/app/api/push/test")
    async def push_test(request: Request):
        _, svc, _ = ctx(request)
        n = await push_all(svc, "🔔 So sehen Benachrichtigungen der App aus.")
        return {"ok": n > 0, "delivered": n}


# --- App-Symbol (PNG-Dateien aus deploy/make_icons.py) ------------------------------------------------
ICON = "komet"
ICON_VARIANTS = ("gold", "silber")  # App-Symbol: Gold für Premium, Silber für Pro


__all__ = ["mount", "TeeMessenger", "push_all", "FILE_MARK", "UploadFile"]
