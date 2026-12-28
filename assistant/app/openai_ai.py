"""OpenAI (GPT-5 mini) als KI-Anbieter – umschaltbar im Admin-Konto.

Warum: Gemini erlaubt laut Bedingungen keine Apps, die von unter 18-Jährigen genutzt werden. OpenAI erlaubt das
mit zusätzlichen Schutzmaßnahmen.

Aufbau: Die App spricht intern weiter das Gemini-Format. Ist OpenAI eingeschaltet, übersetzt `generate()` jede
Anfrage ins OpenAI-Format (Chat Completions) und die Antwort zurück. So laufen Chat, Werkzeuge, Fotos, PDFs und
alle Hintergrund-Aufgaben ohne weiteren Umbau über OpenAI. Ist OpenAI an, geht KEINE Anfrage mehr an Google.

Schutz des Schlüssels:
- verschlüsselt gespeichert (Schlüssel des Besitzers, wie PayPal), nur im Arbeitsspeicher entschlüsselt;
- wird nie an den Browser zurückgegeben (nur „hinterlegt“ und die letzten 4 Zeichen);
- Ändern nur im Besitzer-Konto UND mit erneuter Passwort-Eingabe; jede Änderung meldet die App per Telegram;
- wird nur an die feste Adresse https://api.openai.com geschickt, nie in Protokolle oder Fehlermeldungen.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re

import httpx

log = logging.getLogger(__name__)

KEY = "openai"  # {"key": verschlüsselt, "on": bool, "checked": ISO, "last4": str}
BASE = "https://api.openai.com/v1"
CHAT_MODEL = "gpt-5-mini"
BIG_MODEL = "gpt-5"          # Premium: schwere Fragen im Chat (mit Monatsbudget)
TRANSCRIBE_MODEL = "gpt-4o-mini-transcribe"
TTS_MODEL = "gpt-4o-mini-tts"
KEY_RE = re.compile(r"^sk-[A-Za-z0-9_\-]{20,300}$")
MAX_OUT = 8000  # Obergrenze Ausgabe-Tokens je Anfrage (inkl. Denk-Tokens) – Kostenbremse
VOICE_MAP = {"Kore": "sage", "Puck": "coral", "Charon": "onyx", "Aoede": "shimmer", "Leda": "nova", "Fenrir": "ash"}
_ROOT = None
_cache: dict = {}


class Unsupported(RuntimeError):
    """Diese Funktion gibt es mit OpenAI (noch) nicht – Aufrufer weichen aus."""


# ---------- Einstellungen ----------

def config(root) -> dict:
    return root.store.get(KEY) or {}


def status(root) -> dict:
    c = config(root)
    return {"has_key": bool(c.get("key")), "on": bool(c.get("on") and c.get("key")), "checked": c.get("checked"),
            "last4": c.get("last4", ""), "model": CHAT_MODEL}


def active_key(root) -> str:
    c = config(root)
    if not (c.get("on") and c.get("key")):
        return ""
    if _cache.get("sealed") != c["key"]:
        from .tenants import unseal
        _cache.update(sealed=c["key"], plain=unseal(root.settings.data_dir, c["key"]))
    return _cache["plain"]


def key() -> str:
    """Aktiver OpenAI-Schlüssel – "" wenn OpenAI aus ist (dann gilt Gemini)."""
    try:
        return active_key(_ROOT) if _ROOT is not None else ""
    except Exception:  # noqa: BLE001
        log.error("OpenAI-Schlüssel konnte nicht entschlüsselt werden")
        return ""


def on() -> bool:
    return bool(key())


def valid_format(k: str) -> bool:
    return bool(KEY_RE.match(k or ""))


async def verify(k: str, client: httpx.AsyncClient | None = None) -> bool:
    """Prüft den Schlüssel bei OpenAI (darf er GPT-5 mini nutzen?). Der Schlüssel wird nirgends protokolliert."""
    c = client or httpx.AsyncClient(timeout=15)
    try:
        r = await c.get(f"{BASE}/models/{CHAT_MODEL}", headers={"Authorization": f"Bearer {k}"})
    finally:
        if client is None:
            await c.aclose()
    return r.status_code == 200


def save(root, k: str | None = None, on_: bool | None = None) -> dict:
    from .tenants import seal
    c = config(root)
    if k is not None:
        c.update(key=seal(root.settings.data_dir, k), checked=root.now().isoformat(timespec="minutes"),
                 last4=k[-4:])
    if on_ is not None:
        if on_ and not c.get("key"):
            raise ValueError("Erst einen geprüften OpenAI-Schlüssel eintragen.")
        c["on"] = bool(on_)
    root.store.set(KEY, c)
    _cache.clear()
    return status(root)


def remove(root) -> dict:
    root.store.set(KEY, {})
    _cache.clear()
    return status(root)


# ---------- Übersetzung Gemini-Format -> OpenAI ----------

def _schema(s):
    """Gemini-Schema -> JSON-Schema für OpenAI (Typen klein, nur bekannte Felder)."""
    if isinstance(s, list):
        return [_schema(x) for x in s]
    if not isinstance(s, dict):
        return s
    out = {}
    for k, v in s.items():
        if k == "type" and isinstance(v, str):
            out[k] = v.lower()
        elif k in ("properties",):
            out[k] = {n: _schema(p) for n, p in v.items()}
        elif k in ("items", "anyOf"):
            out[k] = _schema(v)
        elif k in ("description", "enum", "required", "format", "minimum", "maximum", "default"):
            out[k] = v
    if out.get("type") == "array" and "items" not in out:
        out["items"] = {"type": "string"}
    if out.get("type") == "object" and "properties" not in out:
        out["properties"] = {}
    return out


def _tools(body: dict) -> list[dict]:
    out = []
    for t in body.get("tools") or []:
        if "functionDeclarations" not in t:
            raise Unsupported("Dieses Werkzeug gibt es mit OpenAI nicht")
        for d in t["functionDeclarations"]:
            params = _schema(d.get("parameters") or {"type": "object", "properties": {}})
            out.append({"type": "function", "function": {"name": d["name"], "description": d.get("description", "")[:1000],
                                                         "parameters": params}})
    return out


_EXT = {"audio/ogg": "ogg", "audio/webm": "webm", "audio/mp4": "m4a", "audio/m4a": "m4a", "audio/x-m4a": "m4a",
        "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/wav": "wav", "audio/x-wav": "wav", "audio/aac": "m4a",
        "audio/flac": "flac"}


async def _file_part(client, k: str, mime: str, data_b64: str) -> dict:
    mime = (mime or "").split(";")[0].strip().lower()
    if mime.startswith("image/"):
        return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data_b64}"}}
    if mime == "application/pdf":
        return {"type": "file", "file": {"filename": "dokument.pdf", "file_data": f"data:application/pdf;base64,{data_b64}"}}
    if mime.startswith("audio/"):
        text = await transcribe(client, k, base64.b64decode(data_b64), mime)
        return {"type": "text", "text": f"[Sprachnachricht, abgeschrieben]: {text or '(unverständlich)'}"}
    if mime.startswith("text/") or mime in ("application/json", "application/csv"):
        txt = base64.b64decode(data_b64).decode("utf-8", "replace")[:60000]
        return {"type": "text", "text": f"[Datei-Inhalt]\n{txt}"}
    return {"type": "text", "text": f"(Eine Datei vom Typ {mime or 'unbekannt'} kann ich nicht lesen.)"}


async def _messages(client, k: str, body: dict) -> list[dict]:
    msgs: list[dict] = []
    system = "".join(p.get("text", "") for p in (body.get("systemInstruction") or {}).get("parts", []))
    if (body.get("generationConfig") or {}).get("responseMimeType") == "application/json":
        system = (system + "\n\nAntworte ausschließlich mit gültigem JSON.").strip()
    if system:
        msgs.append({"role": "system", "content": system})
    pending: list[str] = []  # IDs der letzten Funktionsaufrufe (Gemini hat keine IDs -> nach Position)
    for i, c in enumerate(body.get("contents") or []):
        parts = c.get("parts") or []
        if c.get("role") == "model":
            text = "".join(p.get("text", "") for p in parts if "text" in p and not p.get("thought"))
            calls = [p["functionCall"] for p in parts if "functionCall" in p]
            m: dict = {"role": "assistant", "content": text or None}
            if calls:
                pending = [f"call_{i}_{j}" for j in range(len(calls))]
                m["tool_calls"] = [{"id": pending[j], "type": "function", "function": {
                    "name": call["name"], "arguments": json.dumps(call.get("args") or {}, ensure_ascii=False)}}
                    for j, call in enumerate(calls)]
            elif not text:
                continue
            msgs.append(m)
            continue
        content: list[dict] = []
        j = 0
        for p in parts:
            if "functionResponse" in p:
                fr = p["functionResponse"]
                cid = pending[j] if j < len(pending) else f"call_{i}_{j}"
                j += 1
                msgs.append({"role": "tool", "tool_call_id": cid,
                             "content": json.dumps(fr.get("response"), ensure_ascii=False, default=str)[:60000]})
            elif "text" in p:
                content.append({"type": "text", "text": p["text"]})
            elif "inlineData" in p or "inline_data" in p:
                d = p.get("inlineData") or p.get("inline_data")
                content.append(await _file_part(client, k, d.get("mimeType", ""), d.get("data", "")))
        if content:
            if all(x["type"] == "text" for x in content):
                msgs.append({"role": "user", "content": "\n\n".join(x["text"] for x in content)})
            else:
                msgs.append({"role": "user", "content": content})
    return msgs


def _to_gemini(data: dict) -> dict:
    """OpenAI-Antwort -> Gemini-Antwort (candidates/parts/usageMetadata)."""
    msg = ((data.get("choices") or [{}])[0]).get("message") or {}
    parts: list[dict] = []
    if msg.get("content"):
        parts.append({"text": msg["content"]})
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except ValueError:
            args = {}
        parts.append({"functionCall": {"name": fn.get("name", ""), "args": args if isinstance(args, dict) else {}}})
    u = data.get("usage") or {}
    return {"candidates": [{"content": {"role": "model", "parts": parts}}],
            "usageMetadata": {"promptTokenCount": u.get("prompt_tokens", 0),
                              "candidatesTokenCount": u.get("completion_tokens", 0),
                              "cachedContentTokenCount": ((u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)}}


def _safe_error(status: int, r: httpx.Response) -> dict:
    """Fehlermeldung ohne Inhalt von OpenAI (könnte Teile des Schlüssels enthalten)."""
    code = ""
    try:
        code = str((r.json().get("error") or {}).get("code") or "")
    except ValueError:
        pass
    if status in (401, 403):
        msg = "OpenAI lehnt den API-Schlüssel ab – bitte im Admin neu eintragen."
    elif code == "insufficient_quota":
        msg = "Das OpenAI-Guthaben bzw. Budget ist aufgebraucht – bitte bei OpenAI aufladen."
    elif status == 429:
        msg = "OpenAI-Limit kurz erreicht – bitte gleich nochmal versuchen."
    else:
        msg = f"OpenAI-Fehler {status}" + (f" ({code})" if re.fullmatch(r"[\w\-]{1,60}", code) else "")
    return {"error": {"message": msg, "code": code}}


async def _stream(client: httpx.AsyncClient, k: str, req: dict, on_delta) -> tuple[int, dict]:
    """Wie eine normale Anfrage, aber Text-Stücke gehen schon während des Schreibens an on_delta."""
    req = {**req, "stream": True, "stream_options": {"include_usage": True}}
    content: list[str] = []
    tcs: dict[int, dict] = {}
    usage: dict = {}
    async with client.stream("POST", f"{BASE}/chat/completions", json=req, timeout=120,
                             headers={"Authorization": f"Bearer {k}"}) as r:
        if r.status_code >= 400:
            await r.aread()
            return r.status_code, _safe_error(r.status_code, r)
        async for line in r.aiter_lines():
            if not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if raw == "[DONE]":
                break
            try:
                ev = json.loads(raw)
            except ValueError:
                continue
            if ev.get("usage"):
                usage = ev["usage"]
            for ch in ev.get("choices") or []:
                delta = ch.get("delta") or {}
                if delta.get("content"):
                    content.append(delta["content"])
                    if not tcs:
                        on_delta(delta["content"])
                for tc in delta.get("tool_calls") or []:
                    e = tcs.setdefault(int(tc.get("index") or 0), {"function": {"name": "", "arguments": ""}})
                    fn = tc.get("function") or {}
                    e["function"]["name"] += fn.get("name") or ""
                    e["function"]["arguments"] += fn.get("arguments") or ""
    msg = {"content": "".join(content) or None, "tool_calls": [tcs[i] for i in sorted(tcs)]}
    return 200, _to_gemini({"choices": [{"message": msg}], "usage": usage})


async def generate(client: httpx.AsyncClient, k: str, body: dict, effort: str = "low", model: str = "",
                   on_delta=None) -> tuple[int, dict]:
    """Eine Gemini-Anfrage über OpenAI ausführen. Gibt (HTTP-Status, Antwort im Gemini-Format) zurück.
    on_delta: Antwort Stück für Stück weitergeben (Live-Anzeige im Chat)."""
    gc = body.get("generationConfig") or {}
    if gc.get("responseModalities") and gc["responseModalities"] != ["TEXT"]:
        raise Unsupported("Bild- oder Tonausgabe über diesen Weg gibt es mit OpenAI nicht")
    req: dict = {"model": model or CHAT_MODEL, "messages": await _messages(client, k, body),
                 "reasoning_effort": effort, "max_completion_tokens": MAX_OUT}
    from .errors import CURRENT_USER
    uid = CURRENT_USER.get()  # feste, nicht zurückführbare Kennung je Konto: OpenAI findet den Zwischenspeicher öfter
    if uid is not None:
        req["prompt_cache_key"] = "ypa-" + hashlib.sha256(f"ypa:{uid}".encode()).hexdigest()[:16]
    tools = _tools(body)
    if tools:
        req["tools"] = tools
    if gc.get("responseMimeType") == "application/json":
        req["response_format"] = {"type": "json_object"}
    if on_delta is not None and not req.get("response_format"):
        return await _stream(client, k, req, on_delta)
    r = await client.post(f"{BASE}/chat/completions", json=req, headers={"Authorization": f"Bearer {k}"}, timeout=120)
    if r.status_code >= 400:
        return r.status_code, _safe_error(r.status_code, r)
    return r.status_code, _to_gemini(r.json())


HELP_TEXT = ("Es klingt, als ginge es dir gerade richtig schlecht. Das ist wichtig, und du musst da nicht allein durch. "
             "Bitte sprich jetzt mit einem Menschen, der helfen kann:\n\n"
             "• Nummer gegen Kummer (Kinder- und Jugendtelefon): 116 111 – kostenlos und anonym\n"
             "• TelefonSeelsorge: 0800 111 0 111 oder 0800 111 0 222 – rund um die Uhr, kostenlos\n"
             "• In akuter Gefahr: Notruf 112\n\n"
             "Du kannst auch einer Person, der du vertraust, sagen, wie es dir geht. Ich bin ein KI-Assistent und kann "
             "keine Hilfe von Menschen ersetzen.")


async def self_harm(client: httpx.AsyncClient, k: str, text: str) -> bool:
    """Kostenlose Sicherheitsprüfung (OpenAI Moderation) – nur Selbstgefährdung. Fehler: nicht blockieren."""
    if not text or len(text) < 4:
        return False
    try:
        r = await client.post(f"{BASE}/moderations", headers={"Authorization": f"Bearer {k}"}, timeout=10,
                              json={"model": "omni-moderation-latest", "input": text[:4000]})
        if r.status_code >= 400:
            return False
        cats = ((r.json().get("results") or [{}])[0]).get("categories") or {}
        return bool(cats.get("self-harm") or cats.get("self-harm/intent") or cats.get("self-harm/instructions"))
    except Exception:  # noqa: BLE001
        return False


async def transcribe(client: httpx.AsyncClient, k: str, audio: bytes, mime: str) -> str:
    ext = _EXT.get((mime or "").split(";")[0].strip().lower(), "m4a")
    r = await client.post(f"{BASE}/audio/transcriptions", headers={"Authorization": f"Bearer {k}"},
                          data={"model": TRANSCRIBE_MODEL, "language": "de"},
                          files={"file": (f"aufnahme.{ext}", audio, mime or "audio/mp4")}, timeout=120)
    if r.status_code >= 400:
        raise RuntimeError(_safe_error(r.status_code, r)["error"]["message"])
    return (r.json().get("text") or "").strip()


async def speak(client: httpx.AsyncClient, k: str, text: str, voice: str) -> bytes:
    """Text -> Sprache als rohes PCM (24 kHz, 16 Bit, mono) – gleiches Format wie bei Gemini."""
    r = await client.post(f"{BASE}/audio/speech", headers={"Authorization": f"Bearer {k}"}, timeout=120, json={
        "model": TTS_MODEL, "input": text[:4000], "voice": VOICE_MAP.get(voice, "sage"), "response_format": "pcm",
        "instructions": "Sprich natürlich, freundlich und locker auf Deutsch."})
    if r.status_code >= 400:
        raise RuntimeError(_safe_error(r.status_code, r)["error"]["message"])
    return r.content
