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


def download_urls(urls: list[str], cache: Path) -> list[Path]:
    """Lädt Hintergrundvideos von Direkt-Links einmalig herunter (Zwischenspeicher bleibt erhalten)."""
    import hashlib

    cache.mkdir(parents=True, exist_ok=True)
    out = []
    for url in urls or []:
        dest = cache / (hashlib.sha1(url.encode()).hexdigest()[:12] + ".mp4")
        if not dest.exists():
            log.info("Lade Hintergrundvideo: %s", url[:80])
            try:
                with requests.get(url, stream=True, timeout=300) as r:
                    r.raise_for_status()
                    with open(dest.with_suffix(".part"), "wb") as fh:
                        for chunk in r.iter_content(1 << 20):
                            fh.write(chunk)
                dest.with_suffix(".part").replace(dest)
            except Exception as e:  # noqa: BLE001
                log.warning("Download fehlgeschlagen (%s): %s", url[:80], e)
                continue
        out.append(dest)
    return out


def prepare(inputs: list[Path], dest_dir: Path, height: int = 1280, part_seconds: int = 120, crf: int = 28) -> list[Path]:
    """Bereitet eigene Videos als Hintergrund auf: Hochformat 9:16 (mittig zugeschnitten), Ton entfernt,
    stark verkleinert und in 2-Minuten-Stücke geteilt – so passen sie ins GitHub-Repo (< 100 MB pro Datei)."""
    import re
    import subprocess

    dest_dir.mkdir(parents=True, exist_ok=True)
    w = height * 9 // 16 // 2 * 2
    made = []
    for src in inputs:
        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", src.stem)[:40]
        pattern = dest_dir / f"{stem}_%03d.mp4"
        res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-an",
                              "-vf", f"scale={w}:{height}:force_original_aspect_ratio=increase,crop={w}:{height},fps=30",
                              "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p",
                              "-f", "segment", "-segment_time", str(part_seconds), "-reset_timestamps", "1",
                              str(pattern)], capture_output=True, text=True)
        if res.returncode != 0:
            log.error("Aufbereitung fehlgeschlagen (%s): %s", src.name, res.stderr[-400:])
            continue
        parts = sorted(dest_dir.glob(f"{stem}_*.mp4"))
        made += parts
        log.info("%s → %d Teile, %.0f MB", src.name, len(parts), sum(p.stat().st_size for p in parts) / 1e6)
    return made
