"""Videoschnitt mit ffmpeg: Hintergrund-Schnitte + Stimme + Musik + eingebrannte Untertitel."""
from __future__ import annotations

import logging
import random
import subprocess
from pathlib import Path

log = logging.getLogger("shorts.render")


def _filter_path(p: Path) -> str:
    return str(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def render(out: Path, voice: Path, ass: Path, duration: float, segments: list[tuple[Path, float, float]],
           music: Path | None, vcfg: dict, rng: random.Random) -> Path:
    W, H, fps = vcfg.get("width", 1080), vcfg.get("height", 1920), vcfg.get("fps", 30)
    args = ["ffmpeg", "-y", "-v", "error", "-stats_period", "30"]
    vf = []
    if segments:
        for path, start, length in segments:
            args += ["-ss", str(start), "-t", str(length), "-i", str(path)]
        for i, (_, _, length) in enumerate(segments):
            # tpad+trim: jedes Segment exakt so lang wie geplant, auch wenn der Clip kürzer ist (letztes Bild hält)
            vf.append(f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                      f"setsar=1,fps={fps},tpad=stop_mode=clone:stop_duration={length},"
                      f"trim=duration={length},setpts=PTS-STARTPTS,format=yuv420p[s{i}]")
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
    vf.append(f"[bgraw]eq=brightness=-0.06:saturation=1.1,ass='{_filter_path(ass)}'[v]")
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
