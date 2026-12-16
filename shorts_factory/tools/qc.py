#!/usr/bin/env python3
"""Automatic quality check of finished videos (replaces manual watching).

    python tools/qc.py output/*.mp4

Per video: duration > 60 s, 1080x1920, loudness ~ -14 LUFS, true peak, blank (white/black)
or frozen frames, and a contact sheet output/<id>_qc.png (16 frames) to glance at once.
Prints one compact line per video; exit code 1 if any FAIL.
"""
import json
import os
import re
import subprocess
import sys

import numpy as np


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def probe(f):
    j = json.loads(run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,codec_type",
                        "-of", "json", f]).stdout)
    v = [s for s in j["streams"] if s["codec_type"] == "video"][0]
    return float(j["format"]["duration"]), v["width"], v["height"], any(s["codec_type"] == "audio" for s in j["streams"])


def loudness(f):
    err = run(["ffmpeg", "-hide_banner", "-nostats", "-i", f, "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
    i = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    tp = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", err)
    return float(i[-1]) if i else None, float(tp[-1]) if tp else None


def frames(f, fps=2):
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-vf", f"fps={fps},scale=36:64", "-f", "rawvideo",
                          "-pix_fmt", "gray", "-"], capture_output=True).stdout
    return np.frombuffer(out, np.uint8).reshape(-1, 64, 36).astype(float)


def main():
    bad = False
    for f in sys.argv[1:]:
        issues = []
        dur, w, h, has_a = probe(f)
        if dur < 60:
            issues.append(f"too short {dur:.1f}s")
        if (w, h) != (1080, 1920):
            issues.append(f"size {w}x{h}")
        if not has_a:
            issues.append("no audio")
        lufs, tp = loudness(f)
        if lufs is None or abs(lufs + 14) > 1.5:
            issues.append(f"loudness {lufs} LUFS")
        if tp is not None and tp > -0.5:
            issues.append(f"peak {tp} dBFS")
        fr = frames(f)
        means = fr.mean(axis=(1, 2))
        blank = [i / 2 for i, m in enumerate(means) if m > 235 or m < 6]
        if blank:
            issues.append(f"blank frames at {blank[:5]}s")
        diffs = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
        frozen = int((diffs < 0.3).sum())
        if frozen > 4:
            issues.append(f"{frozen} frozen seconds/2")
        sheet = os.path.splitext(f)[0] + "_qc.png"
        run(["ffmpeg", "-v", "error", "-y", "-i", f, "-vf", f"fps={16 / dur:.4f},scale=180:320,tile=8x2", "-frames:v", "1", sheet])
        status = "FAIL" if issues else "PASS"
        bad |= bool(issues)
        print(f"[{status}] {os.path.basename(f)}  {dur:.1f}s  {w}x{h}  {lufs} LUFS  peak {tp}  "
              f"{'; '.join(issues) if issues else 'ok'}  sheet: {sheet}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
