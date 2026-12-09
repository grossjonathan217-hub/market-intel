"""Sprachausgabe mit Wort-Zeitstempeln (für Wort-für-Wort-Untertitel)."""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("shorts.tts")


@dataclass
class Word:
    text: str
    start: float  # Sekunden
    end: float


def probe_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def estimate_words(text: str, duration: float, lead: float = 0.05) -> list[Word]:
    """Verteilt Wörter proportional zur Zeichenlänge (+Pausen an Satzzeichen) über die Audiodauer."""
    tokens = text.split()
    weights = [len(t) + 2 + (4 if t[-1:] in ".!?" else 2 if t[-1:] in ",;:" else 0) for t in tokens]
    total = sum(weights) or 1
    span = max(duration - 2 * lead, 0.1)
    words, t = [], lead
    for tok, w in zip(tokens, weights):
        d = span * w / total
        words.append(Word(tok, t, t + d * 0.92))
        t += d
    return words


async def _edge(text: str, voice: str, rate: str, out: Path) -> list[Word]:
    import edge_tts

    kw = {"proxy": os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or None}
    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary", **kw)
    words: list[Word] = []
    with open(out, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                s = chunk["offset"] / 1e7
                words.append(Word(chunk["text"], s, s + chunk["duration"] / 1e7))
    return words


def _align_punctuation(words: list[Word], text: str) -> list[Word]:
    """edge-tts liefert Wörter ohne Satzzeichen – für Untertitel die Originalschreibweise übernehmen."""
    tokens = text.split()
    out, j = [], 0
    for w in words:
        core = w.text.strip()
        for k in range(j, min(j + 4, len(tokens))):
            if core and core.lower() in tokens[k].lower():
                out.append(Word(tokens[k], w.start, w.end))
                j = k + 1
                break
        else:
            out.append(w)
    return out


def synthesize(text: str, voice: str, rate: str, out: Path) -> tuple[list[Word], float]:
    """Erzeugt Audio. Reihenfolge: edge-tts (Neural, kostenlos) → espeak-ng (nur Notfall/Test)."""
    try:
        words = asyncio.run(_edge(text, voice, rate, out))
        if out.exists() and out.stat().st_size > 1000:
            dur = probe_duration(out)
            if not words:
                words = estimate_words(text, dur)
            return _align_punctuation(words, text), dur
        raise RuntimeError("leeres Audio")
    except Exception as e:  # noqa: BLE001
        if os.environ.get("SHORTS_REQUIRE_NEURAL_TTS") == "1":
            raise
        log.warning("edge-tts nicht verfügbar (%s) – Ersatzstimme espeak-ng", type(e).__name__)
    if not shutil.which("espeak-ng"):
        raise RuntimeError("Keine Sprachausgabe verfügbar (edge-tts fehlgeschlagen, espeak-ng nicht installiert)")
    wav = out.with_suffix(".wav")
    lang = voice.split("-")[0] if "-" in voice else "de"
    subprocess.run(["espeak-ng", "-v", lang, "-s", "165", "-w", str(wav), text], check=True, capture_output=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-c:a", "libmp3lame", "-b:a", "128k", str(out)], check=True)
    wav.unlink(missing_ok=True)
    dur = probe_duration(out)
    return estimate_words(text, dur), dur
