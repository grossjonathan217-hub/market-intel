"""Selbsttest: Welche Verbindungen funktionieren gerade? (/status und tägliche Prüfung)"""
from __future__ import annotations

import asyncio
import logging

from .services import Services

log = logging.getLogger(__name__)
TIMEOUT = 25


async def _check(name: str, configured: bool, coro_fn) -> dict:
    if not configured:
        return {"name": name, "ok": None, "detail": "nicht eingerichtet"}
    try:
        detail = await asyncio.wait_for(coro_fn(), TIMEOUT)
        return {"name": name, "ok": True, "detail": detail or "ok"}
    except Exception as e:  # noqa: BLE001
        return {"name": name, "ok": False, "detail": str(e)[:200] or type(e).__name__}


async def check_all(svc: Services) -> list[dict]:
    s = svc.settings
    today = svc.now().date()

    async def messenger():
        if hasattr(svc.wa, "call"):
            ok, data = await svc.wa.call("getMe", {})
            if not ok:
                raise RuntimeError(data.get("description") or "Telegram antwortet nicht")
            return "@" + (data.get("result") or {}).get("username", "?")
        return "WhatsApp"

    async def gemini():
        return await svc.llm.ping()

    async def icloud():
        names = await svc.calendar.calendar_names()
        if not names:
            raise RuntimeError("keine Kalender gefunden")
        return f"{len(names)} Kalender"

    async def gmail():
        mails = await svc.gmail.unread(1)
        return "ok" if mails is not None else "ok"

    async def govee():
        devs = await svc.govee.devices(refresh=True)
        return f"{len(devs)} Lampe(n)"

    async def untis():
        lessons = await svc.untis.timetable(today)
        return f"{len(lessons)} Stunden heute"

    async def bus():
        stop = await svc.transit.find_stop(s.home_stop)
        return stop.get("name", "ok")

    async def weather():
        place, days = await svc.weather.forecast(days=1)
        return f"{place}, {round(days[0]['tmax'])}°C" if days else place

    async def stocks():
        q = await svc.stocks.quote("^GSPC")
        return f"S&P 500 {q['price']:,.0f}"

    checks = [
        ("Telegram" if hasattr(svc.wa, "call") else "WhatsApp", True, messenger),
        ("Gemini (KI)", bool(svc.llm and getattr(svc.llm, "api_key", "")), gemini),
        ("iCloud-Kalender", svc.calendar.configured, icloud),
        ("Gmail", svc.gmail.configured, gmail),
        ("Govee-Licht", svc.govee.configured, govee),
        ("Untis", svc.untis.configured, untis),
        ("Bus/Bahn", bool(s.home_stop), bus),
        ("Wetter", svc.weather.configured, weather),
        ("Börsenkurse", True, stocks),
    ]
    return list(await asyncio.gather(*[_check(n, c, f) for n, c, f in checks]))


def format_status(results: list[dict]) -> str:
    icon = {True: "✅", False: "❌", None: "⚪"}
    lines = ["🩺 *Selbsttest*"]
    for r in results:
        lines.append(f"{icon[r['ok']]} {r['name']}: {r['detail']}")
    broken = [r for r in results if r["ok"] is False]
    lines.append("\nAlles läuft 👍" if not broken else f"\n⚠️ {len(broken)} Verbindung(en) mit Problemen.")
    return "\n".join(lines)


def _age_days(svc: Services, iso: str | None) -> float | None:
    if not iso:
        return None
    from datetime import datetime
    try:
        t = datetime.fromisoformat(iso)
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=svc.settings.tz)
    return (svc.now() - t).total_seconds() / 86400


def setup_checks(svc: Services) -> list[dict]:
    """Was ist eingerichtet, was fehlt noch? (ohne Passwörter anzuzeigen)"""
    import os
    import shutil
    s = svc.settings
    cmd = "einrichten.sh"
    out = []

    def item(name, ok, hint=""):
        out.append({"name": name, "ok": ok, "hint": hint})

    if hasattr(svc.wa, "owner_chat_id"):
        item("Telegram gekoppelt", svc.wa.owner_chat_id is not None, f"{cmd} telegram")
    item("KI (Gemini-Schlüssel)", bool(s.gemini_api_key), f"{cmd} gemini")
    item("iCloud-Kalender", svc.calendar.configured, f"{cmd} icloud")
    item("Wetter (Wohnort)", bool(s.home_city), f"{cmd} wetter")
    item("Bus: Haltestelle zu Hause", bool(s.home_stop), f"{cmd} bus")
    item("Bus: Haltestelle Schule (Bus-Alarm)", bool(s.school_stop), f"{cmd} bus")
    item("Untis-Stundenplan", svc.untis.configured, f"{cmd} untis")
    item("Govee-Licht", svc.govee.configured, f"{cmd} govee")
    item("Gmail", svc.gmail.configured, f"{cmd} gmail")
    item("Sprachantworten (ffmpeg)", bool(shutil.which("ffmpeg")), "Update einspielen (docker compose up -d --build)")
    item("Passwort für iPhone-Kurzbefehle", bool(s.focus_token), f"{cmd} server")

    path = os.path.join(s.data_dir, "last_update_check.txt")
    last = None
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                last = f.read().strip()
        except OSError:
            last = None
    age = _age_days(svc, last)
    item("Automatische Updates", age is not None and age < 2,
         f"{cmd} autoupdate" if age is None else f"letzter Lauf vor {age:.0f} Tagen – {cmd} autoupdate")

    for key, label, where in (("wecker", "iPhone: Wecker-Sync", "README 10c"),
                              ("fokus", "iPhone: Fokus-Sync (Nicht stören)", "README 10"),
                              ("zuhause", "iPhone: Zuhause angekommen", "README 10b"),
                              ("verlassen", "iPhone: Zuhause verlassen", "App → Einrichtung"),
                              ("siri", "iPhone: Siri „Assistent“", "App → Einrichtung"),
                              ("ha", "iPhone: HA-Notiz-Sync", "App → Einrichtung"),
                              ("screen", "iPhone: Bildschirmzeit", "App → Einrichtung")):
        seen = svc.store.get(f"shortcut_seen:{key}")
        a = _age_days(svc, seen)
        item(label, a is not None and a < 14,
             f"Kurzbefehl anlegen ({where}), Adresse mit /kurzbefehle" if a is None
             else f"seit {a:.0f} Tagen nicht mehr gemeldet – Automation prüfen")
    return out


def format_setup(items: list[dict]) -> str:
    done = [i for i in items if i["ok"]]
    missing = [i for i in items if not i["ok"]]
    lines = [f"🧩 *Einrichtung:* {len(done)} von {len(items)} erledigt"]
    if missing:
        lines.append("\n*Fehlt noch:*")
        lines += [f"⬜ {i['name']} → _{i['hint']}_" for i in missing]
    else:
        lines.append("Alles eingerichtet 🎉")
    return "\n".join(lines)
