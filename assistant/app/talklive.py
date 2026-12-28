"""Gesprächsmodus in Echtzeit (Premium): App <-> Server <-> Gemini Live.

Statt „aufnehmen → abschreiben → antworten → vorlesen“ nacheinander wird die Stimme laufend gestreamt:
Gemini erkennt selbst, wann man fertig ist, und antwortet sofort mit Stimme (meist unter 1–2 Sekunden).
Man kann YPA unterbrechen, und lange Gespräche gehen weiter (Sitzung wird bei Bedarf nahtlos erneuert).

Protokoll zur App (JSON-Text; Ton mit ?bin=1 als Bytes – ein Drittel kleiner, kein JSON/base64 in der App):
  App -> Server: Bytes = PCM 16 kHz, 16 Bit (alle 40 ms) – oder alt: {"a": "<PCM base64>"}  ·  {"end": 1}
  Server -> App: {"ready": 1} · Bytes = PCM 24 kHz (bin=1) bzw. {"audio": "<PCM base64>"} · {"interrupted": 1} · {"turn": 1}
                 {"you": "…"} (Gesagtes) · {"ypa": "…"} (Antwort als Text) · {"busy": 1} (YPA erledigt etwas)
                 {"error": "…"}
Jede Runde landet als Text im Gesprächs-Chat (Verlauf → Gespräche), damit YPA sich später erinnert.
Werkzeuge (To-dos, Termine, Wetter …): Gemini ruft die Funktion „ypa“ auf, die den normalen Assistenten fragt.
"""
from __future__ import annotations

import array
import asyncio
import base64
import json
import logging
import time

log = logging.getLogger(__name__)

LIVE_URL = ("wss://generativelanguage.googleapis.com/ws/"
            "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent")
DAY_LIMIT_MIN = 90          # Minuten Gespräch pro Tag (Nutzerkonten, Kostenbremse) – der Admin hat keins
MAX_RECONNECT = 6           # so oft wird eine lange Sitzung nahtlos erneuert
READY_TIMEOUT = 8

TOOL = {"functionDeclarations": [{
    "name": "ypa",
    "description": ("Erledigt etwas mit YPAs normalen Funktionen oder holt aktuelle Infos: To-dos, Erinnerungen, "
                    "Termine/Kalender, Stundenplan, Hausaufgaben, Listen, Wetter, Bus & Bahn, Licht, Notizen, "
                    "Websuche. Gib den Wunsch als vollständigen Satz weiter."),
    "parameters": {"type": "OBJECT", "properties": {"auftrag": {"type": "STRING", "description": "Was YPA tun oder herausfinden soll"}},
                   "required": ["auftrag"]}}]}


def _loud(pcm: bytes | str, level: int = 700) -> bool:
    """Ist in diesem Stück Mikrofon-Ton Stimme drin? (mittlere Lautstärke, sehr billig). pcm: Bytes oder base64."""
    try:
        raw = base64.b64decode(pcm) if isinstance(pcm, str) else pcm
        a = array.array("h", raw[:len(raw) & ~1])
    except Exception:  # noqa: BLE001
        return False
    return bool(a) and sum(abs(x) for x in a[::4]) / len(a[::4]) > level


def _day_key(svc) -> str:
    return f"talk_live_secs:{svc.now().date().isoformat()}"


def minutes_left(svc) -> float:
    if not getattr(svc, "guest", False):
        return 10_000
    return DAY_LIMIT_MIN - (svc.store.get(_day_key(svc)) or 0) / 60


def _add_secs(svc, secs: float) -> None:
    if getattr(svc, "guest", False) and secs > 0:
        k = _day_key(svc)
        svc.store.set(k, int((svc.store.get(k) or 0) + secs))


INTERNET = {
    "name": "internet",
    "description": ("Sucht aktuell im Internet (Google) – für Nachrichten, Ereignisse, Sport, Preise, Öffnungszeiten, "
                    "Fakten, Geschichte und alles, was du nicht sicher weißt. Lieber einmal suchen als raten."),
    "parameters": {"type": "OBJECT", "properties": {"frage": {"type": "STRING", "description": "Suchfrage als ganzer Satz"}},
                   "required": ["frage"]}}
GOOGLE = {"google_search": {}}  # Googles eigene Suche direkt im Live-Gespräch (schnell, ohne Umweg)


def tools(native: bool) -> list:
    """Mit Google-Suche direkt im Gespräch; kennt das Modell sie nicht, die eigene Suchfunktion „internet“."""
    if native:
        return [TOOL, GOOGLE]
    return [{"functionDeclarations": [INTERNET] + TOOL["functionDeclarations"]}]

async def context_block(svc) -> str:
    """Was YPA im Gespräch sofort wissen soll (ohne erst nachzuschauen): Termine der letzten 14 und nächsten
    45 Tage, offene To-dos und Hausaufgaben, die letzten Nachrichten im Hauptchat. Wird 5 Minuten gemerkt."""
    hit = getattr(svc, "_talk_ctx", None)
    if hit and time.monotonic() - hit[0] < 300:
        return hit[1]
    from datetime import timedelta

    from .integrations.icloud_calendar import format_event
    parts, now = [], svc.now()
    try:
        evs = await asyncio.wait_for(svc.calendar.list_events(now - timedelta(days=14), now + timedelta(days=45)), 3)
        past = [format_event(e) for e in evs if e["start"] < now][-15:]
        fut = [format_event(e) for e in evs if e["start"] >= now][:40]
        if past:
            parts.append("Meine Termine der letzten zwei Wochen:\n" + "\n".join(f"- {t}" for t in past))
        if fut:
            parts.append("Meine kommenden Termine:\n" + "\n".join(f"- {t}" for t in fut))
    except Exception:  # noqa: BLE001 – Kalender nicht eingerichtet oder langsam
        pass
    try:
        todos = svc.store.open_todos()[:30]
        if todos:
            parts.append("Meine offenen To-dos/Hausaufgaben:\n" + "\n".join(
                f"- {t['text']}" + (f" (bis {t['due']})" if t.get("due") else "") for t in todos))
    except Exception:  # noqa: BLE001
        pass
    try:
        main = svc.store.main_chat()
        rows = svc.store.query("SELECT role, text FROM messages WHERE chat = ? ORDER BY id DESC LIMIT 10", (main,))
        if rows:
            parts.append("Zuletzt im Chat:\n" + "\n".join(
                f"{'Ich' if r['role'] == 'user' else 'Du'}: {r['text'][:200]}" for r in reversed(rows)))
    except Exception:  # noqa: BLE001
        pass
    text = "\n\n".join(parts)[:8000]
    svc._talk_ctx = (time.monotonic(), text)
    return text


def system_prompt(svc, chat: int, ctx: str = "") -> str:
    from .llm import memory_block, persona_block
    now = svc.now()
    hist = []
    try:
        rows = svc.store.query("SELECT role, text FROM messages WHERE chat = ? ORDER BY id DESC LIMIT 12", (chat,))
        hist = [f"{'Ich' if r['role'] == 'user' else 'Du'}: {r['text'][:300]}" for r in reversed(rows)]
    except Exception:  # noqa: BLE001
        pass
    about = ""
    try:
        from . import about as _about
        about = _about.summary(svc)
    except Exception:  # noqa: BLE001
        pass
    return ("Du bist YPA, mein persönlicher Assistent, und wir reden gerade miteinander (Sprachgespräch). "
            "Sprich natürlich, freundlich und locker auf Deutsch, wie ein guter Freund. Kein Markdown, keine "
            "Aufzählungszeichen. Kurze Fragen beantwortest du kurz; wenn ich etwas ausführlich wissen will oder "
            "wir länger über ein Thema reden, darfst du auch länger und ausführlich antworten. "
            "Wenn ich etwas erledigt haben will (To-do, Erinnerung, Termin, Liste, Licht …) oder aktuelle Infos "
            "brauche (Wetter, Stundenplan, Bahn, Termine außerhalb der Liste unten), rufe die Funktion „ypa“ auf. "
            "Für alles aus der Welt – Nachrichten, Ereignisse (auch vergangene), Sport, Preise, Fakten, was demnächst "
            "ansteht – such mit der Google-Suche (Werkzeug Google-Suche bzw. Funktion „internet“), statt zu raten oder "
            "zu sagen, dass du es nicht weißt. Sag kurz „Moment, ich schau nach“, bevor du suchst. "
            "Erfinde nie, dass du etwas erledigt hast, und erfinde keine Fakten.\n"
            f"Jetzt ist {now:%A, %d.%m.%Y, %H:%M} Uhr.\n"
            + (f"Über mich: {about}\n" if about else "")
            + persona_block(svc.store.get("persona")) + "\n" + memory_block(svc.store.memories())
            + ("\n\n" + ctx if ctx else "")
            + ("\n\nUnser Gespräch bisher:\n" + "\n".join(hist) if hist else ""))


async def find_model(svc) -> str:
    from . import live
    return await live.find_live_model(svc)


async def web(svc, frage: str) -> str:
    """Schnelle Internetsuche (Google-Suche über Gemini, sonst Wikipedia/News) – ohne den ganzen Assistenten."""
    from . import load
    t0 = time.monotonic()
    try:
        async with load.guest_slot(svc):
            res = await asyncio.wait_for(svc.llm.search(frage), 25)
    except Exception as e:  # noqa: BLE001
        log.warning("Gespräch: Suche fehlgeschlagen: %s", str(e)[:120])
        return "Die Suche hat gerade nicht geklappt."
    log.info("Gespräch (live): eigene Suche %.1fs, %s", time.monotonic() - t0,
             res.get("quelle") or f"Google, {len(res.get('sources') or [])} Quellen")
    return str(res.get("answer") or "Nichts gefunden.")[:2500]


async def run_tool(svc, auftrag: str) -> str:
    """Normalen Assistenten (mit allen Werkzeugen) fragen – Ergebnis als kurzer Text für die Stimme."""
    from . import load, voice
    try:
        async with load.guest_slot(svc):
            reply = await asyncio.wait_for(svc.llm.chat([], auftrag, svc.now()), 45)
    except Exception as e:  # noqa: BLE001
        log.warning("Gespräch: Werkzeug fehlgeschlagen: %s", str(e)[:120])
        return "Das hat gerade nicht geklappt."
    return voice.speakable(reply or "Erledigt.")[:1500]


async def bridge(ws, svc, chat: int, key: str, connect=None, binary: bool = False) -> None:
    """Verbindung halten, bis die App auflegt. connect: für Tests austauschbar (websockets.connect).
    binary: Ton zur App als Bytes schicken (neue App-Versionen)."""
    if connect is None:
        import websockets
        connect = websockets.connect
    model = await find_model(svc)
    queue: asyncio.Queue = asyncio.Queue(maxsize=200)
    closed = asyncio.Event()
    t_start = time.monotonic()

    async def from_app():
        try:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if raw := msg.get("bytes"):
                    pcm, a = raw, None
                else:
                    m = json.loads(msg.get("text") or "{}")
                    if m.get("end"):
                        break
                    if not m.get("a"):
                        continue
                    pcm, a = None, m["a"]
                if queue.full():
                    queue.get_nowait()
                queue.put_nowait(a or base64.b64encode(pcm).decode())
                if _loud(pcm if pcm is not None else a):  # nur echte Stimme zählt für die Messung, nicht Stille
                    t_last_in[0] = time.monotonic()
        except Exception:  # noqa: BLE001 – App weg
            pass
        closed.set()

    async def send_app(obj: dict):
        try:
            await ws.send_text(json.dumps(obj))
        except Exception:  # noqa: BLE001
            closed.set()

    async def send_audio(b64: str):
        if not binary:
            return await send_app({"audio": b64})
        try:
            await ws.send_bytes(base64.b64decode(b64))
        except Exception:  # noqa: BLE001
            closed.set()

    you, ypa = [], []
    t_you = None  # wann zuletzt etwas vom Nutzer kam (für die Zeitmessung)
    t_last_in = [None]  # Zeitpunkt des letzten Tons aus der App (Messung: Antwortzeit)
    times: list[float] = []

    def flush():
        a, b = "".join(you).strip(), "".join(ypa).strip()
        if a:
            svc.store.add_message("user", "🎤 " + a[:3000], chat)
        if b:
            svc.store.add_message("model", b[:4000], chat)
        you.clear()
        ypa.clear()

    reader = asyncio.create_task(from_app())
    ctx = await context_block(svc)
    handle, sent_ready, tries, native = None, False, 0, True
    try:
        while not closed.is_set() and tries <= MAX_RECONNECT:
            tries += 1
            setup = {"setup": {
                "model": f"models/{model}",
                "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                    "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": svc.settings.gemini_tts_voice}}}},
                "systemInstruction": {"parts": [{"text": system_prompt(svc, chat, ctx)}]},
                "tools": tools(native),
                "inputAudioTranscription": {}, "outputAudioTranscription": {},
                "contextWindowCompression": {"slidingWindow": {}},
                "sessionResumption": {"handle": handle} if handle else {},
            }}
            go_away = False
            async with connect(f"{LIVE_URL}?key={key}", max_size=None, open_timeout=READY_TIMEOUT) as g:
                await g.send(json.dumps(setup))

                async def to_google():
                    while not closed.is_set():
                        try:
                            a = await asyncio.wait_for(queue.get(), 0.5)
                        except asyncio.TimeoutError:
                            continue
                        await g.send(json.dumps({"realtimeInput": {"audio": {"data": a, "mimeType": "audio/pcm;rate=16000"}}}))

                async def from_google():
                    nonlocal handle, sent_ready, go_away, t_you
                    first_audio = True
                    async for raw in g:
                        msg = json.loads(raw.decode() if isinstance(raw, bytes) else raw)
                        if "setupComplete" in msg and not sent_ready:
                            sent_ready = True
                            await send_app({"ready": 1, "minutes": round(minutes_left(svc))})
                        if (u := msg.get("sessionResumptionUpdate")) and u.get("resumable") and u.get("newHandle"):
                            handle = u["newHandle"]
                        if "goAway" in msg:
                            go_away = True
                            return
                        if tc := msg.get("toolCall"):
                            await send_app({"busy": 1})
                            res = []
                            for fc in tc.get("functionCalls") or []:
                                args = fc.get("args") or {}
                                if fc.get("name") == "internet":
                                    text = await web(svc, str(args.get("frage") or ""))
                                else:
                                    text = await run_tool(svc, str(args.get("auftrag") or ""))
                                res.append({"id": fc.get("id"), "name": fc.get("name"), "response": {"ergebnis": text}})
                            await g.send(json.dumps({"toolResponse": {"functionResponses": res}}))
                            continue
                        sc = msg.get("serverContent") or {}
                        if sc.get("groundingMetadata"):
                            log.info("Gespräch (live): Google-Suche benutzt")
                        if t := (sc.get("inputTranscription") or {}).get("text"):
                            you.append(t)
                            t_you = time.monotonic()
                            await send_app({"you": t})
                        if t := (sc.get("outputTranscription") or {}).get("text"):
                            ypa.append(t)
                            await send_app({"ypa": t})
                        if sc.get("interrupted"):
                            await send_app({"interrupted": 1})
                        for p in (sc.get("modelTurn") or {}).get("parts") or []:
                            if (d := p.get("inlineData")) and d.get("data"):
                                if first_audio and t_last_in[0]:
                                    dt = time.monotonic() - t_last_in[0]
                                    times.append(round(dt, 2))
                                    log.info("Gespräch (live): Antwort-Stimme %.2fs nach dem letzten Ton", dt)
                                first_audio = False
                                await send_audio(d["data"])
                        if sc.get("turnComplete"):
                            first_audio = True
                            flush()
                            await send_app({"turn": 1})
                            if minutes_left(svc) - (time.monotonic() - t_start) / 60 <= 0:
                                await send_app({"error": "Für heute ist das Gesprächs-Kontingent aufgebraucht – morgen geht es weiter."})
                                closed.set()
                                return

                tasks = [asyncio.create_task(to_google()), asyncio.create_task(from_google()),
                         asyncio.create_task(closed.wait())]
                done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for t in pending:
                    t.cancel()
                for t in done:
                    if not t.cancelled() and t.exception():
                        log.warning("Gespräch (live): %s", str(t.exception())[:200])
            if closed.is_set():
                break
            if native and not sent_ready:
                log.warning("Gespräch (live): Google-Suche im Gespräch nicht angenommen – nutze eigene Suche")
                native = False
                continue
            if not (go_away and handle) and not handle:
                await send_app({"error": "Die Verbindung zu Google ist abgebrochen."})
                break
            # Google beendet die Sitzung (Zeitlimit) -> mit dem Merker nahtlos weiter
    except Exception as e:  # noqa: BLE001
        log.warning("Gespräch (live) fehlgeschlagen: %s", str(e)[:200])
        from . import load
        load.note("Live-Gespräch: Verbindung zu Google fehlgeschlagen")
        if not sent_ready:
            await send_app({"error": "Live geht gerade nicht."})
    finally:
        flush()
        _add_secs(svc, time.monotonic() - t_start)
        reader.cancel()
        try:
            await ws.close()
        except Exception:  # noqa: BLE001
            pass
