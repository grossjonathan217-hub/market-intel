"""Videoschnitt mit ffmpeg: Hintergrund-Schnitte + Stimme + Musik + eingebrannte Untertitel."""
from __future__ import annotations

import logging
import random
import subprocess
from pathlib import Path

from .tts import probe_duration

log = logging.getLogger("shorts.render")


def _filter_path(p: Path) -> str:
    return str(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _stretch(seg: tuple[Path, float, float], max_factor: float = 1.35) -> float:
    """Ist der Clip kürzer als die Szene, ihn leicht verlangsamen statt das letzte Bild einzufrieren."""
    path, start, length = seg
    try:
        avail = probe_duration(path) - start
    except Exception:  # noqa: BLE001
        return 1.0
    if avail <= 0 or avail >= length:
        return 1.0
    return min(length / avail, max_factor)


def render(out: Path, voice: Path, ass: Path, duration: float, segments: list[tuple[Path, float, float]],
           music: Path | None, vcfg: dict, rng: random.Random) -> Path:
    W, H, fps = vcfg.get("width", 1080), vcfg.get("height", 1920), vcfg.get("fps", 30)
    args = ["ffmpeg", "-y", "-v", "error", "-stats_period", "30"]
    vf = []
    if segments:
        for path, start, length in segments:
            args += ["-ss", str(start), "-t", str(length), "-i", str(path)]
        punch = float(vcfg.get("punch_zoom", 0.08))
        for i, (_, _, length) in enumerate(segments):
            # tpad+trim: jedes Segment exakt so lang wie geplant, auch wenn der Clip kürzer ist (letztes Bild hält)
            stretch = _stretch(segments[i])
            slow = f"setpts={stretch:.3f}*PTS," if stretch > 1.001 else ""
            f = (f"[{i}:v]{slow}scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                 f"setsar=1,fps={fps},tpad=stop_mode=clone:stop_duration={length},"
                 f"trim=duration={length},setpts=PTS-STARTPTS")
            if punch and i > 0:  # kurzer Zoom-"Punch" bei jedem Schnitt hält die Aufmerksamkeit
                z = f"(1+{punch}*max(0\\,1-t/0.25))"
                f += (f",scale=w='trunc({W}*{z}/2)*2':h='trunc({H}*{z}/2)*2':eval=frame,"
                      f"crop={W}:{H},setsar=1")
            vf.append(f + f",format=yuv420p[s{i}]")
        vf.append("".join(f"[s{i}]" for i in range(len(segments)))
                  + f"concat=n={len(segments)}:v=1:a=0[bgraw]")
        n_v = len(segments)
    else:
        # Ersatz-Hintergrund: langsam animierter Farbverlauf
        c = rng.choice([("0x1a1a2e", "0x16213e", "0x0f3460", "0xe94560"), ("0x0b0c10", "0x1f2833", "0x45a29e", "0x66fcf1"),
                        ("0x2d00f7", "0x6a00f4", "0xbc00dd", "0xf20089")])
        args += ["-f", "lavfi", "-i",
                 f"gradients=s={W}x{H}:r={fps}:d={duration + 1}:speed=0.008:c0={c[0]}:c1={c[1]}:c2={c[2]}:c3={c[3]}:n=4"]
        vf.append("[0:v]format=yuv420p[bgraw]")
        n_v = 1
    args += ["-i", str(voice)]
    vi = n_v
    if music:
        args += ["-stream_loop", "-1", "-i", str(music)]
    bar = ""
    if vcfg.get("progress_bar", True):  # Fortschrittsbalken unten: Zuschauer bleiben bis zum Ende
        bar = (f",drawbox=x=0:y=ih-14:w='iw*t/{duration + 0.6:.2f}':h=14:"
               f"color={vcfg.get('progress_color', '0xFFE500')}@0.95:t=fill")
    vf.append(f"[bgraw]eq=brightness=-0.04:saturation={vcfg.get('saturation', 1.15)}:contrast=1.05,"
              f"ass='{_filter_path(ass)}'{bar}[v]")
    if music:
        vol = vcfg.get("music_volume", 0.1)
        vf.append(f"[{vi + 1}:a]volume={vol},afade=t=in:d=1[m];[{vi}:a]apad=pad_dur=0.6[vo];"
                  f"[vo][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                  f"loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    else:
        vf.append(f"[{vi}:a]apad=pad_dur=0.6,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    total = round(duration + 0.6, 2)
    args += ["-filter_complex", ";".join(vf), "-map", "[v]", "-map", "[a]", "-t", str(total),
             "-c:v", "libx264", "-preset", vcfg.get("preset", "veryfast"), "-crf", str(vcfg.get("crf", 21)),
             "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(fps),
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out)]
    log.info("Rendere %s (%.1f s, %d Schnitte)", out.name, total, len(segments))
    res = subprocess.run(args, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg fehlgeschlagen: {res.stderr[-1500:]}")
    return out
