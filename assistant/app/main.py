"""Webserver: empfängt WhatsApp-Nachrichten und startet den Zeitplan."""
from __future__ import annotations

import asyncio
import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse

from . import kitchen
from .config import settings
from .jobs import focus_state, focus_switch_times, setup_scheduler
from .llm import Gemini
from .services import Services, build_services
from .telegram import Telegram, parse_update
from .tools import ToolRunner
from .whatsapp import parse_incoming, parse_statuses, verify_signature

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("assistant")
logging.getLogger("apscheduler").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)  # keine Schlüssel/URLs im Log

HELP = (
    "👋 Ich bin dein Assistent. Beispiele:\n"
    "• _Was steht diese Woche an?_\n"
    "• _Am 20.12. schreibe ich eine Mathe-Arbeit_\n"
    "• _Neues To-do: Buch zurückgeben_ / _Welche To-dos sind offen?_\n"
    "• _Hab ich neue Mails?_\n"
    "• _Wann fährt der nächste Bus zum Hauptbahnhof?_\n"
    "• _Mach das Licht blau_ / _Licht aus_\n"
    "• _Was hab ich morgen in der Schule?_\n"
    "• _Wie ist mein Notenschnitt?_ / _Trag eine 2 in Englisch ein_\n"
    "• _Merk dir: …_ / _Was weißt du über mich?_"
)


class Assistant:
    def __init__(self, svc: Services):
        self.svc = svc
        self.lock = asyncio.Lock()

    async def handle(self, text: str | None) -> str:
        svc = self.svc
        if not text:
            return "Ich verstehe bisher nur Textnachrichten 🙂"
        if text.strip().lower() in ("hilfe", "/hilfe", "help", "?"):
            return HELP
        now = svc.now()
        # Schnelle Antwort auf die Küchendienst-Frage, ohne KI
        if kitchen.awaiting_answer(svc, now):
            decision = kitchen.classify(text)
            if decision is not None:
                return kitchen.answer(svc, now, decision)
        try:
            reply = await svc.llm.chat(svc.store.history(30), text, now)
        except Exception as e:  # noqa: BLE001
            log.exception("Gemini-Fehler")
            return f"⚠️ Da ist etwas schiefgelaufen: {e}"
        return reply

    async def process(self, msg: dict) -> None:
        async with self.lock:
            svc = self.svc
            await svc.wa.mark_read(msg["id"])
            reply = await self.handle(msg.get("text"))
            if msg.get("text"):
                svc.store.add_message("user", msg["text"])
            await svc.wa.send(reply)  # speichert die Antwort selbst im Verlauf


PRIVACY_HTML = """<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Datenschutz – Persönlicher Assistent</title>
<style>body{font-family:system-ui,sans-serif;max-width:40rem;margin:2rem auto;padding:0 1rem;line-height:1.5}</style>
</head><body>
<h1>Datenschutzerklärung</h1>
<p>Dieser WhatsApp-Assistent ist ein privates, nicht kommerzielles Projekt für eine einzelne Person.
Er beantwortet ausschließlich Nachrichten seines Besitzers; Nachrichten anderer Nummern werden verworfen.</p>
<h2>Welche Daten verarbeitet werden</h2>
<p>Nachrichten des Besitzers werden auf dem eigenen Server gespeichert, um den Gesprächsverlauf, Erinnerungen,
To-dos und Noten zu verwalten. Zur Beantwortung werden Nachrichteninhalte an Google Gemini übermittelt.
Mit Zustimmung des Besitzers greift der Assistent auf dessen Kalender, E-Mails, Stundenplan und Smart-Home-Geräte zu.</p>
<h2>Weitergabe</h2>
<p>Es findet keine Weitergabe an Dritte zu Werbe- oder sonstigen Zwecken statt.</p>
<h2>Löschung</h2>
<p>Der Besitzer kann alle gespeicherten Daten jederzeit löschen lassen, indem er den Server bzw. die Datenbank löscht.</p>
</body></html>"""


SEED_MEMORIES = [
    "Joey wird auch Joana genannt – beide Namen meinen dieselbe Person (Kalender 'Joey').",
    "Ich selbst (dein Besitzer, mit dem du chattest) heiße Jonathan, Spitzname Jonny. "
    "Joey/Joana ist eine ANDERE Person, nicht ich – nie verwechseln.",
]


def seed_memories(svc: Services) -> None:
    """Vorab bekannte Fakten einmalig ins Gedächtnis legen (danach frei änder-/löschbar)."""
    done = set(svc.store.get("seeded_memories", []))
    for fact in SEED_MEMORIES:
        if fact not in done:
            svc.store.add_memory(fact)
            done.add(fact)
    svc.store.set("seeded_memories", sorted(done))


def create_app(svc: Services | None = None, start_scheduler: bool = True) -> FastAPI:
    svc = svc or build_services(settings)
    if svc.llm is None:
        svc.llm = Gemini(svc.settings.gemini_api_key, svc.settings.gemini_model, ToolRunner(svc))
    assistant = Assistant(svc)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        sch = None
        if start_scheduler:
            sch = setup_scheduler(svc)
            sch.start()
            log.info("Zeitplan gestartet: %s", [j.id for j in sch.get_jobs()])
            if isinstance(svc.wa, Telegram) and svc.settings.base_url and svc.settings.telegram_webhook_secret:
                try:
                    await svc.wa.set_webhook(f"{svc.settings.base_url}/telegram/webhook",
                                             svc.settings.telegram_webhook_secret)
                except Exception:  # noqa: BLE001
                    log.exception("Telegram-Webhook konnte nicht gesetzt werden")
        yield
        if sch:
            sch.shutdown(wait=False)

    app = FastAPI(title="Persönlicher Assistent", lifespan=lifespan)
    seed_memories(svc)
    app.state.svc = svc
    app.state.assistant = assistant

    @app.get("/health")
    async def health():
        return {"ok": True}

    @app.get("/datenschutz", response_class=HTMLResponse)
    async def datenschutz():
        return PRIVACY_HTML

    @app.get("/webhook")
    async def verify(mode: str = Query("", alias="hub.mode"), token: str = Query("", alias="hub.verify_token"),
                     challenge: str = Query("", alias="hub.challenge")):
        if mode == "subscribe" and svc.settings.wa_verify_token and hmac.compare_digest(token, svc.settings.wa_verify_token):
            return PlainTextResponse(challenge)
        raise HTTPException(403, "Falscher Verify-Token")

    @app.post("/webhook")
    async def incoming(request: Request, background: BackgroundTasks):
        body = await request.body()
        if not verify_signature(svc.settings.wa_app_secret, body, request.headers.get("X-Hub-Signature-256")):
            raise HTTPException(401, "Ungültige Signatur")
        payload = await request.json()
        for st in parse_statuses(payload):
            if st["status"] == "failed":
                log.error("WhatsApp konnte Nachricht nicht zustellen: %s", "; ".join(st["errors"]) or "unbekannt")
            else:
                log.info("Zustellstatus: %s", st["status"])
        for msg in parse_incoming(payload):
            if msg["from"].lstrip("+") != svc.settings.wa_owner_number:
                log.warning("Nachricht von fremder Nummer ignoriert")
                continue
            if not svc.store.first_time_seen(msg["id"]):
                continue  # Meta stellt manchmal doppelt zu
            svc.wa.mark_inbound()
            log.info("Nachricht empfangen (%s)", msg.get("type"))
            background.add_task(assistant.process, msg)
        return {"ok": True}

    @app.post("/telegram/webhook")
    async def telegram_incoming(request: Request, background: BackgroundTasks):
        secret = svc.settings.telegram_webhook_secret
        got = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not secret or not hmac.compare_digest(got, secret):
            raise HTTPException(401, "Falsches Telegram-Geheimnis")
        if not isinstance(svc.wa, Telegram):
            return {"ok": True}
        msg = parse_update(await request.json())
        if not msg or not svc.store.first_time_seen(msg["id"]):
            return {"ok": True}
        text = (msg.get("text") or "").strip()
        owner = svc.wa.owner_chat_id
        if owner is None:
            if text.startswith("/start ") and msg["chat_type"] == "private" and svc.wa.pair(msg["chat_id"], text[7:]):
                log.info("Telegram-Chat gekoppelt")
                background.add_task(svc.wa.send, "✅ Gekoppelt! Ab jetzt antworte ich nur noch dir.\n\n" + HELP)
            else:
                log.warning("Nachricht von ungekoppeltem Telegram-Chat ignoriert")
            return {"ok": True}
        if msg["chat_id"] != owner:
            log.warning("Nachricht von fremdem Telegram-Chat ignoriert")
            return {"ok": True}
        if text.startswith("/start") or text == "/help":
            msg["text"] = "hilfe"
        log.info("Nachricht empfangen (%s)", msg["type"])
        background.add_task(assistant.process, msg)
        return {"ok": True}

    def _check_token(token: str) -> None:
        if not svc.settings.focus_token or not hmac.compare_digest(token, svc.settings.focus_token):
            raise HTTPException(403, "Falscher Token")

    @app.get("/api/focus")
    async def focus(token: str = ""):
        _check_token(token)
        return await focus_state(svc)

    @app.get("/api/focus/state", response_class=PlainTextResponse)
    async def focus_plain(token: str = ""):
        """Für den iPhone-Kurzbefehl: liefert nur 'an' oder 'aus'."""
        _check_token(token)
        return "an" if (await focus_state(svc))["dnd"] else "aus"

    @app.get("/api/focus/times")
    async def focus_times(token: str = ""):
        """Zeigt, für welche Uhrzeiten du iPhone-Automationen anlegen solltest."""
        _check_token(token)
        return await focus_switch_times(svc)

    return app

