"""Sprachantworten: Text -> Gemini-Sprachausgabe -> Telegram-Sprachnachricht.

Modus (einstellbar per Chat, Funktion set_voice_replies):
  aus   – nur Text
  auto  – wenn du eine Sprachnachricht schickst, antworte ich zusätzlich per Sprache (Standard)
  immer – jede Antwort zusätzlich als Sprachnachricht
Zusätzlich kann der Morgenbrief vorgelesen werden.
"""
from __future__ import annotations

import asyncio
import io
import logging
import re
import shutil
import wave

from .services import Services

log = logging.getLogger(__name__)

MODES = ("aus", "auto", "immer")
MAX_SPOKEN = 1500
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]")


def settings(svc: Services) -> dict:
    return svc.store.get("voice", {"mode": "auto", "morning": False, "voice": None})


def wants_voice(svc: Services, user_sent_voice: bool) -> bool:
    mode = settings(svc).get("mode", "auto")
    return mode == "immer" or (mode == "auto" and user_sent_voice)


def speakable(text: str) -> str:
    t = _EMOJI.sub("", text)
    t = re.sub(r"[*_`#>]", "", t)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"\n\s*•\s*", "\n", t)
    t = re.sub(r"[ \t]+", " ", t).strip()
    if len(t) > MAX_SPOKEN:
        t = t[:MAX_SPOKEN].rsplit(".", 1)[0] + ". Den Rest findest du im Text."
    return t


def pcm_to_wav(pcm: bytes, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


async def pcm_to_ogg(pcm: bytes, rate: int = 24000) -> bytes | None:
    """Wandelt in eine echte Telegram-Sprachnachricht (OGG/Opus) um. None, wenn ffmpeg fehlt."""
    if not shutil.which("ffmpeg"):
        return None
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "pipe:0",
        "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await proc.communicate(pcm)
    if proc.returncode != 0:
        log.error("ffmpeg-Fehler: %s", err.decode(errors="ignore")[:300])
        return None
    return out


async def send_spoken(svc: Services, text: str) -> bool:
    """Liest den Text vor und schickt ihn als Sprachnachricht. Fehler werden nur geloggt."""
    if svc.llm is None or not hasattr(svc.wa, "send_voice"):
        return False
    spoken = speakable(text)
    if not spoken:
        return False
    try:
        await svc.wa.chat_action("record_voice")
        pcm = await svc.llm.speak(spoken, settings(svc).get("voice") or svc.settings.gemini_tts_voice)
        ogg = await pcm_to_ogg(pcm)
        if ogg:
            return await svc.wa.send_voice(ogg)
        return await svc.wa.send_voice(pcm_to_wav(pcm), "antwort.wav", "audio/wav")
    except Exception:  # noqa: BLE001 – Sprachausgabe ist ein Extra, der Text ist schon da
        log.exception("Sprachausgabe fehlgeschlagen")
        return False
