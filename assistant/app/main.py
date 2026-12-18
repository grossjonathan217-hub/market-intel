"""Webserver: empfängt WhatsApp-Nachrichten und startet den Zeitplan."""
from __future__ import annotations

import asyncio
import hmac
import logging
import re
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse

from . import (agent, aicost, alarm, errors, files, homework, improve, kitchen, lights, live, load, reminders, screentime,
               smart, voice, webapp)
from .config import settings
from .jobs import focus_state, focus_switch_times, setup_scheduler
from .llm import Gemini, GeminiBusy
from .services import Services, build_services
from .status import check_all, format_setup, format_status, setup_checks
from .telegram import Telegram, parse_update
from .tenants import Tenants
from .tools import MAIL_SETUP, ToolRunner
from .whatsapp import parse_incoming, parse_statuses, verify_signature

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("assistant")
logging.getLogger("apscheduler").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)  # keine Schlüssel/URLs im Log

HELP = (
    "👋 Ich bin dein Assistent. Du kannst mir schreiben, *Sprachnachrichten* oder *Fotos* schicken. Beispiele:\n"
    "📅 _Was steht diese Woche an?_ · _Am 20.12. schreibe ich eine Mathe-Arbeit_ (inkl. Lernplan)\n"
    "✅ _Neues To-do: Buch zurückgeben um 17 Uhr_ (ich hake alle 30 Min nach – „keine Zeit“ = 1 Std Ruhe)\n"
    "⏰ _Erinnere mich in 2 Stunden an die Wäsche_ · _Jeden Sonntag 18 Uhr: Tasche packen_\n"
    "📝 _Hausaufgabe Mathe S. 45 Nr. 3_ · _Frag mich Englisch Unit 3 ab_ · _Was brauche ich in Mathe für eine 2?_\n"
    "📸 Foto vom Klausurplan → ich trage alles ein\n"
    "🧠 _Vergleich mir die besten Kopfhörer bis 100 €_ · _Was stand auf dem Bio-Arbeitsblatt?_ · Text schicken → Korrektur\n"
    "📇 _Mach Karteikarten zu Mitose_ · _Probeklausur Mathe Brüche_ · _Lernmodus an_ · 🎯 _Mein Ziel: Note 2 in Mathe_\n"
    "📈 _Zeig meine Noten als Diagramm_ · 🎨 _Mach ein Bild von …_ · 📞 _Ruf mich an_ · 🤖 _Nutze Claude_\n"
    "📎 _Mach mir eine PowerPoint über …_ · Word/Excel/PDF schicken → ich lese sie · ▶️ YouTube-Link → Zusammenfassung\n"
    "🔁 _Jeden Morgen um 7: Wetter + Termine + News_ · 🔔 _Sag Bescheid, wenn auf dieser Seite Tickets kommen_\n"
    "🌐 _Bau mir eine Quiz-Webseite zu …_ · 🧠 _Mindmap zu …_ · 📧 _Schreib eine Mail an …_ (geht erst bei „senden“ raus)\n"
    "🔗 Link schicken → ich lese & fasse zusammen · 🧮 _Was sind 15% von 240?_ · 🧠 _Was hab ich dir über Lena erzählt?_\n"
    "🌦️ _Wie wird das Wetter?_ · 🚌 _Wann muss ich los, um 15 Uhr am Bahnhof zu sein?_\n"
    "⏰ _Ich muss morgen um 10 am Hauptbahnhof sein_ (ich plane den Wecker) · _Morgen kein Wecker_\n"
    "💡 _Lernmodus_ · _Gute Nacht_ · _Wecklicht um 6:30_ · _Starte einen Fokus-Timer_\n"
    "📈 _Sag Bescheid, wenn Apple unter 200 fällt_ · _Wie lief die Börse?_\n"
    "🔥 _Neue Gewohnheit: Lesen, Erinnerung 20 Uhr_ · _Notiz: Filmidee …_ · _Milch auf die Einkaufsliste_\n"
    "🧠 _Merk dir: …_ / _Was weißt du über mich?_ · 🛠️ _Hast du Verbesserungsideen?_ · /verbesserungen · 🩺 /status"
)


BUSY = "⏳ Google ist gerade überlastet – ich versuche es gleich automatisch nochmal und melde mich dann."


YES_NO_RE = re.compile(r"(?:soll ich|sollen wir|möchtest du|willst du|darf ich|magst du|passt (?:das|es|dir das)|"
                       r"einverstanden|ist das (?:ok|okay|richtig|so gut)|okay so)[^?\n]*\?\s*$", re.I)


def quick_buttons(reply: str) -> list[str]:
    """Schnellantwort-Knöpfe ohne KI: „Weiter“ nach zu vielen Schritten, „Ja/Nein“ bei Ja-Nein-Fragen am Ende."""
    from .llm import TOO_MUCH
    if TOO_MUCH in reply:
        return ["Weiter"]
    tail = reply.strip().rsplit("\n", 1)[-1][-240:]
    return ["Ja", "Nein"] if YES_NO_RE.search(tail) else []


BUTTONS_RE = re.compile(r"\n*\[\[\s*Kn(?:ö|oe)pfe\s*:\s*(.+?)\]\]\s*$", re.S | re.I)


async def send_reply(svc: Services, reply: str) -> str:
    """Schickt die Antwort; eine Schlusszeile '[[Knöpfe: A | B]]' wird zu Tipp-Knöpfen. Gibt den Text zurück."""
    m = BUTTONS_RE.search(reply)
    if m:
        text = reply[:m.start()].rstrip() or "👍"
        buttons = [b.strip() for b in m.group(1).split("|") if b.strip()][:3]
        if buttons:
            await svc.wa.send_buttons(text, buttons)
            return text
        reply = text
    await svc.wa.send(reply)
    return reply


async def to_mp3(data: bytes, mime: str) -> tuple[bytes, str]:
    """iPhone-Aufnahmen (audio/mp4) für die Spracherkennung in MP3 umwandeln."""
    if mime in ("audio/ogg", "audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav"):
        return data, mime
    proc = await asyncio.create_subprocess_exec("ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-f", "mp3",
                                                "-ac", "1", "-ar", "16000", "pipe:1", stdin=asyncio.subprocess.PIPE,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await asyncio.wait_for(proc.communicate(data), timeout=60)
    if proc.returncode != 0 or not out:
        raise RuntimeError(err.decode(errors="replace")[:200] or "ffmpeg-Fehler")
    return out, "audio/mpeg"


_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2300-\u23FF\u25A0-\u25FF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]+")


def speakable(text: str) -> str:
    """Markdown, Links und Emojis entfernen, damit Siri es sauber vorliest."""
    t = re.sub(r"\[([^\]]+)\]\((?:https?://)[^)]+\)", r"\1", text)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[*_`]+", "", t)
    t = _EMOJI.sub("", t)
    t = re.sub(r"^\s*[•\-]\s*", "", t, flags=re.M)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip() or "Erledigt."


MAX_BODY = 21_000_000
MAX_QUEUE = 4                                 # ab so vielen wartenden App-Nachrichten wird im Hintergrund beantwortet
QUEUED_NOTE = ("🕐 Gerade ist viel los. Deine Nachricht ist gespeichert – die Antwort kommt automatisch hier in den "
               "Chat (mit Mitteilung). Du musst nichts nochmal schicken.")
LIMITS = {"ki": (20, 60), "api": (240, 60)}   # (Anfragen, Sekunden) pro Gerät


class RateLimiter:
    """Einfaches Gleitfenster pro Schlüssel (IP + Art der Anfrage)."""

    def __init__(self):
        self.hits: dict[str, list[float]] = {}

    def allow(self, key: str, limit: int, window: float, now: float | None = None) -> bool:
        import time as _t
        now = _t.monotonic() if now is None else now
        hits = [t for t in self.hits.get(key, []) if now - t < window]
        if len(hits) >= limit:
            self.hits[key] = hits
            return False
        hits.append(now)
        self.hits[key] = hits
        if len(self.hits) > 5000:  # Speicher begrenzen
            self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < window}
        return True



def _saver_ack(svc, text: str) -> str | None:
    """Sparmodus: „Danke“/„Okay“ ohne KI beantworten – aber nie, wenn der Assistent gerade etwas gefragt hat."""
    from .llm import ack_reply
    reply = ack_reply(text)
    if reply is None:
        return None
    last = svc.store.history(1)
    if reply == "👍" and last and last[-1]["role"] == "model" and "?" in last[-1]["text"]:
        return None
    return reply

class Assistant:
    def __init__(self, svc: Services):
        self.svc = svc
        self.lock = asyncio.Lock()
        self.waiting = 0

    async def handle(self, text: str | None, attachments: list[dict] | None = None) -> str:
        svc = self.svc
        if not text and not attachments:
            return "Diese Art Nachricht kann ich leider noch nicht lesen 🙂 (Text, Sprachnachrichten, Fotos und PDFs gehen.)"
        cmd = (text or "").strip().lower()
        if svc.guest and cmd in ("/status", "status", "selbsttest", "/app", "app", "/kurzbefehle", "kurzbefehle",
                                 "/links", "/verbesserungen", "verbesserungen", "/fehler", "fehler", "/einladen",
                                 "einladen", "hilfe", "/hilfe", "help", "?"):
            return ("Ich bin dein persönlicher Assistent 🙂 Frag mich einfach etwas, lass dir etwas erklären, "
                    "trag To-dos ein („Morgen Mathe lernen“) oder lass dich erinnern („Erinnere mich um 18 Uhr …“).")
        if cmd in ("/einladen", "einladen") or cmd.startswith("/einladen "):
            note = text.strip()[len("/einladen"):].strip() if cmd.startswith("/einladen ") else ""
            code = webapp.create_invite(svc, note)
            link = f"{(svc.settings.base_url or '').rstrip('/')}/app/installieren?code={code}"
            return (f"🎟️ Einladungscode: *{code}*\nGilt {webapp.INVITE_DAYS} Tage und nur für ein Konto.\n"
                    f"📲 Link zum Weitergeben (Installation + Code): {link}\n"
                    "Ihre Daten sind komplett von deinen getrennt – du siehst nichts von ihr, sie nichts von dir. "
                    "Alle Konten siehst du in der App im Profil → Administrator.")
        if cmd in ("hilfe", "/hilfe", "help", "?"):
            return HELP
        if cmd in ("/status", "status", "selbsttest"):
            return format_status(await check_all(svc)) + "\n\n" + format_setup(setup_checks(svc))
        if cmd in ("/app", "app"):
            base = svc.settings.base_url
            if not base:
                return "⚠️ Dafür fehlt DOMAIN in der .env (einrichten.sh server)."
            return (f"📱 *Deine App „Your Personal Assistant“ (YPA):* {base}/app/\n\n"
                    "1. Link in *Safari* öffnen\n2. Teilen-Knopf → *Zum Home-Bildschirm*\n"
                    "3. App vom Home-Bildschirm öffnen → *Code anfordern* → Code von hier eingeben\n\n"
                    "In der App unter *Einrichtung* findest du alle Kurzbefehl-Anleitungen mit deinen Links.")
        if cmd in ("/kurzbefehle", "kurzbefehle", "/links"):
            return shortcut_links(svc)
        if cmd in ("/verbesserungen", "verbesserungen"):
            return improve.developer_list(svc)
        if cmd in ("/fehler", "fehler"):
            return errors.format_list(svc)
        now = svc.now()
        if text and not attachments:
            # Schnelle Antwort auf die Küchendienst-Frage, ohne KI
            if kitchen.awaiting_answer(svc, now):
                decision = kitchen.classify(text)
                if decision is not None:
                    return kitchen.answer(svc, now, decision)
            quick = (alarm.quick_answer(svc, text, now) or reminders.quick_answer(svc, text, now) or improve.quick_answer(svc, text, now)
                     or smart.mood_quick(svc, text, now) or await agent.email_quick(svc, text))
            if not quick:
                quick = (homework.quick_answer(svc, text) or await lights.quick_answer(svc, text)
                         or await alarm.school_quick(svc, text))
            if not quick:  # Uhrzeit/Datum brauchen keine KI; Danke/Okay im Sparmodus auch nicht (alle Konten)
                from .llm import clock_reply
                quick = clock_reply(text, now) or (_saver_ack(svc, text)
                                                   if getattr(svc.llm, "saving", lambda: False)() else None)
            if quick:
                return quick
        try:
            # Nutzerkonten: etwas kürzerer Gesprächsverlauf (alles bleibt gespeichert, Gemerktes kommt immer mit)
            history = svc.store.history(20 if svc.guest else 30)
            if attachments:
                reply = await svc.llm.chat(history, text or "", now, attachments)
            else:
                reply = await svc.llm.chat(history, text, now)
        except GeminiBusy:
            log.warning("Gemini überlastet")
            return BUSY
        except Exception:  # noqa: BLE001
            log.exception("Gemini-Fehler")
            return errors.FRIENDLY
        return reply

    async def _media(self, msg: dict) -> tuple[str | None, list[dict], bool, str | None]:
        """Lädt Sprachnachricht/Foto/PDF. Gibt (Text, Anhänge, war_sprache, Fehlertext) zurück."""
        svc, kind = self.svc, msg.get("type")
        if kind not in ("voice", "photo", "document") or not hasattr(svc.wa, "download"):
            return msg.get("text"), [], False, None
        try:
            data = await svc.wa.download(msg["file_id"])
        except Exception:  # noqa: BLE001
            log.exception("Datei-Download fehlgeschlagen")
            return None, [], False, "⚠️ Die Datei konnte nicht geladen werden – einen Moment, wir arbeiten schon daran. " + errors.FIX_NOTE
        if kind == "voice":
            try:
                spoken = await svc.llm.transcribe(data, msg.get("mime") or "audio/ogg")
            except Exception:  # noqa: BLE001
                log.exception("Transkription fehlgeschlagen")
                return None, [], True, errors.FRIENDLY
            if not spoken:
                return None, [], True, "🎤 Ich habe leider nichts verstanden – sag's nochmal?"
            return "🎤 " + spoken, [], True, None
        mime, name = msg.get("mime") or "image/jpeg", msg.get("file_name") or ""
        if mime.startswith("image/") or mime == "application/pdf" or mime.startswith(("video/", "audio/")):
            if len(data) > 19_000_000:
                return None, [], False, "⚠️ Die Datei ist zu groß (max. ca. 19 MB)."
            return msg.get("text"), [{"mime": mime, "data": data}], False, None
        kind = files.kind_of(mime, name)
        if not kind:
            return None, [], False, (f"⚠️ Mit dieser Dateiart ({name or mime}) kann ich noch nichts anfangen. Ich kann: "
                                     "Fotos, PDF, Word, PowerPoint, Excel, CSV, Text-/Code-Dateien, Audio und Video.")
        try:
            content = files.read_bytes(data, kind)
        except Exception:  # noqa: BLE001
            log.exception("Datei nicht lesbar")
            return None, [], False, "⚠️ Die Datei konnte nicht gelesen werden – einen Moment, wir arbeiten schon daran. " + errors.FIX_NOTE
        smart.ensure(svc)
        svc.store.insert("INSERT INTO documents(ts, title, text) VALUES(?, ?, ?)",
                         (svc.now().isoformat(), name or "Datei", content[:30000]))
        caption = msg.get("text") or "Schau dir die Datei an."
        return f"[📄 Datei „{name}“]\n{caption}\n\n--- Inhalt ---\n{content}", [], False, None

    async def process(self, msg: dict) -> None:
        async with self.lock:
            svc = self.svc
            await svc.wa.mark_read(msg["id"])
            text, attachments, was_voice, error = await self._media(msg)
            if error:
                await svc.wa.send(error)
                return
            reply = await self.handle(text, attachments)
            if attachments:
                m0 = attachments[0]["mime"]
                label = ("📄 PDF" if m0 == "application/pdf" else "🎬 Video" if m0.startswith("video/")
                         else "🎧 Audio" if m0.startswith("audio/") else "📸 Foto")
                svc.store.add_message("user", f"[{label} gesendet] {text or ''}".strip())
            elif text:
                if text.startswith("[📄 Datei") and len(text) > 1500:  # Verlauf schlank halten
                    text = text[:1500] + "\n… (ganzer Inhalt im Dokument-Archiv: search_documents)"
                svc.store.add_message("user", text)
            if reply == BUSY:
                if attachments:
                    await svc.wa.send("⏳ Google ist gerade überlastet. Schick mir die Datei bitte gleich nochmal.")
                    return
                await svc.wa.send(BUSY)
                asyncio.create_task(self.retry_later(text, was_voice))
                return
            reply = await send_reply(svc, reply)  # speichert die Antwort selbst im Verlauf
            if attachments:  # Dokument-Gedächtnis: im Hintergrund lesen & archivieren
                asyncio.create_task(smart.archive_document(svc, attachments[0], text))
            if voice.wants_voice(svc, was_voice):
                await voice.send_spoken(svc, reply)

    async def app_message(self, text: str, data: bytes | None, mime: str | None, name: str | None,
                          voice: bool, context: str = "", force: bool = False) -> dict:
        """Nachricht aus der Web-App (Text, Sprachaufnahme, Foto oder Datei). Antwort kommt direkt zurück."""
        svc = self.svc
        if self.waiting >= MAX_QUEUE and not force:
            # Schon viele Nachrichten in der Warteschlange: nichts wegwerfen, sondern später beantworten
            asyncio.create_task(self._answer_later(text, data, mime, name, voice, context))
            return {"reply": "", "queued": True, "buttons": [], "notice": QUEUED_NOTE}
        attachments: list[dict] = []
        label = None
        heard = None
        if data is not None and voice:
            try:
                audio, amime = await to_mp3(data, mime or "audio/mp4")
                spoken = await svc.llm.transcribe(audio, amime)
            except Exception:  # noqa: BLE001
                log.exception("App-Sprachnachricht nicht verstanden")
                return {"reply": errors.FRIENDLY, "buttons": []}
            if not spoken:
                return {"reply": "🎤 Ich habe leider nichts verstanden – sag's nochmal?", "buttons": []}
            text = "🎤 " + spoken
            heard = spoken
        elif data is not None:
            url = webapp.save_file(svc, data, name or "datei")
            if mime.startswith("image/") or mime == "application/pdf" or mime.startswith(("video/", "audio/")):
                attachments = [{"mime": mime, "data": data}]
                label = ("📄 PDF" if mime == "application/pdf" else "🎬 Video" if mime.startswith("video/")
                         else "🎧 Audio" if mime.startswith("audio/") else "📸 Foto")
            else:
                kind = files.kind_of(mime, name)
                if not kind:
                    return {"reply": f"⚠️ Mit dieser Dateiart ({name or mime}) kann ich noch nichts anfangen.",
                            "buttons": []}
                content = files.read_bytes(data, kind)
                smart.ensure(svc)
                from .premium import set_doc_file
                set_doc_file(svc, svc.store.insert("INSERT INTO documents(ts, title, text) VALUES(?, ?, ?)",
                                                   (svc.now().isoformat(), name or "Datei", content[:30000])), url)
                text = f"[📄 Datei „{name}“]\n{text or 'Schau dir die Datei an.'}\n\n--- Inhalt ---\n{content}"
            file_note = f"\n[[file:{url}|{name or 'datei'}]]"
        else:
            file_note, url = "", None
        self.waiting += 1
        try:
            await self.lock.acquire()
        finally:
            self.waiting -= 1
        try:
            before = (svc.store.get(alarm.KEY), svc.store.get(alarm.PREF_KEY))
            # Kontext (z. B. Einrichtungs-Anleitung) bekommt nur die KI, im Verlauf steht nur die Frage
            svc.mail_setup_hint = False
            svc.home_runs = []
            reply = await self.handle(f"{context}\n\n{text}" if context and text else text, attachments or None)
            if getattr(svc, "mail_setup_hint", False) and MAIL_SETUP not in reply:
                reply += "\n" + MAIL_SETUP  # App: blauer Link „E-Mail verbinden“ unter der Antwort
            for a in getattr(svc, "home_runs", None) or []:  # App: Knopf, der den Apple-Home-Kurzbefehl startet
                reply += f"\n[[home:{a['shortcut']}|{a['name']}]]"
            alarm_changed = before != (svc.store.get(alarm.KEY), svc.store.get(alarm.PREF_KEY))
            if label:
                svc.store.add_message("user", f"[{label} gesendet] {text or ''}".strip() + file_note)
            elif text:
                stored = text[:1500] + "\n… (ganzer Inhalt im Dokument-Archiv)" if text.startswith("[📄 Datei") \
                    and len(text) > 1500 else text
                svc.store.add_message("user", stored + (file_note if data is not None and not voice else ""))
            if reply == BUSY:
                reply = "⏳ Google ist gerade überlastet – schick es bitte gleich nochmal."
            buttons: list[str] = []
            m = BUTTONS_RE.search(reply)
            if m:
                buttons = [b.strip() for b in m.group(1).split("|") if b.strip()][:3]
                reply = reply[:m.start()].rstrip() or "👍"
            if not buttons:
                buttons = quick_buttons(reply)
            if alarm_changed and "/wecker" not in reply and svc.settings.base_url:
                # Wie in Telegram: Wecker sofort per Kurzbefehl „Wecker-Sync“ aufs iPhone bringen
                if "laden" not in reply.lower():
                    reply += "\n\n🔌 Der Wecker kommt automatisch aufs iPhone, sobald du dein Handy ans Laden hängst."
                reply += f"\n📲 Sofort aufs iPhone übertragen: {svc.settings.base_url}/wecker"
            svc.store.add_message("model", reply)
        finally:
            self.lock.release()
        if attachments:
            asyncio.create_task(smart.archive_document(svc, attachments[0], text, url))
        return {"reply": reply, "buttons": buttons, "alarm_sync": alarm_changed, "heard": heard}

    async def ask(self, text: str) -> str:
        """Für Siri: Frage beantworten und als vorlesbaren Text zurückgeben (nicht an Telegram schicken)."""
        svc = self.svc
        text = (text or "").strip()
        if not text:
            return "Ich habe nichts verstanden. Sag es bitte nochmal."
        async with self.lock:
            reply = await self.handle(text)
            svc.store.add_message("user", f"🗣️ (Siri) {text}")
            if reply == BUSY:
                return "Google ist gerade überlastet. Versuch es bitte gleich nochmal."
            m = BUTTONS_RE.search(reply)
            if m:
                reply = reply[:m.start()].rstrip()
            svc.store.add_message("model", reply)
        return speakable(reply)

    async def _answer_later(self, text, data, mime, name, voice, context) -> None:
        try:
            res = await self.app_message(text, data, mime, name, voice, context, force=True)
            if res.get("reply"):
                await webapp.push_all(self.svc, res["reply"])
        except Exception:  # noqa: BLE001
            log.exception("Nachgereichte Antwort fehlgeschlagen")

    async def retry_later(self, text: str, was_voice: bool, delays=(60, 120, 300)) -> None:
        """Wenn Google überlastet war: später automatisch nochmal versuchen und dann antworten."""
        svc = self.svc
        for delay in delays:
            await asyncio.sleep(delay)
            async with self.lock:
                history = [h for h in svc.store.history(30) if h["text"] != BUSY]
                if history and history[-1]["role"] == "user" and history[-1]["text"] == text:
                    history = history[:-1]
                try:
                    reply = await svc.llm.chat(history, text, svc.now())
                except GeminiBusy:
                    continue
                except Exception:  # noqa: BLE001
                    log.exception("Gemini-Fehler beim Wiederholen")
                    reply = errors.FRIENDLY
                reply = await send_reply(svc, reply)
                if voice.wants_voice(svc, was_voice):
                    await voice.send_spoken(svc, reply)
                return
        await svc.wa.send("😕 Google ist immer noch überlastet – frag mich bitte später nochmal.")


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


def shortcut_links(svc: Services) -> str:
    """Die Adressen für die iPhone-Kurzbefehle zum Kopieren (nur im eigenen Chat)."""
    base, tok = svc.settings.base_url, svc.settings.focus_token
    if not base or not tok:
        return "⚠️ Dafür fehlen DOMAIN oder FOCUS_TOKEN in der .env (einrichten.sh server)."
    return ("📲 *Adressen für deine iPhone-Kurzbefehle* (lange drücken → Kopieren). Nicht weitergeben!\n\n"
            f"⏰ Wecker-Sync:\n`{base}/api/alarm?token={tok}`\n\n"
            f"🔕 Fokus-An / Fokus-Aus (gleicher Link):\n`{base}/api/focus/state?token={tok}`\n\n"
            f"🏠 Zuhause angekommen:\n`{base}/api/arrived?token={tok}`\n\n"
            f"🚪 Zuhause verlassen (Licht aus):\n`{base}/api/left?token={tok}`\n\n"
            f"🗣️ Siri-Assistent:\n`{base}/api/ask?token={tok}`\n\n"
            f"📝 HA-Notiz-Sync:\n`{base}/api/notes?token={tok}`\n\n"
            f"📱 Bildschirmzeit – App geöffnet (App-Namen anhängen):\n`{base}/api/screen?token={tok}&e=auf&app=`\n\n"
            f"📱 Bildschirmzeit – App geschlossen:\n`{base}/api/screen?token={tok}&e=zu&app=`\n\n"
            f"🕗 Uhrzeiten für die Nicht-stören-Automationen (im Browser öffnen):\n`{base}/api/focus/times?token={tok}`")


async def welcome_home(svc: Services) -> None:
    now = svc.now()
    lamp = ""
    if svc.govee.configured and (now.hour >= 16 or now.hour < 7):
        try:
            await lights.apply_scene(svc, "chillen")
            lamp = " Licht ist an 💡"
        except Exception:  # noqa: BLE001
            log.exception("Licht beim Heimkommen fehlgeschlagen")
    lines = [f"🏠 Willkommen zuhause!{lamp}"]
    todos = [t for t in svc.store.open_todos() if t.get("remind_date") and t["remind_date"] <= now.date().isoformat()]
    if todos:
        lines.append("\n✅ *Heute noch offen:*")
        lines += [f"• {t['text']}" for t in todos[:8]]
    try:
        events = await svc.calendar.list_events(now, now + timedelta(hours=8)) if svc.calendar.configured else []
        timed = [e for e in events if not e["all_day"]]
        if timed:
            lines.append(f"\n📅 Nächster Termin: *{timed[0]['summary']}* um {timed[0]['start']:%H:%M}")
    except Exception:  # noqa: BLE001
        pass
    if len(lines) == 1:
        lines.append("Nichts offen – genieß den Feierabend 😎")
    await svc.wa.send("\n".join(lines))


async def leave_home(svc: Services) -> None:
    """Haus verlassen: alle Lampen aus und kurz Bescheid geben."""
    if not svc.govee.configured:
        return
    svc.store.set("lights_off_at", None)
    try:
        lamps = await svc.govee.control(None, False)
    except Exception as e:  # noqa: BLE001
        log.exception("Licht beim Verlassen fehlgeschlagen")
        await svc.wa.send(f"🚪 Du bist los – aber das Licht ging nicht aus: {e}\nSchreib „Licht aus“, um es nochmal zu versuchen.")
        return
    await svc.wa.send(f"🚪 Tschüss! Alle Lichter sind aus ({len(lamps)}).")


def create_app(svc: Services | None = None, start_scheduler: bool = True) -> FastAPI:
    svc = svc or build_services(settings)
    if svc.llm is None:
        svc.llm = Gemini(svc.settings.gemini_api_key, svc.settings.gemini_model, ToolRunner(svc),
                         tts_model=svc.settings.gemini_tts_model, pro_model=svc.settings.gemini_pro_model)
        svc.llm.image_model = svc.settings.gemini_image_model
    if not isinstance(svc.wa, webapp.TeeMessenger):
        svc.wa = webapp.TeeMessenger(svc.wa, svc)
    assistant = Assistant(svc)
    errors.install(svc)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        sch = None
        if start_scheduler:
            from . import watchdog
            watchdog.start()  # hängt die App, startet Docker sie neu
            sch = setup_scheduler(svc)
            sch.start()
            log.info("Zeitplan gestartet: %s", [j.id for j in sch.get_jobs()])
            if isinstance(getattr(svc.wa, "_inner", svc.wa), Telegram) and svc.settings.base_url and svc.settings.telegram_webhook_secret:
                try:
                    await svc.wa.set_webhook(f"{svc.settings.base_url}/telegram/webhook",
                                             svc.settings.telegram_webhook_secret)
                except Exception:  # noqa: BLE001
                    log.exception("Telegram-Webhook konnte nicht gesetzt werden")
            note = improve.read_update_note(svc)
            if note:
                try:
                    await svc.wa.send(note)
                except Exception:  # noqa: BLE001
                    log.exception("Update-Hinweis konnte nicht gesendet werden")
        yield
        if sch:
            sch.shutdown(wait=False)

    app = FastAPI(title="Persönlicher Assistent", lifespan=lifespan)
    seed_memories(svc)
    app.state.svc = svc
    app.state.assistant = assistant

    limiter = RateLimiter()

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        errors.record(svc, f"HTTP {request.method} {request.url.path}", exc)
        return JSONResponse({"detail": errors.FRIENDLY}, status_code=500)

    from . import updates
    from .webapp import WEB_DIR
    APP_VERSION = updates.app_version(WEB_DIR)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        """Schutz vor Überlastung: zu große Anfragen und zu viele Anfragen pro Minute abweisen."""
        size = request.headers.get("content-length")
        if size and size.isdigit() and int(size) > MAX_BODY:
            return JSONResponse({"detail": "Datei zu groß (max. 20 MB)"}, status_code=413)
        path = request.url.path
        if not path.startswith(("/webhook", "/health", "/app/ypa-", "/app/icon-")):
            # Port 8000 ist nur über Caddy erreichbar → X-Forwarded-For ist vertrauenswürdig
            fwd = request.headers.get("x-forwarded-for", "")
            ip = fwd.split(",")[0].strip() or (request.client.host if request.client else "?")
            kind = "ki" if path in ("/app/api/chat", "/api/ask") else "api"
            if not limiter.allow(f"{kind}:{ip}", *LIMITS[kind]):
                return JSONResponse({"detail": "Zu viele Anfragen – bitte kurz warten."}, status_code=429,
                                    headers={"Retry-After": "30"})
        resp = await call_next(request)
        if path.startswith("/app/api/"):
            resp.headers["X-YPA-Load"] = load.level()  # die App zeigt dann „Server gerade ausgelastet“
            # Update läuft -> alle Konten sehen das drehende Logo; neue Version -> die App lädt sich selbst neu
            resp.headers["X-YPA-Update"] = "1" if updates.state(svc.settings.data_dir)["updating"] else "0"
            resp.headers["X-YPA-Version"] = APP_VERSION
        return resp

    @app.get("/health")
    async def health():
        try:
            svc.store.query("SELECT 1")
        except Exception:  # noqa: BLE001
            return JSONResponse({"ok": False, "db": False}, status_code=503)
        return {"ok": True}

    @app.get("/datenschutz", response_class=HTMLResponse)
    async def datenschutz():
        from . import legal
        return legal.datenschutz(svc)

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
        if not isinstance(getattr(svc.wa, "_inner", svc.wa), Telegram):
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

    def _check_token(token: str, shortcut: str | None = None) -> None:
        if not svc.settings.focus_token or not hmac.compare_digest(token, svc.settings.focus_token):
            raise HTTPException(403, "Falscher Token")
        if shortcut:  # merken, dass der iPhone-Kurzbefehl funktioniert (für /status)
            svc.store.set(f"shortcut_seen:{shortcut}", svc.now().isoformat(timespec="minutes"))

    def _auth(token: str, shortcut: str):
        """Kurzbefehl-Link: Besitzer-Token ODER der eigene Link eines App-Kontos (nur Wecker, Bildschirmzeit, Siri,
        und nur, wenn das Konto die Funktion freigeschaltet hat). Gibt (Dienste, Assistent) DIESES Kontos zurück."""
        if svc.settings.focus_token and token and hmac.compare_digest(token, svc.settings.focus_token):
            _check_token(token, shortcut)
            return svc, assistant
        from .tenants import SHORTCUT_FEATURES, enabled
        uid = webapp.token_user(svc, token) if svc.tenants is not None else None
        if uid and shortcut in SHORTCUT_FEATURES:
            gsvc, gassistant = svc.tenants.get(uid)
            # Nicht stören braucht keine Freischaltung: ist es in YPA aus, antwortet der Link einfach „aus“
            if gsvc.guest and (shortcut == "fokus" or SHORTCUT_FEATURES[shortcut] in enabled(gsvc)):
                gsvc.store.set(f"shortcut_seen:{shortcut}", gsvc.now().isoformat(timespec="minutes"))
                return gsvc, gassistant
        raise HTTPException(403, "Falscher Token")

    @app.get("/api/focus")
    async def focus(token: str = ""):
        _check_token(token)
        return await focus_state(svc)

    @app.get("/api/focus/state", response_class=PlainTextResponse)
    async def focus_plain(token: str = ""):
        """Für den iPhone-Kurzbefehl: liefert nur 'an' oder 'aus'."""
        fsvc, _ = _auth(token, "fokus")  # Admin-Token oder eigener Link eines App-Kontos
        return "an" if (await focus_state(fsvc))["dnd"] else "aus"

    @app.get("/api/arrived", response_class=PlainTextResponse)
    async def arrived(background: BackgroundTasks, token: str = ""):
        """Für die iPhone-Automation „Wenn ich zuhause ankomme“: Licht an + Begrüßung mit offenen Sachen."""
        _check_token(token, "zuhause")
        background.add_task(welcome_home, svc)
        return "ok"

    @app.get("/api/left", response_class=PlainTextResponse)
    async def left_home(background: BackgroundTasks, token: str = ""):
        """Für die iPhone-Automation „Wenn ich mein Zuhause verlasse“: alle Lichter aus."""
        _check_token(token, "verlassen")
        background.add_task(leave_home, svc)
        return "ok"

    async def _body_text(request: Request) -> str:
        raw = await request.body()
        ctype = request.headers.get("content-type", "")
        if "json" in ctype:
            try:
                data = await request.json()
                if isinstance(data, dict):
                    v = data.get("text") or data.get("q") or data.get("notiz") or ""
                    return v if isinstance(v, str) else str(v)
                return str(data)
            except Exception:  # noqa: BLE001
                pass
        if "form" in ctype:
            form = await request.form()
            return str(form.get("text") or form.get("q") or "")
        return raw.decode("utf-8", "replace")

    @app.api_route("/api/ask", methods=["GET", "POST"], response_class=PlainTextResponse)
    async def siri_ask(request: Request, token: str = "", q: str = ""):
        """Für den Siri-Kurzbefehl „Assistent“: Frage rein, vorlesbare Antwort raus."""
        asvc, asst = _auth(token, "siri")
        text = q or (await _body_text(request) if request.method == "POST" else "")
        if not text.strip() and request.headers.get("text"):
            # Häufiger Fehler im Kurzbefehl: Feld „text“ unter „Header“ statt im JSON-Hauptteil
            raw = request.headers["text"]
            try:
                text = raw.encode("latin-1").decode("utf-8")
            except (UnicodeEncodeError, UnicodeDecodeError):
                text = raw
        if asvc.guest and not svc.tenants.allow_message(asvc):
            from .tenants import LOCK_MSG, premium_locked
            if premium_locked(svc, asvc):
                return LOCK_MSG
            return "Für heute ist dein Nachrichten-Limit erreicht – morgen geht's weiter."
        answer = await asst.ask(text)
        if asvc.guest:
            svc.tenants.refund(asvc, getattr(asvc.llm, "last_tools", []))
        return answer

    @app.post("/api/notes", response_class=PlainTextResponse)
    async def notes_sync(request: Request, background: BackgroundTasks, token: str = ""):
        """Für den Kurzbefehl „HA-Sync“: Inhalt der Notiz „HA“ abgleichen."""
        _check_token(token, "ha")
        text = await _body_text(request)
        res = await homework.sync(svc, text)
        msg = homework.added_message(res)
        if msg:
            background.add_task(svc.wa.send, msg)
        return f"ok: {len(res['homework'])} Hausaufgaben, {len(res['todos'])} To-dos"

    @app.get("/api/alarm", response_class=PlainTextResponse)
    async def alarm_time(token: str = ""):
        """Für den Kurzbefehl „Wecker-Sync“: nächste Weckzeit als 'HH:MM' oder 'aus'."""
        asvc, _ = _auth(token, "wecker")
        nxt = await alarm.next_alarm(asvc)
        return f"{nxt[0]:%H:%M}" if nxt else "aus"

    @app.api_route("/api/screen", methods=["GET", "POST"], response_class=PlainTextResponse)
    async def screen_event(token: str = "", app: str = "", e: str = "auf"):
        """Für die Bildschirmzeit-Automationen: App geöffnet (e=auf) oder geschlossen (e=zu)."""
        asvc, _ = _auth(token, "screen")
        return screentime.event(asvc, app, "open" if e.lower() in ("auf", "open", "an", "start") else "close")

    @app.get("/p/{slug}")
    async def own_page(slug: str):
        """Vom Assistenten gebaute Webseiten/Mini-Apps (Link mit zufälligem Namen)."""
        html = agent.read_page(svc, slug)
        if html is None:
            raise HTTPException(404, "Seite nicht gefunden")
        return HTMLResponse(html, headers={
            "Content-Security-Policy": "default-src 'self' 'unsafe-inline' data: blob:; connect-src 'none'",
            "X-Robots-Tag": "noindex"})

    @app.get("/anruf")
    async def call_page(token: str = ""):
        """Live-Sprachgespräch im Browser (Link aus dem Chat: „Ruf mich an“)."""
        _check_token(token, "anruf")
        return HTMLResponse(live.PAGE)

    @app.websocket("/api/live")
    async def call_socket(ws: WebSocket, token: str = ""):
        if not svc.settings.focus_token or not hmac.compare_digest(token, svc.settings.focus_token):
            await ws.close(code=1008)
            return
        await live.bridge(ws, svc)

    @app.get("/wecker")
    async def alarm_sync_now():
        """Link aus dem Chat: öffnet auf dem iPhone den Kurzbefehl und stellt den Wecker sofort."""
        return RedirectResponse("shortcuts://run-shortcut?name=Wecker-Sync", status_code=302)

    @app.get("/api/focus/times")
    async def focus_times(token: str = ""):
        """Zeigt, für welche Uhrzeiten du iPhone-Automationen anlegen solltest."""
        _check_token(token)
        return await focus_switch_times(svc)

    def guest_saver() -> bool:
        return bool(svc.store.get(webapp.SAVER_KEY, True))

    def tool_stat(group: str | None) -> None:
        """Zähler für die Werkzeugauswahl (Admin sieht, welche Gruppen die KI nachfordern musste)."""
        st = svc.store.get("tool_stats") or {"routed": 0, "misses": {}}
        if group is None:
            st["routed"] = st.get("routed", 0) + 1
        else:
            st.setdefault("misses", {})[group] = st["misses"].get(group, 0) + 1
        svc.store.set("tool_stats", st)

    def make_llm(gsvc: Services):
        # Nutzerkonten: immer das schnelle, sparsame Modell (auch für Hintergrund-Aufgaben)
        pro = svc.settings.gemini_model if gsvc.guest else svc.settings.gemini_pro_model
        llm = Gemini(svc.settings.gemini_api_key, svc.settings.gemini_model, ToolRunner(gsvc),
                     tts_model=svc.settings.gemini_tts_model, pro_model=pro)
        llm.image_model = svc.settings.gemini_image_model
        if gsvc.guest:  # Premium und Pro: kein Tageslimit, starkes Modell für schwierige Aufgaben
            from .tenants import tier
            llm.saver = guest_saver  # Sparmodus für alle Stufen; Tageslimits bleiben je Stufe
            llm.level = lambda: {"premium": "voll", "pro": "mittel"}.get(tier(svc, gsvc), "spar")
            llm.usage_hook = lambda model, usage: aicost.record(
                svc.store, svc.now().strftime("%Y-%m"), tier(svc, gsvc), str(gsvc.settings.data_dir), model, usage)
            llm.pro_pick = lambda: svc.settings.gemini_pro_model if tier(svc, gsvc) != "free" else None
            llm.light = lambda: svc.tenants is not None and svc.tenants.light_mode(gsvc)
            llm.route_hook = lambda: tool_stat(None)
            llm.miss_hook = tool_stat
        return llm

    if hasattr(svc.llm, "saver") and svc.llm.saver is None:  # Admin: gleiche Sparmaßnahmen, kein Limit
        svc.llm.saver = guest_saver
        svc.llm.level = lambda: "mittel"
        svc.llm.usage_hook = lambda model, usage: aicost.record(
            svc.store, svc.now().strftime("%Y-%m"), "admin", "admin", model, usage)
        svc.llm.route_hook = lambda: tool_stat(None)
        svc.llm.miss_hook = tool_stat
    if svc.tenants is None:
        Tenants(svc, assistant, make_llm, Assistant)
    webapp.mount(app, svc, assistant)
    return app

