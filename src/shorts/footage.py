"""Hintergrundmaterial: eigene Clips → Pexels (lizenzfrei) → animierter Farbverlauf."""
from __future__ import annotations

import logging
import os
import random
from pathlib import Path

import requests

from .tts import probe_duration

log = logging.getLogger("shorts.footage")
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".aac"}


def local_files(folder: Path, exts: set[str]) -> list[Path]:
    return sorted(p for p in folder.glob("**/*") if p.suffix.lower() in exts) if folder.exists() else []


def pexels_clips(queries: list[str], cache: Path, rng: random.Random, want: int = 4) -> list[Path]:
    """Lädt hochkant Stockvideos von Pexels (kostenlos, kommerziell nutzbar). Braucht PEXELS_API_KEY."""
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        return []
    cache.mkdir(parents=True, exist_ok=True)
    found: list[Path] = []
    for q in rng.sample(queries, len(queries)):
        if len(found) >= want:
            break
        try:
            r = requests.get("https://api.pexels.com/videos/search", headers={"Authorization": key}, timeout=30,
                             params={"query": q, "orientation": "portrait", "size": "medium", "per_page": 15})
            r.raise_for_status()
            vids = r.json().get("videos", [])
        except Exception as e:  # noqa: BLE001
            log.warning("Pexels-Suche '%s' fehlgeschlagen: %s", q, e)
            continue
        rng.shuffle(vids)
        for v in vids[:3]:
            if v.get("duration", 0) < 5:
                continue
            files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4"
                     and (f.get("height") or 0) >= 1280 and (f.get("height") or 0) <= 2560
                     and (f.get("height") or 0) > (f.get("width") or 0)]
            if not files:
                continue
            f = min(files, key=lambda x: abs(x["height"] - 1920))
            dest = cache / f"pexels_{v['id']}.mp4"
            if not dest.exists():
                try:
                    with requests.get(f["link"], stream=True, timeout=120) as resp:
                        resp.raise_for_status()
                        with open(dest, "wb") as fh:
                            for chunk in resp.iter_content(1 << 20):
                                fh.write(chunk)
                except Exception as e:  # noqa: BLE001
                    log.warning("Pexels-Download fehlgeschlagen: %s", e)
                    dest.unlink(missing_ok=True)
                    continue
            found.append(dest)
    return found


def plan_segments(clips: list[Path], total: float, cut_range: tuple[float, float],
                  rng: random.Random) -> list[tuple[Path, float, float]]:
    """Zufällige Ausschnitte (Datei, Start, Länge), die zusammen die Videolänge abdecken."""
    durations = {}
    for c in clips:
        try:
            durations[c] = probe_duration(c)
        except Exception:  # noqa: BLE001
            log.warning("Clip unlesbar, übersprungen: %s", c)
    usable = [c for c, d in durations.items() if d >= 2]
    if not usable:
        return []
    segs, t, last = [], 0.0, None
    while t < total:
        seg_len = min(rng.uniform(*cut_range), total - t + 0.5)
        choices = [c for c in usable if c != last] or usable
        c = rng.choice(choices)
        d = durations[c]
        seg_len = min(seg_len, d)
        start = rng.uniform(0, max(d - seg_len, 0))
        segs.append((c, round(start, 2), round(seg_len, 2)))
        t += seg_len
        last = c
    return segs
