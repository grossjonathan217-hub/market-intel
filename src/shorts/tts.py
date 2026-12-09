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
    speaker: str = "erzaehler"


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
    female = any(n in voice for n in ("Seraphina", "Katja", "Amala", "Louisa", "Elke", "Gisela", "Tanja", "Maja"))
    variant = f"{lang}+{'f' if female else 'm'}{1 + sum(map(ord, voice)) % 5}"  # unterscheidbare Ersatzstimmen
    subprocess.run(["espeak-ng", "-v", variant, "-s", "165", "-w", str(wav), text], check=True, capture_output=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-c:a", "libmp3lame", "-b:a", "128k", str(out)], check=True)
    wav.unlink(missing_ok=True)
    dur = probe_duration(out)
    return estimate_words(text, dur), dur


# ------------------------------------------------------------------ mehrere Sprecher
def assign_voices(story: dict, voices: dict | list, rng, max_voices: int = 3) -> dict[str, str]:
    """Erzähler + eigene Stimme je Person (passend zum Geschlecht, nie gleich wie der Erzähler)."""
    if isinstance(voices, list):  # alte Konfiguration: eine Liste
        voices = {"m": voices, "f": voices}
    pools = {g: list(v) for g, v in voices.items() if v}
    ng = story.get("narrator_gender", "m") if story.get("narrator_gender", "m") in pools else next(iter(pools))
    mapping = {"erzaehler": rng.choice(pools[ng])}
    used = {mapping["erzaehler"]}
    genders = {c["name"]: c.get("gender", "m") for c in story.get("characters", [])}
    speakers = [x["speaker"] for x in story["segments"] if x["speaker"] != "erzaehler"]
    for sp in dict.fromkeys(speakers):
        g = genders.get(sp, "m") if genders.get(sp, "m") in pools else ng
        fresh = [v for v in pools[g] if v not in used]
        if fresh and len(used) < max_voices:
            mapping[sp] = rng.choice(fresh)
            used.add(mapping[sp])
        else:  # Stimmen-Limit: eine vorhandene Nicht-Erzähler-Stimme gleichen Geschlechts wiederverwenden
            others = [v for k, v in mapping.items() if k != "erzaehler" and v in pools[g]] or \
                     [v for v in pools[g] if v != mapping["erzaehler"]] or pools[g]
            mapping[sp] = rng.choice(others)
    return mapping


def synthesize_segments(segments: list[dict], voice_map: dict[str, str], rate: str, out: Path,
                        gap: float = 0.12) -> tuple[list[Word], float]:
    """Spricht jedes Segment mit der Stimme seines Sprechers und fügt alles exakt aneinander."""
    parts, words, t = [], [], 0.0
    tmp = out.parent / "_tts"
    tmp.mkdir(exist_ok=True)
    for i, seg in enumerate(segments):
        voice = voice_map.get(seg["speaker"], voice_map["erzaehler"])
        mp3 = tmp / f"{i:03d}.mp3"
        ws, _ = synthesize(seg["text"], voice, rate, mp3)
        wav = tmp / f"{i:03d}.wav"  # unkomprimiert → exakte Längen, keine Verschiebung der Untertitel
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-af", f"apad=pad_dur={gap}",
                        "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)], check=True)
        d = probe_duration(wav)
        words += [Word(w.text, w.start + t, w.end + t, seg["speaker"]) for w in ws]
        parts.append(wav)
        t += d
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts), "utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c:a", "libmp3lame", "-b:a", "192k", str(out)], check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    return words, probe_duration(out)
